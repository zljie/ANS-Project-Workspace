"""Public entry point checks for compiler, semantic gates and audited readback."""
import unittest

from base import ANS, read, tree
from report_fixture21 import ReportFixture


@unittest.skipUnless(ANS, "set AWP_TEST_ANS")
class SemanticTest(ReportFixture):
    def test_real_readback_and_trace_both_directions(self):
        self.setup_report()
        claim = self.start()
        self.assertEqual([c["hook"] for c in claim["semantic"]["checks"]], ["context", "pre_action"])
        packet = self.call("loop", "packet", "TASK-1")
        self.assertEqual(self.call("skill", "context", "--task", "TASK-1", "--mode", "build")["semantic"],
                         packet["semantic"])
        sent = self.submit(self.lease)
        self.assertEqual(sent["semantic"]["checks"][0]["hook"], "post_action")
        review = self.call("loop", "packet", "review")
        self.assertEqual(review["semantic"], [packet["semantic"]])
        event = self.request("check")
        receipt = self.send(event)
        self.assertEqual(receipt["phase"], "CANDIDATE", receipt)
        delivered = self.call("delivery", "--check")
        self.assertTrue(self.call("board", "--check")["qualified"])
        self.assertEqual(delivered["semantic"], receipt["semantic"])
        self.assertEqual(self.send(event), self.call("loop", "receipt", event["id"]))
        raw = read(self.evidence / "raw" / (delivered["observation"] + ".json"))
        actual = raw["commands"]["CASE-1"]["observations"]
        self.assertEqual(actual[2]["actual"], actual[0]["actual"])
        self.assertEqual(actual[2]["actual"]["state"], "draft")
        forward = self.call("semantic", "trace", "BIZ-WeeklyReport")["paths"]
        self.assertEqual(len(forward), 1)
        row = forward[0]
        self.assertEqual(row["engineering"]["Commit"], self.head)
        self.assertEqual(row["execution"]["evidence"], receipt["evidence"])
        self.assertEqual(row["observations"], actual)
        self.assertEqual(row["test_execution"]["method"], "test_report.ReportTests.test_download")
        self.assertEqual(row["test_execution"]["result"], "PASS")
        self.assertEqual(row["test_execution"]["raw"], row["engineering"]["Evidence"]["test_raw"])
        self.assertEqual([s["name"] for s in row["symbols"]], ["weekly_report", "download", "test_download"])
        for key in [receipt["evidence"], row["mapping"]["test"], "RULE-download", "requirements.md"]:
            self.assertEqual(self.call("semantic", "trace", key)["paths"], forward)

    def test_published_policy_rejects_same_draft_though_journeys_and_assurance_pass(self):
        self.setup_report("published")
        end = self.run_case()
        self.assertEqual(end["phase"], "BLOCKED")
        self.assertEqual(end["semantic"]["result"], "FAIL")
        delivery = self.call("delivery", "--check", code=1)
        self.assertEqual((delivery["engineering"], delivery["independent"]), ("PASS", "PASS"))
        self.assertIn("RULE-published", delivery["differences"][0]["difference"])
        self.assertTrue(self.call("board", "--engineering", "--check")["qualified"])
        self.assertFalse(self.call("board", "--check", code=1)["qualified"])
        self.assertEqual(delivery["owner_acceptance"], "NOT_RUN")

    def test_published_version_with_independent_disk_readback(self):
        self.setup_report("published", published=True)
        result = self.run_case()
        self.assertEqual(result["phase"], "CANDIDATE")
        sem = self.call("delivery", "--check")["semantic"]
        self.assertEqual(sem["result"], "PASS")
        self.assertTrue(all(row["result"] == "PASS" for row in sem["checks"]))
        self.assertEqual(self.call("board", "--check")["facts"]["deployed"], "NOT_RUN")

    def test_approval_for_different_version_must_fail(self):
        self.setup_report("published", published=True, approval_version="v2")
        self.assertEqual(self.run_case()["phase"], "BLOCKED")
        delivered = self.call("delivery", "--check", code=1)
        self.assertEqual(delivered["independent"], "PASS")
        failed = [x["id"] for x in delivered["semantic"]["checks"] if x["result"] == "FAIL"]
        self.assertEqual(failed, ["RULE-approval-version"])

    def test_missing_readback_is_unknown_not_a_draft_exception(self):
        self.setup_report("published", published=True, readback=False)
        self.assertEqual(self.run_case()["semantic"]["result"], "UNKNOWN")
        delivered = self.call("delivery", "--check", code=1)
        self.assertEqual(delivered["semantic"]["checks"][-1]["result"], "UNKNOWN")
        self.assertEqual(delivered["independent"], "PASS")

    def test_disabling_a_rule_is_explicit_and_never_grants_approval(self):
        self.setup_report("download", readback=False)
        receipt = self.run_case()
        self.assertEqual(receipt["phase"], "CANDIDATE")
        checks = self.call("delivery", "--check")["semantic"]["checks"]
        self.assertEqual([row["result"] for row in checks], ["PASS"] + ["N/A"] * 5)
        self.assertEqual(self.call("board", "--check")["facts"]["business_acceptance"], "NOT_RUN")

    def test_changed_policy_needs_new_review_and_old_result_cannot_transfer(self):
        from tools.report_fixture import read as example
        self.setup_report()
        previous = self.run_case()
        self.assertTrue(self.call("delivery", "--check")["qualified"])
        self.spec["rules"] = example("rules-published")
        self.assertIn("revision", self.preview(code=1)["error"])
        self.spec["revision"] = 2
        self.assertIn("rule version", self.preview(code=1)["error"])
        for rule in self.spec["rules"]:
            rule["version"] = 2
        new = self.draft()
        self.assertIn(previous["evidence"], new["impact"]["evidence"])
        self.assertIsNone(new["basis"])
        self.approve(code=1)
        self.confirm = new["semantic"]["confirmation"]
        self.approve()
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "NOT_RUN")
        self.assertNotEqual(self.version, previous["version"])
        self.call("loop", "receipt", previous["event"], code=1)
        del self.intent["semantics"]
        self.assertIn("drop", self.preview(code=1)["error"])

    def test_draft_conflicts_and_wrong_endpoints_do_not_become_facts(self):
        from tools.report_fixture import wiki_page
        self.setup_report()
        self.assertEqual(self.proposal["status"], "PROPOSED")
        wiki_page(self.ws, self.code, self.head, "weekly", status="draft")
        draft = self.candidate()
        self.assertTrue(draft["ambiguities"])
        self.assertIn("draft", self.preview(code=1)["error"])
        wiki_page(self.ws, self.code, self.head, "weekly")
        duplicate = "business/conflict.md"
        wiki_page(self.ws, self.code, self.head, "weekly", page=duplicate)
        self.assertIn("weekly.md", " ".join(self.candidate("--page", duplicate)["ambiguities"]))
        self.spec["pages"].append(duplicate)
        self.assertIn("ambiguous", self.preview(code=1)["error"])
        self.spec["pages"].pop()
        mapping = self.spec["bindings"][0]
        mapping["implementation"], mapping["caller"] = mapping["caller"], mapping["implementation"]
        self.assertIn("dependency", self.preview(code=1)["error"])
        mapping["test"] = "b" * 64
        self.assertIn("symbol ID", self.preview(code=1)["error"])

    def test_owner_review_and_wiki_drift(self):
        self.setup_report()
        draft = self.draft()
        self.confirm = draft["semantic"]["confirmation"]
        self.call("align", "freeze", "--confirm", self.version, "--actor", "owner-ref",
                  "--authority", "fixture:review", code=1)
        self.approve(actor="lead", code=1)
        self.approve()
        self.page.write_text(self.page.read_text() + "\nNew editorial content.\n")
        self.assertEqual(self.call("align", "status")["status"], "DRIFT")
        self.event("start", mode="delegated", code=1)
        self.call("semantic", "context", "--task", "TASK-1", code=1)

    def test_wrong_operation_missing_fact_and_bad_rule_grammar(self):
        self.setup_report("published", published=True)
        rule = self.spec["rules"][-1]
        rule["shell"] = "unsupported"
        self.assertIn("unknown field", self.preview(code=1)["error"])
        del rule["shell"]
        rule["other_step"] = 1
        self.assertIn("later", self.preview(code=1)["error"])
        rule["other_step"] = 3
        rule["operation"] = "save"
        self.spec["rules"][3]["field"] = "absent"
        report = self.run_case()["semantic"]
        self.assertEqual(report["result"], "UNKNOWN")
        self.assertEqual([x["id"] for x in report["checks"] if x["result"] == "UNKNOWN"],
                         ["RULE-download", "RULE-read"])

    def test_unauthorized_claim_and_policy_denial_do_not_create_worker(self):
        self.setup_report()
        self.spec["rules"][1]["paths"] = ["test_report.py"]
        self.assertIn("grant", self.preview(code=1)["error"])
        self.spec["rules"][1]["paths"] = ["requirements.md"]
        self.freeze()
        self.event("start", mode="delegated")
        before = tree(self.ws)
        self.event("claim", task="TASK-1", actor="outsider", code=1)
        self.assertIn("RULE-scope", self.event("claim", task="TASK-1", code=1)["error"])
        self.assertEqual(before, tree(self.ws))

    def test_index_reuse_real_worker_change_and_stale_submission(self):
        self.setup_report()
        self.start()
        worker = self.ws / self.call("loop", "packet", "TASK-1")["checkout"]
        updated = (worker / "report.py").read_text().replace('return {"id":', 'report_id = "week-7"\n    return {"id":')
        updated = updated.replace('{"id": "week-7",', '{"id": report_id,')
        for root in (worker, self.code):
            (root / "report.py").write_text(updated)
            self.commit(root)
        ref = self.idx["index"]
        diff = self.call("semantic", "impact", "--index", ref, code=1)
        self.assertEqual(diff["changed"], ["report.py"])
        self.assertIn("test_download", [s["name"] for s in diff["affected"]])
        self.assertIn("RULE-download", diff["rules"])
        self.assertIn("STALE", self.submit(self.lease, code=1)["error"])
        renewed = self.index("--save", "--previous", ref)
        self.assertEqual(renewed["reused"], ["test_report.py"])
        self.assertEqual(renewed["parsed"], ["report.py"])
        self.assertNotEqual(ref, renewed["index"])
        self.assertEqual(renewed["index"], self.index()["index"])
        self.assertEqual(self.submit(self.lease, indexes={"TASK-1": renewed["index"]})["phase"], "TEST_READY")
        self.assertEqual(self.event("check")["phase"], "CANDIDATE")
        self.assertEqual(self.call("delivery", "--check")["semantic"]["indexes"]["TASK-1"], renewed["index"])
        trace = self.call("semantic", "trace", "BIZ-WeeklyReport")["paths"][0]
        self.assertEqual(trace["index"], renewed["index"])
        self.assertNotEqual(trace["baseline"]["commit"], self.head)

    def test_index_not_reused_across_dirty_alternate_checkout_or_branch(self):
        from base import write
        self.setup_report()
        ref = self.idx["index"]
        before = tree(self.code)
        self.assertEqual(self.index()["index"], ref)
        self.assertEqual(before, tree(self.code))
        self.git(self.code, "switch", "-qc", "different-branch")
        self.assertIn("branch", self.index("--previous", ref, code=1)["error"])
        self.git(self.code, "switch", "-q", "fixture")
        other = self.tmp / "other"
        self.git(self.code, "worktree", "add", "-q", "--detach", str(other), self.head)
        file = self.ws / ".awp-local/repos/code.json"
        binding = read(file)
        write(file, dict(binding, path=str(other)))
        self.assertIn("worktree", self.candidate(code=1)["error"])
        write(file, binding)
        (self.code / "untracked.txt").write_text("draft")
        self.assertIn("dirty", self.index("--previous", ref, code=1)["error"])

    def test_corrupt_cache_and_missing_scip_tool_block(self):
        from base import write
        self.setup_report()
        self.assertIn("SCIP", self.index("--adapter", "scip-python", code=1)["error"])
        path = self.ws / ".awp-local/code-index" / (self.idx["index"] + ".json")
        data = read(path)
        data["index"]["symbols"][0]["line"] += 1
        write(path, data)
        self.assertIn("digest", self.preview(code=1)["error"])
