"""Adverse inputs for the version, identity and authority boundaries."""

import hashlib
import json
import unittest

from base import ANS, read, tree, write
from scenario import Scenario


def publish(directory, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    key = hashlib.sha256(raw).hexdigest()
    (directory / (key + ".json")).write_bytes(raw)
    return key


@unittest.skipUnless(ANS, "requires pinned native ANS integration")
class IntegrityTest(Scenario):
    def setUp(self):
        super().setUp()
        self.configure()
        self.install()

    def test_git_assume_unchanged_cannot_hide_modified_tests(self):
        self.verify()
        self.git(self.code, "update-index", "--assume-unchanged", "test_calc.py")
        (self.code / "test_calc.py").write_text("import unittest\n")
        self.assertEqual(self.git(self.code, "status", "--porcelain"), "")
        state = self.call("status")
        self.assertNotEqual(state["facts"]["tested"], "PASS")
        self.assertEqual(state["evidence"][0]["currency"], "STALE")
        self.assertEqual(state["repositories"]["code"]["unchecked_paths"], 1)
        self.assertEqual(self.verify(code=1)["result"], "BLOCKED")

    def test_coverage_gap_and_cross_environment_not_combined(self):
        goal = self.ws / "Project-Control/goals/GOAL-1.json"
        doc = read(goal)
        doc["criteria"].append({"id": "GSC-2", "expected": "Boundary"})
        write(goal, doc)
        self.verify()
        data = self.call("status")
        self.assertEqual([x["result"] for x in data["coverage"]], ["PASS", "NOT_RUN"])
        self.assertNotEqual(data["facts"]["tested"], "PASS")
        m = read(self.ws / "project.yaml")
        m["environments"].append({**m["environments"][0], "id": "another", "data_version": "v2"})
        write(self.ws / "project.yaml", m)
        story = self.ws / "Project-Scrum/stories/STORY-1.json"
        doc = read(story)
        doc["criteria"].append({"id": "AC-2", "gsc": "GSC-2", "expected": "Boundary"})
        write(story, doc)
        write(
            self.task.parent / "TASK-2.json",
            {**read(self.task), "id": "TASK-2", "env": "another", "ac": ["AC-2"]},
        )
        self.verify()
        self.call("verify", "TASK-2", "--runner", "unittest")
        state = self.call("status")
        self.assertEqual(set(state["results"].values()), {"PASS"})
        self.assertEqual(state["facts"]["tested"], "BLOCKED")
        self.assertIn("mixed environment", str(state["gaps"]))

    def test_untrusted_origin_and_orphan_cannot_override_history(self):
        first = self.verify()
        folder = self.evidence / "verifications"
        original = folder / (first["id"] + ".json")
        item = read(original)
        original.unlink()
        masked = publish(folder, {**item, "proof": "0" * 64})
        state = self.call("status")
        self.assertEqual(state["evidence"][0]["currency"], "UNVERIFIED")
        self.assertEqual(state["facts"]["tested"], "BLOCKED")
        (folder / (masked + ".json")).unlink()
        publish(folder, item)
        later = self.verify()
        (folder / (later["id"] + ".json")).unlink()
        state = self.call("status")
        self.assertIn("unlinked", str(state["gaps"]))
        self.assertNotEqual(state["facts"]["tested"], "PASS")
        self.verify()
        state = self.call("status")
        self.assertEqual(state["facts"]["tested"], "PASS")
        self.assertTrue(state["ready"])

    def test_secret_output_suppressed_and_setup_errors_not_assertions(self):
        test = self.code / "test_calc.py"
        marker = "fixture-suppression-marker"
        test.write_text(test.read_text() + f'\nprint("api_key={marker}")\n')
        self.commit(self.code)
        run = self.verify(code=1)
        self.assertEqual(run["result"], "BLOCKED")
        for path in self.evidence.rglob("*.json"):
            self.assertNotIn(marker, path.read_text())
        test.write_text("from missing_fixture_module import X\n")
        self.commit(self.code)
        setup = self.verify(code=1)
        self.assertEqual(setup["result"], "BLOCKED")
        self.assertNotEqual(setup["exit_code"], 0)

    def test_release_and_acceptance_are_only_external_reports(self):
        dec = read(self.ws / "Project-Control/templates/decision.json")
        dec["authority"] = "fixture:synthetic-review"
        write(self.ws / "Project-Control/decisions/DEC-1.json", dec)
        run = self.verify()
        version = run["candidate"]
        target = hashlib.sha256(
            (json.dumps(version, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        ).hexdigest()
        base = {
            "project": "orbit",
            "goal": "GOAL-1",
            "gsc": ["GSC-1"],
            "candidate": version,
            "decision": "DEC-1",
            "actor": "synthetic",
            "at": "2026-01-01T00:00:00Z",
            "scope": "negative-test only",
        }
        for kind, reported in [("release", "DEPLOYED"), ("acceptance", "ACCEPTED")]:
            entry = dict(base, schema=f"awp-{kind}/1", outcome=reported)
            raw = {
                "project": "orbit",
                "issuer": "synthetic",
                "candidate": target,
                "receipt": "fixture only",
                "kind": kind,
                "goal": "GOAL-1",
                "gsc": ["GSC-1"],
                "outcome": reported,
                "actor": "synthetic",
            }
            entry["raw"] = publish(self.evidence / "raw", raw)
            if kind == "release":
                entry["readback"] = publish(self.evidence / "raw", {**raw, "kind": "readback"})
            publish(self.evidence / ("releases" if kind == "release" else kind), entry)
        before = tree(self.ws)
        state = self.call("status")
        self.assertEqual(tree(self.ws), before)
        self.assertEqual(state["facts"]["tested"], "PASS")
        self.assertEqual(state["facts"]["deployed"], "UNVERIFIED")
        self.assertEqual(state["facts"]["business_acceptance"], "UNVERIFIED")
        self.assertEqual(len(state["receipts"]), 2)
        self.assertEqual(state["records"]["goal"]["GOAL-1"]["status"], "confirmed")
        raw = self.evidence / "raw" / (entry["raw"] + ".json")
        raw.unlink()  # A new host frequently has the portable reference but no private original.
        unavailable = self.call("status")
        self.assertEqual(unavailable["facts"]["tested"], "PASS")
        self.assertEqual(unavailable["facts"]["business_acceptance"], "UNVERIFIED")
        self.assertEqual(unavailable["evidence"][0]["id"], run["id"])
        self.assertIn(entry["raw"], str(unavailable["receipts"]))
        raw.write_text("{}")
        damaged = self.call("status", code=1)
        self.assertIn("digest mismatch", str(damaged["errors"]))
        self.assertEqual(damaged["evidence"][0]["id"], run["id"])
        self.assertEqual(damaged["facts"]["tested"], "PASS")
        self.assertEqual(damaged["facts"]["business_acceptance"], "UNVERIFIED")

    def test_untracked_local_key_must_be_protected(self):
        config = self.ws / ".gitignore"
        config.write_text("# unprotected\n")
        report = self.verify(code=1)
        self.assertEqual(report["result"], "BLOCKED")
        self.assertFalse((self.ws / ".awp-local/receipt.key").exists())

    def test_corrupt_history_cannot_be_hidden_by_a_successful_rerun(self):
        first = self.verify()
        path = self.evidence / "raw" / (first["raw"] + ".json")
        original = path.read_bytes()
        path.write_text("{}")
        before = tree(self.ws)
        blocked = self.verify(code=1)
        self.assertIn("digest mismatch", str(blocked))
        self.assertEqual(tree(self.ws), before)
        path.write_bytes(original)
        self.assertEqual(self.verify()["previous"], first["id"])

    def test_tracked_private_raw_file_prevents_publication(self):
        path = self.evidence / "raw/old.json"
        path.write_text("{}")
        self.git(self.ws, "add", "-f", "Project-Evidence/raw/old.json")
        before = tree(self.ws)
        self.assertIn("tracked", str(self.verify(code=1)))
        self.assertEqual(tree(self.ws), before)

    def test_native_context_includes_bound_project_inputs(self):
        profile = self.ws / "Project-ANS/profiles/test_agent.json"
        write(profile, {**read(profile), "extensions": ["signed.md"]})
        skill = self.ws / "Project-ANS/skills/signed.md"
        skill.write_text("Check signed operands in isolation.")
        run = self.verify()
        pack = read(self.evidence / "raw" / (run["raw"] + ".json"))["pack"]
        paths = {item["ref"]: item["sha256"] for group in pack["sources"].values() for item in group}
        for name, path in {
            "ans/profiles/test_agent.json": profile,
            "ans/skills/signed.md": skill,
            "ans/bindings/code.json": self.ws / "Project-ANS/bindings/code.json",
            "ans/policies/boundary.md": self.ws / "Project-ANS/policies/boundary.md",
            "wiki/knowledge/provenance.md": self.ws / "Project-Wiki/wiki/knowledge/provenance.md",
        }.items():
            self.assertEqual(paths.get(name), hashlib.sha256(path.read_bytes()).hexdigest(), name)
        skill.write_text("Changed scope.")
        self.assertEqual(self.call("status")["evidence"][0]["currency"], "STALE")

    def test_native_pack_cannot_be_spliced_onto_another_candidate(self):
        report = self.verify()
        previous = {}
        for folder, key in (("raw", "raw"), ("runs", "run"), ("verifications", "id")):
            path = self.evidence / folder / (report[key] + ".json")
            entry = read(path)
            path.unlink()
            if key == "raw":
                refs = entry["pack"]["sources"]["requirements"]
                next(r for r in refs if r["ref"] == "candidate.json")["sha256"] = "0" * 64
            previous = {key: publish(path.parent, {**entry, **previous})}
        state = self.call("status", code=1)
        self.assertIn("Context Pack", str(state["errors"]))
        self.assertEqual(state["facts"]["tested"], "BLOCKED")

    def test_test_process_cannot_publish_changed_inputs_as_pass(self):
        test = self.code / "test_calc.py"
        test.write_text(
            test.read_text() + '\nfrom pathlib import Path\nPath("calc.py").write_text("# changed by test")\n'
        )
        self.commit(self.code)
        before = tree(self.code)
        run = self.verify(code=1)
        self.assertEqual(run["exit_code"], 0)
        self.assertEqual(run["result"], "BLOCKED")
        self.assertIn("changed during execution", run["reason"])
        self.assertEqual(tree(self.code), before)
        self.assertEqual(self.call("status")["facts"]["tested"], "BLOCKED")
