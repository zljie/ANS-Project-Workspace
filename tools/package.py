#!/usr/bin/env python3
"""Rebuild a portable release from a doubly qualified Git commit. No local bindings or secrets."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import bus_evidence
import semantic_evidence
from qualify import ROOT, checkout, git, relay_summary, sha


def verify_result(path, commit, entry, artifact):
    if path.resolve() != path or not path.is_file():
        raise ValueError("linked or unavailable result")
    result = json.loads(path.read_text(encoding="utf-8"))
    if (result["result"] != "PASS" or result["candidate"] != commit or result["entry"] != entry
            or result["zip_sha256"] != artifact or not result["relay"]["complete"]
            or result["skipped"] or result["unexpected_exits"]):
        raise ValueError(f"incomplete {entry} qualification")
    listed_files = set(result["files"])
    present = {p.relative_to(path.parent).as_posix() for p in path.parent.rglob("*") if p.is_file() and p != path}
    required = {"suite.log", "build.log", "cli.jsonl", "quality/observations.jsonl", "relay/observations.jsonl"}
    if not required <= listed_files or present != listed_files:
        raise ValueError(f"incomplete {entry} file inventory")
    for name, expected in result["files"].items():
        item = path.parent / name
        if (item.resolve() != item or not item.is_relative_to(path.parent)
                or not item.is_file() or sha(item) != expected):
            raise ValueError(f"missing or changed {entry} evidence {name}")
    suite = (path.parent / "suite.log").read_text(encoding="utf-8")
    commands = [json.loads(line) for line in (path.parent / "cli.jsonl").read_text(encoding="utf-8").splitlines()]
    passed = re.search(r"^Ran (\d+) tests? in .*?s\s+OK$", suite, re.MULTILINE)
    if (not passed or int(passed[1]) != result["tests"] or len(commands) != result["invocations"]
            or any(row["exit"] != row["expected"] for row in commands)
            or relay_summary(path.parent) != result["relay"]
            or not result["semantics"]["complete"] or semantic_evidence.summary(path.parent) != result["semantics"]
            or not result["orchestration"]["complete"] or bus_evidence.summary(path.parent) != result["orchestration"]
            or not result["coverage"]["complete"] or semantic_evidence.coverage(suite) != result["coverage"]):
        raise ValueError(f"inconsistent {entry} observations")
    return result


def pack(base, commit):
    """Use stable modes, lexicographic names and a fixed timestamp, independent of host umask."""
    stream = io.BytesIO()
    prefix = "awp-2.2/"
    files = {}
    for path in sorted(base.rglob("*")):
        if path.is_symlink():
            raise ValueError("symbolic link in archive")
        if path.is_file():
            key = path.relative_to(base).as_posix()
            if ".awp-local" in path.parts or ("dist" in path.relative_to(base).parts and key != "dist/ans-workspace"):
                raise ValueError("unexpected local material")
            files[key] = (path.read_bytes(), 0o755 if path.stat().st_mode & 0o111 else 0o644)
    files["COMMIT"] = ((commit + "\n").encode(), 0o644)
    manifest = "".join(f"{hashlib.sha256(b).hexdigest()}  {k}\n" for k, (b, _) in sorted(files.items()))
    files["MANIFEST.sha256"] = (manifest.encode(), 0o644)
    with ZipFile(stream, "w") as archive:
        for name, (content, mode) in sorted(files.items()):
            info = ZipInfo(prefix + name)
            info.create_system = 3
            info.external_attr = (0o100000 | mode) << 16
            archive.writestr(info, content)
    return stream.getvalue()


def persist(path, payload):
    if path.resolve() != path:
        raise ValueError("linked output")
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError("existing release differs")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(payload)
    try:
        os.link(stream.name, path)
    finally:
        Path(stream.name).unlink()


def main():
    commit = git("rev-parse", "HEAD").decode().strip()
    target = ROOT / "dist"
    if target.resolve() != target:
        raise ValueError("linked output directory")
    runs = target / "evidence" / commit
    chosen = {}
    with tempfile.TemporaryDirectory(prefix="awp-release-") as tmp:
        base = Path(tmp).resolve()
        checkout(commit, base, documentation=True)
        subprocess.run([sys.executable, "-B", "tools/build.py"], cwd=base, check=True)
        artifact = sha(base / "dist/ans-workspace")
        for entry in ("source", "zip"):
            proofs = sorted(runs.glob(entry + "-*/result.json"), key=lambda p: p.stat().st_mtime_ns)
            if not proofs:
                raise SystemExit(f"qualify {commit} --entry {entry} first")
            run = verify_result(proofs[-1], commit, entry, artifact)
            expected_cli = artifact if entry == "zip" else sha(base / "ans-workspace")
            if (run["cli_sha256"] != expected_cli or
                    run["tree"] != git("rev-parse", commit + "^{tree}").decode().strip()):
                raise ValueError(f"wrong {entry} executable or tree")
            chosen[entry] = dict(sha256=sha(proofs[-1]), tests=run["tests"], calls=run["invocations"],
                                 coverage=run["coverage"], semantic_receipts=len(run["semantics"]["receipts"]),
                                 bus_candidates=len(run["orchestration"]["candidates"]),
                                 bus_receipts=len(run["orchestration"]["receipts"]))
        if (chosen["source"]["tests"] != chosen["zip"]["tests"]
                or chosen["source"]["coverage"] != chosen["zip"]["coverage"]):
            raise ValueError("test counts disagree")
        data = pack(base, commit)
    package = target / ("awp-2.2-" + commit[:12] + ".zip")
    persist(package, data)
    checksum = sha(package)
    persist(package.with_suffix(".zip.sha256"), f"{checksum}  {package.name}\n".encode())
    print(json.dumps(dict(package=str(package.relative_to(ROOT)), sha256=checksum, size=len(data),
                          candidate=commit, zipapp_sha256=artifact, verified=chosen), indent=2))


if __name__ == "__main__":
    main()
