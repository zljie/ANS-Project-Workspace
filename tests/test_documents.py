import sys
from concurrent.futures import ThreadPoolExecutor

from base import Sandbox, read, tree, write
from scenario import Scenario


class DocumentsTest(Scenario):
    def setUp(self):
        super().setUp()
        self.configure()

    def test_file_only_handoff_ignores_self_reported_status(self):
        row = read(self.task)
        row["status"] = "done"
        row["blockers"] = ["awaiting independent verification"]
        write(self.task, row)
        before = tree(self.ws)
        data = self.call("status", cwd=self.home)
        self.assertIn("GSC-1", str(data["coverage"]))
        self.assertIn("AC-1", str(data["coverage"]))
        self.assertIn("TASK-1", str(data["coverage"]))
        self.assertEqual(data["facts"]["tested"], "NOT_RUN")
        self.assertEqual(data["facts"]["coded"]["TASK-1"], "PRESENT")
        self.assertEqual(data["facts"]["committed"]["TASK-1"], "MATCH")
        self.assertIn("independent verification", self.call("status", as_json=False))
        self.assertEqual(tree(self.ws), before)
        (self.code / "calc.py").write_text("changed")
        facts = self.call("status")["facts"]
        self.assertEqual(facts["coded"]["TASK-1"], "PRESENT")
        self.assertEqual(facts["committed"]["TASK-1"], "UNCONFIRMED")

    def test_identity_and_dangling_authority_links(self):
        task = read(self.task)
        for changes in [
            {"project": "other"},
            {"id": "TASK-2"},
            {"story": "STORY-2"},
            {"ac": ["AC-2"]},
            {"repo": "typo"},
            {"env": "unlisted"},
            {"revision": True},
            {"inputs": [".env"]},
            {"updated_at": "never"},
        ]:
            with self.subTest(changes=changes):
                write(self.task, {**task, **changes})
                self.assertTrue(self.call("status", code=1)["errors"])
        write(self.task, task)
        story_path = self.ws / "Project-Scrum/stories/STORY-1.json"
        story = read(story_path)
        story["criteria"][0]["gsc"] = "GSC-missing"
        write(story_path, story)
        self.assertIn("unknown GSC", str(self.call("doctor", code=1)))

    def test_wiki_portable_old_revisions_and_conflict(self):
        args = ("cite", "code", "calc.py", "--title", "Arithmetic")
        page = self.call(*args)["page"]
        original = tree(self.ws)
        self.call(*args)
        self.call(*args[:-1], "Conflict", code=1)
        self.assertEqual(original, tree(self.ws))
        path = self.ws / "Project-Wiki/wiki" / page
        self.assertNotIn("return a + b", path.read_text())
        self.assertEqual(self.call("status")["wiki"]["review"], [])
        (self.code / "calc.py").write_text("def add(a,b):return a+b")
        self.commit(self.code)
        updated = self.call(*args)["page"]
        self.assertNotEqual(page, updated)
        self.assertTrue(path.is_file())
        self.assertIn("historical source", str(self.call("status")["wiki"]["review"]))
        (self.ws / "Project-Wiki/wiki/knowledge/link.md").write_text(
            path.read_text() + "\n[wrong](/%2e%2e/%2e%2e/.env)\n"
        )
        self.assertIn("escapes OKF", str(self.call("status")["wiki"]["review"]))
        (self.ws / "Project-Wiki/wiki/knowledge/escape").symlink_to(self.home)
        self.assertIn("symbolic link", str(self.call("doctor", code=1)))

    def test_cite_concurrent_duplicate_and_protected_paths(self):
        def cite(_):
            return self.call("cite", "code", "calc.py", "--title", "Arithmetic")

        with ThreadPoolExecutor(max_workers=2) as pool:
            pages = list(pool.map(cite, range(2)))
        self.assertEqual(pages[0]["page"], pages[1]["page"])
        self.assertEqual((self.ws / "Project-Wiki/wiki/log.md").read_text().count(pages[0]["page"]), 1)
        for name in [".env", "x/../calc.py", ".git/config", "credentials.json", "/etc/passwd"]:
            self.call("cite", "code", name, "--title", "rejected", code=1)

    def test_changed_authority_paths_and_unknown_capability(self):
        m = read(self.ws / "project.yaml")
        (self.ws / "Project-Scrum").rename(self.ws / "delivery")
        m["modules"]["scrum"] = "delivery"
        write(self.ws / "project.yaml", m)
        data = self.call("status")
        self.assertEqual(data["sources"]["TASK-1"], "delivery/tasks/TASK-1.json")
        self.assertEqual(data["capabilities"]["model"], "UNVERIFIED")

    def test_machine_schemas_are_exportable(self):
        for name in (
            "project",
            "instance",
            "lock",
            "goal",
            "story",
            "task",
            "run",
            "artifact",
            "verification",
            "release",
            "acceptance",
        ):
            schema = self.call("schema", name)
            self.assertEqual(schema["type"], "object")
            self.assertFalse(schema["additionalProperties"])
            self.assertTrue(schema["required"])


class RecoveryTest(Sandbox):
    def test_interrupted_init_replay_and_mismatched_content(self):
        # Crash after writing the recoverable intent. Exercise the real CLI with Git absent.
        old = self.env["PATH"]
        # A pristine Python-only bin avoids incidental Git in the system Python directory.
        binaries = self.tmp / "python-bin"
        binaries.mkdir()
        (binaries / "python3").symlink_to(sys.executable)
        self.env["PATH"] = str(binaries)
        report = self.call("init", "--id", "recover", code=1)
        self.assertIn("management Git", str(report))
        self.env["PATH"] = old
        journal = self.ws / ".awp-init.json"
        self.assertTrue(journal.exists())
        file = self.ws / "AGENTS.md"
        old_guide = file.read_bytes()
        file.write_text("concurrent user content")
        self.call("init", code=1)
        self.assertEqual(file.read_text(), "concurrent user content")
        file.write_bytes(old_guide)
        self.call("init")
        self.assertFalse(journal.exists())
        self.assertEqual(self.call("status")["project"]["id"], "recover")

    def test_nested_link_and_existing_nested_workspace(self):
        self.init()
        self.call("init", self.ws / "nested", code=1)
        self.call("init", self.ws / ".git/unsafe", code=1)
        self.init(ws=self.tmp / "separate", project="another")
        (self.tmp / "separate").rename(self.ws / "nested")
        self.call("attach", "nested", code=1)
        before = tree(self.home)
        (self.tmp / "via").symlink_to(self.home)
        self.call("init", self.tmp / "via/escape", code=1)
        self.assertEqual(tree(self.home), before)

    def test_noncanonical_external_mapping(self):
        self.init()
        outside = self.repo(self.tmp / "outside")
        self.call("attach", outside, "--external")
        local = self.ws / ".awp-local/repos/outside.json"
        write(local, {"project": "other", "path": str(outside)})
        self.assertIn("another project", str(self.call("doctor", code=1)))

    def test_failure_preserves_ignored_raw_and_git(self):
        self.init()
        for path in (
            ".awp-local/receipt.key",
            "Project-ANS/runtime/cache",
            "Project-Evidence/raw/private",
            "Project-Wiki/raw/customer",
            ".env.test",
        ):
            self.assertEqual(self.git(self.ws, "check-ignore", path), path)
        self.assertEqual(self.git(self.ws, "remote"), "")
