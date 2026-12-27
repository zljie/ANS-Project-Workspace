from scenario import Scenario
from base import tree, read, write
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import subprocess
import time
from base import CLI


class Collaboration(Scenario):
    def setUp(self):
        super().setUp()
        self.configure()
        extra = read(self.task)
        extra["id"] = "TASK-2"
        write(self.task.with_name("TASK-2.json"), extra)

    def event(self, action, revision, *argv, actor="alice", session="session-a", task="TASK-1", code=0):
        return self.call("work", action, task, "--actor", actor, "--session", session,
                         "--expect", revision, *argv, code=code)

    def test_revision_pause_resume_and_named_transfer_without_assignment(self):
        self.event("claim", 0)
        self.event("claim", 0, code=1)
        self.event("pause", 1, code=1)
        self.event("pause", 1, "--reason", "break", "--next", "read spec")
        before = tree(self.ws)
        packet = self.call("resume", "TASK-1")
        self.assertEqual(packet["next_step"], "read spec")
        self.assertEqual(tree(self.ws), before)
        self.event("resume", 2, actor="mallory", code=1)
        self.event("resume", 2, session="a2")
        self.event("handoff", 3, "--to", "bob", "--reason", "shift", "--next", "regress", session="a2")
        self.event("take", 4, actor="else", session="other", code=1)
        self.event("take", 4, actor="bob", session="a2", code=1)
        result = self.event("take", 4, actor="bob", session="b1")
        self.assertEqual(result["dispatch"], "NOT_PERFORMED")
        self.assertEqual(result["next_step"], "regress")
        self.assertEqual(self.call("resume", "TASK-1")["owner"], "bob")

    def test_subtree_port_and_database_conflict_wait_and_release(self):
        self.event("claim", 0, "--resource", "path:code/src", "--resource", "port:8844",
                   "--resource", "db:fixture")
        other = dict(actor="bob", session="b", task="TASK-2")
        for value in ["repo:code", "path:code/src/a", "path:code/../secret", "port:65536"]:
            self.event("claim", 0, "--resource", value, **other, code=1)
        for value in ["db:Fixture", "port:8844"]:
            self.event("claim", 0, "--resource", "path:code/docs", "--resource", value, **other, code=1)
        row = self.event("wait", 0, "--reason", "port busy", "--next", "recheck", "--resource",
                         "path:code/docs", "--resource", "port:8844", **other)
        self.assertEqual(row["conflicts"][0]["resources"], ["port:8844"])
        self.event("release", 1)
        item = self.call("resume", "TASK-2")["coordination"]
        self.assertEqual(item["conflicts"], [])
        self.event("claim", 1, **other)

    def test_expiry_never_auto_steals_and_recovery_is_explicit(self):
        self.event("claim", 0, "--ttl", 1)
        # A real wall-clock expiry is part of the public cross-process contract.
        time.sleep(1.05)
        self.event("claim", 0, task="TASK-2", code=1)
        self.event("pause", 1, "--reason", "late", "--next", "continue", code=1)
        packet = self.call("resume", "TASK-1")
        self.assertTrue(packet["coordination"]["expired"])
        self.event("recover", 1, "--reason", "reviewed", "--accept", "wrong", code=1)
        self.event("recover", 1, "--reason", "reviewed", "--accept", packet["recovery"],
                   actor="bob", session="b")

    def test_dirty_and_changed_candidate_require_review(self):
        self.event("claim", 0)
        (self.code / "calc.py").write_text("def add(a,b):return a+b\n")
        self.event("pause", 1, "--reason", "machine change", "--next", "check")
        self.event("resume", 2, code=1)
        self.commit(self.code, "follow-up")
        self.event("resume", 2, code=1)
        packet = self.call("resume", "TASK-1")
        self.assertTrue(packet["coordination"]["drift"])
        self.event("resume", 2, "--accept", packet["recovery"])

    def test_history_corruption_stops_writes(self):
        self.event("claim", 0)
        path = next((self.ws / "Project-Scrum/handoffs/TASK-1").glob("*.json"))
        item = read(path)
        item["session"] = "fake"
        write(path, item)
        self.call("status", code=1)
        self.event("release", 1, code=1)

    def test_independent_contenders_only_one_holder(self):
        def contend(i):
            command = [str(CLI), "--root", str(self.ws), "--json", "work", "claim", f"TASK-{i}",
                       "--actor", f"agent{i}", "--session", f"s{i}", "--expect", "0"]
            return subprocess.run(command, env=self.env, cwd=self.tmp, capture_output=True, timeout=30)
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = list(pool.map(contend, (1,2)))
        self.assertEqual(sorted(c.returncode for c in calls), [0,1])
        for c in calls:
            if os.environ.get("AWP_TEST_TRACE"):
                self.trace(c, c.returncode)
            if c.returncode:
                self.assertIn("conflict", json.loads(c.stdout)["error"])
        self.assertEqual(len(self.call("status")["coordination"]), 1)

    def test_readable_board_and_released_holder(self):
        self.event("claim", 0)
        self.event("pause", 1, "--reason", "interruption", "--next", "restore context")
        self.assertEqual(self.call("board")["pending"], ["TASK-1"])
        self.assertIn("restore context", self.call("board", as_json=False))
        self.event("release", 2)
        self.assertIsNone(self.call("resume", "TASK-1")["owner"])
        self.assertEqual(self.call("board")["pending"], [])

    def test_rehashed_invalid_event_does_not_create_a_holder(self):
        self.event("claim", 0)
        path = next((self.ws / "Project-Scrum/handoffs/TASK-1").glob("*.json"))
        item = read(path)
        item["action"] = "take"
        raw = (json.dumps(item, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
        path.unlink()
        path.with_name("000001-" + hashlib.sha256(raw).hexdigest() + ".json").write_bytes(raw)
        self.assertIn("transition", " ".join(self.call("status", code=1)["errors"]))
