"""No model is required for CI. Exercise materialized SKILL.md and each host-facing read-only route."""
import hashlib
import os
import subprocess
import unittest
from pathlib import Path

from base import ANS, ROOT, Sandbox, read, tree, write
from relay_fixture import CACHE, PW, RelayFixture


def install(suite):
    before = tree(suite.ws)
    info = suite.call("skill", "status")
    suite.assertEqual(info["status"], "MISSING")
    tx = suite.call("skill", "install", "--dry-run")
    suite.assertEqual(before, tree(suite.ws))
    suite.call("skill", "install", "--confirm", tx["transaction"])
    installed = suite.call("skill", "status")
    suite.assertEqual(installed["status"], "INSTALLED")
    suite.assertEqual(installed["host_activation"], "UNVERIFIED")
    path = suite.ws / ".agents/skills/awp-goal/SKILL.md"
    suite.assertEqual(path.read_bytes(), (ROOT / "skills/awp-goal/SKILL.md").read_bytes())
    suite.assertEqual(installed["actual"], hashlib.sha256(path.read_bytes()).hexdigest())
    return tx["transaction"], path


class Installation(Sandbox):
    def setUp(self):
        super().setUp()
        self.init()

    def test_project_local_install_conflicts_and_rollback(self):
        key, path = install(self)
        self.assertFalse((self.home / ".agents").exists())
        self.call("skill", "install", "--dry-run", code=1)
        undo = self.call("rollback", key, "--dry-run")
        self.call("rollback", key, "--confirm", undo["confirmation"])
        self.assertFalse(path.exists())
        path.write_text("team customization")
        self.assertEqual(self.call("skill", "status")["status"], "CONFLICT")
        self.call("skill", "install", "--dry-run", code=1)
        self.assertEqual(path.read_text(), "team customization")

    def test_no_root_no_authority_no_external_writes(self):
        other = self.tmp / "ordinary"
        other.mkdir()
        before = tree(other)
        self.call("skill", "context", "--mode", "build", ws=other, code=1)
        self.assertEqual(before, tree(other))
        (self.ws / ".agents").symlink_to(other)
        self.call("skill", "install", "--dry-run", code=1)
        self.assertEqual(before, tree(other))

    def test_consult_discuss_and_review_do_not_start_work(self):
        install(self)
        before = tree(self.ws)
        for mode in ("consult", "explore", "review"):
            result = self.call("skill", "context", "--mode", mode)
            self.assertTrue(result["read_only"])
            self.assertEqual(result["route"], "READ_ONLY")
        self.assertEqual(self.call("skill", "context", "--mode", "fix", code=1)["route"], "NEEDS_SCOPE")
        self.assertEqual(before, tree(self.ws))


@unittest.skipUnless(ANS, "provide the pinned ANS source")
class Workflow(RelayFixture):
    def setUp(self):
        super().setUp()
        self.setup_canvas()
        self.plan_batch()
        install(self)

    def context(self, mode, code=0):
        before = tree(self.ws)
        result = self.call("skill", "context", "--mode", mode, "--goal", "GOAL-1", code=code)
        self.assertEqual(before, tree(self.ws))
        return result

    def test_blocked_acceptance_discussion_scope_and_unauthorized_goal(self):
        for mode in ("build", "fix", "iterate"):
            self.assertEqual(self.context(mode)["route"], "ALIGN")
        self.draft()
        self.assertEqual(self.context("accept", code=1)["route"], "BLOCKED")
        self.assertEqual(self.context("review")["feature_map"][0]["journey"], "readback")
        path = self.ws / "Project-Control/goals/GOAL-1.json"
        goal = read(path)
        goal.update(status="draft", authorization=None)
        write(path, goal)
        self.assertEqual(self.context("build", code=1)["route"], "BLOCKED")
        self.assertEqual(self.context("explore")["route"], "READ_ONLY")
        self.assertFalse((self.ws / "Project-Scrum/loops").exists())

    @unittest.skipUnless(PW and CACHE, "provide browser cache and Playwright")
    def test_installed_entry_through_claim_wait_resume_and_independent_acceptance(self):
        self.freeze()
        self.assertEqual(self.context("build")["route"], "APPROVED_SCOPE")
        self.event("start", mode="delegated")
        self.assertEqual(self.context("resume")["route"], "READ_OUTBOX")
        lease = self.claim()
        self.assertEqual(self.context("resume")["route"], "READ_HANDOFF")
        self.event("pause", reason="break", next_step="inspect worker")
        self.assertEqual(self.context("resume")["route"], "WAIT")
        self.event("resume", reason="same worker verified")
        self.submit(lease)
        self.assertEqual(self.context("accept")["route"], "INDEPENDENT_CHECK")
        self.event("check", web=True)
        result = self.context("accept")
        self.assertEqual(result["route"], "READ_DELIVERY")
        self.assertEqual(result["delivery"]["independent"], "PASS")
        self.assertEqual(result["alignment"]["version"], self.version)
        self.assertEqual(result["delivery"]["owner_acceptance"], "NOT_RUN")
        self.assertEqual(self.context("resume")["route"], "READ_DELIVERY")
        self.assertEqual(self.context("review")["route"], "READ_ONLY")
        okf = os.environ.get("AWP_TEST_OKF")
        if okf:
            import sys
            validator = Path(okf) / "skills/okf-generate/scripts/validate.py"
            proc = subprocess.run([sys.executable, "-B", str(validator), str(self.ws / "Project-Wiki/wiki"),
                                   "--strict", "--json"], cwd=self.tmp, env=self.env, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
