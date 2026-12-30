"""Check scoped reads, actual projection interoperability and bounded project configuration."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

from base import ANS, read, tree, write
from report_fixture21 import ReportFixture
from test_interop import OKF, OKF_COMMIT, VALIDATOR_DIGEST, checksum
from tools.report_fixture import read as example, wiki_page


@unittest.skipUnless(ANS, "set AWP_TEST_ANS")
class ProjectScope(ReportFixture):
    def test_scoped_read_omits_unrelated_wiki_but_validates_bound_pages(self):
        self.setup_report()
        self.start()
        expected = self.call("semantic", "context", "--task", "TASK-1")["semantic"]
        # A whole-bundle scan would reject this unrelated large material.
        path = self.ws / "Project-Wiki/wiki/unrelated.md"
        with path.open("wb") as stream:
            stream.truncate(4_000_001)
        self.assertIn("not a bounded file: unrelated.md", self.call("status", code=1)["error"])
        for args in (["semantic", "context", "--task", "TASK-1"],
                     ["skill", "context", "--mode", "build", "--task", "TASK-1"],
                     ["loop", "packet", "TASK-1"]):
            self.assertEqual(self.call(*args)["semantic"], expected)
        self.page.write_text(self.page.read_text() + "\nChanged\n")
        self.call("semantic", "context", "--task", "TASK-1", code=1)
        self.call("loop", "packet", "TASK-1", code=1)

    def test_related_concept_reverse_trace_and_cycle(self):
        self.setup_report()
        primary, other = example("concept"), example("approval-concept")
        primary["relations"] = [dict(relation="depends_on", target=other["id"])]
        self.intent["terms"].append({k: other[k] for k in ("name", "definition", "boundary")})
        page = "business/approval.md"
        self.spec["pages"].append(page)

        def publish():
            wiki_page(self.ws, self.code, self.head, "weekly", concept=primary)
            wiki_page(self.ws, self.code, self.head, "weekly", concept=other, page=page, source="approval.json")

        primary["relations"][0]["relation"] = "is_a"
        other["relations"] = [dict(relation="is_a", target=primary["id"])]
        publish()
        self.assertIn("cycle", self.preview(code=1)["error"])
        other["relations"] = []
        primary["relations"][0]["relation"] = "depends_on"
        publish()
        self.freeze()
        row = self.call("semantic", "trace", page)["paths"][0]
        self.assertEqual(row["concept"]["id"], primary["id"])
        self.assertEqual(row["related"][0]["id"], other["id"])
        self.assertIsNone(row["execution"])
        self.assertEqual(row["observations"], [])
        self.assertEqual(self.call("semantic", "trace", other["id"])["paths"], [row])
        minimal = self.call("semantic", "context", "--task", "TASK-1")["semantic"]
        self.assertEqual({x["id"] for x in minimal["concepts"]}, {primary["id"], other["id"]})

    def test_changed_requirement_invalidates_context_before_dispatch(self):
        self.setup_report()
        self.freeze()
        path = self.code / "requirements.md"
        path.write_text(path.read_text() + "\nChanged scope.\n")
        self.commit(self.code)
        impact = self.call("semantic", "impact", "--index", self.idx["index"], code=1)
        self.assertEqual(impact["changed_inputs"], ["requirements.md"])
        self.assertIn("RULE-download", impact["rules"])
        self.assertEqual(impact["mappings"], self.spec["bindings"])
        self.assertIn("SEMANTIC_DRIFT", str(self.status()["attention"]))
        self.call("semantic", "context", "--task", "TASK-1", code=1)
        self.event("start", mode="delegated", code=1)
        self.assertEqual(self.status()["phase"], "NOT_STARTED")

    def test_tsconfig_missing_inherited_out_of_scope_and_unreviewed_tools(self):
        self.project()
        path = self.ws / "Project-Scrum/tasks/TASK-1.json"
        data = read(path)
        data.update(inputs=["app.ts"], tests=["app.test.ts"])
        for source in ("app.ts", "app.test.ts"):
            (self.code / source).write_text("export function get() { return 1; }\n")
        config = self.code / "tsconfig.json"
        write(config, {"extends": "./tsconfig.base.json"})
        self.commit(self.code)
        write(path, data)
        flags = ["--adapter", "scip-typescript"]
        self.assertIn("add tsconfig.json", self.index(*flags, code=1)["error"])
        data["inputs"].append("tsconfig.json")
        write(path, data)
        self.assertIn("add tsconfig.base.json", self.index(*flags, code=1)["error"])
        for bad in ({"extends": "../tsconfig.json"}, {"extends": "./tsconfig.json"},
                    {"compilerOptions": {"paths": {"foo": ["./../secret"]}}},
                    {"compilerOptions": {"plugins": [{"name": "unreviewed"}]}}):
            write(config, bad)
            self.commit(self.code)
            self.assertIn("UNKNOWN: TypeScript", self.index(*flags, code=1)["error"])
        write(config, {"compilerOptions": {"paths": {"foo": ["./app"]}}})
        self.commit(self.code)
        self.assertIn("SCIP requires reviewed", self.index(*flags, code=1)["error"])
        self.assertFalse((self.ws / ".awp-local/code-index").exists())

    @unittest.skipUnless(OKF, "set AWP_TEST_OKF and use validation environment")
    def test_actual_okf_and_json_schemas(self):
        from jsonschema import Draft202012Validator, FormatChecker

        self.setup_report()
        self.start()
        worker = self.call("loop", "packet", "TASK-1")
        self.submit(self.lease)
        review = self.call("loop", "packet", "review")
        ack = self.event("check")
        delivery = self.call("delivery", "--check")
        self.assertEqual(self.git(OKF, "rev-parse", "HEAD"), OKF_COMMIT)
        script = Path(OKF) / "skills/okf-generate/scripts/validate.py"
        self.assertEqual(checksum(script), VALIDATOR_DIGEST)
        before = tree(self.ws)
        result = subprocess.run([sys.executable, "-B", str(script), str(self.ws / "Project-Wiki/wiki"),
                                 "--strict", "--json"], cwd=self.tmp, env=self.env, capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        counts = json.loads(result.stdout)
        self.assertEqual((counts["errors"], counts["warnings"], counts["files_checked"]), (0, 0, 5))
        ledger = self.ws / "Project-Control/contracts"
        docs = {"concept": example("concept"), "semantics": self.spec, "intent": self.intent,
                "contract": read(next(ledger.glob("*-" + self.version + ".json"))),
                "freeze": read(next(ledger.glob("*.freeze.json"))), "semantic-context": worker["semantic"],
                "packet": worker, "review-packet": review, "ack": ack, "semantic-report": delivery["semantic"],
                "independent": read(self.evidence / "independent" / (ack["evidence"] + ".json"))}
        for name, sample in docs.items():
            schema = self.call("schema", name)
            Draft202012Validator.check_schema(schema)
            Draft202012Validator(schema, format_checker=FormatChecker()).validate(sample)
        self.assertEqual(tree(self.ws), before)
