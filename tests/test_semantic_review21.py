"""Independent review counterexamples. Real CLI, plus one deterministic publication clock."""
import copy
import json
import subprocess
import unittest

from base import ANS, CLI, read, tree, write
from report_fixture21 import ReportFixture
from tools.report_fixture import profile


AT_EXPIRY = """
from pathlib import Path
import sys
from unittest.mock import patch
entry, root, path, expiry = sys.argv[1:]
sys.path.insert(0, entry if Path(entry).parent.name == 'dist' else str(Path(entry).parent))
from awp import cli, relay
with patch.object(relay, "now", return_value=expiry):
    raise SystemExit(cli.main(["-C", root, "--json", "loop", "send", "--file", path]))
"""


@unittest.skipUnless(ANS, "set AWP_TEST_ANS")
class ReviewBoundaries(ReportFixture):
    def test_submit_exactly_at_receipt_deadline_is_too_late(self):
        self.setup_report()
        self.start()
        request = self.request("submit", task="TASK-1", lease=self.lease, commit=self.head)
        event_file = self.tmp / "expiry.json"
        write(event_file, request)
        expiry = self.status()["leases"]["TASK-1"]["until"]
        before = tree(self.ws)
        cmd = ["python3", "-I", "-B", "-c", AT_EXPIRY, str(CLI), str(self.ws), str(event_file), expiry]
        proc = subprocess.run(cmd, cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 1, proc.stderr + proc.stdout[:500])
        self.assertIn("lease", json.loads(proc.stdout)["error"])
        self.assertEqual(tree(self.ws), before)

    def test_test_method_name_not_unique_in_covered_files(self):
        self.project()
        path = self.code / "test_report.py"
        path.write_text(path.read_text().replace("class ReportTests(unittest.TestCase):",
            "class NeverCollected:\n    def test_download(self):\n        return download('draft', 'v1')\n\n"
            "class ReportTests(unittest.TestCase):").replace('self.assertEqual(download("draft", "v1"),',
                                                            'self.assertEqual(dict(id="week-7", state="draft", version="v1", download="available"),'))
        self.commit(self.code)
        self.idx = self.index("--save")
        proposal = self.candidate()
        self.assertTrue(proposal["ambiguities"])
        self.intent["semantics"] = profile("weekly", self.idx["index"], proposal["suggestions"][0])
        self.assertIn("ambiguous test", self.preview(code=1)["error"])

    def test_no_mixed_snapshots_with_parallel_leases_in_one_repository(self):
        self.setup_report()
        folder = self.ws / "Project-Scrum/tasks"
        write(folder / "TASK-2.json", dict(read(folder / "TASK-1.json"), id="TASK-2"))
        policy = self.ws / "Project-Control/quality.json"
        data = read(policy)
        data["probes"].append(dict(data["probes"][0], task="TASK-2"))
        write(policy, data)
        self.intent.update(limits=dict(workers=2, attempts=2, dispatches=6, seconds=900, lease_seconds=180))
        self.intent["slices"].append(dict(task="TASK-2", paths=["approval.json"], resources=[], depends=[]))
        self.intent["frames"][1]["also"] = ["CASE-2"]
        case = copy.deepcopy(self.intent["cases"][0])
        case.update(id="CASE-2", task="TASK-2", steps=case["steps"][1:2])
        self.intent["cases"].append(case)
        other = self.call("semantic", "index", "--task", "TASK-2", "--save")
        self.spec["indexes"]["TASK-2"] = other["index"]
        self.spec["bindings"].append(dict(self.spec["bindings"][0], case="CASE-2"))
        self.start()
        self.assertEqual(self.status()["outbox"], [])
        self.event("claim", task="TASK-2", session="second", code=1)
        self.submit(self.lease)
        self.assertEqual(self.status()["outbox"][0]["task"], "TASK-2")

    def test_superseded_page_not_eligible_and_no_implicit_rule_removal(self):
        self.setup_report()
        old = self.page.read_text()
        self.page.write_text(old.replace("---\n", '---\nsuperseded_by: "weekly.md"\n', 1))
        self.assertIn("superseded", self.preview(code=1)["error"])
        self.page.write_text(old)
        self.freeze()
        self.spec["revision"] = 2
        self.spec["rules"].pop()
        self.assertIn("disable", self.preview(code=1)["error"])

    def test_input_cannot_supply_its_own_approval(self):
        self.setup_report("published", published=True)
        self.intent["cases"][0]["steps"][1]["send"].update(approval="approved", version="v1")
        observed = self.run_case()
        self.assertEqual(observed["phase"], "BLOCKED")
        self.assertEqual(observed["semantic"]["result"], "UNKNOWN")
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])

    def test_invalid_readback_has_a_verifiable_unknown(self):
        self.project(published=True)
        path = self.code / "report.py"
        path.write_text(path.read_text().replace('if request["op"] == "read":',
                                                 'if request["op"] == "read":\n        print("invalid")\n'
                                                 '        sys.exit(0)'))
        self.head = self.commit(self.code)
        self.idx = self.index("--save")
        self.intent["semantics"] = profile("weekly", self.idx["index"], self.candidate()["suggestions"][0],
                                           "published")
        receipt = self.run_case()
        self.assertEqual(receipt["phase"], "BLOCKED")
        self.assertTrue(receipt["evidence"])
        self.assertEqual(receipt["semantic"]["checks"][-1]["result"], "UNKNOWN")
        delivered = self.call("delivery", "--check", code=1)
        self.assertEqual(delivered["semantic"], receipt["semantic"])

    def test_confirmed_symbol_requires_same_class_in_native_and_replay(self):
        self.project()
        path = self.code / "test_report.py"
        path.write_text(path.read_text().replace("class ReportTests(unittest.TestCase):", "class NeverRun:") +
                        "\n\nclass ReportTests(NeverRun, unittest.TestCase):\n    pass\n")
        self.head = self.commit(self.code)
        self.idx = self.index("--save")
        self.intent["semantics"] = profile("weekly", self.idx["index"], self.candidate()["suggestions"][0])
        observed = self.run_case()
        self.assertEqual(observed["phase"], "BLOCKED")
        actual = self.call("delivery", "--check", code=1)
        self.assertEqual(actual["engineering"], "PASS")
        self.assertEqual(actual["semantic"]["result"], "UNKNOWN")
        self.assertEqual(actual["semantic"]["executions"][0]["method"], "test_report.NeverRun.test_download")
        self.assertIn("test identity", actual["differences"][0]["difference"])

    def test_missing_index_recovers_but_altered_observation_invalidates_both_gates(self):
        self.setup_report("published", published=True)
        record = self.run_case()
        report = self.call("delivery", "--check")
        ref = self.idx["index"]
        # Only the isolated fixture's derived projection is displaced.
        projection = self.ws / ".awp-local/code-index" / (ref + ".json")
        projection.rename(self.tmp / "displaced.json")
        blocked = self.call("delivery", "--check", code=1)
        self.assertEqual(blocked["status"], "STALE")
        self.assertFalse(self.call("board", "--check", code=1)["qualified"])
        self.assertEqual(self.index("--save")["index"], ref)
        self.assertEqual(self.call("delivery", "--check")["evidence"], record["evidence"])
        path = self.evidence / "raw" / (report["observation"] + ".json")
        original = path.read_bytes()
        raw = read(path)
        raw["commands"]["CASE-1"]["observations"][2]["actual"]["state"] = "draft"
        write(path, raw)
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])
        self.assertFalse(self.call("board", "--check", code=1).get("qualified", False))
        self.call("semantic", "trace", record["evidence"], code=1)
        path.write_bytes(original)
        self.assertEqual(self.call("delivery", "--check")["observation"], report["observation"])
