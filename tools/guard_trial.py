#!/usr/bin/env python3
"""Exercise actual host dispatch only in a new synthetic worker. No global configuration."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import shlex
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import subprocess
from pathlib import Path

from demo import ROOT, check, fresh_dir, save
from semantic_trial import ReportLab, TASK


def guard_args(lab, host):
    return list(map(str, [lab.cli, "-C", lab.ws, "--json", "semantic", "guard", "--host", host, "--task", TASK,
                          "--version", lab.version, "--lease", lab.packet["lease"], "--actor", lab.packet["actor"],
                          "--session", lab.packet["session"]]))


def git_trial(lab, worker, *, bus=False):
    hooks = lab.root / "only-this-command"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\nexec " + shlex.join(guard_args(lab, "git-pre-commit")) + "\n")
    hook.chmod(0o700)
    result = []
    for name, allowed in (("report.py", True), ("approval.json", False)):
        before = lab.git(worker, "rev-parse", "HEAD")
        with (worker / name).open("a") as stream:
            stream.write("\n")
        lab.git(worker, "add", "--", name)
        cmd = ["git", "-c", "core.hooksPath=" + str(hooks), "-c", "user.name=lab",
               "-c", "user.email=fixture@example.invalid", "commit", "-m", "controlled guard trial"]
        if bus and allowed:
            unacknowledged = subprocess.run(cmd, cwd=worker, env=lab.env, capture_output=True, timeout=60, text=True)
            reason = unacknowledged.stdout + unacknowledged.stderr
            check(unacknowledged.returncode and "acknowledge the role packet" in reason
                  and lab.git(worker, "rev-parse", "HEAD") == before, "unsigned assignment passed hook")
            (lab.root / "before-ack.log").write_text(reason)
            signed = lab.bus_client.send("ack", lab.worker)
            result.append(dict(path=name, allowed=False, exit=unacknowledged.returncode, before=before,
                               after=before, marker="missing ack", subsequent_ack=signed["receipt"],
                               log_sha256=hashlib.sha256(reason.encode()).hexdigest()))
        proc = subprocess.run(cmd, cwd=worker, env=lab.env, capture_output=True, timeout=60, text=True)
        observed = proc.stdout + proc.stderr
        after = lab.git(worker, "rev-parse", "HEAD")
        (lab.root / (name + ".log")).write_text(observed)
        check((proc.returncode == 0) == (before != after) == allowed, "unexpected Git outcome: " + observed[:500])
        marker = "RULE-scope" if allowed else "outside leased scope"
        check(marker in observed, "Git did not return the native hook result: " + observed[:300])
        result.append(dict(path=name, allowed=allowed, exit=proc.returncode, before=before, after=after,
                           marker=marker, log_sha256=hashlib.sha256(observed.encode()).hexdigest()))
    return result


CAPTURE = """
import hashlib, json, pathlib, subprocess, sys
payload = sys.stdin.buffer.read(65537)
event = json.loads(payload)
result = subprocess.run(sys.argv[2:], input=payload, capture_output=True, check=True, timeout=12)
row = dict(event=event['hook_event_name'], cwd=event['cwd'],
           prompt_sha256=hashlib.sha256(event['prompt'].encode()).hexdigest(),
           turn_sha256=hashlib.sha256(event['turn_id'].encode()).hexdigest(),
           answer=json.loads(result.stdout))
with pathlib.Path(sys.argv[1]).open('x') as stream:
    json.dump(row, stream, indent=2)
sys.stdout.buffer.write(result.stdout)
"""


def codex_trial(lab, worker, codex):
    """Compare native context injection, a stopped lease and the same host without a hook."""
    home = lab.root / "codex-home"
    home.mkdir(mode=0o700)
    scratch = lab.root / "host-tmp"
    scratch.mkdir()
    env = dict(lab.env, CODEX_HOME=str(home), HOME=str(home), TMPDIR=str(scratch), DO_NOT_TRACK="1",
               NO_PROXY="127.0.0.1,localhost")
    cli = str(codex.resolve())
    version = subprocess.check_output([cli, "--version"], env=env, cwd=worker, text=True).strip()
    check(version == "codex-cli 0.180.0", "review the host version before this optional trial")
    check(not any(Path(p).exists() for p in ("/etc/codex/hooks.json", "/etc/codex/requirements.toml",
                                             worker / ".codex", lab.ws / ".codex")), "unexpected host configuration")
    receipt = lab.root / "host-event.json"
    capture = lab.root / "capture.py"
    capture.write_text(CAPTURE, encoding="utf-8")
    invocation = [sys.executable, "-I", "-B", str(capture), str(receipt), *guard_args(lab, "codex-prompt")]
    definition = {"hooks": {"UserPromptSubmit": [{"hooks": [
        {"type": "command", "command": shlex.join(invocation), "timeout": 15}]}]}}
    # A loopback-only request counter. Discard the body and return a terminal error without inference.
    calls = []

    class Reject(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 8 * 1024 * 1024))
            calls.append((self.path, b"AWP reviewed task data only" in body and b"BIZ-WeeklyReport" in body))
            self.send_error(400, "offline control, no inference")

    with HTTPServer(("127.0.0.1", 0), Reject) as sink:
        worker_thread = threading.Thread(target=sink.serve_forever, daemon=True)
        worker_thread.start()
        url = f"http://127.0.0.1:{sink.server_port}/v1"
        config = ('model_provider = "lab"\nmodel = "no-inference"\n'
                  '[model_providers.lab]\nname = "No inference"\nbase_url = "' + url + '"\n'
                  'wire_api = "responses"\nrequest_max_retries = 0\nstream_max_retries = 0\n'
                  '[features]\nhooks = true\n[analytics]\nenabled = false\n')
        (home / "config.toml").write_text(config)
        # One pre-reviewed command in a fresh CODEX_HOME. No approval or sandbox bypass.
        cmd = [cli, "exec", "--sandbox", "read-only", "--ephemeral", "--no-subagents", "--no-read-memories",
               "--web-search", "disabled", "--dangerously-bypass-hook-trust", "--json", "-C", str(worker),
               "AWP offline lease probe"]
        # A control turn without a handler must reach the disabled loopback provider and fail.
        control = subprocess.run(cmd, cwd=worker, env=env, input="", text=True, capture_output=True, timeout=60)
        (lab.root / "control.log").write_text(control.stdout + control.stderr)
        check(control.returncode != 0 and not receipt.exists()
              and "turn.failed" in control.stdout and calls == [("/v1/responses", False)],
              "unusable no-hook control: " + (control.stdout + control.stderr)[-480:])
        no_hook_calls = len(calls)
        save(home / "hooks.json", definition)
        check(json.loads((home / "hooks.json").read_text()) == definition and capture.read_text() == CAPTURE,
              "unreviewed hook configuration")
        active = subprocess.run(cmd, cwd=worker, env=env, input="", text=True, capture_output=True, timeout=60)
        (lab.root / "active.log").write_text(active.stdout + active.stderr)
        check(receipt.is_file() and active.returncode != 0 and "turn.failed" in active.stdout
              and calls[no_hook_calls:] == [("/v1/responses", True)],
              "native context did not reach the inert endpoint: " + str(calls) + active.stderr[-360:])
        granted = json.loads(receipt.read_text())
        context = granted["answer"]["hookSpecificOutput"]
        check(granted["event"] == context["hookEventName"] == "UserPromptSubmit" and granted["cwd"] == str(worker)
              and lab.packet["semantic"]["rules"] in context["additionalContext"], "unexpected task context")
        active_event = lab.root / "host-context.json"
        receipt.rename(active_event)
        lab.event("stop", reason="completed isolated hook worker, no promotion")
        count_before_block = len(calls)
        proc = subprocess.run(cmd, cwd=worker, env=env, input="", text=True, capture_output=True, timeout=60)
        sink.shutdown()
        worker_thread.join(timeout=5)
        check(len(calls) == count_before_block, "blocked turn attempted a model request")
    text = proc.stdout + proc.stderr
    (lab.root / "codex.log").write_text(text)
    marker = "AWP semantic guard: AWP lease is inactive or outside this session"
    check(receipt.is_file(), "missing native event")
    recorded = json.loads(receipt.read_text())
    complete = [json.loads(line) for line in proc.stdout.splitlines() if '"turn.completed"' in line]
    check(recorded["event"] == "UserPromptSubmit" and recorded["cwd"] == str(worker)
          and recorded["prompt_sha256"] == hashlib.sha256(cmd[-1].encode()).hexdigest()
          and recorded["answer"] == {"decision": "block", "reason": marker}
          and proc.returncode == 0 and len(complete) == 1 and not any(complete[0]["usage"].values())
          and "turn.failed" not in proc.stdout, "native prompt block unconfirmed: " + text[:600])
    return dict(host=version, event="UserPromptSubmit", marker=marker, exit=proc.returncode,
                no_hook_exit=control.returncode, no_hook_requests=no_hook_calls, blocked_requests=0,
                active_requests=count_before_block-no_hook_calls, active_task_context=True,
                active_event_sha256=hashlib.sha256(active_event.read_bytes()).hexdigest(),
                actual_decision=recorded["answer"]["decision"],
                event_sha256=hashlib.sha256(receipt.read_bytes()).hexdigest(), usage=complete[0]["usage"],
                scope="active and stopped lease, disposable user configuration, rejecting loopback, no inference",
                log_sha256=hashlib.sha256(text.encode()).hexdigest())


def run(args):
    folder = fresh_dir("guard")
    print(folder.relative_to(ROOT), flush=True)
    lab = ReportLab(folder, args.entry, args.ans_source)
    lab.setup_report(bus=args.bus)
    worker = lab.ws / lab.packet["checkout"]
    check(worker == lab.ws / ".awp-local/workers" / lab.packet["lease"] / "code", "unrecognized checkout")
    result = dict(entry=args.entry, git=lab.git(worker, "--version"), bus=args.bus,
                  commits=git_trial(lab, worker, bus=args.bus))
    if args.codex:
        result["codex"] = codex_trial(lab, worker, args.codex)
    else:
        lab.event("stop", reason="completed isolated hook worker, no promotion")
    check(lab.git(lab.code, "rev-parse", "HEAD") == lab.head and not lab.git(lab.code, "status", "--porcelain"),
          "selected source must remain unchanged")
    result.update(lab.summary())
    save(folder / "result.json", result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    parser.add_argument("--ans-source", type=Path, required=True)
    parser.add_argument("--bus", action="store_true", help="require an Agent Collaboration Bus acknowledgement")
    parser.add_argument("--codex", type=Path, help="optional exact, reviewed local CLI path")
    run(parser.parse_args())
