"""Rebuild project state and handoff from files. This module never writes a view."""

from __future__ import annotations

import platform
import shutil

from . import wiki
from .ans import INSTANCE, check_instance, overlays, standard
from .audit import audit
from .contracts import check_quality, validate
from .framework import LOCK, get_lock, verify_installation
from .git import blob, git, repository, snapshot
from .project import legacy
from .records import LOCATIONS, combined, coverage, read_records
from .storage import Problem, digest, load, now, read_bytes, require, safe, sha


def capabilities(root, required):
    result = {
        name: "UNVERIFIED"
        for name in ("browser", "subagent", "model", "resume", "credentials", "deployment", *required)
    }
    result.update(python=platform.python_version(), git="UNVERIFIED")
    if shutil.which("git"):
        result["git"] = git(root, "--version")
    return result


def inspect(ws, *, focused=False):
    """Freeze configuration and Git observations independently of any test verdict."""
    gaps, errors, repos, mappings = [], [], {}, {}
    rows = {kind: {} for kind in LOCATIONS}
    paths, common = {}, set()
    from .transactions import pending
    interrupted = pending(ws)
    if interrupted:
        errors.append(f"incomplete transaction: inspect rollback {interrupted} --dry-run")
    if not ws.project["owner"]:
        gaps.append("project owner unconfigured")
    for ref in ["PROJECT.md", "AGENTS.md", ".gitignore"]:
        if not safe(ws.root, ref).is_file():
            errors.append(f"missing {ref}")
    try:
        ws.local("receipt.key")
        ws.protect_raw()
    except Problem as exc:
        errors.append(str(exc))
    for key, repo in ws.repos.items():
        try:
            root = ws.location(repo)
            directory = repository(root)
            require(directory not in common, "repository registered more than once")
            common.add(directory)
            require(not safe(root, "project.yaml").exists(), "nested workspace")
            state = snapshot(root)
            require(
                git(root, "cat-file", "-t", repo["commit"], optional=True) == "commit",
                "registered base commit missing from repository",
            )
            repos[key] = {
                **state,
                "location": repo["location"],
                "changed_since_attach": state["commit"] != repo["commit"],
            }
            if state["dirty"]:
                gaps.append(f"{key}: dirty worktree, commit or isolate before verification")
            if state["unchecked_paths"]:
                gaps.append(
                    f"{key}: {state['unchecked_paths']} paths hidden by Git index flags, use a full checkout"
                )
            mapping = legacy(root)
            if mapping["mappings"]:
                mappings[key] = mapping
                if mapping["in_flight"] or mapping["conflicts"]:
                    gaps.append(f"{key}: review existing authorities and in-flight work")
        except Problem as exc:
            errors.append(f"{key}: {exc}. Check the binding or repeat attach with the original ID")
    if not repos:
        gaps.append("no committed repository attached")
    try:
        rows, paths = read_records(ws)
    except Problem as exc:
        errors.append(str(exc))
    if not any(g["status"] == "confirmed" for g in rows["goal"].values()):
        gaps.append("no confirmed Goal with criteria and authorization reference")
    if not any(
        env["authorization"] and env["kind"] == "fixture" and not env["credential_ref"]
        for env in ws.envs.values()
    ):
        gaps.append("no authorized isolated fixture environment")
    lock, instance, declared, bindings = {}, {}, {}, {}
    if ws.module("ans", LOCK).exists():
        try:
            declared = get_lock(ws)
            instance = validate("instance", load(ws.module("ans", INSTANCE)))
            lock = verify_installation(ws)
            instance = check_instance(ws, lock)
            bindings = {key: load(ws.module("ans", f"bindings/{key}.json")) for key in instance["repos"]}
        except Problem as exc:
            errors.append(f"ANS: {exc}. Confirm the pinned source and restore with instantiate")
    else:
        gaps.append("ANS not instantiated, run instantiate with a trusted revision")
    selected = None
    if focused and ws.data["awp_version"] in ("2.1", "2.2"):
        from .alignment import current
        body = current(ws)[0]
        if body and body.get("semantic"):
            selected = set(instance.get("standards", [])) | set(body["semantic"]["pages"])
    knowledge = wiki.inspect(ws, repos, selected)
    if instance and instance["mode"] != "local":
        gaps.append("execution mode UNVERIFIED: " + instance["mode"])
    if not instance.get("roles"):
        gaps.append("no ANS role bound")
    caps = capabilities(ws.root, instance.get("required_capabilities", []))
    for capability in instance.get("required_capabilities", []):
        if caps[capability] == "UNVERIFIED":
            gaps.append(f"required capability UNVERIFIED: {capability}")
    for name in instance.get("standards", []):
        if any(item.startswith(name + ":") for item in knowledge["review"]):
            gaps.append(f"review bound standard {name}")
    for task in rows["task"].values():
        if task["repo"] in repos:
            try:
                root = ws.location(ws.repos[task["repo"]])
                for name in task["inputs"] + task["tests"]:
                    safe(root, name)
            except Problem as exc:
                errors.append(f"{task['id']}: {exc}")
        if task["role"] not in instance.get("roles", []):
            gaps.append(f"{task['id']}: role unbound")
        env = ws.envs[task["env"]]
        if env["kind"] != "fixture" or not env["authorization"] or env["credential_ref"]:
            gaps.append(f"{task['id']}: required environment UNVERIFIED")
    context = {
        "manifest": ws.data,
        "lock": lock,
        "instance": instance,
        "overlays": overlays(ws),
        "standards": {n: sha(read_bytes(standard(ws, n))) for n in instance.get("standards", [])}
        if not errors
        else {},
        "goals": rows["goal"],
        "decisions": rows["decision"],
        "stories": rows["story"],
        "contracts": [
            {
                k: v
                for k, v in task.items()
                if k not in ("status", "next_step", "blockers", "updated_at", "revision", "author")
            }
            for task in rows["task"].values()
        ],
    }
    quality = None
    if ws.data["awp_version"] in ("1.5", "2.0", "2.1", "2.2"):
        try:
            policy = ws.module("control", "quality.json")
            if policy.exists():
                quality = check_quality(ws, rows, load(policy))
                context["quality"] = quality
        except Problem as exc:
            errors.append(f"quality: {exc}")
    if ws.data["awp_version"] in ("2.0", "2.1", "2.2"):
        context["risks"] = rows["risk"]
        charter = ws.module("control", "charter.md")
        for name, path in (("charter", charter), ("guide", safe(ws.root, "AGENTS.md")),
                           ("project_guide", safe(ws.root, "PROJECT.md"))):
            context[name] = sha(read_bytes(path)) if path.is_file() else None
    base_context = digest(context)
    alignment = None
    if ws.data["awp_version"] in ("2.0", "2.1", "2.2"):
        from .alignment import observe
        try:
            alignment = observe(ws, base_context, repos)
            if alignment["version"]:
                context["alignment"] = {k: alignment[k] for k in ("version", "status", "authority")}
        except Problem as exc:
            errors.append(f"alignment: {exc}")
            alignment = {"status": "INVALID", "version": None}
    baseline = {
        "commits": {key: repo["commit"] for key, repo in repos.items()},
        "context": digest(context),
        "framework": lock.get("commit"),
    }
    return {
        "project": ws.project,
        "base_context": base_context,
        "alignment": alignment,
        "quality_contract": quality,
        "repositories": repos,
        "environments": ws.envs,
        "modules": ws.data["modules"],
        "legacy_review": mappings,
        "records": rows,
        "sources": paths,
        "wiki": knowledge,
        "capabilities": caps,
        "ans": {
            "integrity": "VERIFIED" if lock else "UNVERIFIED",
            "source": declared.get("source"),
            "commit": declared.get("commit"),
            "version": declared.get("version"),
            "instance": instance,
            "bindings": bindings,
            "agent_execution": "NOT_RUN",
        },
        "candidate": baseline,
        "errors": errors,
        "gaps": gaps,
    }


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
        result[key] = {
            "coded": "PRESENT" if coded else "MISSING",
            "committed": "MATCH" if coded and committed else "UNCONFIRMED",
        }
    return result


def project_view(ws, *, focused=False, with_board=False, ledger=None):
    state = inspect(ws, focused=focused)
    tasks = source_facts(ws, state)
    invalid_baseline = bool(state["errors"])
    entries, receipts, outcomes = audit(ws, state)
    matrix = coverage(state["records"], outcomes)
    environments = {t["env"] for t in state["records"]["task"].values()}
    result = combined([row["result"] for row in matrix])
    if len(environments) > 1 and all(outcome == "PASS" for outcome in outcomes.values()):
        state["gaps"].append("mixed environment results cannot prove one delivery")
        result = "BLOCKED"
    # A broken test chain blocks its outcomes in audit(). An invalid external
    # acceptance or release blocks readiness without rewriting valid test results.
    if invalid_baseline:
        result = "BLOCKED"
    facts = {
        "coded": {key: row["coded"] for key, row in tasks.items()},
        "committed": {key: row["committed"] for key, row in tasks.items()},
        "tested": result,
        "deployed": "NOT_RUN",
        "business_acceptance": "NOT_RUN",
    }
    for receipt in receipts:
        if receipt["currency"] != "STALE":
            facts["deployed" if receipt["kind"] == "release" else "business_acceptance"] = "UNVERIFIED"
    state.update(
        generated_at=now(),
        baseline=digest(state["candidate"]),
        facts=facts,
        evidence=entries,
        receipts=receipts,
        coverage=matrix,
        results=outcomes,
        ready=not state["gaps"] and not state["errors"],
        authority="local prerequisites only, no authorization or acceptance granted",
    )
    from .coordination import project
    state["coordination"] = {}
    try:
        if ws.data["awp_version"] in ("1.5", "2.0", "2.1", "2.2"):
            state["coordination"] = project(ws, state)
    except Problem as exc:
        state["errors"].append(f"handoff: {exc}")
        state["ready"] = False
    if ws.data["awp_version"] in ("1.5", "2.0", "2.1", "2.2"):
        from .quality import evaluate, projection
        try:
            state["quality"] = evaluate(ws, state)
        except Problem as exc:
            state["errors"].append(f"quality: {exc}")
            state["ready"] = False
            state["quality"] = projection(state, "BLOCKED", str(exc))
    if state["alignment"] is not None:
        from .loop import project as loop_project
        from .delivery import report
        from .alignment import references
        try:
            aligned = state["alignment"]
            if aligned.get("bus") and ledger is None:
                from . import relay
                ledger = relay.ledger(ws, aligned["version"])[0]
            state["loop"] = loop_project(ws, state, ledger)
            if aligned.get("impact", {}).get("tasks"):
                aligned["impact"]["evidence"] = references(state)
            state["delivery"] = report(ws, state, ledger)
            if aligned.get("bus") and state["delivery"].get("missing"):
                state["loop"]["attention"].append("EVIDENCE_MISSING")
                state["loop"]["outbox"] = []
            if aligned.get("bus") and with_board:
                from .alignment import current
                from .delivery_board import progress
                state["delivery_board"] = progress(ws, state, current(ws)[0], ledger)
        except Problem as exc:
            state["errors"].append(f"relay: {exc}")
            state["loop"] = {"phase": "INVALID"}
            state["delivery"] = {"qualified": False, "status": "INVALID", "reason": str(exc)}
            state["ready"] = False
    return state


def render(data):
    p = data["project"]
    facts = data["facts"]
    lines = [
        f"{p['name']} ({p['id']})   {data['generated_at']}",
        f"Baseline {data['baseline']}",
        "Local prerequisites: " + ("READY" if data["ready"] else "BLOCKED"),
        "Read-only view. Authorization and business acceptance remain with the responsible owner.",
        "",
        "Repositories and environment",
    ]
    for key, row in data["repositories"].items():
        status = "DIRTY" if row["dirty"] else "UNVERIFIED" if row["unchecked_paths"] else "clean"
        lines.append(f"{key}  {row['commit']}  {status}  {row['location']}")
    for env in data["environments"].values():
        lines.append(f"{env['id']}  {env['kind']}  {env['data_version']}  {env['scope']}")
    lines += [
        f"ANS {data['ans']['integrity']}  {data['ans']['commit'] or '-'}",
        "Host " + "  ".join(f"{k}={v}" for k, v in data["capabilities"].items()),
        f"Wiki {data['wiki']['index']}",
        "",
        "Handoff",
    ]
    for kind, rows in data["records"].items():
        for key, row in rows.items():
            lines.append(f"{key}  {row['title']}  {row.get('status', '')}  [{data['sources'][key]}]")
            if kind == "goal":
                lines.append(f"  {row['value']}  authority={row['authorization'] or 'UNVERIFIED'}")
                lines.extend("  Constraint: " + item for item in row["constraints"])
            if kind == "risk":
                lines.append(f"  {row['impact']}  /  {row['mitigation']}")
            if kind == "task":
                lines.append(
                    f"  {row['story']} / {row['repo']} / {row['env']} / {row['role']}"
                    f"  coded={facts['coded'][key]}  committed={facts['committed'][key]}"
                    f"  tested={data['results'][key]}"
                )
                lines.append("  Next: " + row["next_step"])
                lines.extend("  Blocker: " + x for x in row["blockers"])
    lines.extend(["", "Coverage and evidence · fixture scope"])
    for row in data["coverage"]:
        lines.append(f"{row['goal']} / {row['gsc']}  {row['result']}  {row['expected']}")
        for link in row["links"]:
            tasks = ", ".join(link["tasks"]) or "no task"
            lines.append(f"  {link['story']} / {link['ac']}  {tasks}  {link['result']}")
    for row in data["evidence"]:
        lines.append(
            f"{row['at']}  {row['task']}  {row['currency']}  {row['result']}  "
            f"exit={row['exit_code']}  {' '.join(row['command'])}"
        )
        lines.append(
            f"  {row['actor']['account']}  {row['actor']['version']}  {row['reason']}  [{row['id']}]"
        )
    for row in data["receipts"]:
        lines.append(f"{row['kind']}  {row['reported']}  {row['currency']}  [{row['id']}]")
        for ref, key in row.get("missing_originals", {}).items():
            lines.append(f"  Original unavailable: {ref} [{key}]")
    lines.extend(
        ["", "  ".join(f"{key}={facts[key]}" for key in ("tested", "deployed", "business_acceptance"))]
    )
    for label, items in [
        ("ERROR", data["errors"]),
        ("GAP", data["gaps"]),
        ("REVIEW", data["wiki"]["review"]),
    ]:
        lines.extend(f"{label}  {item}" for item in items)
    if "quality" in data:
        q = data["quality"]
        lines.append(f"Engineering conditions {q['verified']}/{q['total']}  {q['status']}  (see board)")
    if data.get("alignment"):
        lines.append("Delivery " + data["delivery"]["status"] + "  |  alignment " +
                     data["alignment"]["status"] + "  |  loop " + data["loop"]["phase"])
    return "\n".join(lines)
