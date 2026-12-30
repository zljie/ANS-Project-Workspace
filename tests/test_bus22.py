"""Black-box authority, handoff, recovery, budget and transport boundaries."""
import time
import unittest

from base import ANS, tree
from bus_fixture22 import BusFixture
from tools.bus_fixture import Client


@unittest.skipUnless(ANS, "provide pinned ANS")
class Bus(BusFixture):
    def test_product_choice_has_a_recipient_and_requires_owner(self):
        self.demo()
        self.intent["questions"][0]["selected"] = None
        p = self.preview()
        self.call("align", "draft", "--file", self.file, "--actor", "maker", "--confirm", p["version"], code=1)
        self.draft()
        request, = self.call("bus", "inbox", "--actor", "owner-ref")["notifications"]
        self.assertEqual((request["kind"], request["decision"]), ("DECISION_NEEDED", "DEC-1"))
        self.assertFalse(self.call("bus", "inbox", "--actor", "lead")["notifications"])
        self.call("align", "freeze", "--confirm", self.version, "--actor", "owner-ref", "--authority",
                  "fixture:decision", code=1)
        self.intent["questions"][0]["selected"] = "separate"
        self.draft()
        self.call("align", "freeze", "--confirm", self.version, "--actor", "designer",
                  "--authority", "fixture:decision", code=1)
        self.call("align", "freeze", "--confirm", self.version, "--actor", "owner-ref",
                  "--authority", "fixture:decision")
        self.assertEqual(self.call("align", "status")["status"], "FROZEN")

    def test_cannot_lower_risk_or_reuse_identities_or_give_arbitrary_work(self):
        self.demo("configuration")
        spec = self.intent["bus"]
        for change in (dict(product="Maker"), dict(product="owner-ref"), dict(experts=[]),
                       dict(risk="standard"), dict(heavy=["TASK-2"]),
                       dict(experts=[dict(actor="independent", role="ans-developer")]),
                       dict(experts=[dict(actor="checker", role="reviewer")]),
                       dict(command="run-this"), dict(url="https://example.invalid/")):
            self.intent["bus"] = {**spec, **change}
            self.assertIn("error", self.preview(code=1))
        self.intent["bus"] = spec
        self.intent["limits"]["dispatches"] = 3
        self.assertIn("budget", self.preview(code=1)["error"])

    def test_take_ack_duplicate_revision_session_and_no_loop_bypass(self):
        self.demo()
        c = self.start()
        offer, = c.inbox("maker")["outbox"]
        job = dict(actor="maker", session="dev")
        request = dict(id="immutable", message=offer["message"], revision=1)
        old = tree(self.ws)
        for override in (dict(actor="checker"), dict(session="Design-1"), dict(session="coordinator"),
                         dict(revision=0), dict(contract="0" * 64), dict(candidate="3" * 64)):
            c.send("take", job, code=1, **{**request, **override})
        self.event("claim", task="TASK-1", code=1)
        self.assertEqual(old, tree(self.ws))
        ack = c.send("take", job, **request)
        replay = c.send("take", job, **request)
        self.assertEqual(replay["receipt"], ack["receipt"])
        self.assertTrue(replay["duplicate"])
        c.send("take", job, **request, session="new", code=1)
        job.update(lease=ack["lease"], message=offer["message"])
        head = self.git(self.code, "rev-parse", "HEAD")
        self.assertIn("acknowledge", c.submit(job, head, code=1)["error"])
        c.send("ack", job, session="foreign", code=1)
        c.send("ack", job, actor="lead", code=1)
        c.send("ack", job)
        c.send("ack", job, code=1)
        self.revision = c.revision
        self.event("submit", task="TASK-1", session="dev", lease=job["lease"], commit=head, code=1)
        c.send("submit", job, task="TASK-1", commit=head, message="2" * 64, code=1)
        self.assertIn("assure", c.submit(job, head, code=1)["error"])
        self.assertEqual(self.call("loop", "receipt", ack["event"])["receipt"], ack["receipt"])

    def test_atomic_local_receive_replays_receipt_without_stale_packet(self):
        self.demo()
        c = self.start()
        req = dict(actor="maker", session="entry")
        opts = dict(id="pull", kind="implementation", task="TASK-1", revision=1)
        job, packet = c.receive("plan", "survey")
        self.assertIn("positive_negative", packet)
        c.send("receive", req, code=1, **opts)
        opts["revision"] = c.revision
        issued = c.send("receive", req, **opts)
        self.assertEqual(issued["ack"]["lease"], issued["packet"]["packet"]["lease"])
        self.assertTrue(issued["packet"]["assignment"]["ack_at"])
        c.revision = issued["ack"]["revision"]
        self.lead("revoke", issued["ack"])
        replay = c.send("receive", req, **opts)
        self.assertTrue(replay["ack"]["duplicate"])
        self.assertIsNone(replay["packet"])
        self.call("bus", "packet", issued["ack"]["lease"], code=1)
        self.assertIn("REVOKED", [row["kind"] for row in c.inbox("maker")["notifications"]])
        c.send("receive", req, kind="implementation", code=1)
        c.send("complete", job, result="PASS", binding="1" * 64, finding="independent operation", code=1)

    def test_live_dispatch_needs_result_and_no_implicit_qa(self):
        self.demo()
        c = self.start()
        job = c.take("implementation", "dispatch-1", ack=False)
        first = c.send("dispatch", job, id="reserve")
        second = c.send("dispatch", job, id="reserve", revision=first["revision"] - 1)
        self.assertTrue(second["duplicate"])
        self.assertEqual(first["dispatch"], second["dispatch"])
        c.send("dispatch", job, code=1)
        seat = dict(host="lab", thread="local", room="room-1", member="dev", dispatch=first["dispatch"])
        c.send("observe", job, host_state="started", dispatch="b" * 64, thread="new", host="lab", code=1)
        c.send("observe", job, host_state="mailbox", **seat)
        c.send("ack", job, code=1)
        c.send("observe", job, host_state="failed", **seat)
        self.assertEqual(c.inbox()["active"][0]["host"]["state"], "unknown")
        c.send("observe", job, host_state="completed", response="e" * 64, **seat)
        self.assertEqual(c.inbox()["active"][0]["host"]["state"], "unknown")
        c.send("ack", job, code=1)
        c.send("observe", job, **dict(seat, member="intruder"), host_state="started", code=1)
        c.send("observe", job, turn="turn-1", host_state="completed", response="e" * 64, **seat)
        c.send("ack", job)
        c.send("observe", job, turn="turn-2", host_state="completed", response="e" * 64, code=1, **seat)
        self.assertFalse(self.call("board", "--check", code=1)["qualified"])
        self.assertFalse(self.status()["submitted"])

    def test_private_context_never_recycled_and_cross_host_thread_ids_are_distinct(self):
        self.demo()
        c = self.start()
        first = c.take("plan", "review-1", ack=False)
        d = c.send("dispatch", first)["dispatch"]
        seat = dict(host="one", thread="shared", turn="t1", host_state="completed", response="1" * 64)
        c.send("observe", first, **seat, dispatch=d, room="group", member="qa", code=1)
        c.send("observe", first, **seat, dispatch=d)
        c.send("ack", first)
        c.complete(first)
        next_job = c.take("implementation", "review-2", ack=False)
        other = c.send("dispatch", next_job)["dispatch"]
        c.send("observe", next_job, **seat, dispatch=other, code=1)
        c.send("observe", next_job, **dict(seat, host="two"), dispatch=other)
        c.send("ack", next_job)
        self.assertEqual(self.call("board")["delivery_board"]["assignments"][1]["host"]["seat"]["host"], "two")

    def test_lost_result_is_quarantined_without_automatic_resend(self):
        self.demo()
        c = self.start()
        first = c.take("implementation", "seat", ack=False)
        handle = c.send("dispatch", first)["dispatch"]
        c.send("observe", first, host_state="unknown", dispatch=handle)
        c.send("dispatch", first, code=1)
        c.send("ack", first, code=1)
        c.send("revoke", first, actor="lead", session="wrong", reason="not current lead", code=1)
        self.lead("revoke", first)
        self.assertFalse(c.inbox()["outbox"])
        self.assertEqual(c.inbox()["phase"], "BLOCKED")
        self.assertEqual(self.call("board")["delivery_board"]["route"], "environment")

    def test_expired_offer_recovery_uses_fresh_context(self):
        self.demo()
        self.intent["limits"].update(lease_seconds=4)
        c = self.start()
        first, _ = c.receive("plan", "first")
        time.sleep(4.1)
        self.assertIn("LEASE_EXPIRED", c.inbox()["attention"])
        self.assertEqual(c.inbox("lead")["notifications"][0]["kind"], "LEASE_EXPIRED")
        c.send("ack", first, code=1)
        self.revision = c.revision
        self.event("recover", lease=first["lease"], reason="isolated original worker")
        c.revision = self.revision
        c.send("receive", first, kind="plan", lease=None, code=1)
        fresh, _ = c.receive("plan", "replacement")
        self.assertNotEqual(first["lease"], fresh["lease"])
        self.assertNotEqual(first["message"], fresh["message"])

    def test_budget_and_failure_category_route_without_authority(self):
        self.demo()
        self.intent["limits"]["dispatches"] = 3
        c = self.start()
        for i in range(3):
            item, _ = c.receive("plan", "trial" + str(i))
            self.lead("revoke", item)
        self.assertEqual(c.inbox()["phase"], "STOPPED")
        self.assertFalse(c.inbox()["outbox"])

    def test_design_uncertainty_stays_blocked(self):
        self.demo()
        c = self.start()
        item, packet = c.receive("plan", "plan")
        c.send("complete", item, binding=packet["binding"], result="UNKNOWN", finding="missing design decision",
               category="design")
        self.assertEqual(c.inbox()["phase"], "BLOCKED")
        self.assertEqual(self.call("board")["delivery_board"]["route"], "design")
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])

    def test_parallel_failure_cannot_requeue_a_worker_with_unknown_host_result(self):
        self.demo()
        c = self.start()
        plan, p = c.receive("plan", "preflight")
        job = c.take("implementation", "pending", ack=False)
        dispatch = c.send("dispatch", job)["dispatch"]
        c.send("observe", job, dispatch=dispatch, host_state="unknown")
        c.send("complete", plan, binding=p["binding"], finding="a prerequisite was unresolved",
               category="implementation", result="FAIL")
        self.assertEqual(c.inbox()["phase"], "BLOCKED")
        self.assertFalse(c.inbox()["outbox"])
        self.assertEqual(self.call("board")["delivery_board"]["route"], "environment")
        c.send("receive", dict(actor="maker", session="other"), kind="implementation", code=1)

    def test_before_start_control_is_a_json_refusal_and_expired_role_can_be_stopped(self):
        self.demo()
        self.intent["limits"].update(seconds=5, lease_seconds=5)
        self.freeze()
        closed = self.event("pause", reason="wait", next_step="inspect", code=1)
        self.assertIn("start", closed["error"])
        self.event("start", mode="delegated")
        c = Client(self.call, self.version)
        c.receive("plan", "preflight")
        time.sleep(5.1)
        self.assertTrue(c.inbox()["active"])
        self.revision = c.revision
        self.assertEqual(self.event("stop", reason="time budget")["phase"], "STOPPED")
        self.assertEqual(c.inbox()["active"], [])
