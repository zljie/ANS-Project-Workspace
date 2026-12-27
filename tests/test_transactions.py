"""Run both 1.5 distribution entry points via the public argv contract."""
from pathlib import Path
from base import Sandbox, tree, read, write
import json
import stat


class TransactionTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.init()
        self.manifest = self.ws / 'project.yaml'
        self.assertEqual(read(self.manifest)['awp_version'], '1.5')

    def old(self):
        raw = read(self.manifest)
        raw['awp_version'] = '1.0'
        self.manifest.write_text(json.dumps(raw, separators=(',', ':')) + '\n')
        self.manifest.chmod(0o640)
        return self.manifest.read_bytes()

    def apply(self, *argv):
        before = tree(self.ws)
        preview = self.call(*argv, '--dry-run')
        self.assertEqual(before, tree(self.ws))
        key = preview['transaction']
        self.assertEqual(self.call(*argv, '--confirm', key)['action'], 'applied')
        return key

    def undo(self, key):
        preview = self.call('rollback', key, '--dry-run')
        self.call('rollback', key, '--confirm', key, code=1)
        self.assertEqual(self.call('rollback', key, '--confirm', preview['confirmation'])['action'], 'restored')
        self.call('rollback', key, '--dry-run', code=1)

    def test_upgrade_requires_confirmation_and_restores_exact_bytes_and_mode(self):
        original = self.old()
        custom = self.ws / 'Project-ANS/policies/custom.md'
        custom.write_text('extension\n')
        before = tree(self.ws)
        self.call('migrate', code=2)
        self.call('migrate', '--confirm', 'no', code=1)
        self.call('attach', './code', code=1)
        self.assertEqual(before, tree(self.ws))
        key = self.apply('migrate')
        self.assertEqual(read(self.manifest)['awp_version'], '1.5')
        self.assertEqual(custom.read_text(), 'extension\n')
        self.undo(key)
        self.assertEqual(original, self.manifest.read_bytes())
        self.assertEqual(stat.S_IMODE(self.manifest.stat().st_mode), 0o640)
        self.assertEqual(custom.read_text(), 'extension\n')

    def test_change_after_preview_or_after_apply_never_clobbered(self):
        self.old()
        ref = self.call('migrate', '--dry-run')['transaction']
        custom = self.ws / 'Project-ANS/policies/custom.md'
        custom.write_text('different\n')
        self.call('migrate', '--confirm', ref, code=1)
        key = self.apply('migrate')
        self.manifest.write_text(self.manifest.read_text() + ' ')
        current = tree(self.ws)
        self.call('rollback', key, '--dry-run', code=1)
        self.assertEqual(current, tree(self.ws))

    def test_onboard_no_source_mutation_and_no_stale_head(self):
        repo = self.repo(self.tmp / 'service', {'src.txt':'v1'})
        args = ['migrate', '--source', repo, '--id', 'sample', '--authorization', 'fixture:read']
        preview = self.call(*args, '--dry-run')
        (repo / 'src.txt').write_text('v2')
        self.call(*args, '--confirm', preview['transaction'], code=1)
        self.commit(repo)
        self.call(*args, '--confirm', preview['transaction'], code=1)
        before = tree(repo)
        key = self.apply(*args)
        self.assertEqual(read(self.manifest)['repositories'][0]['id'], 'sample')
        self.assertTrue((self.ws / '.awp-local/repos/sample.json').exists())
        self.undo(key)
        self.assertFalse((self.ws / '.awp-local/repos/sample.json').exists())
        self.assertEqual(before, tree(repo))

    def test_inflight_and_links_block_onboarding(self):
        repo = self.repo(self.tmp / 'legacy', {'wiki/workitems/active.md':'pending'})
        args = ['migrate', '--source', repo, '--id', 'other', '--authorization', 'fixture:read']
        before = tree(repo)
        self.call(*args, '--dry-run', code=1)
        self.assertEqual(before, tree(repo))
        unsafe = self.tmp / 'shortcut'
        unsafe.symlink_to(repo)
        args[2] = unsafe
        self.call(*args, '--dry-run', code=1)
        self.assertEqual(read(self.manifest)['repositories'], [])

    def batch(self):
        spec = dict(project="orbit", author="test", at="2026-12-01T12:30:30Z", records={})
        for kind in ['goal', 'decision', 'story']:
            domain = 'Scrum' if kind == 'story' else 'Control'
            item = read(self.ws / f'Project-{domain}/templates/{kind}.json')
            for field in ['project', 'author', 'revision', 'updated_at']:
                item.pop(field)
            spec['records'][kind] = [item]
        return spec

    def test_batch_preflights_complete_graph_and_refuses_duplicates(self):
        spec = self.batch()
        file = self.tmp / 'batch.json'
        args = ['plan', '--file', file]
        before = tree(self.ws)
        spec['records']['decision'][0]['id'] = 'DECISION-1'
        write(file, spec)
        self.call(*args, '--dry-run', code=1)
        spec['records']['decision'][0]['id'] = 'DEC-1'
        spec['records']['story'][0]['goal'] = 'GOAL-nonexistent'
        write(file, spec)
        self.call(*args, '--dry-run', code=1)
        self.assertEqual(before, tree(self.ws))
        write(file, self.batch())
        key = self.apply(*args)
        self.assertTrue((self.ws/'Project-Scrum/stories/STORY-1.json').exists())
        self.call(*args, '--dry-run', code=1)
        self.undo(key)
        self.assertFalse((self.ws/'Project-Control/goals/GOAL-1.json').exists())

    def test_interrupted_batch_blocks_writers_and_recovers(self):
        file = self.tmp / 'batch.json'
        write(file, self.batch())
        key = self.apply('plan', '--file', file)
        (self.ws/'Project-Scrum/stories/STORY-1.json').unlink()
        write(self.ws/'.awp-local/transactions/pending.json', {"id": key})
        self.assertIn('transaction', str(self.call('doctor', code=1)))
        self.call('plan', '--file', file, '--dry-run', code=1)
        self.undo(key)
        self.assertFalse((self.ws/'Project-Control/decisions/DEC-1.json').exists())
        self.assertFalse((self.ws/'.awp-local/transactions/pending.json').exists())

    def test_backup_is_local_and_tamper_evident(self):
        self.old()
        key = self.apply('migrate')
        backup = self.ws/f'.awp-local/transactions/{key}.backup.json'
        record = read(backup)
        record['intent']['entries'][0]['path'] = '../not-ours'
        write(backup, record)
        self.call('rollback', key, '--dry-run', code=1)
        self.assertEqual(read(self.manifest)['awp_version'], '1.5')
