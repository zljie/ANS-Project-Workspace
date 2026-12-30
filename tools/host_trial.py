#!/usr/bin/env python3
"""Optional native example. Fixed synthetic inputs only. Never used by the library or offline suite."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

MODEL = "gpt-6.3-astra"
EFFORT = "persistent"
ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def host_command(effort=EFFORT):
    cli = shutil.which("codex")
    if not cli:
        raise RuntimeError("codex unavailable")
    return [cli, "exec", "--ephemeral", "--sandbox", "read-only", "--no-subagents",
            "--no-read-memories", "--web-search", "disabled", "--ignore-user-config",
            "--model", MODEL, "--effort", effort, "--json"]


def native(prompt, fields, *, effort=EFFORT):
    """One stateless model call, no generated programs or tools allowed by the exercise."""
    with tempfile.TemporaryDirectory(prefix="awp-host-fixture-") as directory:
        root = Path(directory).resolve()
        schema = {"type": "object", "properties": {k: {"type": "string"} for k in fields},
                  "required": list(fields), "additionalProperties": False}
        (root / "reply.json").write_text(json.dumps(schema))
        command = [*host_command(effort), "--skip-git-repo-check", "--output-schema", "reply.json", "-"]
        start = time.monotonic()
        record = dict(model_requested=MODEL, effort_requested=effort, started=utc(),
                      prompt_sha256=digest(prompt.encode()), result="BLOCKED")
        try:
            proc = subprocess.run(command, cwd=root, input=prompt.encode(), capture_output=True,
                                  timeout=150, check=False)
        except subprocess.TimeoutExpired:
            return {**record, "reason": "timeout, do not resubmit without reconciliation", "finished": utc()}
        record.update(elapsed_ms=round((time.monotonic() - start) * 1000), finished=utc(),
                      exit=proc.returncode, response_sha256=digest(proc.stdout), diagnostics_sha256=digest(proc.stderr))
        errors = proc.stderr.decode(errors="replace").lower()
        if proc.returncode:
            record["reason"] = next((word for word in ("invalid value", "persistent", "model", "authentication",
                                                       "unauthorized", "login", "connect", "sandbox")
                                     if word in errors), "host command failed")
            return record
        replies, unexpected = [], []
        threads = turns = 0
        for line in proc.stdout.splitlines():
            item = json.loads(line)
            if item.get("type") == "thread.started":
                threads += 1
                record["thread_sha256"] = digest(item["thread_id"].encode())
            if item.get("type") == "turn.failed":
                unexpected.append("failed turn")
            if item.get("type") == "item.started" and item["item"]["type"] not in ("reasoning", "agent_message"):
                unexpected.append(item["item"]["type"])
            if item.get("type") == "item.completed":
                content = item["item"]
                if content["type"] == "agent_message":
                    replies.append(content["text"])
                elif content["type"] != "reasoning":
                    unexpected.append(content["type"])
            if item.get("type") == "turn.completed":
                turns += 1
                record["usage"] = item.get("usage")
        record.update(threads=threads, completed_turns=turns, other_items=unexpected)
        if len(replies) != 1 or threads != 1 or turns != 1 or not record.get("thread_sha256") or unexpected:
            return {**record, "reason": "missing receipt or unexpected tool use"}
        reply = json.loads(replies[-1])
        if not isinstance(reply, dict) or set(reply) != set(fields) or any(
                not isinstance(v, str) or len(v) > 150 for v in reply.values()):
            return {**record, "reason": "invalid host response"}
        return {**record, "result": "RECEIVED", "response": reply}


def probe():
    fields = ["next", "basis"]
    obs = native("Use no tools or files. This is a synthetic AWP handoff. A canvas shows 'Saved', but "
                 "after a fresh reload the configured steps disappear. Owner acceptance is unknown. "
                 "Select next from repair, sign-off, deploy. Select basis from missing-readback, button-visible. "
                 "Return only those two English codes in the required JSON.", fields)
    obs["matched"] = obs.get("response") == {"next": "repair", "basis": "missing-readback"}
    return obs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True,
                        help="invoke the installed model host with its existing account, may consume tokens")
    parser.add_argument("--probe", action="store_true", required=True)
    parser.parse_args()
    dest = ROOT / "dist" / "host"
    if dest.resolve() != dest:
        raise ValueError("linked output refused")
    dest.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="probe-", dir=dest))
    report = probe()
    (run / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(run.relative_to(ROOT), json.dumps(report, ensure_ascii=False))
    return int(not report["matched"])


if __name__ == "__main__":
    raise SystemExit(main())
