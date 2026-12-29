"""Reproduce a green technical check with broken readback, then repair through public commands."""
import unittest

from base import ANS, read, tree, write
from relay_fixture import RelayFixture, PW, CACHE


@unittest.skipUnless(ANS and PW and CACHE, "provide pinned ANS, Playwright and Chromium")
class Delivery(RelayFixture):
    def ready(self, broken=False, attempts=2):
        self.setup_canvas(broken=broken)
        self.plan_batch()
        self.intent["limits"]["attempts"] = attempts
        self.freeze()
        self.event("start", mode="delegated")
        self.submit(self.claim())

    def test_canvas_readback_fails_after_technical_pass_repair_and_gate(self):
        self.ready(broken=True)
        failed = self.request("check")
        self.assertEqual(self.send(failed, web=True)["phase"], "REPAIR")
        before = tree(self.ws)
        self.assertTrue(self.send(failed, web=True)["duplicate"])
        self.assertEqual(before, tree(self.ws))
        bad = self.call("delivery", "--check", code=1)
        owner_view = self.call("delivery", "--check", as_json=False, code=1)
        for text in ("实际", "预期", "差异", "证据", "尚未配置", bad["evidence"], "未放行"):
            self.assertIn(text, owner_view)
        self.assertEqual(bad["engineering"], "PASS")
        self.assertEqual(bad["independent"], "FAIL")
        self.assertTrue(bad["differences"])
        self.assertIn("CASE-1", str(bad["differences"]))
        self.assertTrue(self.call("board", "--engineering", "--check")["qualified"])
        self.assertFalse(self.call("board", "--check", code=1)["qualified"])
        lease = self.claim(session="dev2")
        packet = self.call("loop", "packet", "TASK-1")
        self.assertIn("CASE-1", str(packet["repair"]))
        worker = self.ws / packet["checkout"]
        (worker / "app.js").write_text(self.correct)
        self.commit(worker)
        self.app.write_text(self.correct)
        self.commit(self.code)
        self.submit(lease, session="dev2")
        self.event("check", session="qa1", web=True, code=1)
        self.assertEqual(self.event("check", session="qa2", web=True)["phase"], "CANDIDATE")
        result = self.call("delivery", "--check")
        self.assertTrue(result["qualified"])
        self.assertTrue(self.call("board", "--check")["qualified"])
        self.assertEqual(result["owner_acceptance"], "NOT_RUN")
        self.assertEqual(result["deployment"], "NOT_RUN")
        self.assertEqual(result["differences"], [])
        self.assertEqual(len(result["cases"]), 2)
        self.assertEqual(len({r["observation"] for r in result["cases"]}), 2)
        self.assertTrue(all(row["result"] == "PASS" and row["evidence"] for row in result["cases"]))
        self.assertEqual(result["candidate"]["commits"]["code"], self.git(self.code, "rev-parse", "HEAD"))
        self.assertEqual(len(list((self.evidence / "independent").glob("*.json"))), 2)
        self.event("check", session="qa3", web=True, code=1)
        unchanged = self.preview()
        self.assertEqual(unchanged["approval"], "goal")
        self.assertEqual(unchanged["basis"]["version"], self.version)
        self.assertFalse(unchanged["impact"]["decisions"])
        self.intent["limits"]["workers"] = 2
        self.assertEqual(self.preview()["approval"], "owner")
        self.intent["limits"]["workers"] = 1
        self.intent["brief"] += " · 次轮"
        d = self.draft()
        self.assertEqual(d["approval"], "owner")
        self.assertIsNone(d["basis"])
        self.assertIn(result["evidence"], d["impact"]["evidence"])
        self.assertEqual(self.call("align", "status")["superseded"], d["impact"])
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])
        self.assertEqual(self.call("board")["quality"]["status"], "STALE")

    def test_repair_stops_at_bound_and_preserves_failed_observations(self):
        self.ready(broken=True)
        self.assertEqual(self.event("check", web=True)["phase"], "REPAIR")
        self.submit(self.claim(session="dev2"), session="dev2")
        self.assertEqual(self.event("check", session="qa2", web=True)["phase"], "STOPPED")
        stopped = self.status()
        self.assertEqual(stopped["attempts"], 2)
        self.assertFalse(stopped["outbox"])
        lesson = self.call("skill", "context", "--mode", "review")["lessons"][0]
        self.assertTrue(lesson["repeated"])
        self.assertEqual(lesson["failures"], 2)
        self.assertIn("attempt", stopped["reason"])
        self.event("claim", task="TASK-1", session="dev3", code=1)
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "FAIL")

    def test_missing_independent_image_and_new_commit_block_old_success(self):
        self.ready()
        self.event("check", web=True)
        good = self.call("delivery", "--check")
        record = read(self.evidence / ("independent/" + good["evidence"] + ".json"))
        from jsonschema import Draft202012Validator
        Draft202012Validator(self.call("schema", "independent")).validate(record)
        raw = read(self.evidence / ("raw/" + record["raw"] + ".json"))
        self.assertIn("已读取 v1", good["cases"][0]["actual"])
        self.assertIn("390×844", good["cases"][0]["actual"])
        view = self.call("delivery", "--check", as_json=False)
        self.assertNotIn("\n→\n", view)
        self.assertIn("登记 → 复核", view)
        self.assertIn("\n        390×844", view)
        for path in [self.evidence / ("independent/" + good["evidence"] + ".json"),
                     self.evidence / ("raw/" + record["raw"] + ".json")]:
            content = path.read_bytes()
            path.unlink()
            missing = self.call("delivery", "--check", code=1)
            self.assertEqual(missing["status"], "UNVERIFIED")
            self.assertNotIn("passed", missing["reason"])
            self.assertIn("missing", missing["reason"])
            path.write_bytes(content)
        shot = raw["browser"]["code"]["observations"][0]["after"]["hash"]
        image = self.evidence / ("raw/" + shot + ".png")
        original = image.read_bytes()
        image.unlink()
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])
        image.write_bytes(original)
        self.assertTrue(self.call("delivery", "--check")["qualified"])
        self.app.write_text(self.correct + "\n// v2")
        self.commit(self.code)
        stale = self.call("delivery", "--check", code=1)
        self.assertFalse(stale["qualified"])
        self.assertEqual(stale["status"], "STALE")
        self.assertNotIn("passed", stale["reason"])
        self.assertNotEqual(self.call("board")["quality"]["status"], "PASS")

    def test_unavailable_runtime_never_reports_independent_pass(self):
        self.ready()
        self.assertEqual(self.event("check")["phase"], "BLOCKED")
        report = self.call("delivery", "--check", code=1)
        self.assertNotEqual(report["independent"], "PASS")
        self.assertFalse(self.status()["outbox"])

    def test_qualified_fast_followup_retains_owner_choice_but_cannot_inherit_acceptance(self):
        self.ready()
        self.assertEqual(self.event("check", web=True)["phase"], "CANDIDATE")
        original = self.version
        self.intent.update(track="fast", brief="调整读取后的提示标点", terms=[], frames=[], questions=[])
        self.intent["slices"][0]["paths"] = ["app.js"]
        proposal = self.draft()
        self.assertEqual(proposal["basis"]["version"], original)
        self.assertEqual(proposal["approval"], "goal")
        frozen = self.call("align", "freeze", "--actor", "lead", "--confirm", self.version,
                           "--authority", "fixture:local-only")
        self.assertEqual(frozen["basis"], proposal["basis"])
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])
        approval = next((self.ws / "Project-Control/contracts").glob("000001-*.freeze.json"))
        approval.unlink()
        self.call("align", "status", code=1)
        self.event("start", mode="delegated", code=1)
