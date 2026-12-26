"""Projection of evidence integrity, applicability and scope. No approval or status writes."""
from __future__ import annotations

import hmac

from .evidence import ids, proof, read, summary, verdict
from .records import by_task, task_candidate
from .storage import Problem, digest, require


def applicable(state, key, run, artifact):
    if key not in state["records"]["task"] or task_candidate(state, key) != artifact["candidate"]:
        return False
    if any(row["dirty"] for row in state["repositories"].values()):
        return False
    goal, story, task = by_task(state["records"], key)
    require(run["story"] == story["id"] and run["goal"] == goal["id"]
            and run["ac"] == task["ac"] and run["actor"]["role"] == task["role"]
            and artifact["repo"] == task["repo"] and set(artifact["tests"]) == set(task["tests"])
            and set(artifact["inputs"]) == set(task["inputs"]), "verification scope mismatch")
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
        raw = read(ws, "raw", run["raw"])
        result, reason = verdict(artifact, run, raw)
        require(item["result"] == result and item["reason"] == reason, "verdict does not match evidence")
        seal = proof(ws, ref)
        if not seal or not hmac.compare_digest(seal, item["proof"]):
            row["currency"] = "UNVERIFIED"
        elif not applicable(state, run["task"], run, artifact):
            row["currency"] = "STALE"
        else:
            row["currency"] = "CURRENT"
        entries.append(row)
    if set(runs) != linked:
        state["gaps"].append("unlinked run: interrupted publication, inspect before retry")
    entries.sort(key=lambda item: (item["at"], item["id"]))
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
    return entries, outcomes


def external(ws, state):
    """Verify links to existing receipts. The CLI does not authenticate human or service issuers."""
    receipts = []
    for kind in ("release", "acceptance"):
        for key in ids(ws, kind):
            item = read(ws, kind, key)
            decision = state["records"]["decision"].get(item["decision"])
            goal = state["records"]["goal"].get(item["goal"])
            require(goal and decision and decision["authority"] and decision["goal"] == item["goal"],
                    f"{kind}: missing Control authority reference")
            require(set(item["gsc"]) <= {c["id"] for c in goal["criteria"]}, f"{kind}: GSC mismatch")
            env = item["candidate"]["environment"]
            for ref in ["raw", "readback"] if kind == "release" else ["raw"]:
                raw = read(ws, "raw", item[ref])
                require(isinstance(raw, dict) and raw.get("candidate") == digest(item["candidate"])
                        and raw.get("project") == ws.project["id"] and raw.get("issuer")
                        and raw.get("receipt"), f"{kind}: unbound {ref}")
            current = item["candidate"] == {**state["candidate"], "environment": state["environments"].get(env["id"])}
            receipts.append({"kind": kind, "id": key, "goal": item["goal"], "gsc": item["gsc"],
                             "reported": item["outcome"], "decision": item["decision"],
                             "currency": "UNVERIFIED" if current else "STALE"})
    return receipts


def audit(ws, state):
    try:
        receipts = external(ws, state)
        entries, outcomes = history(ws, state)
    except Problem as exc:
        state["errors"].append(f"evidence: {exc}")
        return [], [], {key: "BLOCKED" for key in state["records"]["task"]}
    return entries, receipts, outcomes
