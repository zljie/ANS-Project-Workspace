"""Bounded Python fallback. Never promote a shadowed local into a static module dependency."""
import unittest

from base import ANS, write
from report_fixture21 import ReportFixture
from tools.report_fixture import profile


@unittest.skipUnless(ANS, "set AWP_TEST_ANS")
class PythonGraph(ReportFixture):
    def test_local_bindings_do_not_link_the_shadowed_global(self):
        self.project()
        source = self.code / "report.py"
        for body in ("class weekly_report:\n        pass\n    return weekly_report()",
                     "try:\n        raise ValueError()\n    except ValueError as weekly_report:\n"
                     "        return weekly_report()",
                     "return [weekly_report() for weekly_report in []]",
                     "weekly_report = object\n    return weekly_report()"):
            with self.subTest(body=body):
                source.write_text("def weekly_report():\n    return None\n\n"
                                  "def download():\n    " + body + "\n")
                self.commit(self.code)
                self.idx = self.index("--save")
                by_name = {s["name"]: s["id"] for s in self.idx["symbols"]}
                self.assertFalse(any(edge["source"] == by_name["download"] and
                                     edge["target"] == by_name["weekly_report"] for edge in self.idx["edges"]))
                proposal = self.candidate()
                self.assertEqual(proposal["suggestions"], [])
                self.assertTrue(proposal["ambiguities"])
                manual = dict(concept="BIZ-WeeklyReport", case="CASE-1", implementation=by_name["weekly_report"],
                              caller=by_name["download"], test=by_name["test_download"])
                self.intent["semantics"] = profile("weekly", self.idx["index"], manual)
                self.assertIn("dependency", self.preview(code=1)["error"])
                self.intent.pop("semantics")
                write(self.file, self.intent)

    def test_import_alias_resolves_a_real_external_module_function(self):
        self.project()
        source = self.code / "report.py"
        source.write_text("from base_report import weekly_report as make\n"
                          "def download():\n    return make()\n")
        (self.code / "base_report.py").write_text("def weekly_report():\n    return 7\n")
        self.commit(self.code)
        from base import read
        task = self.ws / "Project-Scrum/tasks/TASK-1.json"
        item = read(task)
        write(task, dict(item, inputs=item["inputs"] + ["base_report.py"]))
        self.idx = self.index("--save")
        self.assertEqual(self.idx["adapter"]["version"], "2")
        proposals = self.candidate()
        self.assertFalse(proposals["ambiguities"])
        names = {x["id"]: x["path"] for x in self.idx["symbols"]}
        self.assertEqual(names[proposals["suggestions"][0]["implementation"]], "base_report.py")
