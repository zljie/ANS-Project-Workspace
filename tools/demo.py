#!/usr/bin/env python3
"""Exercise the public CLI on new synthetic repositories only. No network or agent host required."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANS_COMMIT = "b275e31047344843c6d75ce40ab542b775cd4eaa"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def fresh_dir(category):
    dest = ROOT / "dist" / category
    check(dest.resolve() == dest, "refuse linked output")
    dest.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="run-", dir=dest))


class Lab:
    """All mutation is limited to this new laboratory, including worker promotion."""
    def __init__(self, root, entry, ans_source):
        self.root, self.ans = root, ans_source.resolve()
        self.ws, self.code = root / "manager", root / "code"
        self.cli = ROOT / ("dist/ans-workspace" if entry == "zip" else "ans-workspace")
        self.env = dict(PATH=os.environ["PATH"], HOME=str(root), TMPDIR=str(root), LANG="en_US.UTF-8",
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_TERMINAL_PROMPT="0", PYTHONDONTWRITEBYTECODE="1",
                        GIT_AUTHOR_DATE="2026-12-29T00:00:00Z", GIT_COMMITTER_DATE="2026-12-29T00:00:00Z")
        self.count, self.seq = 0, 0
        self.web = []

    def git(self, path, *args):
        check(self.root in path.resolve().parents, "synthetic Git roots only")
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=AWP fixture",
                                        "-c", "user.email=fixture@example.invalid", *args],
                                       cwd=path, env=self.env, text=True).strip()

    def commit(self, path, message):
        self.git(path, "add", "--all")
        self.git(path, "commit", "-qm", message)
        return self.git(path, "rev-parse", "HEAD")

    def call(self, *args, expected=0):
        argv = [str(self.cli), "-C", str(self.ws), "--json", *map(str, args)]
        proc = subprocess.run(argv, cwd=self.root, env=self.env, capture_output=True, text=True, timeout=300)
        self.count += 1
        result = json.loads(proc.stdout) if proc.stdout else {}
        line = {"argv": [arg.replace(str(ROOT), "<awp>").replace(str(self.ans), "<ans>") for arg in argv],
                "exit": proc.returncode, "expected": expected, "result": result}
        with (self.root / "calls.jsonl").open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(line, ensure_ascii=False) + "\n")
        check(proc.returncode == expected, f"{args[0]} exit={proc.returncode} {proc.stderr} {str(result)[:800]}")
        return result

    def bootstrap(self, plan):
        self.git(self.code, "init", "-q", "--template=", "--initial-branch=fixture")
        self.commit(self.code, "synthetic baseline")
        self.call("init", "--id", plan["project"], "--owner", "fixture-owner")
        self.call("attach", self.code, "--external", "--id", "code", "--authorization", "fixture:local-only")
        self.call("instantiate", "--ans-source", self.ans, "--ans-commit", ANS_COMMIT,
                  "--role", "developer_agent", "--role", "test_agent")
        save(self.root / "plan.json", plan)
        args = ["plan", "--file", "plan.json"]
        tx = self.call(*args, "--dry-run")["transaction"]
        self.call(*args, "--confirm", tx)

    def setup(self, plan, intent, *, freeze=True):
        self.bootstrap(plan)
        save(self.root / "intent.json", intent)
        p = self.call("align", "preview", "--file", "intent.json")
        save(self.root / "preview.json", p)
        self.version = p["version"]
        self.call("align", "draft", "--file", "intent.json", "--confirm", self.version)
        self.call("delivery", "--check", expected=1)
        if freeze:
            self.freeze()

    def freeze(self):
        self.call("align", "freeze", "--confirm", self.version, "--actor", "fixture-owner",
                  "--authority", "fixture:synthetic-intent")
        self.call("doctor")

    def event(self, action, actor="lead", session="control", **params):
        self.seq += 1
        args = ["loop", "prepare", action, "--actor", actor, "--session", session,
                "--id", f"event-{self.seq:02d}"]
        for key, value in params.items():
            args.extend(["--" + key.replace("_", "-"), value])
        event = self.call(*args)
        check(event["version"] == self.version, "contract drift")
        path = self.root / (event["id"] + ".json")
        save(path, event)
        return self.call("loop", "send", "--file", path, *(self.web if action == "check" else []))

    def take(self, key, actor, session):
        receipt = self.event("claim", actor, session, task=key)
        packet = self.call("loop", "packet", key)
        check(packet["lease"] == receipt["lease"] and packet["version"] == self.version, "wrong packet")
        return packet

    def deliver(self, packet, name=None, contents=None):
        if name:
            check(name in packet["paths"] and "/" not in name and ".." not in name, "outside fixture grant")
            worker = self.ws / packet["checkout"]
            check(self.ws / ".awp-local/workers" in worker.resolve().parents, "unknown worker checkout")
            (worker / name).write_text(contents, encoding="utf-8")
            self.commit(worker, "worker " + packet["task"]["id"])
            # Synthetic integrator selects the exact same file for testing. AWP never performs this step.
            (self.code / name).write_text(contents, encoding="utf-8")
            self.commit(self.code, "select " + packet["task"]["id"])
        return self.event("submit", packet["actor"], packet["session"], task=packet["task"]["id"],
                          lease=packet["lease"], commit=self.git(self.code, "rev-parse", "HEAD"))

    def summary(self):
        from build import build
        entry = self.cli.read_bytes()
        artifact = entry if self.cli.parent.name == "dist" else build()
        return {"runtime_zip_sha256": hashlib.sha256(artifact).hexdigest(),
                "entry_sha256": hashlib.sha256(entry).hexdigest(), "version": self.version,
                "cli_invocations": self.count, "commit": self.git(self.code, "rev-parse", "HEAD"),
                "log_sha256": hashlib.sha256((self.root / "calls.jsonl").read_bytes()).hexdigest()}


def canvas(args):
    root = fresh_dir("demo")
    print(root.relative_to(ROOT), flush=True)
    lab = Lab(root, args.entry, args.ans_source)
    lab.web = ["--playwright", args.playwright_source.resolve(), "--browser-cache", args.browser_cache.resolve()]
    shutil.copytree(ROOT / "examples/canvas", lab.code)
    app = lab.code / "app.js"
    correct = app.read_text()
    app.write_text(correct.replace("localStorage.setItem(storageKey, JSON.stringify(current));", "// missing write"))
    lab.setup(read(ROOT / "examples/canvas-plan.json"), read(ROOT / "examples/canvas-intent.json"))
    lab.event("start", mode="event")
    lab.event("trigger", reason="synthetic local signal")
    lab.deliver(lab.take("TASK-1", "maker", "developer-1"))
    receipt = lab.event("check", "checker", "independent-1")
    check(receipt["phase"] == "REPAIR", f"missing repair {receipt}")
    first = lab.call("delivery", "--check", expected=1)
    check(first["engineering"] == "PASS" and first["independent"] == "FAIL", "wrong verification layers")
    save(root / "failed.json", first)
    print("readback defect", first["differences"], flush=True)
    duplicate = lab.call("loop", "send", "--file", root / (receipt["event"] + ".json"))
    check(duplicate["duplicate"] and receipt["receipt"] == duplicate["receipt"], "non-idempotent check")
    packet = lab.take("TASK-1", "maker", "developer-2")
    check(packet["repair"] == first["differences"], "repair feedback lost in transit")
    lab.deliver(packet, "app.js", correct)
    lab.event("check", "checker", "independent-2")
    final = lab.call("delivery", "--check")
    check(final["qualified"] and final["owner_acceptance"] == final["deployment"] == "NOT_RUN",
          "candidate must have evidence and no inferred approval")
    save(root / "delivery.json", final)
    check(lab.call("board", "--check")["qualified"], "board disagrees with delivery")
    report = {**lab.summary(), "entry": args.entry, "scope": "local fixture, no model call",
              "before": first["evidence"], "after": final["evidence"], "phase": final["phase"]}
    save(root / "result.json", report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    for name in ("ans-source", "playwright-source", "browser-cache"):
        parser.add_argument("--" + name, required=True, type=Path)
    canvas(parser.parse_args())
