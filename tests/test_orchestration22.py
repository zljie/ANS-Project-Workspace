"""Scheduling and composition with existing 2.1 semantics, authorities and browser observations."""
import copy
import unittest

from base import ANS, read
from bus_fixture22 import BusFixture
from relay_fixture import PW, CACHE
from report_fixture21 import ReportFixture
from tools.bus_fixture import Client, enable
from tools.report_fixture import read as example


@unittest.skipUnless(ANS, "provide pinned ANS")
class Schedule(BusFixture):
    def setup_pair(self, *, resources=None, heavy=None, depends=False, overlap=False):
        self.setup_canvas()
        self.name = "canvas"
        enable(self.intent, heavy=heavy)
        self.intent["actors"]["developers"].append("maker2")
        first = self.intent["slices"][0]
        first.update(paths=["app.js"], resources=resources or [])
        self.intent["slices"].append(dict(task="TASK-2", paths=["app.js" if overlap else "flow.js"],
                                          resources=resources or [], depends=["TASK-1"] if depends else []))
        self.intent["cases"][1].update(task="TASK-2")
        self.plan["records"]["task"].append(dict(copy.deepcopy(self.plan["records"]["task"][0]), id="TASK-2"))
        self.plan["quality"]["probes"].append(dict(self.plan["quality"]["probes"][0], task="TASK-2"))
        self.plan_batch()
        c = self.start()
        plan, packet = c.receive("plan", "prepare")
        c.send("complete", plan, binding=packet["binding"], result="PASS", finding="Reviewed both AC pairs")
        self.first, self.first_packet = c.receive("implementation", "one", task="TASK-1")
        return c

    def expect_conflict(self, **options):
        c = self.setup_pair(**options)
        self.assertFalse(c.inbox("maker2")["outbox"])
        pending, = self.call("board")["delivery_board"]["waiting"]
        self.assertEqual(pending["task"], "TASK-2")
        self.assertEqual(pending["conflicts"][0]["lease"], self.first["lease"])
        c.send("receive", dict(actor="maker2", session="two"), kind="implementation", task="TASK-2", code=1)
        self.lead("revoke", self.first)
        second, _ = c.receive("implementation", "two", actor="maker2", task="TASK-2")
        self.assertNotEqual(self.first["lease"], second["lease"])

    def test_dependency_requires_predecessor_submission(self):
        c = self.setup_pair(depends=True)
        self.assertFalse(c.inbox("maker2")["outbox"])
        self.assertEqual(self.call("board")["delivery_board"]["waiting"][0]["dependencies"], ["TASK-1"])
        head = self.git(self.code, "rev-parse", "HEAD")
        c.submit(self.first, head)
        self.assertEqual(c.inbox("maker2")["outbox"][0]["task"], "TASK-2")

    def test_shared_file_is_exclusive(self):
        self.expect_conflict(overlap=True)

    def test_named_port_lease(self):
        self.expect_conflict(resources=["port:4101"])

    def test_named_database_lease(self):
        self.expect_conflict(resources=["db:reports"])

    def test_heavy_jobs_are_serial(self):
        self.expect_conflict(heavy=["TASK-1", "TASK-2"])

    def test_distinct_files_allow_separate_light_checkouts_with_a_worker_limit(self):
        c = self.setup_pair()
        self.assertFalse(c.inbox("maker")["outbox"])
        job, second = c.receive("implementation", "second", actor="maker2", task="TASK-2")
        self.assertEqual(len(c.inbox()["active"]), 2)
        self.assertFalse(c.inbox()["outbox"])
        one, two = self.ws / self.first_packet["checkout"], self.ws / second["checkout"]
        self.assertNotEqual(one.resolve(), two.resolve())
        self.assertNotEqual(self.git(one, "rev-parse", "--absolute-git-dir"),
                            self.git(two, "rev-parse", "--absolute-git-dir"))
        self.assertNotEqual(job["lease"], self.first["lease"])

    @unittest.skipUnless(PW and CACHE, "provide pinned Chromium")
    def test_browser_workflow_requires_complete_journey_and_checks_both_viewports(self):
        self.setup_canvas()
        self.name = "canvas"
        enable(self.intent)
        self.plan_batch()
        c = self.start()
        dev = self.work()
        self.call("assure", "--playwright", PW, "--browser-cache", CACHE)
        selected = c.submit(dev, self.git(self.code, "rev-parse", "HEAD"))["candidate"]
        qa, _ = c.receive("qa", "test", candidate=selected)
        self.assertIn("browser:local", c.inbox()["active"][0]["resources"])
        self.assertIn("complete", c.send("check", qa, case="CASE-1", code=1)["error"])
        c.send("check", qa, playwright=PW, browser_cache=CACHE)
        actual = self.call("delivery", "--check")
        self.assertEqual([r["result"] for r in actual["cases"]], ["PASS", "PASS"])
        output = read(self.evidence / "raw" / (actual["observation"] + ".json"))
        self.assertEqual(len({row["width"] for row in output["browser"]["code"]["observations"]}), 2)


@unittest.skipUnless(ANS, "provide pinned ANS")
class SemanticIntegration(ReportFixture):
    def draft(self):
        p = self.preview()
        self.version, self.revision = p["version"], 0
        return self.call("align", "draft", "--file", self.file, "--confirm", self.version, "--actor", "designer")

    def make_candidate(self):
        enable(self.intent)
        self.freeze()
        self.event("start", mode="delegated")
        self.c = Client(self.call, self.version)
        plan, pairs = self.c.receive("plan", "prep")
        job, packet = self.c.receive("implementation", "engineer")
        self.assertEqual(packet["semantic"]["rules"], self.call("align", "status")["semantic"]["rules"])
        self.c.send("complete", plan, binding=pairs["binding"], result="PASS", finding="Approved positive and negative pairs")
        self.call("assure")
        self.key = self.c.submit(job, self.head)["candidate"]
        qa, _ = self.c.receive("qa", "qa", candidate=self.key)
        return self.c.send("check", qa)

    def test_new_candidate_traces_back_to_real_rule_symbol_and_independent_evidence(self):
        self.setup_report()
        receipt = self.make_candidate()
        result = self.call("delivery", "--check")
        self.assertEqual(result["semantic"]["result"], "PASS")
        self.assertIn("N/A", {x["result"] for x in result["semantic"]["checks"]})
        path, = self.call("semantic", "trace", self.key)["paths"]
        self.assertEqual(path["engineering"]["DeliveryCandidate"], self.key)
        self.assertEqual(path["engineering"]["Evidence"]["independent"], receipt["evidence"])
        self.assertEqual(path["engineering"]["AgentRoles"]["designer"], "ans-product")
        self.assertEqual(self.call("semantic", "trace", "BIZ-WeeklyReport")["paths"], [path])
        self.assertEqual(path["test_execution"]["result"], "PASS")
        record = self.call("bus", "trace", self.idx["index"])["candidates"][0]["record"]
        self.assertEqual(record["rules"], result["semantic"]["rules"])
        self.assertEqual(record["indexes"], [{"task": "TASK-1", "index": self.idx["index"]}])
        self.spec["rules"] = example("rules-published")
        self.spec.update(revision=2)
        for rule in self.spec["rules"]:
            rule.update(version=2)
        p = self.draft()
        self.assertIn(receipt["evidence"], p["impact"]["evidence"])
        self.assertIn(self.key, p["impact"]["evidence"])
        self.approve(code=1)
        self.confirm = p["semantic"]["confirmation"]
        self.approve()
        self.assertIsNone(self.call("bus", "inbox")["candidate"])
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "NOT_RUN")

    def test_green_journeys_with_draft_instead_of_published_block_business_delivery(self):
        self.setup_report("published")
        self.assertEqual(self.make_candidate()["phase"], "BLOCKED")
        decision = self.call("delivery", "--check", code=1)
        self.assertEqual((decision["engineering"], decision["independent"], decision["semantic"]["result"]),
                         ("PASS", "PASS", "FAIL"))
        board = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual((board["valid_ac"], board["criteria"][0]["status"]), (0, "fail"))

    def test_missing_approval_readback_cannot_become_current(self):
        self.setup_report("published", published=True, readback=False)
        self.make_candidate()
        actual = self.call("delivery", "--check", code=1)
        self.assertEqual(actual["semantic"]["result"], "UNKNOWN")
        board = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual(board["criteria"][0]["status"], "unknown")
        self.assertFalse(board["inbox"]["outbox"])

    def test_modified_source_invalidates_current_candidate_and_all_its_receipts(self):
        self.setup_report()
        receipt = self.make_candidate()
        self.call("delivery", "--check")
        original = self.code / "report.py"
        original.write_text(original.read_text().replace('return {"id":', 'return {"id": ', 1))
        self.commit(self.code)
        impact = self.call("semantic", "impact", "--index", self.idx["index"], code=1)
        self.assertEqual(impact["delivery_candidate"], self.key)
        self.assertIn(receipt["evidence"], impact["evidence"])
        self.assertEqual(self.call("bus", "trace", self.key)["candidates"][0]["currency"], "STALE")
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "STALE")
