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

import bus_evidence
import semantic_evidence

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkout(commit, root, *, documentation=False):
    # No worktree registration, checkout hooks, mutable untracked inputs or changes to the source repository.
    paths = ["ans-workspace", "awp", "tests", "tools", "examples", "skills"]
    if documentation:
        paths.extend(["README.md", "AGENTS.md", ".gitignore", "docs"])
    snapshot = git("archive", "--format=tar", commit, *paths)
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
        timeout=5400,
    )
    output.write_bytes(proc.stdout)
    report["commands"].append(
        {"argv": ["<validation-python>", *command[1:]], "log": output.name, "exit": proc.returncode}
    )
    return proc.returncode


def relay_summary(out):
    """Count distinct delivery verdicts, never repeated reads or an Agent's assessment."""
    root = out / "relay"
    log = root / "observations.jsonl"
    rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    entries = [row["observed"] for row in rows]
    receipts, images, errors = set(), set(), []
    for item in root.glob("*/Evidence/independent/*.json"):
        receipt = json.loads(item.read_text())
        raw_dir = item.parent.parent / "raw"
        original = raw_dir / (receipt["raw"] + ".json")
        if sha(item) != item.stem or not original.exists() or sha(original) != receipt["raw"]:
            errors.append(item.stem)
            continue
        data = json.loads(original.read_text())
        if any(data[k] != receipt[k] for k in ("project", "version", "event", "process", "quality", "baseline")):
            errors.append(item.stem)
        for browser in data["browser"].values():
            for obs in browser["observations"]:
                for instant in ("before", "after"):
                    if instant in obs:
                        key = obs[instant]["hash"]
                        image = raw_dir / (key + ".png")
                        if not image.exists() or sha(image) != key:
                            errors.append(key)
                        images.add(key)
        receipts.add(item.stem)
    accepted, rejected = set(), set()
    for row in entries:
        ref = row.get("evidence")
        if row.get("qualified"):
            cases = row.get("cases", [])
            if (ref not in receipts or not cases or row.get("independent") != "PASS"
                    or row.get("engineering") != "PASS" or row.get("owner_acceptance") != "NOT_RUN"
                    or any(c["result"] != "PASS" or c["evidence"] not in receipts or
                           (not row.get("delivery_candidate") and c["evidence"] != ref) for c in cases)
                    or len({c["observation"] for c in cases}) != len(cases)):
                errors.append(ref or "missing receipt")
            accepted.add(ref)
        if row.get("independent") == "FAIL" and row.get("engineering") == "PASS" and row.get("differences"):
            if ref not in receipts:
                errors.append(ref or "untraceable mismatch")
            rejected.add(ref)
    phases = sorted({row["phase"] for row in entries if row.get("phase")})
    routes = sorted({row["route"] for row in entries if row.get("route")})
    duplicates = {row["receipt"] for row in entries if row.get("duplicate") and row.get("receipt")}
    complete = (accepted and rejected and not accepted.intersection(rejected) and images and duplicates
                and {"CANDIDATE", "REPAIR", "WAITING", "STOPPED", "VERIFYING", "BLOCKED"} <= set(phases)
                and {"READ_ONLY", "BLOCKED", "READ_DELIVERY"} <= set(routes) and not errors)
    return dict(observations=len(entries), independent_receipts=len(receipts), screenshots=len(images),
                candidate_receipts=sorted(accepted), technical_pass_independent_fail=sorted(rejected),
                duplicate_receipts=len(duplicates), phases=phases, skill_routes=routes, errors=errors,
                complete=bool(complete))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ans-source", required=True, type=Path)
    parser.add_argument("--okf-source", required=True, type=Path)
    parser.add_argument("--entry", choices=("source", "zip"), required=True)
    parser.add_argument("--playwright-source", required=True, type=Path)
    parser.add_argument("--browser-cache", required=True, type=Path)
    args = parser.parse_args()
    package = json.loads((args.playwright_source / "package.json").read_text())
    if package["name"] != "playwright-core" or not args.browser_cache.is_dir():
        parser.error("explicit local playwright-core package and browser cache required")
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
        "scope": "isolated synthetic fixtures with offline browser replay",
        "playwright": package["version"],
        "node": subprocess.check_output(["node", "--version"], text=True).strip(),
        "git": git("--version").decode().strip(),
        "cli_python": subprocess.check_output(["python3", "-V"], text=True).strip(),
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
            "AWP_TEST_PLAYWRIGHT": str(args.playwright_source.resolve()),
            "AWP_TEST_BROWSER_CACHE": str(args.browser_cache.resolve()),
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
            audit = out / "quality/observations.jsonl"
            checks = [json.loads(line) for line in audit.read_text().splitlines()] if audit.exists() else []
            report["quality_runs"] = len(checks)
            report["quality_passes"] = sum(row["result"] == "PASS" for row in checks)
            report["browser_versions"] = sorted({entry["version"] for row in checks
                                                  for entry in row["browser"].values()
                                                  if entry.get("version")})
            report["screenshots"] = len(list((out / "quality/raw").glob("*.png")))
            report["relay"] = relay_summary(out)
            report["coverage"] = semantic_evidence.coverage(printed)
            report["semantics"] = semantic_evidence.summary(out)
            report["orchestration"] = bus_evidence.summary(out)
            if code:
                report["result"] = "FAIL"
            elif (not report["relay"]["complete"] or not rows or not report["coverage"]["complete"]
                  or not report["semantics"]["complete"] or not report["orchestration"]["complete"]
                  or report["skipped"] or report["unexpected_exits"]
                  or not report["browser_versions"] or not report["quality_passes"] or not report["screenshots"]):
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
