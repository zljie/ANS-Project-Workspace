"""Functional regressions from independent review. Faults run only in disposable test fixtures."""
from __future__ import annotations

import copy
import json
import subprocess
import unittest

from base import ANS, CLI, write
from relay_fixture import CACHE, PW, RelayFixture


@unittest.skipUnless(ANS, "provide pinned ANS")
class Authority(RelayFixture):
    def setUp(self):
        super().setUp()
        self.setup_canvas()

    def test_switching_goals_cannot_erase_an_unresolved_product_decision(self):
        records = self.plan["records"]
        for kind, changes in (("goal", {"id": "GOAL-2"}), ("decision", {"id": "DEC-2", "goal": "GOAL-2"}),
                              ("story", {"id": "STORY-2", "goal": "GOAL-2"}),
                              ("task", {"id": "TASK-2", "story": "STORY-2"})):
            records[kind].append({**copy.deepcopy(records[kind][0]), **changes})
        probes = self.plan["quality"]["probes"]
        probes.append({**probes[0], "task": "TASK-2", "positive": "separate recovery expectation"})
        self.plan_batch()
        first = copy.deepcopy(self.intent)
        self.intent["questions"][0]["selected"] = None
        self.assertEqual(self.draft()["open"], ["DEC-1"])
        self.intent = copy.deepcopy(first)
        self.intent["goal"] = "GOAL-2"
        self.intent["questions"][0]["decision"] = "DEC-2"
        self.intent["slices"][0]["task"] = "TASK-2"
        for case in self.intent["cases"]:
            case["task"] = "TASK-2"
        self.draft()
        self.intent = copy.deepcopy(first)
        self.intent.update(track="fast", terms=[], questions=[], frames=[])
        self.intent["slices"][0]["paths"] = ["app.js"]
        self.intent["limits"]["workers"] = 4
        self.preview(code=1)
        self.intent = first
        self.intent["questions"][0]["kind"] = "engineering"
        self.preview(code=1)
        self.intent["questions"][0]["kind"] = "product"
        self.assertIn("DEC-1", self.preview()["impact"]["decisions"])

    def test_lost_contract_checkpoint_keeps_occupation_until_explicit_stop(self):
        self.plan_batch()
        self.freeze()
        self.event("start", mode="delegated")
        lease = self.claim()
        (self.ws / ".awp-local/contract-head.json").unlink()
        flow = self.status()
        self.assertIn("DRIFT", flow["attention"])
        self.assertEqual(flow["leases"]["TASK-1"]["id"], lease)
        self.assertFalse(flow["outbox"])
        self.call("work", "claim", "TASK-1", "--actor", "other", "--session", "two", "--expect", 0, code=1)
        p = self.preview()
        self.call("align", "draft", "--file", self.file, "--confirm", p["version"], code=1)
        self.event("stop", reason="checked original isolated worker has stopped")
        self.freeze()
        self.assertEqual(self.status()["phase"], "NOT_STARTED")


# A deterministic clock/interleaving seam in a separate test process. The application has no test flags.
INTERPOSE = """
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

entry, root, event_file, pw, cache, fault = sys.argv[1:]
sys.path.insert(0, entry if Path(entry).parent.name == "dist" else str(Path(entry).parent))
from awp import cli, delivery, relay
send = ["-C", root, "--json", "loop", "send", "--file", event_file]
web = ["--playwright", pw, "--browser-cache", cache]
real_run = delivery.run
real_append = relay.append

def inject_assurance(*a, **kw):
    outcome = real_run(*a, **kw)
    subprocess.run([entry, "-C", root, "--json", "assure", *web], check=True, capture_output=True, timeout=100)
    return outcome

def finish_at_deadline(ws, event, flow, previous, **kw):
    if kw.get("stage") == "finish":
        rows = relay.ledger(ws, event["version"])[0]
        until = rows[-1]["state"]["verification"]["until"]
        with patch.object(relay, "now", return_value=until):
            return real_append(ws, event, flow, previous, **kw)
    return real_append(ws, event, flow, previous, **kw)

if fault == "deadline":
    relay.append = finish_at_deadline
else:
    delivery.run = inject_assurance
raise SystemExit(cli.main(send + web))
"""


@unittest.skipUnless(ANS and PW and CACHE, "provide pinned ANS, Playwright and Chromium")
class Completion(RelayFixture):
    def ready(self, tab_only=False, link_missing=False):
        self.setup_canvas()
        if tab_only:
            self.app.write_text(self.correct.replace("localStorage", "sessionStorage"))
            self.commit(self.code)
        if link_missing:
            broken = self.correct.replace("if (path.childNodes.length) path.append('→');", "")
            self.assertNotEqual(broken, self.correct)
            self.app.write_text(broken)
            self.commit(self.code)
        self.plan_batch()
        self.freeze()
        self.event("start", mode="delegated")
        self.submit(self.claim())

    def check_boundary(self, fault):
        self.ready()
        request = self.request("check")
        path = self.tmp / "interpose.json"
        write(path, request)
        cmd = ["python3", "-I", "-B", "-c", INTERPOSE, str(CLI), str(self.ws), str(path), PW, CACHE, fault]
        proc = subprocess.run(cmd, cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=150)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout[:600])
        confirmation = json.loads(proc.stdout)
        self.assertEqual((confirmation["stage"], confirmation["phase"]), ("finish", "BLOCKED"))
        self.assertFalse(confirmation["evidence"])
        self.assertEqual(self.call("loop", "receipt", request["id"]), self.send(request))
        self.assertFalse(self.status()["verification"])
        self.assertFalse(self.call("delivery", "--check", code=1)["qualified"])
        return confirmation

    def test_finish_timestamp_must_precede_the_reserved_deadline(self):
        self.assertIn("lease", self.check_boundary("deadline")["reason"])

    def test_interleaved_new_assurance_gets_a_final_blocked_receipt(self):
        self.assertIn("assurance", self.check_boundary("assurance")["reason"])

    def test_data_only_in_the_current_tab_is_not_durable(self):
        self.ready(tab_only=True)
        self.assertEqual(self.event("check", web=True)["phase"], "REPAIR")
        report = self.call("delivery", "--check", code=1)
        self.assertEqual(report["engineering"], "PASS")
        self.assertEqual(report["independent"], "FAIL")
        self.assertIn("尚未配置", report["differences"][0]["actual"])
        self.assertIn("step 11", report["differences"][0]["actual"])
        self.assertEqual(report["differences"][0]["case"], "CASE-1")

    def test_correct_status_cannot_hide_a_missing_connection_in_the_canvas(self):
        self.ready(link_missing=True)
        self.assertEqual(self.event("check", web=True)["phase"], "REPAIR")
        result = self.call("delivery", "--check", code=1)
        self.assertEqual((result["engineering"], result["independent"]), ("PASS", "FAIL"))
        self.assertIn("step 12", result["differences"][0]["actual"])
        self.assertEqual(result["differences"][0]["case"], "CASE-1")
