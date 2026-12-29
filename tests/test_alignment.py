"""Alignment controls must fail closed before a release is considered."""
import copy
import unittest

from base import ANS, read, tree, write
from relay_fixture import RelayFixture


@unittest.skipUnless(ANS, "provide pinned ANS")
class Alignment(RelayFixture):
    def setUp(self):
        super().setUp()
        self.setup_canvas()
        self.plan_batch()

    def test_preview_frozen_context_traces_authority_and_no_signoff(self):
        before = tree(self.ws)
        preview = self.preview()
        owner_view = self.call("align", "preview", "--file", self.file, as_json=False)
        for text in (preview["version"], "编辑员", "CASE-1", "预演未写入", "DEC-1"):
            self.assertIn(text, owner_view)
        self.assertEqual(before, tree(self.ws))
        self.assertEqual(preview["trace"][0]["gsc"], "GSC-1")
        self.assertEqual(preview["trace"][0]["positive"], "preserve link and labels")
        self.assertEqual(preview["trace"][0]["case"], "CASE-1")
        self.assertIsNone(preview["next_question"])
        self.assertEqual(self.call("delivery", "--check", code=1)["status"], "UNFROZEN")
        self.draft()
        self.event("start", mode="delegated", code=1)
        self.call("align", "freeze", "--confirm", self.version, "--actor", "lead",
                  "--authority", "fixture:agent", code=1)
        self.call("align", "freeze", "--confirm", "0" * 64, "--actor", "owner-ref",
                  "--authority", "fixture:owner", code=1)
        frozen = self.call("align", "freeze", "--confirm", self.version,
                           "--actor", "owner-ref", "--authority", "fixture:owner")
        self.assertEqual(frozen["status"], "FROZEN")
        self.assertEqual(self.call("resume", "TASK-1")["alignment"]["version"], self.version)
        self.assertEqual(self.call("delivery", "--check", code=1)["owner_acceptance"], "NOT_RUN")
        self.assertTrue(any("草稿" in p.read_text() for p in
                            (self.ws / "Project-Wiki/wiki/business").glob("*.md")))

    def test_preview_pins_scope_open_choices_reject_stale_approval(self):
        self.intent["questions"][0]["selected"] = None
        old = self.draft()
        self.assertTrue(old["open"])
        self.assertEqual(old["next_question"]["decision"], "DEC-1")
        self.call("align", "freeze", "--confirm", self.version, "--actor", "owner-ref",
                  "--authority", "fixture:owner", code=1)
        self.intent["questions"][0]["selected"] = "local"
        preview = self.preview()
        self.intent["frames"][1]["after"] = "changed after preview"
        write(self.file, self.intent)
        self.call("align", "draft", "--file", self.file, "--confirm", preview["version"], code=1)
        self.freeze()
        version = self.version
        self.intent["brief"] += " · 新意图"
        change = self.draft()
        self.assertNotEqual(self.version, version)
        self.assertIn("TASK-1", change["impact"]["tasks"])
        self.assertIn("DEC-1", change["impact"]["decisions"])
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])
        self.event("start", mode="delegated", version=version, code=1)

    def test_wrong_goal_duplicate_case_out_of_scope_and_cycles(self):
        good = self.intent
        def check(method):
            self.intent = copy.deepcopy(good)
            method(self.intent)
            self.assertEqual(self.preview(code=1)["result"], "BLOCKED")

        check(lambda x: x.update(project="other"))
        check(lambda x: x.update(goal="GOAL-2"))
        check(lambda x: x["cases"][0].update(ac="AC-unknown"))
        check(lambda x: x["frames"][0].update(also=["CASE-missing"]))
        check(lambda x: x["cases"][1].update(journey="readback"))
        check(lambda x: x["questions"][0].update(selected="missing"))
        check(lambda x: x["slices"][0].update(depends=["TASK-1"]))
        check(lambda x: x["slices"][0].update(paths=["acceptance.json"]))
        check(lambda x: x["slices"][0].update(paths=["../other"]))
        check(lambda x: x["slices"][0].update(resources=["repo:other"]))
        check(lambda x: x["actors"].update(reviewers=["maker"]))
        check(lambda x: x["limits"].update(workers=5))
        check(lambda x: x["limits"].update(seconds=0))
        check(lambda x: x.update(brief="password=should-not-be-copied"))
        check(lambda x: x.update(track="fast"))
        self.assertFalse((self.ws / "Project-Control/contracts").exists())

    def test_contract_adr_wiki_and_quality_drift_are_explicit(self):
        self.freeze()
        before = self.call("status")["baseline"]
        wiki = next((self.ws / "Project-Wiki/wiki/business").glob("*.md"))
        for path in (wiki, self.ws / "Project-Control/charter.md", self.ws / "AGENTS.md",
                     self.ws / "Project-Control/decisions/DEC-1.json",
                     self.ws / "Project-Control/quality.json", self.ws / "Project-Scrum/tasks/TASK-1.json"):
            prior = path.read_bytes()
            if path.suffix == ".md":
                path.write_bytes(prior + b"extra\n")
            else:
                obj = read(path)
                if "probes" in obj:
                    obj["probes"][0]["negative"] += " changed"
                else:
                    obj["scope"] += " changed"
                write(path, obj)
            status = self.call("status")
            self.assertEqual(status["alignment"]["status"], "DRIFT")
            self.assertNotEqual(before, status["baseline"])
            self.assertIn("TASK-1", status["alignment"]["impact"]["tasks"])
            self.event("start", mode="delegated", code=1)
            path.write_bytes(prior)
        self.assertEqual(before, self.call("status")["baseline"])

    def test_fast_path_requires_reversible_change_and_existing_authority(self):
        self.intent.update(track="fast", brief="调整提示文案，不改变草稿行为", terms=[], frames=[], questions=[])
        self.intent["slices"][0]["paths"] = ["app.js"]
        self.intent.pop("limits")
        self.draft()
        self.call("align", "freeze", "--actor", "lead", "--confirm", self.version,
                  "--authority", "fixture:wider", code=1)
        a = self.call("align", "freeze", "--actor", "lead", "--confirm", self.version,
                      "--authority", "fixture:local-only")
        self.assertEqual(a["status"], "FROZEN")
        self.assertEqual(a["limits"]["workers"], 1)
        self.assertEqual(a["authority"], "fixture:local-only")
        self.intent["slices"][0]["paths"].append("flow.js")
        self.preview(code=1)

    def test_removing_approval_or_newest_draft_does_not_reactivate_older_authority(self):
        self.freeze()
        root = self.ws / "Project-Control/contracts"
        approval = next(root.glob("*.freeze.json"))
        saved = approval.read_bytes()
        approval.unlink()
        self.call("align", "status", code=1)
        self.event("start", mode="delegated", code=1)
        approval.write_bytes(saved)
        self.intent["brief"] += " · revised"
        self.draft()
        newest = next(root.glob("000002-*.json"))
        newest.unlink()
        self.call("align", "status", code=1)
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])

    def test_multifile_routine_engineering_reuses_goal_without_product_reclassification(self):
        self.intent["questions"][0].update(kind="engineering", question="选择哪一种内部修复方式？")
        self.assertEqual(self.draft()["approval"], "goal")
        self.call("align", "freeze", "--actor", "lead", "--confirm", self.version,
                  "--authority", "fixture:scope-changed", code=1)
        self.call("align", "freeze", "--actor", "lead", "--confirm", self.version,
                  "--authority", "fixture:local-only")
        self.intent["questions"][0]["kind"] = "product"
        self.freeze()
        self.intent["questions"][0]["kind"] = "engineering"
        self.preview(code=1)

    def test_equal_user_actions_are_not_new_independent_cases(self):
        acceptance = self.code / "acceptance.json"
        recipes = read(acceptance)
        # A renamed technical replay with different comparisons still drives the same actions.
        journey = read(self.code / "browser.json")["journeys"][0]
        journey["id"] = "readback"
        journey["steps"][-1] = {"expect": "#path", "contains": "登记"}
        recipes["journeys"][0] = journey
        write(acceptance, recipes)
        self.commit(self.code)
        self.assertIn("same execution", self.preview(code=1)["error"])
        self.assertFalse((self.ws / "Project-Control/contracts").exists())

    def test_declared_json_steps_cannot_reuse_an_action_sequence(self):
        for index, case in enumerate(self.intent["cases"]):
            case.pop("journey")
            case.update(driver="node-json", entry="app.js",
                        steps=[dict(send={"event": "open"}, expect={"result": str(index)})])
        self.assertIn("same execution", self.preview(code=1)["error"])
