"""Offline protocol shape checks and controlled CLI interleavings. Not a native host execution."""
from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from base import ANS, CLI, read, write
from bus_fixture22 import BusFixture
from tools.codexhost_adapter import correlate, sha


class Protocol(unittest.TestCase):
    def sample(self):
        thread, turn, task, cwd = "thread-1", "turn-1", "test synthetic inputs", Path.cwd()
        reply = '{"gate":"FAIL"}'
        start = dict(hostId="local", threadId=thread, turnId=turn, harnessId="codex", cwd=str(cwd))
        terminal = dict(threadId=thread, harnessId="codex", cwd=str(cwd), roleSlug="ans-test",
                        turn=dict(turnId=turn, status="completed"), status="completed", pendingQuestions=[],
                        result=dict(availability="available", text=reply))
        message = dict(turnId=turn, turnNumber=1, status="completed",
                       messages=[dict(role="user", text=task), dict(role="agent", text=reply, phase="final")])
        snapshot = dict(terminal, totalTurns=1, turns=[message])
        return task, start, terminal, snapshot

    def test_codexhost_067_message_contract(self):
        row = correlate("qa", Path.cwd(), *self.sample())
        self.assertEqual(row["thread_sha256"], sha("thread-1"))
        self.assertEqual(row["response"], {"gate": "FAIL"})

    def test_idle_missing_turn_wrong_host_or_count_cannot_confirm_delivery(self):
        task, start, terminal, snapshot = self.sample()
        for change in (dict(turn=None), dict(threadId="different"), dict(roleSlug="lead"),
                       dict(hostId="another"), dict(status="idle"), dict(timedOut=True),
                       dict(pendingQuestions=["waiting"]), dict(totalTurns=2), dict(result=dict(availability="pending"))):
            with self.assertRaises(ValueError):
                correlate("qa", Path.cwd(), task, start, terminal, dict(snapshot, **change))
        with self.assertRaises(ValueError):
            correlate("qa", Path.cwd(), task, start, terminal,
                      dict(snapshot, turn=dict(turnId="turn-1", status="failed")))
        snapshot["turns"][0]["messages"].insert(1, dict(role="user", text="different task"))
        with self.assertRaises(ValueError):
            correlate("qa", Path.cwd(), task, start, terminal, snapshot)
        snapshot["turns"][0]["messages"].pop(1)
        snapshot["turns"][0]["turnId"] = None
        with self.assertRaises(ValueError):
            correlate("qa", Path.cwd(), task, start, terminal, snapshot)


# Interleave a real second CLI call or advance the post-run projection clock to the expert deadline.
INTERLEAVE = """
import json, subprocess, sys
from pathlib import Path
from unittest.mock import patch
source, root, instructions = sys.argv[1:]
sys.path.insert(0, source if Path(source).parent.name == "dist" else str(Path(source).parent))
from awp import cli, delivery, loop, relay
options = json.loads(Path(instructions).read_text())
original_run = delivery.run
original_append = relay.append
def inspect_while_running(*args, **kwargs):
    completed = original_run(*args, **kwargs)
    if "expired" in options:
        loop.now = lambda: options["expired"]
        return completed
    expert = subprocess.run([source, "-C", root, "--json", *options["review"]], capture_output=True,
                            check=True, timeout=60)
    assert json.loads(expert.stdout)["phase"] == "VERIFYING"
    return completed
def append(ws, event, flow, previous, **kwargs):
    if options.get("late") and kwargs.get("stage") == "finish":
        until = kwargs["reservation"]["state"]["verification"]["until"]
        with patch.object(relay, "now", return_value=until):
            return original_append(ws, event, flow, previous, **kwargs)
    return original_append(ws, event, flow, previous, **kwargs)
delivery.run, relay.append = inspect_while_running, append
raise SystemExit(cli.main(["-C", root, "--json", *options["check"]]))
"""


@unittest.skipUnless(ANS, "provide pinned ANS")
class Interleaving(BusFixture):
    def interleaved(self, **options):
        config = self.tmp / "interleave.json"
        write(config, options)
        proc = subprocess.run(["python3", "-I", "-B", "-c", INTERLEAVE, str(CLI), str(self.ws), str(config)],
                              cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=100)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout[:300])
        return json.loads(proc.stdout)

    def test_other_expiring_expert_does_not_erase_timely_qa(self):
        self.demo("configuration", fixed=True)
        c = self.start()
        key = self.integrate(self.work())
        audit, _ = c.receive("review", "earlier-expert", candidate=key)
        qa, _ = c.receive("qa", "timely-test", candidate=key)
        jobs = self.status()["bus"]["jobs"]
        expires = jobs["review-auditor"]["until"]
        self.assertLess(expires, jobs["qa"]["until"])
        check = ["bus", "check", "--lease", qa["lease"], "--actor", qa["actor"], "--session", qa["session"],
                 "--contract", self.version, "--revision", str(c.revision), "--candidate", key]
        response = self.interleaved(check=check, expired=expires)
        self.assertEqual(response["phase"], "TEST_READY")
        c.revision = response["revision"]
        self.assertTrue(response["evidence"])
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "PASS")
        self.lead("revoke", audit)
        self.assertEqual([j["kind"] for j in c.inbox()["outbox"]], ["review"])
        next_expert, _ = c.receive("review", "new-expert", candidate=key)
        c.complete(next_expert)
        self.assertEqual(self.call("delivery", "--check")["evidence"], response["evidence"])

    def run_review(self, late, *, rejection=False):
        self.demo("configuration", fixed=True)
        c = self.start()
        candidate = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa-live", candidate=candidate)
        audit, _ = c.receive("review", "audit-live", candidate=candidate)

        def event(action, job, revision):
            return ["bus", action, "--lease", job["lease"], "--actor", job["actor"], "--session", job["session"],
                    "--contract", self.version, "--revision", str(revision), "--candidate", candidate]

        check = event("check", qa, c.revision) + ["--id", "QA-look"]
        review = event("complete", audit, c.revision + 1) + ["--id", "risk-look", "--result", "PASS",
                                                            "--binding", candidate, "--finding", "Matches contract"]
        if rejection:
            review[review.index("PASS")] = "FAIL"
            review[-1] = "Schema violates migration rules"
            review.extend(["--category", "review"])
        received = self.interleaved(check=check, review=review, late=late)
        self.assertEqual(received["revision"], c.revision + 3)
        self.assertEqual(self.call("loop", "receipt", "risk-look")["phase"], "VERIFYING")
        self.assertEqual(self.call("loop", "receipt", "QA-look")["receipt"], received["receipt"])
        state = self.status()["bus"]
        verdict = state["rejection"] if rejection else state["reviews"]["auditor"]
        self.assertEqual(verdict["binding"], candidate)
        return received

    def test_concurrent_rejection_cannot_be_erased_by_a_later_qa_pass(self):
        result = self.run_review(False, rejection=True)
        self.assertEqual(result["phase"], "REPAIR")
        report = self.call("delivery", "--check", code=1)
        self.assertEqual((report["independent"], report["review"]), ("PASS", "FAIL"))
        board = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual(board["criteria"][0]["status"], "stale")
        self.assertEqual(board["valid_ac"], 0)

    def test_concurrent_review_survives_successful_qa(self):
        self.assertEqual(self.run_review(False)["phase"], "CANDIDATE")
        self.call("delivery", "--check")

    def test_late_qa_keeps_parallel_receipt_but_never_promotes(self):
        result = self.run_review(True)
        self.assertEqual((result["phase"], result["evidence"]), ("BLOCKED", None))
        self.assertFalse(self.call("board", "--check", code=1)["qualified"])

    def test_unaffected_submissions_survive_scoped_negative_readback(self):
        self.demo()
        task = self.ws / "Project-Scrum/tasks/TASK-1.json"
        write(task.with_name("TASK-2.json"), dict(read(task), id="TASK-2"))
        self.intent["slices"].append(dict(task="TASK-2", paths=["app.py"], resources=[], depends=[]))
        self.intent["cases"][1].update(task="TASK-2")
        policy = self.ws / "Project-Control/quality.json"
        data = read(policy)
        data["probes"].append(dict(data["probes"][0], task="TASK-2"))
        write(policy, data)
        c = self.start()
        plan, pairs = c.receive("plan", "plan-test")
        c.send("complete", plan, binding=pairs["binding"], result="PASS", finding="Checks distinguish the tasks")
        other, _ = c.receive("implementation", "other", task="TASK-2")
        c.submit(other, self.git(self.code, "rev-parse", "HEAD"), task="TASK-2")
        main, _ = c.receive("implementation", "main", task="TASK-1")
        first = self.integrate(main)
        qa, _ = c.receive("qa", "qa-first", candidate=first)
        self.assertEqual(c.send("check", qa)["phase"], "REPAIR")
        self.assertEqual(set(self.status()["submitted"]), {"TASK-2"})
        self.assertEqual({row["task"] for row in c.inbox()["outbox"]}, {"TASK-1"})
        repair, _ = c.receive("implementation", "fix-main")
        self.fix(repair)
        fresh = self.integrate(repair)
        final, packet = c.receive("qa", "qa-retest", candidate=fresh)
        self.assertEqual(set(packet["selection"]), {"CASE-1", "CASE-2"})
        c.send("check", final)
        self.call("delivery", "--check")

    def test_self_test_must_follow_all_workers_in_either_submission_order(self):
        self.demo(fixed=True)
        spec = self.ws / "Project-Scrum/tasks/TASK-1.json"
        write(spec.with_name("TASK-2.json"), dict(read(spec), id="TASK-2"))
        policy = self.ws / "Project-Control/quality.json"
        data = read(policy)
        data["probes"].append(dict(data["probes"][0], task="TASK-2"))
        write(policy, data)
        self.intent["actors"]["developers"].append("maker2")
        self.intent["slices"].append(dict(task="TASK-2", paths=["app.py"], resources=[], depends=[]))
        self.intent["cases"][1].update(task="TASK-2")
        c = self.start()
        plan, _ = c.receive("plan", "prepare")
        c.complete(plan)
        first, _ = c.receive("implementation", "one", task="TASK-1")
        old = self.call("assure")["receipt"]["id"]
        second, _ = c.receive("implementation", "two", actor="maker2", task="TASK-2")
        head = self.git(self.code, "rev-parse", "HEAD")
        c.submit(second, head, task="TASK-2")
        error = c.submit(first, head, code=1)["error"]
        self.assertIn("acknowledgement for TASK-2", error)
        self.assertIsNone(c.inbox()["candidate"])
        current = self.call("assure")["receipt"]["id"]
        self.assertNotEqual(old, current)
        key = c.submit(first, head)["candidate"]
        self.assertEqual(self.call("bus", "trace", key)["candidates"][0]["record"]["quality"], current)
