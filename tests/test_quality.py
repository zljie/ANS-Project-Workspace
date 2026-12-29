"""Black-box quality counterexamples. Fixtures contain no project data."""

import hashlib
import json
import os
from pathlib import Path
import unittest

from base import ANS, read, tree, write
from scenario import Scenario

PW = os.environ.get("AWP_TEST_PLAYWRIGHT")
CACHE = os.environ.get("AWP_TEST_BROWSER_CACHE")
NODE_EXTRA = """
test('positive operand', async () => {await Promise.resolve(); assert.equal(add(4, 2), 6)});
test('invalid input', () => assert.equal(Number.isNaN(add(NaN, 2)), true));
test('no check inside', () => {});
"""
PY_EXTRA = """
    def test_positive(self):
        self.assertEqual(add(4, 2), 6)
    def test_invalid(self):
        self.assertRaises(TypeError, add, None, 2)
"""


@unittest.skipUnless(ANS, "provide the pinned ANS source")
class Engineering(Scenario):
    def trace(self, proc, expected):
        """Fixture-only evidence bundle. Do not copy any local binding or receipt key."""
        super().trace(proc, expected)
        if "assure" not in proc.args or not proc.stdout:
            return
        report = json.loads(proc.stdout)
        if not report.get("receipt"):
            return
        dest = Path(os.environ["AWP_TEST_TRACE"]).parent / "quality"
        dest.mkdir(exist_ok=True)
        row = {"test": self.id(), "result": report["status"], "receipt": report["receipt"],
               "verified": report["verified"], "total": report["total"], "checks": report["checks"],
               "methods": report.get("methods", {}),
               "browser": report.get("browser", {}), "reasons": report["reasons"]}
        with (dest / "observations.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        for folder in ("checks", "raw", "verifications", "artifacts", "runs"):
            for path in (self.evidence / folder).glob("*"):
                if not path.is_file() or path.suffix not in (".json", ".png"):
                    continue
                data = path.read_bytes()
                key = hashlib.sha256(data).hexdigest()
                self.assertTrue(path.stem.endswith(key))
                target = dest / folder / path.name
                target.parent.mkdir(exist_ok=True)
                if target.exists():
                    self.assertEqual(data, target.read_bytes())
                else:
                    target.write_bytes(data)

    def setup_fixture(self, stack="node", web=False, role="test_agent"):
        self.configure(stack)
        node = stack == "node"
        self.test_file = self.code / ("test_calc.mjs" if node else "test_calc.py")
        with self.test_file.open("a") as f:
            f.write(NODE_EXTRA if node else PY_EXTRA)
        self.contract = self.ws / "Project-Control/quality.json"
        self.spec = {
            "schema": "awp-quality/1", "project": "luna" if node else "orbit",
            "probes": [{"task": "TASK-1", "ac": "AC-1", "journeys": ["click"] if web else [],
                        "positive": "positive operand" if node else "test_positive",
                        "negative": "negative operand" if node else "test_negative"}],
            "security": [{"task": "TASK-1", "test": "invalid input" if node else "test_invalid"}],
            "web": [{"repo": "code", "plan": "browser.json"}] if web else [],
        }
        task = read(self.task)
        task["role"] = role
        if web:
            self.page = self.code / "index.html"
            self.page.write_text('<!doctype html><html><body><button id="inc" style="width:80px;height:50px">'
                                 'Add</button><p id="count">0</p><script src="increment.js"></script></body></html>')
            (self.code / "increment.js").write_text(
                "document.querySelector('#inc').addEventListener('click', () => {"
                "document.querySelector('#count').textContent = '1'});\n")
            self.recipe = {"schema": "awp-browser/1", "entry": "index.html", "journeys": [
                {"id": "click", "query": {}, "steps": [
                    {"expect": "#count", "equals": "0"}, {"click": "#inc"}, {"expect": "#count", "equals": "1"}
                ]}
            ]}
            write(self.code / "browser.json", self.recipe)
            task["inputs"] += ["index.html", "increment.js"]
        write(self.task, task)
        write(self.contract, self.spec)
        self.commit(self.code, "bound tests")
        if role == "test_agent":
            self.install()
        else:
            from base import ANS_COMMIT
            self.call("instantiate", "--ans-source", ANS, "--ans-commit", ANS_COMMIT, "--role", role)

    def assure(self, code=0, browser=False):
        options = ["--playwright", PW, "--browser-cache", CACHE] if browser else []
        return self.call("assure", *options, code=code)

    def test_registered_role_or_plain_green_does_not_establish_execution(self):
        self.setup_fixture()
        self.verify("node")
        untested = self.call("board", "--engineering", "--check", code=1)
        self.assertEqual(untested["facts"]["tested"], "PASS")
        self.assertEqual(untested["quality"]["verified"], 0)
        done = self.assure()
        self.assertEqual(done["verified"], 1)
        self.assertEqual(done["checks"]["ui"], "NOT_APPLICABLE")
        self.assertEqual(done["checks"]["skill"], "PASS")
        before = tree(self.ws)
        report = self.call("board", "--engineering", "--check")
        self.assertTrue(report["qualified"])
        self.assertEqual(report["facts"]["business_acceptance"], "NOT_RUN")
        self.assertIn("1/1 conditions verified", self.call("board", as_json=False))
        self.assertEqual(tree(self.ws), before)
        self.verify("node")
        self.assertFalse(self.call("board", "--engineering", "--check", code=1)["qualified"])

    def test_python_method_actual_recheck_and_local_evidence(self):
        self.setup_fixture("python", role="developer_agent")
        q = self.assure()
        state = self.call("status")
        raw = read(self.evidence / "raw" / (state["evidence"][-1]["raw"] + ".json"))
        skill = raw["skill_execution"]
        self.assertEqual(list(skill["methods"]), ["delivery-loop"])
        self.assertIsNone(skill["browser_binding"])
        self.assertNotIn("frontend-engineering", q["methods"]["TASK-1"]["assets"])
        self.assertIn("CURRENT VERIFY matches inputs", skill["output"])
        self.assertGreater(skill["replay"]["assertions"]["test_positive"], 0)
        (self.evidence / "raw" / (q["receipt"]["raw"] + ".json")).unlink()
        self.assertEqual(self.call("board", "--engineering", "--check", code=1)["quality"]["status"], "UNVERIFIED")
        self.assertTrue(self.assure()["qualified"])

    @unittest.skipUnless(PW and CACHE, "provide explicit browser paths")
    def test_actual_web_touch_desktop_and_image_recheck(self):
        self.setup_fixture(web=True, role="developer_agent")
        q = self.assure(browser=True)
        self.assertEqual(q["checks"]["ui"], "PASS")
        proof = q["methods"]["TASK-1"]
        self.assertIn("frontend-engineering", proof["assets"])
        self.assertEqual(proof["browser_evidence"], q["receipt"]["raw"])
        flows = q["browser"]["code"]["observations"]
        self.assertEqual([(r["width"],r["height"]) for r in flows], [(1440,900),(390,844)])
        shot = self.evidence / "raw" / (flows[-1]["after"]["hash"] + ".png")
        self.assertTrue(shot.read_bytes().startswith(b"\x89PNG"))
        shot.unlink()
        partial = self.call("board", "--engineering", "--check", code=1)["quality"]
        self.assertEqual(partial["verified"], 0)
        self.assertEqual(partial["checks"]["skill"], "BLOCKED")
        self.assertNotIn("frontend-engineering", partial["methods"]["TASK-1"]["assets"])
        q = self.assure(browser=True)
        self.assertTrue(q["qualified"])
        shot = self.evidence / "raw" / (q["browser"]["code"]["observations"][0]["before"]["hash"] + ".png")
        shot.write_bytes(b"not an image")
        self.assertIn("screenshot", " ".join(self.call("status", code=1)["errors"]))


    def test_declared_green_and_empty_assertion_cannot_cover_missing_goals(self):
        self.setup_fixture()
        goal = self.ws / "Project-Control/goals/GOAL-1.json"
        data = read(goal)
        data["criteria"].append({"id": "GSC-2", "expected": "unimplemented result"})
        write(goal, data)
        q = self.assure(code=1)
        self.assertEqual((q["verified"], q["total"]), (1, 2))
        self.assertIn("missing Story", q["criteria"][-1]["reasons"][0])
        self.spec["probes"][0]["positive"] = "no check inside"
        write(self.contract, self.spec)
        self.assertEqual(self.call("board")["quality"]["status"], "STALE")
        q = self.assure(code=1)
        self.assertEqual(q["verified"], 0)
        self.assertIn("no check inside", q["criteria"][0]["reasons"][0])
        self.assertEqual(q["checks"]["business"], "BLOCKED")
        self.assertEqual(self.call("status")["facts"]["tested"], "NOT_RUN")

    def test_dirty_drift_blocker_and_failed_regression_supersede_success(self):
        self.setup_fixture()
        self.assure()
        task = read(self.task)
        task["blockers"] = ["external dependency"]
        write(self.task, task)
        self.assertEqual(self.call("board", "--engineering", "--check", code=1)["quality"]["verified"], 0)
        task["blockers"] = []
        write(self.task, task)
        self.assertTrue(self.call("board", "--engineering", "--check")["qualified"])
        with self.test_file.open("a") as f:
            f.write("test('must reject unexpected result',()=>assert.equal(add(1,2),4));\n")
        self.assertEqual(self.call("board", "--engineering", "--check", code=1)["quality"]["verified"], 0)
        self.commit(self.code)
        self.assertEqual(self.call("board")["quality"]["status"], "STALE")
        result = self.assure(code=1)
        self.assertEqual(result["checks"]["regression"], "BLOCKED")
        self.assertEqual(self.call("status")["facts"]["tested"], "FAIL")

    def test_unexecuted_guard_and_committed_risk_either_block(self):
        self.setup_fixture()
        self.spec["security"][0]["test"] = "absent"
        write(self.contract, self.spec)
        result = self.assure(code=1)
        self.assertEqual(result["security"]["missing"], self.spec["security"])
        self.spec["security"][0]["test"] = "invalid input"
        write(self.contract, self.spec)
        (self.code / "synthetic.mjs").write_text("const password = 'synthetic-example';\n")
        self.commit(self.code)
        result = self.assure(code=1)
        self.assertEqual(result["checks"]["security"], "BLOCKED")
        self.assertEqual(result["security"]["scan"]["risks"][0]["file"], "synthetic.mjs")
        self.assertNotIn("synthetic-example", str(result))

    def test_contract_and_receipt_integrity_fail_closed(self):
        self.setup_fixture()
        self.spec["probes"][0]["negative"] = self.spec["probes"][0]["positive"]
        write(self.contract, self.spec)
        self.assertIn("distinct", " ".join(self.call("doctor", code=1)["errors"]))
        self.spec["probes"][0]["negative"] = "negative operand"
        write(self.contract, self.spec)
        self.assure()
        receipt = next((self.evidence / "checks").glob("*.json"))
        data = read(receipt)
        data["baseline"] = "0" * 64
        write(receipt, data)
        self.assertIn("chain", " ".join(self.call("board", "--engineering", "--check", code=1)["errors"]))
        self.assertIn("chain", self.assure(code=1)["error"])

    def test_implicit_web_no_plan_no_browser_and_no_script_execution(self):
        self.setup_fixture(web=True)
        del self.spec["web"][:]
        self.spec["probes"][0]["journeys"] = []
        write(self.contract, self.spec)
        self.assertEqual(self.assure(code=1)["checks"]["ui"], "BLOCKED")
        self.spec["web"].append({"repo": "code", "plan": "browser.json"})
        self.spec["probes"][0]["journeys"] = ["click"]
        write(self.contract, self.spec)
        q = self.assure(code=1)
        self.assertIn("--playwright", str(q["browser"]["code"]["errors"]))
        if PW and CACHE:
            self.recipe["journeys"][0]["steps"][1] = {"eval": "1"}
            write(self.code / "browser.json", self.recipe)
            self.commit(self.code)
            q = self.assure(code=1, browser=True)
            self.assertIn("invalid browser assertion", str(q["browser"]["code"]["errors"]))

    @unittest.skipUnless(PW and CACHE, "provide explicit browser paths")
    def test_touch_failure_then_no_op_and_browser_error_block(self):
        self.setup_fixture(web=True, role="developer_agent")
        self.page.write_text(self.page.read_text().replace("height:50px", "height:25px"))
        self.commit(self.code)
        q = self.assure(code=1, browser=True)
        flows = q["browser"]["code"]["observations"]
        self.assertEqual([row["complete"] for row in flows], [True,False])
        self.assertIn("touch target", str(q["browser"]["code"]["errors"]))
        self.assertEqual(q["checks"]["skill"], "BLOCKED")
        self.assertIn("browser_binding", q["methods"]["TASK-1"])
        self.assertNotIn("frontend-engineering", q["methods"]["TASK-1"]["assets"])
        self.page.write_text(self.page.read_text().replace("height:25px", "height:50px"))
        (self.code / "increment.js").write_text("console.error('synthetic');\n")
        self.commit(self.code)
        q = self.assure(code=1, browser=True)
        errors = str(q["browser"]["code"]["errors"])
        self.assertIn("assertion mismatch", errors)
        self.assertIn("console error", errors)
        self.assertEqual(q["verified"], 0)


    @unittest.skipUnless(PW and CACHE, "provide explicit browser paths")
    def test_documented_counter_lifecycle_and_rebind_after_clone(self):
        from base import ROOT, ANS_COMMIT
        from jsonschema import Draft202012Validator, FormatChecker
        source = ROOT / "examples/counter"
        files = {path.name: path.read_text() for path in source.iterdir() if path.is_file()}
        self.code = self.repo(self.tmp / "counter", files)
        before = tree(self.code)
        self.init(project="counter")
        self.evidence = self.ws / "Project-Evidence"
        self.call("doctor", code=1)
        self.call("adopt", self.code, "--dry-run")
        self.call("attach", self.code, "--id", "code", "--external")
        install = ("instantiate", "--ans-source", ANS, "--ans-commit", ANS_COMMIT, "--role", "test_agent")
        self.call(*install)
        args = ("plan", "--file", ROOT / "examples/plan.json")
        key = self.call(*args, "--dry-run")["transaction"]
        self.call(*args, "--confirm", key)
        self.call("cite", "code", "counter.js", "--title", "Counter")
        self.call("doctor")
        self.call("upgrade", "--dry-run")
        actor = ("--actor", "qa", "--session", "run1")
        self.call("work", "claim", "TASK-1", *actor, "--expect", 0)
        self.call("verify", "TASK-1", "--runner", "node")
        self.call("work", "pause", "TASK-1", *actor, "--expect", 1, "--reason", "switch",
                  "--next", "replay")
        packet = self.call("resume", "TASK-1", cwd=self.home)
        self.assertEqual(packet["quality"][0]["verified"], False)
        self.assertEqual(packet["next_step"], "replay")
        actor = ("--actor", "qa", "--session", "run2")
        self.call("work", "resume", "TASK-1", *actor, "--expect", 2)
        self.assure(browser=True)
        self.call("work", "release", "TASK-1", *actor, "--expect", 3)
        completed = self.call("board", "--engineering", "--check")
        self.assertEqual(completed["quality"]["verified"], 1)
        self.assertEqual(completed["quality"]["methods"]["TASK-1"]["observed_case_count"], 3)
        self.assertEqual(tree(self.code), before)
        for name, path in (
            ("quality", self.ws / "Project-Control/quality.json"),
            ("quality-run", next((self.evidence / "checks").glob("*.json"))),
            ("handoff", next((self.ws / "Project-Scrum/handoffs/TASK-1").glob("*.json"))),
        ):
            schema = self.call("schema", name)
            Draft202012Validator.check_schema(schema)
            Draft202012Validator(schema, format_checker=FormatChecker()).validate(read(path))
        self.commit(self.ws)
        clone = self.tmp / "reconstructed"
        self.git(self.tmp, "clone", "--no-local", str(self.ws), str(clone))
        self.ws = clone
        self.evidence = clone / "Project-Evidence"
        self.assertFalse((clone / ".awp-local/receipt.key").exists())
        self.call("attach", self.code, "--id", "code", "--external")
        self.call(*install)
        cold = self.call("board", "--engineering", "--check", code=1)
        self.assertEqual(cold["quality"]["status"], "UNVERIFIED")
        self.assertEqual(cold["quality"]["verified"], 0)
        self.assertTrue(self.assure(browser=True)["qualified"])
        self.assertEqual(tree(self.code), before)

    def test_identical_pair_cannot_inflate_different_criteria(self):
        self.setup_fixture()
        goal_path = self.ws / "Project-Control/goals/GOAL-1.json"
        story_path = self.ws / "Project-Scrum/stories/STORY-1.json"
        goal, story, task = read(goal_path), read(story_path), read(self.task)
        goal["criteria"].append({"id": "GSC-2", "expected": "one more promise"})
        story["criteria"].append({"id": "AC-2", "gsc": "GSC-2", "expected": "another observable behavior"})
        task["ac"].append("AC-2")
        write(goal_path, goal)
        write(story_path, story)
        write(self.task, task)
        # Different labels, same assertions, including a reversal of the pair.
        self.spec["probes"].append({"task": "TASK-1", "ac": "AC-2", "journeys": [],
                                    "positive": "negative operand", "negative": "positive operand"})
        write(self.contract, self.spec)
        result = self.call("board", "--engineering", "--check", code=1)
        self.assertIn("same test pair", str(result["errors"]))
        self.assertEqual(result["quality"]["verified"], 0)
        self.assertIn("same test pair", self.assure(code=1)["error"])
