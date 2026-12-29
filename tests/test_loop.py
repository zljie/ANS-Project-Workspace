"""The outbox is only an offer. A versioned, leased receipt grants one local slice."""
from __future__ import annotations

import copy
import json
import subprocess
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from base import ANS, CLI, read, tree, write
from relay_fixture import RelayFixture, after


def wait_for_deadline(iso_time):
    remaining = datetime.fromisoformat(iso_time.replace("Z", "+00:00")) - datetime.now(timezone.utc)
    time.sleep(max(0, remaining.total_seconds()) + 0.08)


@unittest.skipUnless(ANS, "provide pinned ANS")
class Loop(RelayFixture):
    def setUp(self):
        super().setUp()
        self.setup_canvas()

    def start(self, mode="delegated", **kwargs):
        self.plan_batch()
        self.freeze()
        return self.event("start", mode=mode, **kwargs)

    def parallel(self, depends=False):
        self.intent["limits"].update(workers=2, dispatches=8)
        self.intent["actors"]["developers"].append("maker2")
        self.intent["slices"][0]["paths"] = ["app.js"]
        self.intent["slices"].append({"task": "TASK-2", "paths": ["flow.js"], "resources": [],
                                      "depends": ["TASK-1"] if depends else []})
        self.intent["cases"][1].update(task="TASK-2")
        second = copy.deepcopy(self.plan["records"]["task"][0])
        second["id"] = "TASK-2"
        self.plan["records"]["task"].append(second)
        probe = copy.deepcopy(self.plan["quality"]["probes"][0])
        probe["task"] = "TASK-2"
        self.plan["quality"]["probes"].append(probe)

    def test_idempotence_expiry_wrong_revision_and_packet_resume(self):
        self.start()
        event = self.request("claim", task="TASK-1")
        self.send({**event, "revision": 0}, code=1)
        self.send({**event, "expires_at": after(-200)}, code=1)
        self.send({**event, "version": "a" * 64}, code=1)
        self.send({**event, "actor": "other"}, code=1)
        self.send({**event, "extra_scope": ["production"]}, code=1)
        receipt = self.send(event)
        before = tree(self.ws)
        repeat = self.send(event)
        self.assertTrue(repeat["duplicate"])
        self.assertEqual(repeat["lease"], receipt["lease"])
        self.send({**event, "actor": "other"}, code=1)
        self.assertEqual(before, tree(self.ws))
        packet = self.call("loop", "packet", "TASK-1")
        self.assertEqual(packet["version"], self.version)
        self.assertEqual(packet["lease"], receipt["lease"])
        self.assertEqual(packet["paths"], ["app.js", "flow.js"])
        self.assertEqual(packet["cases"][0]["id"], "CASE-1")
        self.assertEqual(packet["authority"]["goal"], "fixture:local-only")
        self.assertEqual(packet["goal"]["id"], "GOAL-1")
        self.assertEqual(self.call("resume", "TASK-1")["loop"]["leases"]["TASK-1"]["id"], receipt["lease"])
        self.submit("b" * 64, code=1)
        self.submit(receipt["lease"], session="alien", code=1)
        self.assertEqual(self.submit(receipt["lease"])["phase"], "TEST_READY")
        self.assertEqual(self.status()["outbox"][0]["role"], "test_agent")
        self.event("check", actor="maker", session="dev2", code=1)
        self.event("check", session="dev1", code=1)
        self.event("check", result="PASS", code=1)

    def test_modes_wait_pause_restart_stop(self):
        self.assertEqual(self.start("interactive")["phase"], "NEEDS_APPROVAL")
        self.event("claim", task="TASK-1", code=1)
        self.event("approve", actor="maker", code=1)
        self.event("approve", reason="lead confirms existing scope")
        self.event("wait", reason="resource offline", next_step="restore lab")
        self.assertEqual(self.status()["phase"], "WAITING")
        self.event("claim", task="TASK-1", code=1)
        self.event("resume", reason="restored")
        lease = self.claim()
        self.event("pause", reason="interrupted", next_step="collect receipt")
        self.submit(lease, code=1)
        self.assertEqual(self.status()["leases"]["TASK-1"]["id"], lease)
        self.event("resume", reason="same job still active")
        self.submit(lease)
        self.event("stop", reason="fixture ended")
        self.event("check", code=1)
        self.event("resume", reason="too late", code=1)
        self.assertEqual(self.status()["phase"], "STOPPED")

    def test_scheduled_not_before_and_event_trigger_once(self):
        self.plan_batch()
        self.freeze()
        self.event("start", mode="scheduled", due=after(9999), code=1)
        due = after(6)
        self.event("start", mode="scheduled", due=due)
        self.event("tick", code=1)
        self.assertFalse(self.status()["outbox"])
        wait_for_deadline(due)
        tick = self.request("tick")
        self.assertEqual(self.send(tick)["phase"], "READY")
        self.assertTrue(self.send(tick)["duplicate"])
        self.event("tick", code=1)
        self.event("stop", reason="end time window")
        self.freeze()
        self.assertEqual(self.event("start", mode="event")["phase"], "ARMED")
        self.event("trigger", actor="maker", reason="unauthorized", code=1)
        self.event("trigger", reason="controlled local signal")
        self.assertEqual(len(self.status()["outbox"]), 1)
        self.event("trigger", reason="again", code=1)

    def test_concurrent_claim_exactly_once_and_legacy_work_exclusion(self):
        self.start()
        file = self.tmp / "claim.json"
        event = self.request("claim", task="TASK-1")
        write(file, event)
        def claim(_):
            return subprocess.run([str(CLI), "-C", str(self.ws), "--json", "loop", "send", "--file", str(file)],
                                  cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=60)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(claim, [1, 2]))
        self.assertEqual([p.returncode for p in results], [0, 0], results)
        receipts = [json.loads(p.stdout) for p in results]
        self.assertEqual(sorted(p["duplicate"] for p in receipts), [False, True])
        self.assertEqual(len({p["lease"] for p in receipts}), 1)
        self.call("work", "claim", "TASK-1", "--actor", "legacy", "--session", "one", "--expect", 0, code=1)
        self.assertEqual(len(self.status()["leases"]), 1)

    def test_legacy_holder_blocks_loop_and_stale_goal_requires_stop(self):
        self.plan_batch()
        self.freeze()
        common = ["--actor", "legacy", "--session", "one"]
        self.call("work", "claim", "TASK-1", "--expect", 0, *common)
        self.event("start", mode="delegated", code=1)
        self.call("work", "release", "TASK-1", "--expect", 1, *common)
        self.event("start", mode="delegated")
        self.claim()
        path = self.ws / "Project-Control/goals/GOAL-1.json"
        goal = read(path)
        goal["value"] = "changed product intent"
        write(path, goal)
        self.assertIn("DRIFT", self.status()["attention"])
        self.event("check", code=1)
        p = self.preview()
        self.call("align", "draft", "--file", self.file, "--confirm", p["version"], code=1)
        self.event("stop", reason="old work isolated")
        self.freeze()
        self.assertEqual(self.status()["phase"], "NOT_STARTED")

    def test_expired_lease_explicit_recovery_and_dispatch_budget(self):
        # A complete second claim and submit must fit even on a slow zipapp interpreter.
        self.intent["limits"].update(lease_seconds=6, dispatches=2)
        self.start()
        lease = self.claim()
        self.event("recover", task="TASK-1", lease=lease, reason="still running", code=1)
        wait_for_deadline(self.status()["leases"]["TASK-1"]["until"])
        self.submit(lease, code=1)
        self.event("claim", task="TASK-1", session="dev2", code=1)
        self.assertIn("LEASE_EXPIRED", self.status()["attention"])
        self.event("recover", task="TASK-1", lease=lease, reason="checked worker has stopped")
        lease2 = self.claim(session="dev2")
        self.assertNotEqual(lease, lease2)
        self.assertEqual(self.submit(lease2, session="dev2")["phase"], "STOPPED")
        self.assertIn("dispatch", self.status()["reason"])
        self.event("check", code=1)

    def test_deadline_prevents_new_and_late_results(self):
        self.intent["limits"].update(seconds=1, lease_seconds=1)
        self.start()
        time.sleep(1.1)
        self.assertEqual(self.status()["phase"], "STOPPED")
        self.event("claim", task="TASK-1", code=1)
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])

    def test_parallel_workers_are_physically_isolated_and_scoped(self):
        self.parallel()
        self.start()
        one = self.claim()
        two = self.claim("TASK-2", "dev2", actor="maker2")
        first = self.ws / self.call("loop", "packet", "TASK-1")["checkout"]
        second = self.ws / self.call("loop", "packet", "TASK-2")["checkout"]
        self.assertNotEqual(first, second)
        (first / "app.js").write_text("// worker 1\n")
        self.assertEqual((second / "app.js").read_text(), self.correct)
        self.assertEqual(self.app.read_text(), self.correct)
        self.submit(one, code=1)
        self.commit(first)
        self.submit(one, code=1)  # no selected matching integration commit yet
        self.app.write_text((first / "app.js").read_text())
        self.commit(self.code)
        self.submit(one)
        self.assertEqual(self.submit(two, "TASK-2", "dev2", actor="maker2")["phase"], "TEST_READY")
        self.assertEqual(self.status()["dispatches"], 2)

    def test_dependency_release_and_out_of_scope_commit(self):
        self.parallel(depends=True)
        self.start()
        self.assertEqual([x["task"] for x in self.status()["outbox"]], ["TASK-1"])
        self.event("claim", task="TASK-2", session="dev2", actor="maker2", code=1)
        self.submit(self.claim())
        two = self.claim("TASK-2", "dev2", actor="maker2")
        (self.code / "index.html").write_text("unapproved change")
        self.commit(self.code)
        self.submit(two, "TASK-2", "dev2", actor="maker2", code=1)
        self.assertIn("CANDIDATE_DRIFT", self.status()["attention"])

    def test_record_integrity_preserves_history(self):
        self.start()
        self.claim()
        record = sorted((self.ws / "Project-Scrum/loops").rglob("*.json"))[-1]
        event = read(record)
        event["result"] = "PASS"
        write(record, event)
        self.call("loop", "status", code=1)
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])

    def test_interrupted_verification_requires_reconciliation_before_another_session(self):
        self.intent["limits"].update(lease_seconds=8)
        self.start()
        self.submit(self.claim())
        review = self.call("loop", "packet", "review")
        self.assertEqual(review["attempt"], 1)
        event = self.request("check")
        command = self.tmp / "interrupt.json"
        write(command, event)
        head = self.ws / ".awp-local/loop-heads" / (self.version + ".json")
        # Interrupt just this child's CLI after the durable reservation, before its independent replay.
        with subprocess.Popen([str(CLI), "-C", str(self.ws), "--json", "loop", "send", "--file", str(command)],
                              cwd=self.tmp, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            end = time.monotonic() + 12
            while proc.poll() is None and time.monotonic() < end and read(head)["revision"] == self.revision:
                time.sleep(.01)
            if proc.poll() is None:
                proc.terminate()
            stdout, stderr = proc.communicate(timeout=15)
            self.assertLess(proc.returncode, 0, (stdout, stderr))
        receipt = self.call("loop", "receipt", event["id"])
        self.assertEqual((receipt["phase"], receipt["stage"]), ("VERIFYING", "begin"))
        self.assertEqual(receipt, self.send(event))
        self.revision = receipt["revision"]
        self.assertFalse(self.status()["outbox"])
        self.event("recover", lease=receipt["lease"], reason="too early", code=1)
        self.event("check", session="qa2", code=1)
        wait_for_deadline(self.status()["verification"]["until"])
        self.assertIn("LEASE_EXPIRED", self.status()["attention"])
        self.event("recover", lease="0" * 64, reason="wrong lease", code=1)
        self.event("recover", lease=receipt["lease"], reason="isolated checker has exited")
        self.assertEqual(self.call("loop", "packet", "review")["attempt"], 2)
        self.event("check", session="qa1", code=1)
        self.assertEqual(self.send(event), receipt)
        self.assertEqual(self.status()["dispatches"], 2)
        self.event("stop", reason="end interruption exercise")
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])

    def test_handoff_and_receipt_conform_to_public_schemas(self):
        from jsonschema import Draft202012Validator
        self.start()
        event = self.request("claim", task="TASK-1")
        ack = self.send(event)
        packet = self.call("loop", "packet", "TASK-1")
        self.assertEqual({**ack, "duplicate": True}, self.call("loop", "receipt", event["id"]))
        self.call("loop", "receipt", "unknown", code=1)
        self.submit(ack["lease"])
        review = self.call("loop", "packet", "review")
        self.assertNotIn("repair", review)
        self.assertNotIn("checkout", review)
        self.assertEqual(review["version"], packet["version"])
        contract = self.ws / packet["contract"]
        samples = {"event": event, "intent": self.intent, "contract": read(contract),
                   "freeze": read(contract.with_suffix(".freeze.json")), "packet": packet, "ack": ack,
                   "review-packet": review}
        for kind, sample in samples.items():
            with self.subTest(kind=kind):
                schema = self.call("schema", kind)
                Draft202012Validator.check_schema(schema)
                Draft202012Validator(schema).validate(sample)

    def test_truncated_receipts_do_not_reoffer_a_lease(self):
        self.start()
        event = self.request("claim", task="TASK-1")
        receipt = self.send(event)
        last = sorted((self.ws / "Project-Scrum/loops").rglob("*.json"))[-1]
        old = last.read_bytes()
        last.unlink()
        self.call("loop", "status", code=1)
        self.send(event, code=1)
        last.write_bytes(old)
        self.assertEqual(self.send(event)["lease"], receipt["lease"])
        self.assertEqual(self.status()["dispatches"], 1)

    def test_conflicting_resource_labels_block_the_second_worker_until_release(self):
        self.parallel()
        for item in self.intent["slices"]:
            item["resources"] = ["port:9001", "db:fixture"]
        self.start()
        lease = self.claim()
        self.assertEqual(self.status()["outbox"], [])
        self.event("claim", task="TASK-2", session="dev2", actor="maker2", code=1)
        self.submit(lease)
        self.assertEqual(self.status()["outbox"][0]["task"], "TASK-2")
        # Labels are advisory reservations. No port or external database is accessed.
        self.event("stop", reason="test ended")

    def test_read_commands_cannot_consume_prepared_mutations(self):
        self.start()
        before = tree(self.ws)
        for args in (["loop", "status", "stop"], ["loop", "status", "--reason", "change"],
                     ["loop", "prepare", "stop", "--file", "ignored.json"], ["loop", "packet"],
                     ["loop", "receipt"], ["align", "status", "--confirm", self.version]):
            self.call(*args, code=1)
        self.assertEqual(tree(self.ws), before)
