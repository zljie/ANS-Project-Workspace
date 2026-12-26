import json
from concurrent.futures import ThreadPoolExecutor

from base import Sandbox, read, tree, write


class ProjectTest(Sandbox):
    def test_empty_navigation_idempotence_and_move(self):
        self.init()
        original = read(self.ws / "project.yaml")
        self.assertEqual(original["project"]["id"], "orbit")
        self.assertEqual(set(original["modules"]), {"control", "scrum", "ans", "wiki", "evidence"})
        for path in [
            ".git",
            "AGENTS.md",
            ".gitignore",
            "PROJECT.md",
            "Project-Wiki/wiki/index.md",
            "Project-Wiki/wiki/log.md",
            "Project-ANS/skills",
            "Project-Control/templates/goal.json",
            "Project-Scrum/templates/task.json",
            "Project-Evidence/runs",
        ]:
            self.assertTrue((self.ws / path).exists(), path)
        (self.ws / "PROJECT.md").write_text("Hand written")
        before = tree(self.ws)
        self.init()
        self.call("init", "--id", "imposter", code=1)
        self.assertFalse(self.call("doctor", code=1)["ready"])
        self.assertEqual(self.call("status")["facts"]["tested"], "NOT_RUN")
        self.assertEqual(tree(self.ws), before)
        self.ws = self.ws.rename(self.tmp / "changed-name")
        self.assertEqual(self.call("status")["project"]["id"], "orbit")

    def test_nonempty_and_unborn_never_overwritten(self):
        self.ws.mkdir()
        (self.ws / "AGENTS.md").write_text("special")
        before = tree(self.ws)
        self.assertIn("adopt", str(self.call("init", code=1)))
        self.assertEqual(tree(self.ws), before)
        self.init(ws=self.tmp / "other")
        empty = self.tmp / "other" / "code"
        empty.mkdir()
        self.git(empty, "init", "--quiet")
        self.call("attach", "code", ws=self.tmp / "other", code=1)
        self.assertFalse(read(self.tmp / "other/project.yaml")["repositories"])

    def test_external_scan_attach_and_repetition(self):
        existing = self.repo(
            self.tmp / "service",
            {
                "package.json": "{}",
                "wiki/workitems/TASK-46.md": "in progress",
                ".ai/framework-version": "legacy",
                "schema/local.txt": "retained",
            },
        )
        (existing / "local.txt").write_text("dirty")
        before = tree(existing)
        scan = self.call("adopt", "--dry-run", existing)
        self.assertIn("wiki/workitems", str(scan["mappings"]))
        self.assertIn("TASK-46", str(scan["in_flight"]))
        self.assertTrue(scan["repositories"][0]["dirty"])
        self.assertFalse(self.ws.exists())
        self.init()
        self.call("attach", "../service", code=1)
        self.call("attach", existing, code=1)
        self.call("attach", existing, "--external", "--id", "ui")
        full = tree(self.ws)
        self.call("attach", existing, "--external", "--id", "ui")
        self.call("attach", existing, "--external", "--id", "other", code=1)
        self.assertEqual(full, tree(self.ws))
        self.assertNotIn(str(self.tmp), (self.ws / "project.yaml").read_text())
        self.assertEqual(tree(existing), before)

    def test_unsafe_paths_and_duplicate_keys(self):
        self.init()
        self.repo(self.tmp / "outside")
        (self.ws / "via-link").symlink_to(self.tmp / "outside")
        before = tree(self.tmp / "outside")
        self.call("attach", "via-link", code=1)
        self.call("attach", "x/../via-link", code=1)
        manifest = self.ws / "project.yaml"
        original = read(manifest)
        for location in ["../outside", "/etc", ".git", "via-link", "Project-Scrum", "Project-Scrum/sub"]:
            bad = json.loads(json.dumps(original))
            bad["modules"]["control"] = location
            write(manifest, bad)
            self.call("doctor", code=1)
        manifest.write_text('{"project": {}, "project": {}}')
        self.assertIn("duplicate", str(self.call("status", code=1)).lower())
        self.assertEqual(tree(self.tmp / "outside"), before)

    def test_parallel_attach_no_lost_updates(self):
        self.init()
        self.repo(self.ws / "api")
        self.repo(self.ws / "ui", {"package.json": "{}"})
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda name: self.call("attach", name), ["api", "ui"]))
        repos = read(self.ws / "project.yaml")["repositories"]
        self.assertEqual({r["id"] for r in repos}, {"api", "ui"})
        self.assertEqual(len(repos), 2)

    def test_clone_restores_multiple_external_bindings_one_at_a_time(self):
        self.init()
        api = self.repo(self.tmp / "api", {"schema.txt": "v1"})
        ui = self.repo(self.tmp / "ui", {"package.json": "{}"})
        for repo in (api, ui):
            self.call("attach", repo, "--external")
        self.commit(self.ws)
        clone = self.tmp / "fresh-manager"
        self.git(self.tmp, "clone", "--quiet", "--no-hardlinks", str(self.ws), str(clone))
        self.ws = clone
        before = tree(api), tree(ui), (clone / "project.yaml").read_bytes()
        self.call("attach", ui, "--external", "--id", "other", code=1)
        restored = self.call("attach", ui, "--external")
        self.assertEqual(restored["action"], "restored")
        self.assertEqual(restored["pending_bindings"], ["api"])
        self.assertIn("api", str(self.call("doctor", code=1)["errors"]))
        self.call("attach", ui, "--external", "--id", "api", code=1)
        self.assertFalse((clone / ".awp-local/repos/api.json").exists())
        self.assertEqual(self.call("attach", api, "--external")["pending_bindings"], [])
        self.assertEqual(set(self.call("status")["repositories"]), {"api", "ui"})
        self.assertEqual(before, (tree(api), tree(ui), (clone / "project.yaml").read_bytes()))
        self.assertFalse(self.git(clone, "status", "--porcelain"))

    def test_dry_run_mandatory_and_ambiguous_mapping(self):
        self.repo(self.ws, {"wiki/workitems/one": "", "Project-Scrum/tasks/two": ""})
        before = tree(self.ws)
        for name in ("upgrade", "adopt"):
            self.call(name, code=2)
        self.assertTrue(self.call("adopt", "--dry-run", code=1)["conflicts"])
        self.assertEqual(before, tree(self.ws))

    def test_legacy_inspection_precedes_publication(self):
        self.init()
        outside = self.repo(self.tmp / "existing")
        (outside / ".ai").symlink_to(self.home)
        before = tree(self.ws)
        self.call("attach", outside, "--external", code=1)
        self.assertEqual(before, tree(self.ws))
        (outside / ".ai").unlink()
        (outside / "raw/evidence").mkdir(parents=True)
        (outside / "raw/evidence/claimed.json").write_text('{"result":"PASS"}')
        self.assertEqual(self.call("adopt", outside, "--dry-run")["review"]["evidence"], "UNVERIFIED")
        self.assertEqual(before, tree(self.ws))
