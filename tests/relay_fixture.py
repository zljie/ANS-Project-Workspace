"""Black-box drive of the same public AWP CLI used by a relay host."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from base import ANS, ANS_COMMIT, ROOT, Sandbox, read, write

PW = os.environ.get("AWP_TEST_PLAYWRIGHT")
CACHE = os.environ.get("AWP_TEST_BROWSER_CACHE")


def after(seconds=240):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


class RelayFixture(Sandbox):
    def setup_canvas(self, broken=False):
        self.init(project="canvas")
        self.code = self.repo(self.tmp / "canvas", {
            path.name: path.read_text() for path in (ROOT / "examples/canvas").iterdir() if path.is_file()
        })
        self.app = self.code / "app.js"
        self.correct = self.app.read_text()
        if broken:
            self.app.write_text(self.correct.replace("localStorage.setItem(storageKey, JSON.stringify(current));",
                                                     "// missing persistence"))
            self.commit(self.code)
        self.call("attach", self.code, "--external", "--id", "code")
        self.call("instantiate", "--ans-source", ANS, "--ans-commit", ANS_COMMIT,
                  "--role", "developer_agent", "--role", "test_agent")
        self.plan = read(ROOT / "examples/canvas-plan.json")
        self.intent = read(ROOT / "examples/canvas-intent.json")
        self.evidence = self.ws / "Project-Evidence"
        self.counter = 0

    def plan_batch(self):
        spec = self.tmp / "plan.json"
        write(spec, self.plan)
        preview = self.call("plan", "--file", spec, "--dry-run")
        self.call("plan", "--file", spec, "--confirm", preview["transaction"])

    def preview(self, code=0):
        self.file = self.tmp / "intent.json"
        write(self.file, self.intent)
        return self.call("align", "preview", "--file", self.file, code=code)

    def draft(self):
        p = self.preview()
        result = self.call("align", "draft", "--file", self.file, "--confirm", p["version"])
        self.version = result["version"]
        self.assertEqual(p["version"], self.version)
        self.revision = 0
        return result

    def freeze(self):
        self.draft()
        return self.call("align", "freeze", "--confirm", self.version,
                         "--actor", "owner-ref", "--authority", "fixture:owner-approval")

    def request(self, action, **kwargs):
        self.counter += 1
        actor, session = {
            "claim": ("maker", "dev1"), "submit": ("maker", "dev1"),
            "check": ("checker", "qa1"),
        }.get(action, ("lead", "coordinator"))
        return {"schema": "awp-event/1", "project": "canvas", "version": self.version,
                "id": f"msg-{self.counter}", "revision": self.revision, "action": action,
                "actor": actor, "session": session, "expires_at": after(), **kwargs}

    def send(self, event, code=0, web=False):
        file = self.tmp / (event["id"] + ".json")
        write(file, event)
        options = ["--playwright", PW, "--browser-cache", CACHE] if web else []
        receipt = self.call("loop", "send", "--file", file, *options, code=code)
        if "revision" in receipt and not receipt["duplicate"]:
            self.revision = receipt["revision"]
        return receipt

    def event(self, action, code=0, web=False, **kwargs):
        return self.send(self.request(action, **kwargs), code, web)

    def status(self):
        return self.call("loop", "status")

    def claim(self, task="TASK-1", session="dev1", **kwargs):
        return self.event("claim", task=task, session=session, **kwargs)["lease"]

    def submit(self, lease, task="TASK-1", session="dev1", **kwargs):
        return self.event("submit", task=task, session=session, lease=lease,
                          commit=self.git(self.code, "rev-parse", "HEAD"), **kwargs)

    def trace(self, proc, expected):
        super().trace(proc, expected)
        if not proc.stdout or "--json" not in proc.args or not ({"delivery", "loop", "align", "skill", "bus"} & set(proc.args)):
            return
        dest = Path(os.environ["AWP_TEST_TRACE"]).parent / "relay"
        dest.mkdir(exist_ok=True)
        data = json.loads(proc.stdout)
        with (dest / "observations.jsonl").open("a", encoding="utf-8") as stream:
            row = {"test": self.id(), "exit": proc.returncode,
                   "observed": {k: data[k] for k in (
                       "phase", "status", "version", "revision", "event", "duplicate", "evidence",
                       "qualified", "differences", "cases", "owner_acceptance", "error",
                       "mode", "route", "engineering", "independent", "stage", "receipt",
                       "candidate", "semantic", "observation", "quality_receipt", "delivery_candidate",
                       "observations", "review", "last_rejected", "attention", "rejection", "dispatch",
                       "message", "lease", "ack", "notifications") if k in data}}
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        if "delivery" in proc.args and data.get("cases"):
            if "semantic" in data:
                # Preserve only derived projections. No local receipt key or worker checkout leaves the lab.
                folder = dest / self.id() / "Projection"
                folder.mkdir(parents=True, exist_ok=True)
                for src in (self.ws / ".awp-local/code-index").glob("*.json"):
                    write(folder / src.name, read(src)["index"])
                for src in (self.ws / "Project-Wiki/wiki/business").glob("*.md"):
                    raw = src.read_bytes()
                    (folder / (hashlib.sha256(raw).hexdigest() + ".md")).write_bytes(raw)
            for domain, folder in (("Control", "contracts"), ("Scrum", "loops"), ("Evidence", "independent"),
                                   ("Evidence", "checks"), ("Evidence", "candidates"), ("Evidence", "raw"), ("Evidence", "runs"),
                                   ("Evidence", "verifications"), ("Evidence", "artifacts")):
                root = self.ws / ("Project-" + domain) / folder
                for src in root.rglob("*"):
                    if src.is_file() and src.suffix in (".json", ".png"):
                        target = dest / self.id() / domain / folder / src.relative_to(root)
                        target.parent.mkdir(exist_ok=True, parents=True)
                        if target.exists():
                            self.assertEqual(target.read_bytes(), src.read_bytes())
                        else:
                            target.write_bytes(src.read_bytes())
