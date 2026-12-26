#!/usr/bin/env python3
"""Run local regression against an exact Git archive and keep private, digest-indexed fixture evidence."""

import argparse
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkout(commit, root):
    # No worktree registration, checkout hooks, mutable untracked inputs or changes to the source repository.
    snapshot = git("archive", "--format=tar", commit, "ans-workspace", "awp", "tests", "tools")
    with tarfile.open(fileobj=io.BytesIO(snapshot)) as archive:
        for member in archive:
            if member.isdir():
                continue
            dest = root / member.name
            if not member.isfile() or not dest.resolve().is_relative_to(root):
                raise ValueError("unexpected archived path")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.extractfile(member).read())
            dest.chmod(member.mode & 0o755)


def run(command, base, env, report, output):
    proc = subprocess.run(
        command,
        cwd=base,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=1800,
    )
    output.write_bytes(proc.stdout)
    report["commands"].append(
        {"argv": ["<validation-python>", *command[1:]], "log": output.name, "exit": proc.returncode}
    )
    return proc.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ans-source", required=True, type=Path)
    parser.add_argument("--okf-source", required=True, type=Path)
    parser.add_argument("--entry", choices=("source", "zip"), required=True)
    args = parser.parse_args()
    commit = git("rev-parse", "HEAD").decode().strip()
    target = ROOT / "dist" / "evidence" / commit
    if target.resolve() != target:
        raise ValueError("refusing linked output directory")
    target.mkdir(exist_ok=True, parents=True)
    out = Path(tempfile.mkdtemp(prefix=args.entry + "-", dir=target))
    report = {
        "candidate": commit,
        "tree": git("rev-parse", commit + "^{tree}").decode().strip(),
        "started": utc(),
        "entry": args.entry,
        "scope": "isolated synthetic fixtures",
        "platform": platform.platform(),
        "validation_python": platform.python_version(),
        "commands": [],
        "result": "NOT_RUN",
    }
    print(f"{commit} {args.entry} -> {out.relative_to(ROOT)}", flush=True)
    with tempfile.TemporaryDirectory(prefix="awp-candidate-") as folder:
        base = Path(folder).resolve()
        checkout(commit, base)
        trace = out / "cli.jsonl"
        cli = base / ("ans-workspace" if args.entry == "source" else "dist/ans-workspace")
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(base),
            "LANG": "en_US.UTF-8",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "AWP_TEST_ANS": str(args.ans_source.resolve()),
            "AWP_TEST_OKF": str(args.okf_source.resolve()),
            "AWP_CLI": str(cli),
            "AWP_TEST_TRACE": str(trace),
        }
        build = [sys.executable, "-B", "tools/build.py"]
        suite = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
        log = out / "suite.log"
        if run(build, base, env, report, out / "build.log"):
            report["result"] = "BLOCKED"
        else:
            report["zip_sha256"] = sha(base / "dist/ans-workspace")
            report["cli_sha256"] = sha(cli)
            code = run(suite, base, env, report, log)
            printed = log.read_text(errors="replace")
            count = re.search(r"^Ran (\d+) tests? in ", printed, re.MULTILINE)
            report["tests"] = int(count[1]) if count else 0
            report["skipped"] = len(re.findall(r"\.\.\. skipped ", printed))
            rows = [json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []
            report["invocations"] = len(rows)
            report["unexpected_exits"] = sum(row["exit"] != row["expected"] for row in rows)
            if code:
                report["result"] = "FAIL"
            elif not rows or not report["tests"] or report["skipped"] or report["unexpected_exits"]:
                report["result"] = "BLOCKED"
            else:
                report["result"] = "PASS"
    report["finished"] = utc()
    report["files"] = {
        path.relative_to(out).as_posix(): sha(path) for path in sorted(out.rglob("*")) if path.is_file()
    }
    (out / "result.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "files"}, indent=2))
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
