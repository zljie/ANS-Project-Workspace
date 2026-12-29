#!/usr/bin/env python3
"""Exercise both released 1.5 and candidate 2.0 in a new local synthetic manager."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from demo import ANS_COMMIT, Lab, ROOT, check, fresh_dir, read, save

BASELINE = "1d700ef109d078bbe15f09ca62ccb2d6813d17e41e5d2dee3b914cb0610a1eca"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(ws):
    return {p.relative_to(ws).as_posix(): (digest(p), p.stat().st_mode & 0o777)
            for p in sorted(ws.rglob("*")) if p.is_file() and ".awp-local" not in p.relative_to(ws).parts}


def upgrade(lab):
    preview = lab.call("migrate", "--dry-run")
    check(preview["writes"] == ["project.yaml"] and preview["detail"]["from"] == "1.5",
          "unexpected migration scope")
    lab.call("migrate", "--confirm", preview["transaction"])
    return preview["transaction"]


def exercise(args):
    legacy = args.baseline.resolve()
    check(digest(legacy) == BASELINE, "need the exact published AWP 1.5 zipapp")
    root = fresh_dir("migration")
    print(root.relative_to(ROOT), flush=True)
    lab = Lab(root, args.entry, args.ans_source)
    candidate, lab.cli = lab.cli, legacy
    web = ["--playwright", args.playwright_source.resolve(), "--browser-cache", args.browser_cache.resolve()]
    shutil.copytree(ROOT / "examples/canvas", lab.code)
    lab.bootstrap(read(ROOT / "examples/canvas-plan.json"))
    lab.call("assure", *web)
    old = lab.call("board", "--check")
    original = records(lab.ws)
    lab.cli = candidate
    interpreted = lab.call("board", "--check")
    check(interpreted["baseline"] == old["baseline"] and interpreted["qualified"], "old evidence unreadable")
    lab.call("align", "status", expected=1)
    lab.call("migrate", "--dry-run")
    check(records(lab.ws) == original, "preview or read changed the project")
    tx = upgrade(lab)
    current = lab.call("status")
    check(current["ans"]["commit"] == ANS_COMMIT and current["baseline"] != old["baseline"],
          "unexpected lock change or baseline reuse")
    check(current["quality"]["status"] == "STALE", "legacy test evidence was reused")
    changed = records(lab.ws)
    check(set(original) == set(changed) and [p for p in original if original[p] != changed[p]] == ["project.yaml"],
          "migration changed another managed file")
    undo = lab.call("rollback", tx, "--dry-run")["confirmation"]
    lab.call("rollback", tx, "--confirm", undo)
    check(original == records(lab.ws), "managed bytes or mode not restored")
    lab.cli = legacy
    restored = lab.call("board", "--check")
    check(old["baseline"] == restored["baseline"] and restored["qualified"]
          and old["quality"]["receipt"]["id"] == restored["quality"]["receipt"]["id"],
          "1.5 recheck failed")
    lab.cli = candidate
    second = upgrade(lab)
    lab.call("assure", *web)
    refreshed = lab.call("board", "--engineering", "--check")
    delivery = lab.call("delivery", "--check", expected=1)
    check(refreshed["qualified"] and not delivery["qualified"] and delivery["status"] == "UNFROZEN",
          "engineering pass must leave delivery pending")
    lab.call("board", "--check", expected=1)
    lab.call("rollback", second, "--dry-run", expected=1)
    from build import build
    report = dict(entry=args.entry, entry_sha256=digest(candidate), baseline_zip_sha256=BASELINE,
                  runtime_zip_sha256=digest(candidate) if args.entry == "zip" else hashlib.sha256(build()).hexdigest(),
                  scope="synthetic canvas with real pinned 1.5 browser and assurance records",
                  original=old["baseline"], upgraded=current["baseline"], restored=restored["baseline"],
                  pinned_ans=current["ans"]["commit"], after_upgrade=current["quality"]["status"],
                  restored_files=len(original), original_receipt=old["quality"]["receipt"]["id"],
                  restored_receipt=restored["quality"]["receipt"]["id"], refreshed=refreshed["quality"]["status"],
                  delivery=delivery["status"], cli_invocations=lab.count, log_sha256=digest(root / "calls.jsonl"))
    save(root / "result.json", report)
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    for name in ("baseline", "ans-source", "playwright-source", "browser-cache"):
        parser.add_argument("--" + name, required=True, type=Path)
    exercise(parser.parse_args())
