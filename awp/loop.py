"""Bounded, pull-based relay. No model, shell, remote endpoint, branch switch or merge."""
from __future__ import annotations

import copy
import os
import subprocess

from . import alignment, bus, candidates, relay, semantics
from .contracts import validate
from .coordination import collision, instant, resources
from .git import git, snapshot
from .project import Workspace
from .records import by_task
from .storage import (Problem, digest, explicit, load, locked, now, require, sha, timebox, token)
from .transactions import writable
from .verify import checkout

prepare = relay.prepare
TERMINAL = {"CANDIDATE", "STOPPED", "BLOCKED"}
WORKING = {"READY", "RUNNING", "REPAIR"}


def inactive(flow):
    return (flow["phase"] in TERMINAL | {"NOT_STARTED"} and not flow.get("leases")
            and not flow.get("verification") and not flow.get("bus", {}).get("jobs"))


def requested(task, spec):
    repo = task["repo"]
    return resources(spec["resources"] + ["path:" + repo + "/" + p for p in spec["paths"]], repo)


def offers(state, flow, intent):
    """Compute eligible jobs from prerequisites. Observing a job never starts a process."""
    if flow["dispatches"] >= intent["limits"]["dispatches"]:
        return []
    if flow["phase"] == "TEST_READY":
        return [dict(role="test_agent", goal=intent["goal"], version=flow["version"],
                     commits=flow["commits"], attempt=flow["attempts"] + 1, action="check")]
    if flow["phase"] not in WORKING or len(flow["leases"]) >= intent["limits"]["workers"]:
        return []
    ready = []
    for spec in intent["slices"]:
        key = spec["task"]
        if key in flow["leases"] or key in flow["submitted"] or not set(spec["depends"]) <= flow["submitted"].keys():
            continue
        task = state["records"]["task"][key]
        if intent.get("semantics") and any(state["records"]["task"][k]["repo"] == task["repo"]
                                             for k in flow["leases"]):
            # One reviewed index per repository snapshot. Other repositories can still run concurrently.
            continue
        req = requested(task, spec)
        if any(collision(x, y) for row in flow["leases"].values() for x in row["resources"] for y in req):
            continue
        ready.append(dict(role="developer_agent", task=key, goal=intent["goal"], version=flow["version"],
                          resources=req, commits=flow["commits"], action="claim"))
    return ready


def project(ws, state, ledger=None):
    aligned = state["alignment"]
    version = aligned["version"]
    flow = relay.initial(version)
    if version and (aligned["status"] != "UNVERIFIED" or aligned.get("locally_proven")
                    or ws.local("contract-head.json").exists()
                    or ws.local("loop-heads/" + version + ".json").exists()):
        rows = relay.ledger(ws, version)[0] if ledger is None else ledger
        if rows:
            require(rows[-1]["state"]["version"] == version, "relay version changed")
            flow = copy.deepcopy(rows[-1]["state"])
    flow.update(attention=[], outbox=[])
    if flow["phase"] == "NOT_STARTED":
        if aligned.get("semantic") and aligned["status"] == "FROZEN":
            try:
                semantics.reviewed(ws, state, alignment.current(ws)[0])
            except Problem as exc:
                flow["attention"].append("SEMANTIC_DRIFT: " + str(exc))
        return flow
    attention = flow["attention"]
    stamp = instant(now())
    if aligned["status"] != "FROZEN" or flow["context"] != state["candidate"]["context"]:
        attention.append("DRIFT")
    if (flow["commits"] != state["candidate"]["commits"]
            or flow["branches"] != {k: x["branch"] for k, x in state["repositories"].items()}
            or any(x["dirty"] or x["unchecked_paths"] for x in state["repositories"].values())):
        attention.append("CANDIDATE_DRIFT")
    if state["errors"] or state["gaps"] or any(x["blockers"] for x in state["records"]["task"].values()):
        attention.append("PREREQUISITES")
    if any(x["holds"] or x["event"]["action"] == "wait" for x in state["coordination"].values()):
        attention.append("LEGACY_WORK")
    if flow["phase"] not in TERMINAL:
        if stamp >= instant(flow["deadline"]):
            flow.update(phase="STOPPED", reason="elapsed time budget exhausted", next_step="confirm workers stopped")
            attention.append("DEADLINE")
        for lease in (bus.active(flow) if "bus" in flow else list(flow["leases"].values())) + ([flow["verification"]] if flow["verification"] else []):
            if stamp >= instant(lease["until"]):
                attention.append("LEASE_EXPIRED")
                break
    if "bus" in flow:
        contract = alignment.current(ws)[0]
        if not set(attention) - {"LEASE_EXPIRED"}:
            try:
                if flow["bus"]["current"]:
                    candidates.current(ws, state, contract, flow)
                else:
                    repos = candidates.inputs(ws, state, [x["task"] for x in contract["intent"]["slices"]])[0]
                    require(candidates.homes(repos) == contract["bus_homes"], "worktree changed")
            except Problem as exc:
                attention.append("REGISTRY_STALE: " + str(exc))
    if not attention or ("bus" in flow and set(attention) == {"LEASE_EXPIRED"}):
        contract, _, _, _ = alignment.current(ws)
        if contract.get("semantic"):
            try:
                semantics.reviewed(ws, state, contract, flow.get("indexes"))
            except Problem as exc:
                attention.append("SEMANTIC_DRIFT: " + str(exc))
        if not attention:
            flow["outbox"] = offers(state, flow, contract["intent"])
            if "bus" in flow:
                flow["outbox"] = bus.outbox(state, flow, contract["intent"], flow["outbox"])
    return flow


def packet(ws, state, task):
    flow = state["loop"]
    if task == "review":
        require(flow["phase"] == "TEST_READY" and not flow["attention"] and (flow["outbox"] or flow.get("bus", {}).get("jobs", {}).get("qa")),
                "independent review is not ready")
        body, version, freeze, name = alignment.current(ws)
        intent = body["intent"]
        goal = state["records"]["goal"][intent["goal"]]
        env = ws.envs[body["trace"][0]["environment"]]
        extra = {}
        cases, trace = intent["cases"], body["trace"]
        if "bus" in flow:
            require(flow["bus"]["plan"], "QA preparation not complete")
            remaining = [c["id"] for c in intent["cases"] if c["id"] not in flow["bus"]["covered"]]
            require(remaining, "no remaining QA cases")
            extra = dict(candidate=flow["bus"]["current"], selection=remaining)
            cases = [c for c in cases if c["id"] in remaining]
            trace = [r for r in trace if r["case"] in remaining]
        return validate("review-packet", dict(
            schema="awp-review/1", project=ws.project["id"], version=version, revision=flow["revision"],
            role="test_agent", goal=goal, cases=cases, trace=trace,
            commits=flow["commits"], baseline=state["baseline"], contract=name, attempt=flow["attempts"] + 1,
            authority=dict(goal=goal["authorization"], freeze=freeze["authority"], environment=env["authorization"],
                           repositories={k: r["authorization"] for k, r in ws.repos.items()}),
            deadline=flow["deadline"], limits=intent["limits"], action="check",
            **semantics.packet(ws, state, body), **extra))
    lease = flow["leases"].get(token(task, "task"))
    require(lease and flow["phase"] in WORKING and not flow["attention"], "no active lease, inspect loop status")
    body, version, freeze, name = alignment.current(ws)
    intent = body["intent"]
    spec = next(x for x in intent["slices"] if x["task"] == task)
    goal, story, item = by_task(state["records"], task)
    if body.get("semantic"):
        require(lease["commits"][item["repo"]] == flow["commits"][item["repo"]],
                "semantic packet lease is for an older snapshot")
    return validate("packet", dict(
        schema="awp-packet/1", project=ws.project["id"], version=version, revision=flow["revision"],
        lease=lease["id"], actor=lease["actor"], session=lease["session"], until=lease["until"],
        checkout=lease["checkout"], repo=item["repo"], commits=lease["commits"],
        goal=goal, story=story, task=item, authority=dict(goal=goal["authorization"],
            repo=ws.repos[item["repo"]]["authorization"], environment=ws.envs[item["env"]]["authorization"],
            freeze=freeze["authority"]), paths=spec["paths"], resources=lease["resources"],
        depends=spec["depends"], cases=[c for c in intent["cases"] if c["task"] == task],
        trace=[x for x in body["trace"] if x["task"] == task], repair=flow["repair"],
        next_step=("repair, resubmit and request independent validation" if flow["repair"] else item["next_step"]),
        limits=intent["limits"], deadline=flow["deadline"],
        contract=name, context=flow["context"], adapter="local-checkout/1",
        **semantics.packet(ws, state, body, task),
    ))


def reserve(flow, event, limits, at):
    require(flow["dispatches"] < limits["dispatches"], "dispatch budget exhausted")
    require(event["session"].casefold() not in flow["sessions"], "use a fresh isolated session")
    flow["sessions"].append(event["session"].casefold())
    flow["dispatches"] += 1
    return dict(id=sha(os.urandom(32)), actor=event["actor"], session=event["session"],
                commits=flow["commits"].copy(), until=min(flow["deadline"], relay.plus(at, limits["lease_seconds"]),
                                                          key=instant))


def claim(ws, state, flow, intent, event, at):
    require(event["actor"] in intent["actors"]["developers"], "not a designated developer")
    key = event["task"]
    item = next((x for x in state["loop"]["outbox"] if x.get("task") == key), None)
    require(item, "not ready, already claimed, dependency pending or resource limit reached")
    task = state["records"]["task"][key]
    if intent.get("semantics"):
        # No worker checkout is created until the pre-action policy accepts the requested scope.
        body = alignment.current(ws)[0]
        semantics.event_check(ws, state, body, flow, event)
    lease = reserve(flow, event, intent["limits"], at)
    repo = task["repo"]
    dest = ws.local("workers/" + lease["id"] + "/code")
    source = ws.location(ws.repos[repo])
    # No shared .git index, Git hook, working files or uncommitted data.
    dest.parent.mkdir(mode=0o700, parents=True)
    with timebox(lease["until"]):
        checkout(source, flow["commits"][repo], dest)
    lease.update(resources=item["resources"], checkout=dest.relative_to(ws.root).as_posix())
    flow["leases"][key] = lease
    flow.update(phase="RUNNING", next_step="read packet, finish the isolated work and submit")
    return lease["id"]


def changed(root, base, commit):
    require(git(root, "merge-base", "--is-ancestor", base, commit, optional=True) is not None,
            "candidate history diverged from the authorized base")
    files = git(root, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", base, commit,
                "--", binary=True)
    return {x.decode() for x in files.split(b"\0") if x}


def submit(ws, state, flow, intent, event):
    """Accept only already-selected, committed paths. Source changes are never applied by AWP."""
    key = event["task"]
    lease = flow["leases"].get(key)
    require(flow["phase"] in WORKING and lease and event["lease"] == lease["id"]
            and (event["actor"], event["session"]) == (lease["actor"], lease["session"]),
            "submission must match a live developer lease")
    repo = state["records"]["task"][key]["repo"]
    if intent.get("semantics"):
        require(lease["commits"][repo] == flow["commits"][repo], "semantic submission has an old lease base")
    selected = event["commit"]
    expected = {**flow["commits"], repo: selected}
    require(expected == state["candidate"]["commits"]
            and flow["branches"] == {k: x["branch"] for k, x in state["repositories"].items()},
            "select the exact committed candidate without changing other branches or repositories")
    source = ws.location(ws.repos[repo])
    worker = ws.local("workers/" + lease["id"] + "/code")
    local = snapshot(worker)
    require(not local["dirty"] and not local["unchecked_paths"], "commit the isolated work first")
    selected_state = snapshot(source)
    require(selected_state["commit"] == selected and selected_state["branch"] == flow["branches"][repo]
            and not selected_state["dirty"] and not selected_state["unchecked_paths"], "unclean integration checkout")
    paths = next(x["paths"] for x in intent["slices"] if x["task"] == key)
    for root, base, head in ((source, flow["commits"][repo], selected),
                             (worker, lease["commits"][repo], local["commit"])):
        require(changed(root, base, head) <= set(paths), "change outside the granted file list")
    for path in paths:
        def entry(root, commit):
            return git(root, "--literal-pathspecs", "ls-tree", "-z", commit, "--", path, binary=True)
        expected_entry = entry(worker, local["commit"])
        require(expected_entry.startswith((b"100644 blob ", b"100755 blob "))
                and expected_entry == entry(source, selected), "worker output differs from selected candidate")
    require(instant(now()) < instant(lease["until"]), "submission lease expired before acknowledgment")
    flow["commits"] = expected
    flow["submitted"][key] = dict(actor=lease["actor"], session=lease["session"], lease=lease["id"],
                                  worker=local["commit"], selected=selected)
    if "bus" in flow:
        flow["submitted"][key].update(ack_at=lease["ack_at"], prior_quality=lease["prior_quality"])
    del flow["leases"][key]
    if len(flow["submitted"]) == len(intent["slices"]):
        flow.update(phase="TEST_READY", next_step="independent check on selected commits")
    else:
        flow.update(phase="RUNNING", next_step="claim a ready task or finish outstanding work")


def stop_if_spent(flow, limits):
    if flow.get("bus", {}).get("jobs"):
        return
    if flow["phase"] in WORKING | {"TEST_READY"} and not flow["leases"]:
        if flow["attempts"] >= limits["attempts"] and not flow.get("bus", {}).get("qa_done"):
            flow.update(phase="STOPPED", reason="attempt budget exhausted", next_step="review failure evidence")
        elif flow["dispatches"] >= limits["dispatches"]:
            flow.update(phase="STOPPED", reason="dispatch budget exhausted", next_step="review resource budget")


def start(state, body, flow, event, at, ws=None):
    require(flow["phase"] == "NOT_STARTED", "one run per version, revise the contract to restart")
    require(body["commits"] == state["candidate"]["commits"] and
            body["branches"] == {k: repo["branch"] for k, repo in state["repositories"].items()},
            "candidate moved since approval")
    require(not any(x["holds"] or x["event"]["action"] == "wait" for x in state["coordination"].values()),
            "resolve existing handoffs before starting a loop")
    if "bus" in body["intent"]:
        repos = candidates.inputs(ws, state, [x["task"] for x in body["intent"]["slices"]])[0]
        require(candidates.homes(repos) == body["bus_homes"], "worktree changed since review")
        bus.start(flow, body, event, at)
    mode = event["mode"]
    phase = {"interactive": "NEEDS_APPROVAL", "scheduled": "SCHEDULED", "event": "ARMED", "delegated": "READY"}
    flow.update(mode=mode, phase=phase[mode], started=at, context=state["candidate"]["context"],
                deadline=relay.plus(at, body["intent"]["limits"]["seconds"]),
                commits=body["commits"].copy(), branches=body["branches"].copy(), due=event.get("due"),
                next_step={"interactive": "approve", "scheduled": "tick", "event": "trigger",
                           "delegated": "claim"}[mode])
    if mode == "scheduled":
        require(instant(at) < instant(event["due"]) < instant(flow["deadline"]),
                "scheduled time must be in the future and inside this run's budget")


def control(flow, event, at):
    action, phase = event["action"], flow["phase"]
    if action in ("approve", "trigger", "tick"):
        required = {"approve": "NEEDS_APPROVAL", "trigger": "ARMED", "tick": "SCHEDULED"}
        require(phase == required[action], "trigger does not match the current phase")
        require(action != "tick" or instant(at) >= instant(flow["due"]), "not yet due")
        flow.update(phase="READY", reason=event.get("reason", ""), next_step="claim")
    elif action in ("wait", "pause"):
        require(phase in WORKING | {"TEST_READY", "ARMED", "SCHEDULED", "NEEDS_APPROVAL"},
                "finish or explicitly recover the in-flight check first")
        flow.update(held_phase=phase, held_next=flow["next_step"],
                    phase="WAITING" if action == "wait" else "PAUSED",
                    reason=event["reason"], next_step=event["next_step"])
    elif action == "resume":
        require(phase in ("WAITING", "PAUSED"), "nothing paused")
        flow.update(phase=flow.pop("held_phase"), next_step=flow.pop("held_next"), reason=event["reason"])
    elif action == "recover":
        key = event.get("task")
        lease = flow["leases"].get(key) if key else flow["verification"]
        require(lease and lease["id"] == event["lease"] and instant(at) >= instant(lease["until"]),
                "explicit expired lease and stop confirmation required")
        if key:
            del flow["leases"][key]
        else:
            flow.update(verification=None, phase="TEST_READY")
        flow.update(reason=event["reason"], next_step="review isolated work before requesting a fresh session")
    else:
        require(action == "stop" and not inactive(flow), "nothing active to stop")
        flow.update(phase="STOPPED", reason=event["reason"], leases={}, verification=None, next_step="review")


def send(root, args):
    from .view import project_view
    require(args.file and not args.index and args.subject is None and all(getattr(args, k) is None for k in
            ("actor", "id", "mode", "due", "task", "session", "lease", "commit", "reason", "next_step")),
            "send takes a single prepared --file, without event overrides")
    event = relay.request(load(explicit(args.file)))
    return send_event(root, event, args)


def send_event(root, event, args, *, immediate=False):
    from .view import project_view
    action, version = event["action"], event["version"]
    require(action == "check" or not (args.playwright or args.browser_cache), "browser options only for check")
    with locked(root):
        ws = Workspace(root)
        writable(ws)
        require(event["project"] == ws.project["id"], "foreign event")
        body, current, _, _ = alignment.current(ws)
        require(current == version, "superseded or unfrozen delivery version")
        rows, seen, last = relay.ledger(ws, version)
        if event["id"] in seen:
            row = seen[event["id"]]
            original = row["request"]
            if immediate:
                event["expires_at"] = original["expires_at"]
            require(original == event, "event ID was used with a different payload")
            ack = relay.acknowledgement(row, True)
            return dict(ack=ack, packet=None) if immediate and action == "receive" else ack
        require(event["revision"] == len(rows), "relay revision changed, re-read loop status")
        state = project_view(ws, ledger=rows)
        require(not state["errors"], " | ".join(state["errors"]))
        flow = {k: copy.deepcopy(v) for k, v in state["loop"].items() if k not in ("attention", "outbox")}
        intent, at = body["intent"], now()
        limits = intent["limits"]
        require(instant(at) < instant(event["expires_at"]) <= instant(relay.plus(at, 3600)),
                "expired event or expiry more than one hour ahead")
        require(not rows or instant(rows[-1]["receipt"]["received_at"]) <= instant(at), "clock moved backwards")
        enabled = "bus" in intent
        if enabled:
            require(action == "start" or "bus" in flow, "start the frozen project loop first")
            require(action != "claim", "claim via bus take and acknowledge the message")
        else:
            require(action not in bus.ACTIONS and "message" not in event and
                    (action != "check" or not (event.keys() & {"lease", "candidate", "selection"})),
                    "bus contract required")
        if action not in ({"claim", "submit", "check"} | bus.ACTIONS):
            require(event["actor"] == intent["actors"]["lead"], "coordinator action outside declared authority")
        if action != "stop":
            require(len(rows) < 254, "reserve final event for explicit stop")
            require(state["alignment"]["status"] == "FROZEN", "freeze the current delivery contract first")
            require(not state["gaps"] and not any(t["blockers"] for t in state["records"]["task"].values()),
                    "resolve fixture, environment and task blockers before dispatch")
            attention = set(state["loop"]["attention"])
            if action == "submit":
                attention.discard("CANDIDATE_DRIFT")
            if action in ("recover", "revoke"):
                attention.discard("LEASE_EXPIRED")
            require(not attention and flow["phase"] not in TERMINAL, "human review required: " + str(attention))
        lease = submit_until = None
        job = None
        if enabled and action in bus.ROLE_ACTIONS:
            job, submit_until = bus.apply(ws, state, body, flow, event, at)
            lease = job["id"]
        if action == "start":
            start(state, body, flow, event, at, ws)
        elif action in bus.ACTIONS:
            pass
        elif action == "claim":
            lease = claim(ws, state, flow, intent, event, at)
        elif action == "submit":
            submit(ws, state, flow, intent, event)
            submit_until = state["loop"]["leases"][event["task"]]["until"]
            lease = event["lease"]
        elif action == "check":
            require(flow["phase"] == "TEST_READY" and event["actor"] in intent["actors"]["reviewers"]
                    and flow["attempts"] < limits["attempts"], "independent reviewer and submitted tasks required")
            review = digest(packet(ws, state, "review"))
            if enabled:
                v = job
                v["selection"] = bus.verify_selection(flow, body, event)
                bus.remove(flow, v)
            else:
                v = reserve(flow, event, limits, at)
            v.update(request=digest(event), baseline=state["baseline"], review=review)
            flow.update(phase="VERIFYING", verification=v, attempts=flow["attempts"] + 1,
                        next_step="await the reserved check, do not redispatch")
            lease = v["id"]
        else:
            if not enabled or not bus.control(flow, event, at):
                control(flow, event, at)
        hook = event
        if enabled and action in ("take", "receive") and job["kind"] == "implementation":
            hook = dict(event, action="claim", task=job["slot"])
        semantic = semantics.event_check(ws, state, body, flow, hook)
        if enabled and action == "submit" and flow["phase"] == "TEST_READY":
            candidates.publish(ws, state, body, flow)
            flow["bus"].update(ready=at, route=None)
        stop_if_spent(flow, limits)
        if enabled:
            bus.queued(state, flow, body, now())
        if action != "check":
            # A local pull has no network delivery to reconcile. Return exactly this newly reserved context.
            inline = immediate and action == "receive"
            if inline:
                view = dict(state, loop=dict(flow, revision=flow["revision"] + 1, outbox=[], attention=[]))
                context = bus.packet(ws, view, body, lease)
            ack = relay.append(ws, event, flow, last, lease=lease, semantic=semantic, submit_until=submit_until)
            return dict(ack=ack, packet=context) if inline else ack
        # First persist the reservation. A repeated message can never start the same tests twice.
        relay.append(ws, event, flow, last, stage="begin", lease=lease, semantic=semantic)
    from .delivery import run, finish
    try:
        with timebox(flow["verification"]["until"]):
            outcome = run(ws, state, body, event, flow, args)
    except (Problem, OSError, subprocess.SubprocessError, UnicodeError) as exc:
        outcome = {"blocked": str(exc)[:400] if isinstance(exc, Problem) else "fixture execution unavailable"}
    with locked(root):
        current_ws = Workspace(root)
        writable(current_ws)
        require(alignment.current(current_ws)[1] == version, "version changed during verification")
        history, _, previous = relay.ledger(current_ws, version)
        begin = next((r for r in reversed(history) if r["stage"] == "begin" and r["request"] == event), None)
        require(begin and history[-1]["state"].get("verification") == begin["state"]["verification"]
                and history[-1]["state"]["phase"] == "VERIFYING",
                "reservation stopped or recovered, results cannot be published")
        if enabled:
            flow = copy.deepcopy(history[-1]["state"])
        after = project_view(current_ws, ledger=history)
        require(not after["errors"], " | ".join(after["errors"]))
        attention = set(after["loop"]["attention"])
        # The clock for an unrelated expert does not invalidate an on-time QA reservation.
        # A missing expert receipt still prevents promotion. Re-check the QA clock at publication too.
        if enabled and relay.timely(begin, now()):
            attention.discard("LEASE_EXPIRED")
        if attention or state["baseline"] != after["baseline"]:
            outcome = {"blocked": "verification lost its lease, input or deadline"}
        completion = finish(current_ws, after, body, flow, event, outcome)
        if enabled:
            bus.after_check(body, flow, event, outcome, completion)
        stop_if_spent(flow, limits)
        if enabled:
            bus.queued(after, flow, body, now())
        return relay.append(current_ws, event, flow, previous, stage="finish", lease=lease,
                            reservation=begin, semantic=completion)
