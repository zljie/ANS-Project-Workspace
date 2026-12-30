"""Verify an additive 1.5 upgrade independently of a live business project."""
from base import Sandbox, read, tree, write


class Upgrade20(Sandbox):
    def setUp(self):
        super().setUp()
        self.init()
        self.path = self.ws / "project.yaml"
        manifest = read(self.path)
        manifest["awp_version"] = "1.5"
        write(self.path, manifest)
        self.path.chmod(0o640)
        self.original = self.path.read_bytes()

    def test_no_upgrade_on_read_and_exact_rollback(self):
        custom = self.ws / "Project-ANS/policies/existing.md"
        custom.write_text("team-specific")
        before = tree(self.ws)
        self.call("status")
        self.call("align", "status", code=1)
        self.call("loop", "status", code=1)
        preview = self.call("migrate", "--dry-run")
        self.assertEqual(tree(self.ws), before)
        self.assertEqual(preview["detail"]["from"], "1.5")
        self.assertEqual(preview["detail"]["to"], "2.2")
        self.assertEqual(preview["writes"], ["project.yaml"])
        self.call("migrate", "--confirm", preview["transaction"])
        self.assertEqual(read(self.path)["awp_version"], "2.2")
        self.assertEqual(self.call("align", "status")["status"], "UNFROZEN")
        undo = self.call("rollback", preview["transaction"], "--dry-run")
        self.call("rollback", preview["transaction"], "--confirm", undo["confirmation"])
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.assertEqual(custom.read_text(), "team-specific")

    def test_reservations_collisions_and_post_upgrade_dependency(self):
        for name in ("Project-Control/contracts", "Project-Scrum/loops", "Project-Evidence/independent"):
            path = self.ws / name
            path.write_text("pre-existing custom file")
            self.assertIn("reserved", self.call("migrate", "--dry-run", code=1)["error"])
            self.assertEqual(path.read_text(), "pre-existing custom file")
            path.unlink()
        preview = self.call("migrate", "--dry-run")
        self.call("migrate", "--confirm", preview["transaction"])
        custom = self.ws / "Project-Scrum/retrospectives/after.md"
        custom.write_text("new work")
        self.call("rollback", preview["transaction"], "--dry-run", code=1)
        self.assertEqual(custom.read_text(), "new work")

    def test_unrelated_linked_skill_store_does_not_change_upgrade_scope(self):
        shared = self.tmp / "shared"
        (shared / "skills/awp-goal").mkdir(parents=True)
        (shared / "skills/awp-goal/SKILL.md").write_text("existing user installation")
        before = tree(shared)
        (self.ws / ".agents").symlink_to(shared)
        preview = self.call("migrate", "--dry-run")
        self.call("migrate", "--confirm", preview["transaction"])
        self.call("skill", "install", "--dry-run", code=1)
        self.assertEqual(tree(shared), before)
