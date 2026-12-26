import unittest

from base import ANS, ANS_COMMIT, read, tree, write
from scenario import Scenario


@unittest.skipUnless(ANS, "requires pinned native ANS integration")
class VerificationTest(Scenario):
    def test_failed_assertion_retest_and_version_drift(self):
        self.configure(second_repo=True)
        self.install()
        self.assertTrue(self.call("doctor")["ready"])
        (self.code / "calc.py").write_text("def add(a,b): return a-b\n")
        first = self.commit(self.code, "break")
        failed = self.verify(code=1)
        self.assertEqual(failed["result"], "FAIL")
        self.assertEqual(failed["exit_code"], 1)
        self.assertEqual(failed["candidate"]["commits"]["code"], first)
        self.assertEqual(self.call("status")["facts"]["tested"], "FAIL")
        (self.code / "calc.py").write_text("def add(a,b): return a+b\n")
        self.assertEqual(self.verify(code=1)["result"], "BLOCKED")
        second = self.commit(self.code, "fix")
        passed = self.verify()
        self.assertEqual(passed["result"], "PASS")
        self.assertEqual(passed["candidate"]["commits"]["code"], second)
        self.assertEqual(passed["candidate"]["framework"], ANS_COMMIT)
        self.assertEqual(passed["previous"], failed["id"])
        self.assertEqual(passed["exit_code"], 0)
        self.assertEqual(passed["command"][-1], "test_calc.py")
        before = tree(self.ws)
        state = self.call("status", cwd=self.home)
        self.assertEqual(state["facts"]["tested"], "PASS")
        self.assertEqual(state["facts"]["deployed"], "NOT_RUN")
        self.assertEqual(state["facts"]["business_acceptance"], "NOT_RUN")
        self.assertEqual(len(state["evidence"]), 2)
        self.assertEqual(state["evidence"][0]["currency"], "STALE")
        self.assertEqual(state["coverage"][0]["result"], "PASS")
        self.assertEqual(tree(self.ws), before)
        (self.extra / "schema.txt").write_text("v2")
        self.commit(self.extra)
        stale = self.call("status")
        self.assertEqual(stale["evidence"][-1]["currency"], "STALE")
        self.assertEqual(stale["facts"]["tested"], "NOT_RUN")

    def test_existing_node_fixture_handoff_and_drift(self):
        self.configure("node")
        before = tree(self.code)
        self.install()
        result = self.verify("node")
        self.assertEqual(result["result"], "PASS")
        self.assertEqual(tree(self.code), before)
        self.assertEqual(result["actor"]["kind"], "local_process")
        self.assertIn("node", result["command"])
        state = self.call("status", cwd=self.home)
        self.assertIn("test_agent", state["ans"]["instance"]["roles"])
        self.assertIn("Run signed-operand regression", self.call("status", as_json=False))
        self.assertEqual(state["records"]["risk"]["RISK-1"]["title"], "Sign handling")
        self.assertEqual(state["records"]["goal"]["GOAL-1"]["status"], "confirmed")
        self.assertEqual(state["facts"]["tested"], "PASS")
        for path in ["Project-ANS/skills/new.md", "Project-Wiki/wiki/knowledge/provenance.md"]:
            target = self.ws / path
            data = target.read_bytes() if target.exists() else None
            with target.open("a") as stream:
                stream.write("changed\n")
            self.assertEqual(self.call("status")["facts"]["tested"], "NOT_RUN")
            target.write_bytes(data) if data else target.unlink()
        self.assertEqual(self.call("status")["facts"]["tested"], "PASS")

    def test_tampered_raw_forged_pass_and_zero_tests(self):
        self.configure()
        self.install()
        (self.code / "test_calc.py").write_text("import unittest\n")
        self.commit(self.code)
        report = self.verify(code=1)
        self.assertEqual(report["result"], "BLOCKED")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual(self.call("status")["facts"]["tested"], "BLOCKED")
        raw = next(self.evidence.glob("raw/*.json"))
        original = raw.read_bytes()
        raw.write_text("{}")
        self.assertEqual(self.call("status", code=1)["facts"]["tested"], "BLOCKED")
        raw.write_bytes(original)
        write(self.evidence / "runs/forgery.json", {"result": "PASS", "exit_code": 0})
        self.assertNotEqual(self.call("doctor", code=1)["facts"]["tested"], "PASS")

    def test_no_production_or_secret_execution(self):
        self.configure()
        self.install()
        task = read(self.task)
        task["tests"] = ["../outside.py"]
        write(self.task, task)
        self.assertEqual(self.verify(code=1)["result"], "BLOCKED")
        task["tests"] = ["test_calc.py"]
        write(self.task, task)
        manifest = read(self.ws / "project.yaml")
        manifest["environments"][0]["kind"] = "production"
        write(self.ws / "project.yaml", manifest)
        self.assertEqual(self.verify(code=1)["result"], "BLOCKED")
        self.assertFalse(list(self.evidence.glob("runs/*.json")))
