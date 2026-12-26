import unittest

from base import ANS, ANS_COMMIT, Sandbox, read, tree

PREVIOUS = "8af8fd2cd0b8973316d75efffe1440aa65b8ac61"


@unittest.skipUnless(ANS, "set AWP_TEST_ANS to the trusted local framework checkout")
class FrameworkTest(Sandbox):
    def setUp(self):
        super().setUp()
        self.init()
        self.repo(self.ws / "api")
        self.call("attach", "api")
        self.options = ["--ans-source", ANS, "--ans-commit", ANS_COMMIT, "--ans-version", "1.3"]
        self.module = self.ws / "Project-ANS"
        self.installed = self.ws / ".awp-local/ans" / ANS_COMMIT

    def test_lock_install_roles_and_local_changes(self):
        result = self.call("instantiate", *self.options, "--role", "test_agent", "--require", "browser")
        lock = read(self.module / "ans.lock.yaml")
        self.assertEqual(lock["commit"], ANS_COMMIT)
        self.assertEqual(
            lock["bootstrap"]["initdir.sh"],
            "affe91a6f409405d8a39c90a70ce0a7ed3560fd05acb97076a28ef0bab666dfb",
        )
        self.assertGreater(len(lock["assets"]), 120)
        self.assertEqual(result["framework_check"]["errors"], 0)
        self.assertIn("pyproject.toml", read(self.module / "bindings/api.json")["markers"])
        self.assertTrue(read(self.module / "profiles/test_agent.json")["skills"])
        (self.module / "skills/business.md").write_text("local rule")
        before = tree(self.ws)
        self.call("instantiate", *self.options, "--role", "test_agent", "--require", "browser")
        self.call("instantiate", *self.options, "--role", "other", code=1)
        self.assertIn("UNVERIFIED", str(self.call("doctor", code=1)))
        self.assertEqual(before, tree(self.ws))
        (self.installed / ".ai/tools/evidence.py").write_text("tampered")
        self.assertIn("evidence.py", str(self.call("doctor", code=1)))
        self.call("instantiate", *self.options, code=1)
        self.assertEqual((self.installed / ".ai/tools/evidence.py").read_text(), "tampered")

    def test_reject_unpinned_version_and_unknown_role(self):
        before = tree(self.ws)
        self.call("instantiate", "--ans-version", "1.3", code=1)
        for commit in ["HEAD", "b275e31", "0" * 40]:
            self.call("instantiate", "--ans-source", ANS, "--ans-commit", commit, code=1)
        self.call("instantiate", *self.options[:4], "--ans-version", "9", code=1)
        self.call("instantiate", *self.options, "--role", "invented", code=1)
        self.assertEqual(tree(self.ws), before)

    def test_native_upgrade_same_version_conflict_and_project_overrides(self):
        self.call("instantiate", *self.options, "--role", "developer_agent")
        (self.module / "skills/extension.md").write_text("keep")
        before = tree(self.ws)
        report = self.call("upgrade", "--dry-run", "--ans-source", ANS, "--ans-commit", PREVIOUS)
        self.assertEqual(report["target"]["version"], "1.3")
        self.assertGreater(report["target"]["verified_reference_assets"], 100)
        self.assertTrue(report["commit_changed"])
        self.assertIn("extension.md", str(report["preserved"]))
        self.assertTrue(report["changes"]["UPDATE"])
        self.assertEqual(tree(self.ws), before)
        (self.installed / "initdir.sh").write_text("edited locally")
        drifted = tree(self.ws)
        preview = self.call("upgrade", "--dry-run", "--ans-source", ANS, "--ans-commit", PREVIOUS, code=1)
        self.assertIn("initdir.sh", preview["changes"]["MERGE"])
        self.assertEqual(tree(self.ws), drifted)
        self.assertEqual(read(self.module / "ans.lock.yaml")["commit"], ANS_COMMIT)

    def test_explicit_extension_preserves_local_skills_and_contracts(self):
        self.call("instantiate", *self.options, "--role", "test_agent")
        local = self.module / "skills/local.md"
        local.write_text("local boundary")
        existing = tree(self.module / "profiles")
        self.repo(self.ws / "web", {"package.json": "{}"})
        self.call("attach", "web")
        self.assertIn("--extend", str(self.call("doctor", code=1)))
        self.call("instantiate", "--extend", "--role", "invented", code=1)
        self.assertEqual(tree(self.module / "profiles"), existing)
        self.call("instantiate", "--extend", "--role", "developer_agent")
        state = read(self.module / "instance.yaml")
        self.assertEqual(set(state["repos"]), {"api", "web"})
        self.assertEqual(set(state["roles"]), {"test_agent", "developer_agent"})
        self.assertIn("package.json", read(self.module / "bindings/web.json")["markers"])
        self.assertEqual(local.read_text(), "local boundary")
        before = tree(self.ws)
        self.call("instantiate", "--extend", "--role", "developer_agent")
        self.assertEqual(before, tree(self.ws))
