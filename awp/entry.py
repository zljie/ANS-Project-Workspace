"""One optional, project-scoped natural-language entry. The model picks intent, the CLI reads facts."""
from __future__ import annotations

import pkgutil
from collections import Counter
from pathlib import Path

from . import VERSION, alignment, relay
from .storage import overlaps, read_bytes, require, safe, sha

SKILL = "awp-goal"
TARGET = ".agents/skills/awp-goal/SKILL.md"
MODES = ("consult", "explore", "review", "build", "iterate", "fix", "accept", "resume")


def package():
    if hasattr(__loader__, "archive"):
        data = pkgutil.get_data("awp", "awp-goal/SKILL.md")
    else:
        data = read_bytes(safe(Path(__file__).resolve().parents[1], "skills/awp-goal/SKILL.md"))
    require(data and data.startswith(b"---\nname: awp-goal\n"), "awp-goal missing from distribution")
    return data


def status(ws):
    require(ws.data["awp_version"] == VERSION, "migrate before using the AWP 2.2 entry")
    paths = list(ws.data["modules"].values()) + [r["location"] for r in ws.repos.values()
                                                if not r["location"].startswith("local:")]
    require(not any(overlaps(".agents/skills/awp-goal", p) for p in paths), "entry conflicts with registered root")
    path = safe(ws.root, TARGET)
    expected = sha(package())
    actual = sha(read_bytes(path)) if path.exists() else None
    return {"name": SKILL, "target": TARGET, "scope": "this management root only",
            "expected": expected, "actual": actual,
            "status": "MISSING" if actual is None else "INSTALLED" if actual == expected else "CONFLICT",
            "host_activation": "UNVERIFIED"}


def install(ws):
    info = status(ws)
    require(info["status"] == "MISSING", "entry exists, inspect skill status and retain local changes")
    folder = safe(ws.root, ".agents/skills/awp-goal")
    require(not folder.exists() or (folder.is_dir() and not any(folder.iterdir())),
            "existing skill folder needs manual review")
    return "install-skill", {TARGET: package()}, info


def lessons(ws, state):
    """A review cue, never a claim that the suggested change was implemented."""
    flow = state.get("loop", {})
    if not flow.get("evidence"):
        return []
    rows, _, _ = relay.ledger(ws, flow["version"])
    counts, last = Counter(), {}
    for row in rows:
        if row["stage"] != "finish":
            continue
        for issue in row["state"]["repair"]:
            counts[issue["case"]] += 1
            last[issue["case"]] = issue
    return [dict(case=key, failures=n, latest=last[key], repeated=n > 1,
                 review_order=["interface or architecture", "deterministic regression",
                               "independent application journey", "Wiki with source and version"])
            for key, n in counts.items()]


def route(mode, state, goal, flow, delivery):
    if mode in ("consult", "explore", "review"):
        return "READ_ONLY", []
    if not goal:
        return "NEEDS_SCOPE", ["select or confirm the intended Goal"]
    if goal["status"] != "confirmed" or not goal["authorization"]:
        return "BLOCKED", ["Goal has no current authorization"]
    if state["errors"] or state["gaps"] or flow.get("attention"):
        return "BLOCKED", state["errors"] + state["gaps"] + flow.get("attention", [])
    phase = flow.get("phase", "NOT_STARTED")
    if phase == "CANDIDATE" and mode in ("accept", "resume"):
        if delivery.get("qualified"):
            return "READ_DELIVERY", []
        return "BLOCKED", ["candidate evidence no longer verifies"]
    if phase in ("WAITING", "PAUSED", "VERIFYING", "NEEDS_APPROVAL", "SCHEDULED", "ARMED"):
        return "WAIT", [flow.get("next_step") or phase]
    if phase in ("BLOCKED", "STOPPED", "INVALID"):
        return "BLOCKED", [flow.get("reason") or phase]
    if "bus" in flow and (flow["outbox"] or flow["bus"]["jobs"] or flow["leases"]):
        return ("READ_OUTBOX" if flow["outbox"] else "READ_HANDOFF"), []
    if phase == "TEST_READY":
        return "INDEPENDENT_CHECK", []
    if mode == "accept":
        return "BLOCKED", ["current frozen version and complete submissions required for acceptance"]
    if flow.get("leases"):
        return "READ_HANDOFF", []
    if flow.get("outbox"):
        return "READ_OUTBOX", []
    if mode == "resume" and phase == "NOT_STARTED" and not delivery:
        return "NEEDS_SCOPE", ["no matching relay"]
    if delivery and delivery["status"] == "NOT_STARTED":
        return "APPROVED_SCOPE", []
    return "ALIGN", []


def context(ws, state, args):
    require(args.mode in MODES, "choose --mode for the requested intent")
    info = status(ws)
    rows, aligned = state["records"], state["alignment"]
    goals = rows["goal"]
    active = [key for key, g in goals.items() if g["status"] == "confirmed"]
    key = args.goal or aligned.get("goal") or (active[0] if len(active) == 1 else None)
    require(not args.goal or args.goal in goals, "unknown Goal")
    goal = goals.get(key)
    matching = bool(key and key == aligned.get("goal"))
    flow = state["loop"] if matching else {}
    delivery = state["delivery"] if matching else {}
    features = []
    if matching and aligned.get("version") and not state["errors"]:
        body = alignment.current(ws)[0]
        features = alignment.feature_map(body["intent"], rows, body["trace"])
    choice, reasons = route(args.mode, state, goal, flow, delivery)
    if not matching and state["loop"].get("phase") not in ("NOT_STARTED", "STOPPED", "CANDIDATE") and choice != "READ_ONLY":
        choice, reasons = "BLOCKED", ["another Goal owns the relay"]
    facts = dict(skill=info, mode=args.mode, route=choice, read_only=True, project=ws.project,
                 candidates=active, goal=goal, authority="context grants no permissions",
                 sources=state["sources"], modules=ws.data["modules"], feature_map=features,
                 constraints=goal["constraints"] if goal else [], blockers=reasons,
                 decisions=[d for d in rows["decision"].values() if d["goal"] == key],
                 tasks=[row for row in rows["task"].values() if rows["story"][row["story"]]["goal"] == key],
                 alignment=aligned if matching else None, loop=flow or None, delivery=delivery or None,
                 lessons=lessons(ws, state) if matching and not state["errors"] else [],
                 errors=state["errors"], gaps=state["gaps"], coordination=state["coordination"])
    if matching and state.get("delivery_board"):
        facts["delivery_board"] = state["delivery_board"]
    return facts, int(choice in ("BLOCKED", "NEEDS_SCOPE") or bool(state["errors"]))
