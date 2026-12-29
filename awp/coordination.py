"""Cooperative handoffs in Scrum. Never start, stop or impersonate another process."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .contracts import validate
from .evidence import SECRET
from .records import by_task
from .storage import (
    Problem, clean_path, digest, load, overlaps, require, sensitive, token, write,
)
from .transactions import writable

HOLDS = {"claim", "handoff", "pause", "resume", "take", "recover"}
START = {"claim", "resume", "take", "recover"}


def resources(values, repo):
    result = set()
    own = False
    for name in values:
        kind, sep, value = name.partition(":")
        require(sep and kind in ("repo", "path", "db", "port"), "use repo:, path:, db: or port:")
        if kind == "repo":
            require(value == repo, "resource outside the task repo")
            own = True
        elif kind == "path":
            prefix, slash, relative = value.partition("/")
            require(slash and prefix == repo and not sensitive(clean_path(relative)),
                    "path must be a non-sensitive task repo path")
            own = True
        elif kind == "port":
            require(re.fullmatch(r"[1-9][0-9]{0,4}", value) and int(value) <= 65535, "invalid port")
        else:
            token(value, "database label")
        result.add(name)
    if not own:
        result.add("repo:" + repo)
    return sorted(result)


def collision(a, b):
    ka, va = a.split(":", 1)
    kb, vb = b.split(":", 1)
    if ka in ("repo", "path") and kb in ("repo", "path"):
        return overlaps(va, vb)
    return a.casefold() == b.casefold()


def blockers(events, task, requested):
    return [
        {"task": key, "actor": row["actor"], "session": row["session"],
         "until": row["until"], "resources": conflicts}
        for key, row in events.items() if key != task and row["action"] in HOLDS
        for conflicts in [[a for a in requested if any(collision(a, b) for b in row["resources"])]]
        if conflicts
    ]


def check_transition(prior, item):
    """Protect against structurally invalid rehashed handoffs, not against a malicious writer."""
    action, old = item["action"], prior.get("action")
    same = (prior.get("actor"), prior.get("session")) == (item["actor"], item["session"])
    if action in ("claim", "wait"):
        allowed = old in (None, "release") or (old == "wait" and same)
    elif action == "take":
        allowed = old == "handoff" and item["actor"] == prior["to"] and item["session"] != prior["session"]
    elif action == "resume":
        allowed = old == "pause" and item["actor"] == prior["actor"]
    elif action == "recover":
        allowed = old in HOLDS | {"wait"} and instant(item["at"]) >= instant(prior["until"])
    else:
        allowed = same and (old in START or (action == "release" and old in HOLDS | {"wait"}))
    require(allowed, "invalid handoff transition")
    require((action == "handoff") == bool(item["to"]), "wrong handoff recipient")
    if action not in ("claim", "wait"):
        require(item["resources"] == prior["resources"] and item["repo"] == prior["repo"],
                "assigned resources changed outside acquisition")
    seconds = (instant(item["until"]) - instant(item["at"])).total_seconds()
    require(1 <= seconds <= 604800 and not SECRET.search(item["reason"] + "\n" + item["next_step"]),
            "unsafe handoff or invalid lease")


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def events(ws, tasks):
    root = ws.module("scrum", "handoffs")
    if not root.exists():
        return {}
    require(root.is_dir(), "invalid handoff directory")
    result = {}
    for directory in sorted(root.iterdir()):
        task = directory.name
        require(not directory.is_symlink() and directory.is_dir() and task in tasks,
                f"unmapped handoff directory: {task}")
        previous = None
        for revision, path in enumerate(sorted(directory.iterdir()), 1):
            item = validate("handoff", load(path))
            key = digest(item)
            require(path.name == f"{revision:06d}-{key}.json" and item["revision"] == revision
                    and item["previous"] == previous and item["task"] == task
                    and item["project"] == ws.project["id"], f"broken handoff chain: {task}")
            require(resources(item["resources"], item["repo"]) == item["resources"], "invalid resources")
            check_transition(result.get(task, {}), item)
            previous = key
            result[task] = {**item, "id": key}
    return result


def expired(row):
    return instant(row["until"]) <= datetime.now(timezone.utc)


def current(state, task):
    repo = state["repositories"].get(task["repo"], {})
    return {"baseline": state["baseline"], "branch": repo.get("branch"),
            "dirty": any(r["dirty"] or r["unchecked_paths"] for r in state["repositories"].values())}


def drift(row, context):
    return row["baseline"] != context["baseline"] or row["branch"] != context["branch"] or row["dirty"]


def fingerprint(row, context):
    return digest({"event": row.get("id"), **context})


def project(ws, state):
    tasks = state["records"]["task"]
    latest = events(ws, tasks)
    health = {}
    for key, row in latest.items():
        holds = row["action"] in HOLDS
        waiting = row["action"] == "wait"
        ctx = current(state, tasks[key])
        conflicts = blockers(latest, key, row["resources"]) if holds or waiting else []
        health[key] = {
            "event": row, "holds": holds, "conflicts": conflicts,
            "expired": (holds or waiting) and expired(row),
            "drift": (holds or waiting) and (drift(row, ctx) or ctx["dirty"]),
        }
        if holds and conflicts:
            raise Problem(f"overlapping active work: {key}")
    return health


def resume(ws, state, key):
    goal, story, task = by_task(state["records"], key)
    item = state.get("coordination", {}).get(key, {})
    event = item.get("event", {})
    ctx = current(state, task)
    return dict(project=state["project"], task=task, story=story, goal=goal, context=ctx,
                alignment=state.get("alignment"), loop=state.get("loop"),
                candidate=state["candidate"], owner=event.get("actor") if item.get("holds") else None,
                session=event.get("session"), quality=[row for row in state.get("quality", {}).get("criteria", [])
                    if row["goal"] == goal["id"] and row["gsc"] in
                    {ac["gsc"] for ac in story["criteria"] if ac["id"] in task["ac"]}],
                previous_revision=event.get("revision", 0), coordination=item,
                next_step=event.get("next_step", task["next_step"]), recovery=fingerprint(event, ctx),
                evidence=[{"id": row["id"], "currency": row["currency"], "result": row["result"]}
                          for row in state["evidence"] if row["task"] == key],
                risks=[r for r in state["records"]["risk"].values() if r["goal"] == goal["id"]],
                sources={k: state["sources"][k] for k in (goal["id"], story["id"], key)},
                gaps=state["gaps"], errors=state["errors"], authority="self-declared coordination, not authorization")


def work(ws, args):
    from .view import project_view
    writable(ws)
    state = project_view(ws)
    require(not state["errors"], "repair project integrity first: " + " | ".join(state["errors"]))
    goal, story, task = by_task(state["records"], args.task)
    key, action = args.task, args.action
    if action != "release" and state.get("loop"):
        from .loop import inactive
        require(inactive(state["loop"]), "active loop owns coordination, inspect loop status")
    actor, session = token(args.actor, "actor"), token(args.session, "session")
    latest = {k: v["event"] for k, v in state["coordination"].items()}
    last = latest.get(key, {})
    prev = last.get("action")
    require(args.expect == last.get("revision", 0), "revision changed; re-read resume")
    require(1 <= args.ttl <= 604800, "TTL must be 1..604800 seconds")
    require(not args.resource or action in ("claim", "wait"), "cannot silently change assigned resources")
    require(not args.to or action == "handoff", "--to only applies to handoff")
    ctx = current(state, task)
    same = actor == last.get("actor") and session == last.get("session")
    if prev in HOLDS | {"wait"} and action not in ("release", "recover"):
        require(not expired(last), "lease expired; release or use explicit recover")
        require(last["repo"] == task["repo"] and last["role"] == task["role"],
                "task binding changed; release and reassess resources")
    if action in ("claim", "wait"):
        require(prev in (None, "release") or (prev == "wait" and same), "already assigned; inspect resume")
    elif action == "recover":
        require(prev in HOLDS | {"wait"} and expired(last) and args.reason
                and args.accept == fingerprint(last, ctx), "recovery requires expiry, reason and resume fingerprint")
    elif action == "take":
        require(prev == "handoff" and actor == last["to"] and session != last["session"],
                "handoff recipient and fresh session required")
    elif action == "resume":
        require(prev == "pause" and actor == last["actor"], "only the paused actor can resume")
    else:
        require(same and (prev in START or (action == "release" and prev in HOLDS | {"wait"})),
                "active holder and matching session required")
    if action == "handoff":
        token(args.to, "recipient")
    if action in ("handoff", "wait", "pause"):
        require(args.reason and args.next_step, "state the reason and next step")
    if action in START:
        require(goal["status"] == "confirmed" and goal["authorization"] and not task["blockers"],
                "resolve scope and task blockers before claiming")
        require(not ctx["dirty"], "commit or isolate current edits before acquisition")
        if prev in ("pause", "handoff", "wait") and action != "recover" and drift(last, ctx):
            require(args.accept == fingerprint(last, ctx), "candidate changed; inspect resume and accept its fingerprint")
    requested = resources(args.resource, task["repo"]) if args.resource or not last or prev == "release" else last["resources"]
    overlaps_now = blockers(latest, key, requested)
    if action in HOLDS:
        require(not overlaps_now, f"resource conflict, request wait: {overlaps_now}")
    reason = args.reason or action
    next_step = args.next_step or last.get("next_step", task["next_step"])
    require(not SECRET.search(reason + "\n" + next_step), "do not put credentials in handoffs")
    at = datetime.now(timezone.utc)
    item = validate("handoff", {
        "schema": "awp-handoff/1", "project": ws.project["id"], "task": key,
        "revision": args.expect + 1, "previous": last.get("id"), "action": action,
        "actor": actor, "session": session, "to": args.to, "role": task["role"],
        "at": at.isoformat(), "until": (at + timedelta(seconds=args.ttl)).isoformat(),
        "repo": last["repo"] if action == "release" else task["repo"], "commits": state["candidate"]["commits"], **ctx,
        "resources": requested, "reason": reason, "next_step": next_step,
        "evidence": [r["id"] for r in state["evidence"] if r["task"] == key and r["currency"] == "CURRENT"],
    })
    check_transition(last, item)
    ref = digest(item)
    name = f"handoffs/{key}/{item['revision']:06d}-{ref}.json"
    write(ws.module("scrum", name), item)
    return {**item, "id": ref, "conflicts": overlaps_now, "dispatch": "NOT_PERFORMED"}
