#!/usr/bin/env python3
"""Verify legacy read-only use, migration, stopped-work handling, rollback and renewed evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bus_fixture import Client, enable
from demo import ROOT, check, fresh_dir, save
from orchestration_trial import V21
from migration_trial import digest, records
from report_fixture import PAGE, profile
from semantic_trial import BASELINE, TASK, ReportLab


def upgrade(lab, old):
    preview = lab.call("migrate", "--dry-run")
    check(preview["writes"] == ["project.yaml"] and preview["detail"]["from"] == old,
          "unexpected migration scope")
    lab.call("migrate", "--confirm", preview["transaction"])
    return preview["transaction"]


def exercise(args):
    legacy = args.baseline.resolve()
    stamp = digest(legacy)
    check(stamp in (BASELINE, V21), "use the exact 2.0 or 2.1 published zipapp")
    modern = stamp == V21
    prior = "2.1" if modern else "2.0"
    root = fresh_dir("migration21" if modern else "migration20")
    print(root.relative_to(ROOT), flush=True)
    lab = ReportLab(root, args.entry, args.ans_source)
    candidate, lab.cli = lab.cli, legacy
    lab.setup_report("weekly", "download" if modern else None)
    live = records(lab.ws)
    lab.cli = candidate
    blocked = lab.call("migrate", "--dry-run", expected=1)
    check("leases" in blocked["error"] and live == records(lab.ws), "migration through open lease")
    lab.cli = legacy
    old = lab.exercise("PASS", modern=modern)
    event = f"event-{lab.seq:02d}"
    old_ack = lab.call("loop", "receipt", event)
    old_board = lab.call("board", "--check")
    skill = lab.call("skill", "install", "--dry-run")
    lab.call("skill", "install", "--confirm", skill["transaction"])
    previous_skill = lab.call("skill", "status")
    check(previous_skill["status"] == "INSTALLED", "prior project Skill not installed")
    path = lab.ws / previous_skill["target"]
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\nLocal project note. Retain while upgrading.\n")
    retained_skill = digest(path)
    original = records(lab.ws)
    lab.cli = candidate
    check(lab.call("align", "status")["status"] == "FROZEN", "alignment lost")
    check(lab.call("loop", "receipt", event) == old_ack, "receipt lost")
    interpreted = lab.call("delivery", "--check")
    check(interpreted["evidence"] == old["evidence"] and interpreted["observation"] == old["raw"]
          and lab.call("board", "--check")["baseline"] == old_board["baseline"], "legacy result changed")
    if modern:
        observed = lab.call("semantic", "trace", old["evidence"])["paths"]
        check(observed[0]["index"] == old["index"], "lost 2.1 index")
        lab.call("semantic", "index", "--task", TASK, "--save", expected=1)
    lab.call("migrate", "--dry-run")
    check(original == records(lab.ws), "legacy reads or preview mutated records")
    tx = upgrade(lab, prior)
    changed = records(lab.ws)
    check(set(changed) == set(original) and [k for k in original if original[k] != changed[k]] == ["project.yaml"],
          "upgrade modified unrelated records")
    current = lab.call("status")
    conflict = lab.call("skill", "status")
    check(conflict["status"] == "CONFLICT" and conflict["actual"] == retained_skill,
          "old customized Skill was not preserved")
    lab.call("skill", "install", "--dry-run", expected=1)
    check(digest(path) == retained_skill, "overwrote customized Skill")
    check(current["alignment"]["status"] == "DRIFT" and current["quality"]["status"] == "STALE",
          "old evidence cannot remain current after migration")
    check(not lab.call("delivery", "--check", expected=1)["qualified"], "unexpected delivery")
    index = lab.call("semantic", "index", "--task", TASK, "--save")["index"]
    undo = lab.call("rollback", tx, "--dry-run")["confirmation"]
    lab.call("rollback", tx, "--confirm", undo)
    check(original == records(lab.ws), "managed files or modes not restored")
    lab.cli = legacy
    restored = lab.call("delivery", "--check")
    check(restored["evidence"] == old["evidence"] and restored["observation"] == old["raw"]
          and lab.call("loop", "receipt", event) == old_ack, "receipt did not survive rollback")
    lab.cli = candidate
    second = upgrade(lab, prior)
    lab.index = lab.call("semantic", "index", "--task", TASK, "--save")
    check(index == lab.index["index"], "re-upgrade changed the same snapshot")
    proposal = lab.call("semantic", "propose", "--file", "intent.json", "--task", TASK,
                        "--index", index, "--page", PAGE)
    check(not proposal["ambiguities"], "unresolved review")
    lab.intent["semantics"] = profile("weekly", index, proposal["suggestions"][0])
    enable(lab.intent)
    save(root / "intent.json", lab.intent)
    p = lab.call("align", "preview", "--file", "intent.json")
    lab.version = p["version"]
    lab.call("align", "draft", "--file", "intent.json", "--confirm", lab.version, "--actor", "designer")
    lab.call("align", "freeze", "--actor", "owner-ref", "--authority", "fixture:review-upgrade",
             "--confirm", lab.version, "--confirm-semantics", p["semantic"]["confirmation"])
    lab.event("start", mode="delegated")
    client = Client(lambda *a, code=0: lab.call(*a, expected=code), lab.version)
    plan, pairs = client.receive("plan", "prepare-new")
    job, packet = client.receive("implementation", "renewed")
    check(packet["task"]["id"] == TASK, "wrong migrated packet")
    client.send("complete", plan, binding=pairs["binding"], result="PASS", finding="Checked named pairs for upgrade")
    lab.call("assure")
    selected = client.submit(job, lab.head)["candidate"]
    qa, _ = client.receive("qa", "new-qa", candidate=selected)
    receipt = client.send("check", qa)
    fresh = lab.call("delivery", "--check")
    check(fresh["qualified"] and fresh["semantic"]["result"] == "PASS"
          and fresh["evidence"] == receipt["evidence"] != old["evidence"], "missing renewed acceptance")
    lab.call("rollback", second, "--dry-run", expected=1)
    result = dict(entry=args.entry, baseline_zip_sha256=stamp, upgraded_from=prior, live_lease="BLOCKED",
                  delivery_candidate=selected, old_custom_skill=conflict["status"],
                  retained_skill_sha256=retained_skill, expected_skill_sha256=conflict["expected"],
                  legacy_version=old["version"], legacy_receipt=old_ack["receipt"], raw=old["raw"],
                  legacy_evidence=old["evidence"], restored_evidence=restored["evidence"],
                  restored_files=len(original), writes=["project.yaml"], alignment_after=current["alignment"]["status"],
                  quality_after=current["quality"]["status"], retained_local_cache=index,
                  renewed=fresh["evidence"], semantic=fresh["semantic"]["result"],
                  rollback_after_new_evidence="BLOCKED", **lab.summary())
    save(root / "result.json", result)
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--ans-source", type=Path, required=True)
    exercise(parser.parse_args())
