"""Rebuild project state and handoff from files. This module never writes a view."""
from __future__ import annotations

import os
import platform
import shutil

from . import wiki
from .ans import check_instance, overlays, standard
from .audit import audit
from .framework import LOCK, verify_installation
from .git import blob, git, repository, snapshot
from .project import legacy
from .records import LOCATIONS, combined, coverage, read_records
from .storage import Problem, digest, now, read_bytes, require, safe, sha


def capabilities(required):
    result = {name: "UNVERIFIED" for name in
              ("browser", "subagent", "model", "resume", "credentials", "deployment", *required)}
    result.update(python=platform.python_version(), git="UNVERIFIED")
    if shutil.which("git"):
        result["git"] = git(os.getcwd(), "--version")
    return result


def inspect(ws):
    """Freeze configuration and Git observations independently of any test verdict."""
    gaps, errors, repos, mappings = [], [], {}, {}
    rows = {kind: {} for kind in LOCATIONS}
    paths, common = {}, set()
    if not ws.project["owner"]:
        gaps.append("project owner unconfigured")
    for ref in ["PROJECT.md", "AGENTS.md", ".gitignore"]:
        if not safe(ws.root, ref).is_file():
            errors.append(f"missing {ref}")
    for key, repo in ws.repos.items():
        try:
            root = ws.location(repo)
            directory = repository(root)
            require(directory not in common, "repository registered more than once")
            common.add(directory)
            require(not safe(root, "project.yaml").exists(), "nested workspace")
            state = snapshot(root)
            require(git(root, "cat-file", "-t", repo["commit"], optional=True) == "commit",
                    "registered base commit missing from repository")
            repos[key] = {**state, "location": repo["location"],
                          "changed_since_attach": state["commit"] != repo["commit"]}
            if state["dirty"]:
                gaps.append(f"{key}: dirty worktree, commit or isolate before verification")
            mapping = legacy(root)
            if mapping["mappings"]:
                mappings[key] = mapping
                if mapping["in_flight"] or mapping["conflicts"]:
                    gaps.append(f"{key}: review existing authorities and in-flight work")
        except Problem as exc:
            errors.append(f"{key}: {exc}")
    if not repos:
        gaps.append("no committed repository attached")
    try:
        rows, paths = read_records(ws)
    except Problem as exc:
        errors.append(str(exc))
    if not any(g["status"] == "confirmed" for g in rows["goal"].values()):
        gaps.append("no confirmed Goal with criteria and authorization reference")
    if not any(env["authorization"] and env["kind"] == "fixture" for env in ws.envs.values()):
        gaps.append("no authorized isolated fixture environment")
    knowledge = wiki.inspect(ws, repos)
    lock, instance = {}, {}
    if ws.module("ans", LOCK).exists():
        try:
            lock = verify_installation(ws)
            instance = check_instance(ws, lock)
        except Problem as exc:
            errors.append(f"ANS: {exc}")
    else:
        gaps.append("ANS not instantiated, run instantiate with a trusted revision")
    if not instance.get("roles"):
        gaps.append("no ANS role bound")
    caps = capabilities(instance.get("required_capabilities", []))
    for capability in instance.get("required_capabilities", []):
        if caps[capability] == "UNVERIFIED":
            gaps.append(f"required capability UNVERIFIED: {capability}")
    for name in instance.get("standards", []):
        if any(item.startswith(name + ":") for item in knowledge["review"]):
            gaps.append(f"review bound standard {name}")
    for task in rows["task"].values():
        if task["role"] not in instance.get("roles", []):
            gaps.append(f"{task['id']}: role unbound")
        env = ws.envs[task["env"]]
        if env["kind"] != "fixture" or not env["authorization"]:
            gaps.append(f"{task['id']}: required environment UNVERIFIED")
    context = {
        "manifest": ws.data, "lock": lock, "instance": instance, "overlays": overlays(ws),
        "standards": {n: sha(read_bytes(standard(ws, n))) for n in instance.get("standards", [])},
        "goals": rows["goal"], "decisions": rows["decision"], "stories": rows["story"],
        "contracts": [{k: v for k, v in task.items() if k not in
                       ("status", "next_step", "blockers", "updated_at", "revision", "author")}
                      for task in rows["task"].values()],
    }
    baseline = {"commits": {key: repo["commit"] for key, repo in repos.items()},
                "context": digest(context), "framework": lock.get("commit")}
    return {"project": ws.project, "repositories": repos, "environments": ws.envs,
            "modules": ws.data["modules"], "legacy_review": mappings,
            "records": rows, "sources": paths, "wiki": knowledge, "capabilities": caps,
            "ans": {"integrity": "VERIFIED" if lock else "UNVERIFIED",
                    "source": lock.get("source"), "commit": lock.get("commit"),
                    "version": lock.get("version"), "instance": instance, "agent_execution": "NOT_RUN"},
            "candidate": baseline, "errors": errors, "gaps": gaps}


def source_facts(ws, state):
    result = {}
    for key, task in state["records"]["task"].items():
        repo = task["repo"]
        candidate = state["repositories"].get(repo)
        if not candidate:
            result[key] = {"coded": "UNVERIFIED", "committed": "UNVERIFIED"}
            continue
        root = ws.location(ws.repos[repo])
        coded, committed = True, True
        for name in task["inputs"]:
            try:
                raw = read_bytes(safe(root, name))
                coded &= bool(raw)
                committed &= raw == blob(root, candidate["commit"], name)
            except Problem:
                coded &= safe(root, name).is_file()
                committed = False
        result[key] = {"coded": "PRESENT" if coded else "MISSING",
                       "committed": "MATCH" if coded and committed else "UNCONFIRMED"}
    return result


def project_view(ws):
    state = inspect(ws)
    tasks = source_facts(ws, state)
    entries, receipts, outcomes = audit(ws, state)
    matrix = coverage(state["records"], outcomes)
    environments = {t["env"] for t in state["records"]["task"].values()}
    result = combined([row["result"] for row in matrix])
    if result == "PASS" and len(environments) != 1:
        state["gaps"].append("mixed environment results cannot prove one delivery")
        result = "BLOCKED"
    if state["errors"]:
        result = "BLOCKED"
    facts = {"coded": {key: row["coded"] for key, row in tasks.items()},
             "committed": {key: row["committed"] for key, row in tasks.items()},
             "tested": result,
             "deployed": "NOT_RUN", "business_acceptance": "NOT_RUN"}
    for receipt in receipts:
        if receipt["currency"] != "STALE":
            facts["deployed" if receipt["kind"] == "release" else "business_acceptance"] = "UNVERIFIED"
    state.update(generated_at=now(), baseline=digest(state["candidate"]), facts=facts,
                 evidence=entries, receipts=receipts,
                 coverage=matrix, results=outcomes, ready=not state["gaps"] and not state["errors"],
                 authority="local prerequisites only, no authorization or acceptance granted")
    return state


def render(data):
    p = data["project"]
    facts = data["facts"]
    lines = [f"{p['name']} ({p['id']})   {data['generated_at']}",
             f"Baseline {data['baseline']}",
             "Local prerequisites: " + ("READY" if data["ready"] else "BLOCKED"),
             "No authorization or business decision is issued by this view.", ""]
    for key, row in data["repositories"].items():
        lines.append(f"{key}  {row['commit']}  {'DIRTY' if row['dirty'] else 'clean'}  {row['location']}")
    lines += [f"ANS {data['ans']['integrity']}  {data['ans']['commit'] or '-'}",
              "Host " + "  ".join(f"{k}={v}" for k, v in data["capabilities"].items()),
              f"Wiki {data['wiki']['index']}", ""]
    for kind, rows in data["records"].items():
        for key, row in rows.items():
            lines.append(f"{key}  {row['title']}  {row.get('status', '')}  [{data['sources'][key]}]")
            if kind == "task":
                lines.append(f"  {row['story']} / {row['repo']} / {row['env']} / {row['role']}"
                             f"  coded={facts['coded'][key]}  committed={facts['committed'][key]}"
                             f"  tested={data['results'][key]}")
                lines.append("  Next: " + row["next_step"])
                lines.extend("  Blocker: " + x for x in row["blockers"])
    for row in data["coverage"]:
        lines.append(f"{row['goal']} / {row['gsc']}  {row['result']}")
    for row in data["evidence"]:
        lines.append(f"{row['at']}  {row['task']}  {row['result']}  {row['currency']}  "
                     f"exit={row['exit_code']}  {' '.join(row['command'])}  [{row['id']}]")
    for row in data["receipts"]:
        lines.append(f"{row['kind']}  {row['reported']}  {row['currency']}  [{row['id']}]")
    lines.extend(["", "  ".join(f"{key}={facts[key]}" for key in ("tested", "deployed", "business_acceptance"))])
    for label, items in [("ERROR", data["errors"]), ("GAP", data["gaps"]), ("REVIEW", data["wiki"]["review"])]:
        lines.extend(f"{label}  {item}" for item in items)
    return "\n".join(lines)
