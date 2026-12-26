"""Projection of evidence integrity, applicability and scope. No approval or status writes."""

from __future__ import annotations

import hmac

from .evidence import filename, ids, proof, read, summary, verdict
from .records import by_task, task_candidate
from .storage import Problem, digest, read_bytes, require, safe, sha


def applicable(ws, state, key, run, artifact):
    if key not in state["records"]["task"] or task_candidate(state, key) != artifact["candidate"]:
        return False
    if any(row["dirty"] or row["unchecked_paths"] for row in state["repositories"].values()):
        return False
    goal, story, task = by_task(state["records"], key)
    require(
        run["story"] == story["id"]
        and run["goal"] == goal["id"]
        and run["ac"] == task["ac"]
        and run["actor"]["role"] == task["role"]
        and artifact["repo"] == task["repo"]
        and set(artifact["tests"]) == set(task["tests"])
        and set(artifact["inputs"]) == set(task["inputs"]),
        "verification scope mismatch",
    )
    root = ws.location(ws.repos[task["repo"]])
    for name, expected in {**artifact["inputs"], **artifact["tests"]}.items():
        path = safe(root, name)
        if not path.is_file() or sha(read_bytes(path)) != expected:
            return False
    return True


def history(ws, state):
    runs = {key: read(ws, "run", key) for key in ids(ws, "run")}
    artifacts = {key: read(ws, "artifact", key) for key in ids(ws, "artifact")}
    entries, linked = [], set()
    for key in ids(ws, "verification"):
        item = read(ws, "verification", key)
        ref = item["run"]
        require(ref in runs and ref not in linked, "missing or duplicate Run reference")
        linked.add(ref)
        run = runs[ref]
        require(run["artifact"] in artifacts, "missing Artifact")
        artifact = artifacts[run["artifact"]]
        row = summary(key, item, run, artifact)
        available = filename(ws, "raw", run["raw"]).is_file()
        if available:
            raw = read(ws, "raw", run["raw"])
            result, reason = verdict(artifact, run, raw)
            require(item["result"] == result and item["reason"] == reason, "verdict does not match evidence")
        seal = proof(ws, ref)
        if not available or not seal or not hmac.compare_digest(seal, item["proof"]):
            row["currency"] = "UNVERIFIED"
            row["reason"] = (
                "raw receipt unavailable" if not available else "local proof unavailable"
            ) + ", repeat verify"
        elif not applicable(ws, state, run["task"], run, artifact):
            row["currency"] = "STALE"
        else:
            row["currency"] = "CURRENT"
        entries.append(row)
    entries.sort(key=lambda item: (item["published_at"], item["id"]))
    previous = {}
    outcomes = {key: "NOT_RUN" for key in state["records"]["task"]}
    for row in entries:
        key = row["task"]
        require(row["previous"] == previous.get(key), "broken retest chain")
        previous[key] = row["id"]
        if row["currency"] == "CURRENT":
            outcomes[key] = row["result"]
        elif row["currency"] == "UNVERIFIED" and key in outcomes:
            outcomes[key] = "BLOCKED"
    for ref in set(runs) - linked:
        run = runs[ref]
        key = run["task"]
        if key in outcomes and run["previous"] == previous.get(key):
            outcomes[key] = "BLOCKED"
            state["gaps"].append(f"{key}: unlinked run {ref}, inspect and repeat verification")
    for row in entries:
        if row["currency"] == "UNVERIFIED" and previous.get(row["task"]) == row["id"]:
            state["gaps"].append(f"{row['task']}: {row['reason']}")
    return entries, outcomes


def external_receipt(ws, state, kind, key):
    """Validate available originals. Portable references alone cannot authenticate an issuer."""
    item = read(ws, kind, key)
    decision = state["records"]["decision"].get(item["decision"])
    goal = state["records"]["goal"].get(item["goal"])
    require(
        goal and decision and decision["authority"] and decision["goal"] == item["goal"],
        f"{kind}: missing Control authority reference",
    )
    require(set(item["gsc"]) <= {c["id"] for c in goal["criteria"]}, f"{kind}: GSC mismatch")
    env = item["candidate"]["environment"]
    missing = {}
    for ref in ["raw", "readback"] if kind == "release" else ["raw"]:
        if not filename(ws, "raw", item[ref]).exists():
            missing[ref] = item[ref]
            continue
        raw = read(ws, "raw", item[ref])
        require(
            isinstance(raw, dict)
            and raw.get("candidate") == digest(item["candidate"])
            and raw.get("kind") == ("readback" if ref == "readback" else kind)
            and all(raw.get(k) == item[k] for k in ("project", "goal", "gsc", "outcome", "actor"))
            and raw.get("issuer")
            and raw.get("receipt"),
            f"{kind}: unbound {ref}",
        )
    current = item["candidate"] == {
        **state["candidate"],
        "environment": state["environments"].get(env["id"]),
    }
    return {
        "kind": kind,
        "id": key,
        "goal": item["goal"],
        "gsc": item["gsc"],
        "reported": item["outcome"],
        "decision": item["decision"],
        "missing_originals": missing,
        "currency": "UNVERIFIED" if current else "STALE",
    }


def audit(ws, state):
    receipts = []
    for kind in ("release", "acceptance"):
        try:
            keys = list(ids(ws, kind))
        except Problem as exc:
            state["errors"].append(f"{kind}: {exc}")
            continue
        for key in keys:
            try:
                receipts.append(external_receipt(ws, state, kind, key))
            except Problem as exc:
                state["errors"].append(f"{kind} {key}: {exc}")
                receipts.append({"kind": kind, "id": key, "reported": "INVALID", "currency": "UNVERIFIED"})
    try:
        entries, outcomes = history(ws, state)
    except Problem as exc:
        state["errors"].append(f"evidence: {exc}")
        return [], receipts, {key: "BLOCKED" for key in state["records"]["task"]}
    return entries, receipts, outcomes
