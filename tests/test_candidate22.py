"""Actual public-CLI replays on synthetic business inputs. No GREEN splicing across builds or cases."""
import hashlib
import unittest

from base import ANS, read, write
from bus_fixture22 import BusFixture


@unittest.skipUnless(ANS, "provide pinned ANS")
class Candidates(BusFixture):
    def test_same_name_changed_schema_readback_repair_and_non_overlapping_checks(self):
        self.demo("configuration")
        c = self.start()
        failed = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa-failed", candidate=failed)
        expert, packet = c.receive("review", "review-failed", candidate=failed)
        self.assertEqual(packet["binding"], failed)
        self.assertEqual(len(c.inbox()["active"]), 2)
        receipt = c.send("check", qa)
        self.assertEqual(receipt["phase"], "REPAIR")
        c.send("complete", expert, binding=failed, result="PASS", finding="late report must be ignored", code=1)
        current = self.call("delivery", "--check", code=1)
        self.assertEqual((current["independent"], current["engineering"]), ("FAIL", "PASS"))
        evidence = read(self.evidence / "raw" / (current["observation"] + ".json"))["commands"]
        saved, actual = [s["actual"] for s in evidence["CASE-1"]["observations"]]
        self.assertEqual((saved["status"], actual["count"], actual["body"], actual["schema"]),
                         ("200", "8", "body-1.2", "string"))
        self.assertEqual(evidence["CASE-2"]["observations"][0]["actual"],
                         {"empty_matches_both": "True", "payment": "unknown", "result": "unknown"})
        board = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual((board["stages"]["saved"], board["stages"]["readback"]), ("PASS", "FAIL"))
        self.assertEqual([row["status"] for row in board["cases"]], ["fail", "stale"])
        self.assertEqual(board["valid_ac"], 0)
        self.assertEqual(c.inbox("maker")["notifications"][0]["kind"], "ACCEPTANCE_FAILED")
        fix, repair = c.receive("implementation", "repair-one")
        self.assertEqual(repair["repair"][0]["case"], "CASE-1")
        self.fix(fix)
        new = self.integrate(fix)
        self.assertNotEqual(failed, new)
        self.assertEqual(self.call("delivery", "--check", code=1)["cases"], [])
        c.send("receive", dict(actor="checker", session="wrong"), kind="qa", candidate=failed, code=1)
        first, _ = c.receive("qa", "qa-two", candidate=new)
        rev = c.revision
        a = c.send("check", first, case="CASE-2", id="case-two")
        again = c.send("check", first, case="CASE-2", id="case-two", revision=rev)
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["receipt"], a["receipt"])
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "PARTIAL")
        progress = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual([r["status"] for r in progress["cases"]], ["not_run", "valid"])
        self.assertEqual(progress["valid_ac"], 0)
        final, packet = c.receive("qa", "qa-three", candidate=new)
        self.assertEqual(packet["selection"], ["CASE-1"])
        c.send("check", final, case="CASE-2", code=1)
        c.send("check", final, candidate=failed, code=1)
        b = c.send("check", final)
        pending = self.call("delivery", "--check", code=1)
        self.assertEqual((pending["independent"], pending["review"]), ("PASS", "NOT_RUN"))
        self.assertEqual({r["evidence"] for r in pending["cases"]}, {a["evidence"], b["evidence"]})
        final_review, _ = c.receive("review", "review-two", candidate=new)
        c.send("complete", final_review, result="PASS", binding=failed, finding="other candidate", code=1)
        c.complete(final_review)
        result = self.call("delivery", "--check")
        self.assertTrue(result["qualified"])
        self.assertEqual(result["delivery_candidate"], new)
        actual = read(self.evidence / "raw" / (next(o["raw"] for o in result["observations"]
                      if "CASE-1" in o["cases"]) + ".json"))["commands"]["CASE-1"]["observations"][1]["actual"]
        self.assertEqual((actual["platform"], actual["body"], actual["schema"], actual["count"]),
                         ("platform-1.0", "body-2.0", "object", "9"))
        self.assertEqual((actual["object_array"], actual["string_array"]), ("True", "False"))
        trace = self.call("bus", "trace", "skill.md")
        old, new_row = trace["candidates"]
        self.assertEqual((old["currency"], new_row["currency"]), ("STALE", "CURRENT"))
        self.assertEqual(new_row["changes"]["assets"], ["release", "schema", "skill"])
        self.assertTrue(set(old["receipts"]).isdisjoint(new_row["receipts"]))
        self.assertEqual(self.call("bus", "trace", a["evidence"])["candidates"], [new_row])
        self.assertEqual(self.call("bus", "trace", receipt["evidence"])["candidates"], [old])
        self.assertEqual(self.call("bus", "trace", current["observation"])["candidates"], [old])
        verified = self.call("board", "--check")["delivery_board"]
        self.assertEqual((verified["valid_ac"], verified["total_ac"]), (1, 1))
        self.assertEqual(verified["stages"]["candidate"], "READY")
        self.assertEqual({r["asset"] for r in verified["readbacks"]}, {"skill", "schema", "release", "rules"})
        self.assertTrue(all(r["observed"] == r["expected"] for r in verified["readbacks"]))
        self.assertEqual(verified["stages"]["owner_accepted"], "NOT_RUN")
        self.assertEqual(verified["stages"]["released"], "NOT_RUN")
        self.assertTrue(all(x["finished_at"] for x in verified["assignments"]))
        self.assertEqual(self.call("skill", "context", "--mode", "accept")["delivery_board"]["candidate"], new)
        self.assertIn("智能体协作总线", self.call("board", as_json=False))
        self.assertEqual(len(list((self.evidence / "checks").glob("*.json"))), 2)

    def test_export_is_not_sync_and_only_the_middle_segment_changed(self):
        self.demo()
        c = self.start()
        old = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa-one", candidate=old)
        c.send("check", qa)
        failed = self.call("delivery", "--check", code=1)
        first = read(self.evidence / "raw" / (failed["observation"] + ".json"))
        op, final = [r["actual"] for r in first["commands"]["CASE-1"]["observations"]]
        self.assertEqual((op["status"], final["max_drift_ms"]), ("exported", "450"))
        fix, _ = c.receive("implementation", "worker-two")
        before = read(self.code / "timeline.json")
        self.fix(fix)
        after = read(self.code / "timeline.json")
        self.assertEqual([a["id"] for a, b in zip(before["segments"], after["segments"]) if a != b], ["body"])
        second = self.integrate(fix)
        self.assertNotEqual(old, second)
        qa, _ = c.receive("qa", "qa-two", candidate=second)
        c.send("check", qa)
        actual = self.call("delivery", "--check")
        sha = hashlib.sha256((self.code / "timeline.json").read_bytes()).hexdigest()
        self.assertEqual(actual["cases"][0]["readbacks"][0]["observed"], sha)
        self.assertEqual(actual["cases"][0]["readbacks"][0]["path"], "timeline.json")
        self.assertIn('"max_drift_ms": "0"', actual["cases"][0]["actual"])
        record, = self.call("bus", "trace", sha)["candidates"]
        self.assertEqual(record["changes"]["assets"], ["timeline"])
        self.assertEqual(record["id"], second)

    def test_unavailable_original_cannot_be_replaced_by_partial_success(self):
        self.demo(fixed=True)
        c = self.start()
        key = self.integrate(self.work())
        qa, _ = c.receive("qa", "slice-one", candidate=key)
        receipt = c.send("check", qa, case="CASE-2")
        record = read(self.evidence / "independent" / (receipt["evidence"] + ".json"))
        file = self.evidence / "raw" / (record["raw"] + ".json")
        file.rename(self.tmp / "isolated.json")
        board = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual([r["status"] for r in board["cases"]], ["not_run", "unknown"])
        self.assertEqual(board["inbox"]["outbox"], [])
        c.send("receive", dict(actor="checker", session="new"), kind="qa", candidate=key, code=1)
        (self.tmp / "isolated.json").rename(file)
        qa, _ = c.receive("qa", "slice-two", candidate=key)
        c.send("check", qa)
        self.assertTrue(self.call("delivery", "--check")["qualified"])
        file.rename(self.tmp / "isolated.json")
        current = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual([r["status"] for r in current["cases"]], ["valid", "unknown"])
        self.assertEqual(current["valid_ac"], 0)

    def test_same_sha_other_physical_worktree_environment_and_evidence_drift(self):
        key, receipt = self.prove()
        path = self.ws / ".awp-local/repos/code.json"
        binding = read(path)
        other = self.tmp / "other"
        self.git(self.tmp, "clone", "-q", "--local", str(self.code), str(other))
        self.assertEqual(self.git(self.code, "rev-parse", "HEAD"), self.git(other, "rev-parse", "HEAD"))
        write(path, dict(binding, path=str(other)))
        moved = self.call("board", "--check", code=1)["delivery_board"]
        self.assertEqual(moved["criteria"][0]["status"], "stale")
        self.assertEqual(self.call("bus", "trace", key)["candidates"][0]["currency"], "STALE")
        write(path, binding)
        manifest = self.ws / "project.yaml"
        original, altered = manifest.read_bytes(), read(manifest)
        altered["environments"][0]["data_version"] = "different-data"
        write(manifest, altered)
        self.assertEqual(self.call("board", "--check", code=1)["delivery_board"]["criteria"][0]["status"], "stale")
        manifest.write_bytes(original)
        self.assertTrue(self.call("delivery", "--check")["qualified"])
        file = self.evidence / "candidates" / (key + ".json")
        damaged = read(file)
        damaged["environment"] = "other"
        write(file, damaged)
        self.assertFalse(self.call("board", "--check", code=1)["qualified"])

    def test_replaced_assurance_does_not_keep_old_acceptance(self):
        key, _ = self.prove()
        old = self.call("delivery", "--check")
        self.assertNotEqual(old["quality_receipt"], self.call("assure")["receipt"]["id"])
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "STALE")
        self.assertEqual(self.call("bus", "trace", key)["candidates"][0]["currency"], "STALE")

    def test_expert_fail_after_qa_reopens_engineering_and_unknown_blocks(self):
        self.demo("configuration", fixed=True)
        c = self.start()
        key = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa-one", candidate=key)
        expert, _ = c.receive("review", "expert-one", candidate=key)
        c.send("check", qa)
        self.assertEqual(c.complete(expert, result="FAIL", category="review",
                                    finding="Review uncovered an unresolved issue")["phase"], "REPAIR")
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])
        fix, _ = c.receive("implementation", "retry")
        newer = self.integrate(fix)
        self.assertNotEqual(newer, key)
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "NOT_RUN")
        expert, _ = c.receive("review", "expert-two", candidate=newer)
        self.assertEqual(c.complete(expert, result="UNKNOWN", category="evidence")["phase"], "BLOCKED")
        self.assertFalse(c.inbox()["outbox"])

    def test_fast_path_preserves_choice_and_requires_new_candidate(self):
        original, _ = self.prove()
        initial = self.version
        self.intent.update(track="fast", terms=[], frames=[], questions=[])
        preview = self.preview()
        self.assertEqual(preview["approval"], "goal")
        self.assertEqual(preview["basis"]["version"], initial)
        self.intent["cases"][0]["then"] = "change criteria"
        self.preview(code=1)
        self.intent["cases"][0]["then"] = read(self.folder / "intent.json")["cases"][0]["then"]
        self.draft()
        self.assertNotEqual(initial, self.version)
        self.call("align", "freeze", "--actor", "lead", "--authority", "fixture:delivery", "--confirm", self.version)
        self.assertEqual(self.call("delivery", "--check", code=1)["independent"], "NOT_RUN")
        self.assertIsNone(self.call("bus", "inbox")["candidate"])
        self.assertTrue(original)

    def test_declared_path_and_hash_and_fresh_check_required(self):
        self.demo(fixed=True)
        case = self.intent["cases"][0]
        final = case["steps"][1]
        original = final["expect"].copy()
        final["expect"]["path"] = "other.json"
        self.preview(code=1)
        final["expect"] = original
        self.intent["bus"]["assets"][0].pop("readback")
        self.preview(code=1)
        self.intent["bus"]["assets"][0]["readback"] = 2
        c = self.start()
        self.call("assure")
        job = self.work()
        self.assertIn("self-test", c.submit(job, self.git(self.code, "rev-parse", "HEAD"), code=1)["error"])
        self.assertFalse(self.status()["submitted"])

    def verify_physical_file(self, change, status):
        self.demo(fixed=True)
        file = self.code / "app.py"
        initial = file.read_text()
        altered = change(initial)
        self.assertNotEqual(initial, altered)
        file.write_text(altered)
        self.commit(self.code, "simulate wrong export or reader")
        c = self.start()
        key = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa-file", candidate=key)
        c.send("check", qa)
        result = self.call("delivery", "--check", code=1)
        self.assertEqual(result["independent"], status)
        self.assertFalse(result["qualified"])
        return result["cases"][0]["readbacks"][0]

    def test_reading_the_source_instead_of_a_missing_export_must_fail(self):
        row = self.verify_physical_file(lambda code: code.replace(
            "    Path(TARGET).write_bytes(data)", "    # dropped output").replace(
            "    path = Path(TARGET)", "    path = ROOT / TARGET"), "FAIL")
        self.assertEqual(row["observed"], row["expected"])
        self.assertFalse(row["saved"])
        self.assertEqual(row["disk"], dict(path="timeline.json", saved="MISSING", before="MISSING",
                                            after="MISSING", final="MISSING"))

    def test_reader_cannot_create_a_missing_export_or_mutate_it(self):
        row = self.verify_physical_file(lambda code: code.replace(
            "    Path(TARGET).write_bytes(data)", "    # dropped output").replace(
            "    path = Path(TARGET)", "    path = Path(TARGET)\n    path.write_bytes((ROOT / TARGET).read_bytes())"),
            "FAIL")
        self.assertEqual(row["disk"]["after"], row["expected"])
        self.assertEqual(row["disk"]["before"], "MISSING")

    def test_final_artifact_bytes_cannot_change_during_readback(self):
        row = self.verify_physical_file(lambda code: code.replace(
            "    raw = path.read_bytes()", "    raw = path.read_bytes()\n    path.write_text('changed')"), "FAIL")
        self.assertEqual(row["disk"]["before"], row["observed"])
        self.assertNotEqual(row["disk"]["after"], row["observed"])

    def test_path_or_hash_not_reported_remains_unknown(self):
        row = self.verify_physical_file(lambda code: code.replace(
            "    return result\n", "    result.pop('sha256')\n    return result\n"), "UNKNOWN")
        self.assertIsNone(row["observed"])

    def test_placeholder_uses_selected_artifact_digest_and_validates_declared_fields(self):
        self.demo(fixed=True)
        target = self.intent["cases"][0]["steps"][1]["expect"]
        target["sha256"] = "not-an-asset-id"
        self.preview(code=1)
        target["sha256"] = "$candidate"
        c = self.start()
        key = self.integrate(self.work())
        qa, _ = c.receive("qa", "final", candidate=key)
        c.send("check", qa)
        reading = self.call("delivery", "--check")["cases"][0]["readbacks"][0]
        self.assertEqual(reading["expected"], hashlib.sha256((self.code / "timeline.json").read_bytes()).hexdigest())
        self.assertEqual(reading["disk"]["saved"], reading["expected"])

    def test_missing_field_cannot_mask_real_failure_and_missing_observations_are_unknown(self):
        self.demo("configuration")
        path = self.code / "app.py"
        path.write_text(path.read_text().replace("    return result\n", "    result.pop('release_sha')\n    return result\n"))
        self.commit(self.code, "read eight with incomplete release information")
        c = self.start()
        key = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa", candidate=key)
        self.assertEqual(c.send("check", qa)["phase"], "REPAIR")
        result = self.call("delivery", "--check", code=1)
        self.assertEqual(result["independent"], "FAIL")
        checks = {r["asset"]: r["result"] for r in result["cases"][0]["readbacks"]}
        self.assertEqual((checks["rules"], checks["release"]), ("FAIL", "UNKNOWN"))
        self.assertEqual(self.call("board")["delivery_board"]["criteria"][0]["status"], "fail")
        original = self.evidence / "raw" / (result["observation"] + ".json")
        held = self.tmp / "missing.json"
        original.rename(held)
        try:
            board = self.call("board", "--check", code=1)["delivery_board"]
            self.assertEqual([r["status"] for r in board["cases"]], ["unknown", "unknown"])
            self.assertEqual(board["stages"]["readback"], "UNKNOWN")
        finally:
            held.rename(original)
        self.assertEqual(self.call("board")["delivery_board"]["criteria"][0]["status"], "fail")

    def test_later_step_cannot_replace_an_already_observed_export(self):
        self.demo(fixed=True)
        path = self.code / "app.py"
        path.write_text(path.read_text().replace('    if op == "missing":',
            '    if op == "finish":\n        Path(TARGET).write_text("different")\n'
            '        return {"result":"done"}\n    if op == "missing":'))
        self.commit(self.code, "simulate a later publishing step")
        self.intent["cases"][0]["steps"].append(dict(send={"op": "finish"}, expect={"result": "done"}))
        c = self.start()
        key = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa", candidate=key)
        self.assertEqual(c.send("check", qa)["phase"], "REPAIR")
        failure = self.call("delivery", "--check", code=1)
        self.assertEqual(failure["independent"], "FAIL")
        asset = failure["cases"][0]["readbacks"][0]
        self.assertEqual(asset["disk"]["after"], asset["expected"])
        self.assertNotEqual(asset["disk"]["final"], asset["expected"])

    def test_engineering_choice_goes_to_lead_and_the_approved_scope_is_reused(self):
        self.demo(fixed=True)
        q = self.intent["questions"][0]
        q.update(kind="engineering", question="Should the readback use a fresh local process?", selected=None)
        self.draft()
        msg, = self.call("bus", "inbox", "--actor", "lead")["notifications"]
        self.assertEqual(msg["kind"], "DECISION_NEEDED")
        self.assertFalse(self.call("bus", "inbox", "--actor", "owner-ref")["notifications"])
        q.update(selected="separate")
        c = self.start()
        first = self.version
        key = self.integrate(self.work())
        qa, _ = c.receive("qa", "qa", candidate=key)
        c.send("check", qa)
        self.call("delivery", "--check")
        self.intent.update(track="fast", terms=[], frames=[], questions=[])
        next_version = self.draft()
        self.assertEqual(next_version["basis"]["version"], first)
        self.assertEqual(next_version["approval"], "goal")
        self.call("align", "freeze", "--actor", "lead", "--authority", "fixture:delivery", "--confirm", self.version)
        self.assertEqual(self.call("align", "status")["status"], "FROZEN")
