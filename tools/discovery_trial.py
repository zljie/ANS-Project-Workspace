#!/usr/bin/env python3
"""Optional local Codex skill discovery. No thread, tool execution request or model turn."""
from __future__ import annotations

import argparse
import hashlib
import json
import select
import shutil
import subprocess
import time
from pathlib import Path

from demo import Lab, check, fresh_dir, save

PIN = "codex-cli 0.180.0"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def listing(cli, cwd, env):
    with subprocess.Popen([cli, "app-server", "--stdio"], cwd=cwd, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0) as server:
        end = time.monotonic() + 20

        def send(method, params, request=None):
            packet = dict(jsonrpc="2.0", method=method, params=params)
            if request:
                packet["id"] = request
            server.stdin.write((json.dumps(packet) + "\n").encode())
            if not request:
                return
            for _ in range(64):
                poll, _, _ = select.select([server.stdout], [], [], max(0, end - time.monotonic()))
                check(poll and time.monotonic() < end, "no timely app-server response")
                line = server.stdout.readline(2_000_000)
                check(line.endswith(b"\n"), "incomplete or oversized reply")
                event = json.loads(line)
                if event.get("id") == request:
                    check("result" in event and "error" not in event, "app-server request unavailable")
                    return event["result"]
                check("id" not in event, "unexpected app-server request")
            raise RuntimeError("too many notifications")

        try:
            send("initialize", dict(clientInfo=dict(name="awp_discovery", title="AWP discovery", version="2.2")), 1)
            send("initialized", {})
            result = send("skills/list", dict(cwds=[str(cwd)], forceReload=True), 2)
            entry, = result["data"]
            check(Path(entry["cwd"]).resolve() == cwd and not entry["errors"], "discovery failed or wrong project")
            return [s for s in entry["skills"] if s["name"] == "awp-goal"]
        finally:
            server.stdin.close()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.terminate()
                server.wait(timeout=4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), default="zip")
    args = parser.parse_args()
    root = fresh_dir("discovery")
    print(root, flush=True)
    lab = Lab(root, args.entry, root)
    home = root / "codex-home"
    home.mkdir(mode=0o700)
    temporary = root / "tmp"
    temporary.mkdir(mode=0o700)
    env = dict(lab.env, CODEX_HOME=str(home), TMPDIR=str(temporary))
    cli = shutil.which("codex")
    check(cli and Path(cli).is_absolute() and subprocess.check_output([cli, "--version"], text=True,
          timeout=10, env=env, cwd=root).strip() == PIN, "use the reviewed Codex CLI version")
    lab.call("init", "--id", "discovery", "--owner", "owner-ref")
    check(not listing(cli, lab.ws, env), "unexpected existing project Skill")
    tx = lab.call("skill", "install", "--dry-run")
    lab.call("skill", "install", "--confirm", tx["transaction"])
    info = lab.call("skill", "status")
    path = lab.ws / info["target"]
    found, = listing(cli, lab.ws, env)
    check(found["enabled"] and found["scope"] == "repo" and Path(found["path"]).resolve() == path
          and digest(path) == info["actual"] == info["expected"], "different, disabled or unbound Skill")
    record = dict(cli=PIN, method="skills/list", before=0, after=1, scope=found["scope"], enabled=found["enabled"],
                  entry=args.entry, entry_sha256=digest(lab.cli), skill_sha256=digest(path), model_turns=0,
                  activation="UNVERIFIED", requests=["initialize", "initialized", "skills/list"])
    save(root / "result.json", record)
    print(json.dumps(record))


if __name__ == "__main__":
    main()
