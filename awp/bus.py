"""智能体协作总线 (Agent Collaboration Bus). A role projection over existing signed relay events."""
from __future__ import annotations

from . import candidates, relay
from .contracts import SHA, check
from .coordination import collision, instant
from .storage import Problem, clean_path, digest, now, require, sensitive, unique_ids

ACTIONS = {"receive", "take", "ack", "complete", "dispatch", "observe", "revoke"}
ROLE_ACTIONS = ACTIONS | {"submit", "check"}


def roles(intent):
    actor, profile = intent["actors"], intent["bus"]
    return {actor["lead"]: "lead", profile["product"]: "ans-product",
            **{x: "ans-developer" for x in actor["developers"]},
            **{x: "ans-test" for x in actor["reviewers"]},
            **{s["actor"]: s["role"] for s in profile["experts"]}}


def proposal(ws, state, intent, tasks, previous):
    spec = intent.get("bus")
    old = previous and previous["intent"].get("bus")
    require(spec or not old, "cannot remove the Agent Collaboration Bus from an active Goal")
    if not spec:
        return {}, {}
    actors = intent["actors"]
    experts = spec["experts"]
    ids = [ws.project["owner"], actors["lead"], spec["product"], *actors["developers"],
           *actors["reviewers"], *(r["actor"] for r in experts)]
    require(len(ids) == len({k.casefold() for k in ids}), "Owner and all delivery roles must be distinct")
    require(len(experts) <= 6 and len({r["role"] for r in experts}) == len(experts), "duplicate expert role")
    require((spec["risk"] == "high") == bool(experts), "high risk requires an independent expert review")
    require(set(spec["heavy"]) <= tasks.keys(), "unknown heavy task")
    limits = intent["limits"]
    require(limits["dispatches"] >= len(tasks) + 2 + len(experts), "budget must cover plan, work and reviews")
    if intent["track"] == "fast":
        require(old == spec and not experts and previous["intent"]["goal"] == intent["goal"],
                "fast delivery requires unchanged, previously approved standard roles and artifacts")
    cases = {c["id"]: c for c in intent["cases"]}
    require(len(cases) <= 32 and len(spec["assets"]) <= 32, "split large delivery contracts")
    unique_ids(spec["assets"], "delivery artifact")
    seen, checked = set(), set()
    for asset in spec["assets"]:
        name = clean_path(asset["path"])
        case = cases.get(asset["case"])
        key = asset["task"]
        require(case and case["task"] == key and name in tasks[key]["inputs"] and not sensitive(name),
                "artifact must reference a matching Task input and case")
        identity = tasks[key]["repo"], name
        require(identity not in seen, "duplicate delivery artifact")
        seen.add(identity)
        if "readback" in asset:
            n = asset["readback"]
            steps = case.get("steps", [])
            loc, checksum = candidates.fields(asset)
            columns = {(case["id"], n, loc), (case["id"], n, checksum)}
            require(n <= len(steps) and len(columns) == 2 and not checked.intersection(columns)
                    and steps[n-1]["send"] == {"op": "read"} and steps[0]["send"].get("op") in ("save", "export")
                    and steps[n-1]["expect"].get(loc) == name and checksum in steps[n-1]["expect"],
                    "each asset needs distinct independent path and hash readback fields after save/export")
            expected = steps[n-1]["expect"][checksum]
            if expected != "$candidate":
                check(SHA, expected, "frozen artifact SHA-256")
            checked.update(columns)
        else:
            require("fields" not in asset and asset["kind"] in ("metadata", "data"),
                    "a deliverable needs a final path and hash readback")
    repos, _, _ = candidates.inputs(ws, state, tasks)
    homes = candidates.homes(repos)
    if intent["track"] == "fast":
        require(homes == previous["bus_homes"], "fast path cannot change repository or worktree")
    return {"bus_homes": homes}, dict(bus=dict(roles=roles(intent), risk=spec["risk"], assets=spec["assets"],
        designer=spec["product"], design_session=spec["design_session"], heavy=spec["heavy"], homes=homes,
        transport="fixed local Agent Collaboration Bus events, no authorization granted"))


def start(flow, body, event, at):
    intent = body["intent"]
    design = intent["bus"]["design_session"].casefold()
    lead = event["session"].casefold()
    require(lead != design, "design and lead sessions must be independent")
    flow["sessions"].extend([design, lead])
    flow["bus"] = dict(sequence=0, current=None, registry=[], jobs={}, reviews={}, history={}, notices=[],
                       covered=[], receipts=[], plan=None, ready=at, generation=0, seats=[], route=None,
                       eligible={}, lead_session=event["session"])


def active(flow):
    return [*flow["leases"].values(), *flow["bus"]["jobs"].values()]


def plan(body):
    return digest([{k: row[k] for k in ("task", "case", "ac", "positive", "negative", "environment", "check")}
                   for row in body["trace"]])


def outbox(state, flow, intent, ready):
    """Return deliverable offers only. A revision never silently accepts a previous run's message."""
    bus = flow["bus"]
    limits, spec, actors = intent["limits"], intent["bus"], intent["actors"]
    held = active(flow)
    if (flow["dispatches"] >= limits["dispatches"] or len(held) >= limits["workers"]
            or flow["phase"] not in ("READY", "REPAIR", "RUNNING", "TEST_READY")):
        return []
    waiting = []
    profile = roles(intent)

    def offer(kind, slot, who, resources, task=None):
        if slot in bus["jobs"]:
            return
        if any(collision(a, b) for job in held for a in job["resources"] for b in resources):
            return
        candidate = bus["current"] if kind in ("qa", "review") else None
        for actor in who:
            if any(job["actor"] == actor for job in held):
                continue
            message = digest([flow["version"], kind, slot, actor, bus["generation"], candidate])
            waiting.append(dict(message=message, version=flow["version"], revision=flow["revision"],
                                action="take", kind=kind, slot=slot, task=task, role=profile[actor], actor=actor,
                                candidate=candidate, resources=resources,
                                queued_at=bus["eligible"].get(message, bus["ready"])))

    if not bus["plan"]:
        offer("plan", "plan", actors["reviewers"], [])
    for item in ready:
        if item["action"] == "claim":
            key = item["task"]
            resources = item["resources"] + (["heavy:local"] if key in spec["heavy"] else [])
            offer("implementation", key, actors["developers"], resources, key)
    if flow["phase"] == "TEST_READY" and bus["current"]:
        if bus["plan"] and not bus.get("qa_done") and flow["attempts"] < limits["attempts"]:
            resources = ["heavy:local"]
            if any(c["driver"] == "browser" for c in intent["cases"]):
                resources.append("browser:local")
            offer("qa", "qa", actors["reviewers"], resources)
        for expert in spec["experts"]:
            if expert["actor"] not in bus["reviews"]:
                offer("review", "review-" + expert["actor"], [expert["actor"]], [])
    return waiting


def queued(state, flow, body, at):
    """Stamp the first observed eligible revision. Time behind dependencies is not lease queue time."""
    from .loop import offers
    registry, intent = flow["bus"], body["intent"]
    items = outbox(state, flow, intent, offers(state, flow, intent))
    registry["eligible"] = {j["message"]: registry["eligible"].get(j["message"], at) for j in items}


def assignment(flow, lease):
    found = [job for job in active(flow) if job["id"] == lease]
    require(len(found) == 1, "lease was superseded, revoked, or never issued")
    return found[0]


def matching(flow, event, at):
    job = assignment(flow, event["lease"])
    require((job["actor"], job["session"]) == (event["actor"], event["session"]), "wrong actor or session")
    require(instant(at) < instant(job["until"]), "role lease expired")
    require(job["candidate"] == event.get("candidate") and
            (not job["candidate"] or job["candidate"] == flow["bus"]["current"]), "wrong candidate")
    return job


def take(ws, state, body, flow, event, at):
    from . import loop
    options = [x for x in state["loop"]["outbox"] if x["actor"] == event["actor"]
               and all(x[k] == event[k] for k in ("message", "kind", "task") if k in event)]
    require(len(options) == 1, "no unique message ready for this role, resource or dependency")
    item = options[0]
    require(item["candidate"] == event.get("candidate"), "wrong or missing candidate")
    intent = body["intent"]
    if item["kind"] == "implementation":
        request = dict(event, action="claim", task=item["task"])
        loop.claim(ws, state, flow, intent, request, at)
        job = flow["leases"][item["task"]]
        job["prior_quality"] = (state["quality"]["receipt"] or {}).get("id")
    else:
        job = loop.reserve(flow, event, intent["limits"], at)
        flow["bus"]["jobs"][item["slot"]] = job
    job.update(**{k: item[k] for k in ("kind", "message", "slot", "role", "candidate", "resources", "queued_at")},
               claimed_at=at, ack_at=None, host=None)
    return job


def packet(ws, state, body, lease):
    from . import loop
    flow = state["loop"]
    job = assignment(flow, lease)
    require(not flow["attention"] and flow["phase"] in loop.WORKING | {"TEST_READY", "VERIFYING"},
            "current role lease unavailable")
    kind = job["kind"]
    if kind == "implementation":
        context = loop.packet(ws, state, job["slot"])
    elif kind == "plan":
        context = dict(positive_negative=body["trace"], binding=plan(body))
    elif kind == "qa":
        context = loop.packet(ws, state, "review")
    else:
        context = dict(binding=job["candidate"], trace=body["trace"],
                       manifest=candidates.current(ws, state, body, flow), assets=body["intent"]["bus"]["assets"])
    return dict(version=flow["version"], revision=flow["revision"], assignment=job, packet=context)


def notice(flow, kind, job, at, category):
    bus = flow["bus"]
    bus["notices"].append(dict(kind=kind, message=job["message"], lease=job["id"], actor=job["actor"],
                               candidate=job["candidate"], at=at, category=category))
    bus.update(generation=bus["generation"] + 1, ready=at)


def remove(flow, job):
    if job["kind"] == "implementation":
        del flow["leases"][job["slot"]]
    else:
        del flow["bus"]["jobs"][job["slot"]]


def unresolved(job):
    host = job.get("host")
    return bool(host and host["state"] not in ("failed", "completed"))


def route(flow, category, at, reason, *, scoped=False):
    """A rejection is sticky for this candidate. A different integration gets a different ID."""
    bus = flow["bus"]
    if any(unresolved(job) for job in active(flow)):
        category = "environment"
        reason = "unresolved parallel host dispatch, reconcile before replacing any assignment"
    bus.update(route=category, ready=at, generation=bus["generation"] + 1)
    for job in list(active(flow)):
        notice(flow, "REVOKED", job, at, category)
        remove(flow, job)
    if category in ("implementation", "review") and flow["phase"] != "BLOCKED":
        # delivery.finish already removed the failing tasks and their transitive consumers.
        retained = flow["submitted"] if scoped else {}
        flow.update(phase="REPAIR", submitted=retained, reason=reason,
                    next_step="repair selected inputs and submit a newly tested candidate")
        bus.update(failed=bus["current"], current=None, covered=[], receipts=[], reviews={}, qa_done=False)
    else:
        flow.update(phase="BLOCKED", reason=reason, next_step="resolve " + category + " before re-alignment")


def settled(flow, intent):
    bus = flow["bus"]
    return (bus["current"] and bus["plan"] and not bus.get("rejection") and set(bus["covered"]) == {c["id"] for c in intent["cases"]}
            and all(bus["reviews"].get(x["actor"], {}).get("result") == "PASS"
                    for x in intent["bus"]["experts"]))


def promote(flow, body):
    if settled(flow, body["intent"]):
        flow.update(phase="CANDIDATE", reason="independent checks and required reviews passed",
                    next_step="Owner review, no acceptance or deployment implied")
    else:
        flow.update(phase="TEST_READY", reason="independent checks or required risk review pending",
                    next_step="inspect outstanding cases and expert messages")


def after_check(body, flow, event, outcome, semantic):
    bus, intent = flow["bus"], body["intent"]
    at = now()
    if "blocked" in outcome:
        route(flow, "environment", at, flow["reason"])
        return
    ref = flow["evidence"][-1]
    bus["history"].setdefault(bus["current"], []).append(ref)
    bus["receipts"].append(ref)
    if flow["phase"] == "BLOCKED" or (semantic and semantic["result"] in ("FAIL", "UNKNOWN")):
        route(flow, "evidence", at, flow["reason"])
    elif bus.get("rejection"):
        reject_review(flow, at)
    elif flow["phase"] == "REPAIR":
        route(flow, "implementation", at, "independent readback failed", scoped=True)
    else:
        bus["covered"].extend(outcome["payload"]["selection"])
        bus["qa_done"] = len(bus["covered"]) == len(intent["cases"])
        bus.update(ready=at, generation=bus["generation"] + 1)
        promote(flow, body)


def reject_review(flow, at):
    item = flow["bus"]["rejection"]
    category = item["category"]
    if item["result"] == "UNKNOWN" and category in ("implementation", "review"):
        category = "evidence"
    route(flow, category, at, item["kind"] + " " + item["result"])


def ensure_ack(job):
    require(job.get("ack_at"), "acknowledge this role packet before acting")


def complete(body, flow, job, event, at):
    bus = flow["bus"]
    kind = job["kind"]
    require(kind in ("plan", "review"), "use submit or check for this lease")
    require(event["binding"] == (plan(body) if kind == "plan" else job["candidate"]),
            "plan or candidate review digest differs")
    result, category = event["result"], event.get("category")
    require((result == "PASS") == (category is None), "include a failure category only for FAIL or UNKNOWN")
    row = dict(event=event["id"], result=result, lease=job["id"], actor=job["actor"],
               binding=event["binding"], receipt_ref=digest(event), at=at)
    remove(flow, job)
    if result != "PASS":
        # Keep a blocking finding even if another expert has only requested a repair.
        previous = bus.get("rejection")
        if not previous or (previous["result"] == "FAIL" and previous["category"] in ("implementation", "review")):
            bus["rejection"] = dict(row, kind=kind, finding=event["finding"], category=category)
        if flow["phase"] != "VERIFYING":
            reject_review(flow, at)
    elif kind == "plan":
        bus["plan"] = row
    else:
        bus["reviews"][job["actor"]] = row
        if flow["phase"] != "VERIFYING":
            promote(flow, body)


def verify_selection(flow, body, event):
    rest = [x["id"] for x in body["intent"]["cases"] if x["id"] not in flow["bus"]["covered"]]
    selection = event.get("selection", rest)
    require(selection and set(selection) <= set(rest), "duplicate or unavailable case for this candidate")
    require(selection == rest or (not body.get("semantic") and
            all(c["driver"] != "browser" for c in body["intent"]["cases"])),
            "semantic and browser checks need one complete independent journey")
    return selection

def transport(flow, job, event):
    """Bind an observable host operation once. Delivery, idle and terminal are never QA verdicts."""
    host = job["host"]
    if event["action"] == "dispatch":
        require(host is None and not job["ack_at"], "dispatch already reserved, reconcile before acting")
        job["host"] = dict(dispatch=digest(event), state="reserved", seat=None)
        return
    require(host and host["dispatch"] == event["dispatch"], "host dispatch mismatch")
    state, seat = event["host_state"], event.get("seat")
    require(host["state"] not in ("completed", "failed"), "host result already terminal")
    require((state == "unknown" and not seat) or seat, "a host observation needs its composite seat")
    if seat:
        require(("room" in seat) == ("member" in seat), "incomplete room identity")
        require("room" not in seat or job["kind"] == "implementation", "independent roles need private threads")
        if "invocation" in seat:
            require(seat["host"] == "codex-cli" and "room" not in seat and "turn" not in seat,
                    "only an ephemeral CLI session may use a single process receipt")
        if host["seat"]:
            require(all(seat.get(k) == v for k, v in host["seat"].items()), "host, thread or turn changed")
        else:
            identity = [seat["host"], seat["thread"]]
            require(identity not in flow["bus"]["seats"], "a runtime context cannot serve two leases")
            flow["bus"]["seats"].append(identity)
        host["seat"] = seat
    require((state == "completed") == bool(event.get("response")), "only a completed read has a response digest")
    if state in ("completed", "failed") and not (seat.get("turn") or seat.get("invocation")):
        # In particular, a group watch can lack its Turn ID. Preserve uncertainty.
        state = "unknown"
    require(not host.get("response") or state != "failed", "conflicting host observations, review original")
    if host.get("response") and event.get("response"):
        require(host["response"] == event["response"], "conflicting terminal host result")
    host.update(state=state, response=event.get("response", host.get("response")))


def quarantine(flow, job, at):
    if unresolved(job):
        route(flow, "environment", at, "unresolved host dispatch, reconcile without automatic resend")
        return True
    return False


def apply(ws, state, body, flow, event, at):
    """Perform a closed transition while holding the same lock as loop.send."""
    action, spec = event["action"], body["intent"]
    require("bus" in flow, "start the Agent Collaboration Bus on a frozen contract first")
    if action == "revoke":
        require((event["actor"], event["session"]) == (spec["actors"]["lead"], flow["bus"]["lead_session"]),
                "the initiating lead must revoke the assignment")
        job = assignment(flow, event["lease"])
        remove(flow, job)
        notice(flow, "REVOKED", job, at, "lead")
        quarantine(flow, job, at)
        return job, None
    require(flow["phase"] in ("READY", "RUNNING", "REPAIR", "TEST_READY") or
            (flow["phase"] == "VERIFYING" and action in ("complete", "ack", "observe")),
            "dispatch paused, verifying or stopped")
    if action in ("take", "receive"):
        job = take(ws, state, body, flow, event, at)
        if action == "receive":
            job["ack_at"] = at
        return job, job["until"]
    require(event.get("lease"), "a current role lease is required")
    job = matching(flow, event, at)
    require(flow["phase"] != "VERIFYING" or job["kind"] == "review", "only a concurrent review may finish")
    if action in ("observe", "dispatch"):
        transport(flow, job, event)
    elif action == "ack":
        require(not job["ack_at"], "message already acknowledged, replay the original event")
        require(not job["host"] or job["host"]["state"] == "completed",
                "unresolved host delivery, read back the exact turn or single CLI invocation")
        job["ack_at"] = at
    else:
        ensure_ack(job)
        if action == "complete":
            complete(body, flow, job, event, at)
        elif action == "submit":
            require(job["kind"] == "implementation" and job["slot"] == event["task"]
                    and job["message"] == event.get("message"), "wrong task or implementation message")
        else:
            require(action == "check" and job["kind"] == "qa" and flow["bus"]["plan"],
                    "QA lease and completed independent plan required")
    return job, job["until"]


def control(flow, event, at):
    """Handle additional leases during the original recover and stop transitions."""
    state = flow["bus"]
    require(event["session"] == state["lead_session"], "use the initiating lead session")
    if event["action"] == "stop":
        from .loop import inactive
        require(not inactive(flow), "nothing active to stop")
        held = active(flow) + ([flow["verification"]] if flow.get("verification") else [])
        for job in held:
            notice(flow, "REVOKED", job, at, "stop")
        state["jobs"].clear()
        reconcile = any(unresolved(job) for job in held)
        flow.update(phase="STOPPED", reason=event["reason"], leases={}, verification=None,
                    next_step="reconcile unresolved host before a new version" if reconcile else "review")
        if reconcile:
            state["route"] = "environment"
        return True
    if event["action"] == "recover":
        if not event.get("task") and flow["verification"] and event["lease"] == flow["verification"]["id"]:
            notice(flow, "EXPIRED", flow["verification"], at, "verification")
            if state.get("rejection"):
                require(instant(at) >= instant(flow["verification"]["until"]), "verification lease active")
                flow.update(verification=None, phase="TEST_READY")
                reject_review(flow, at)
                return True
            return False
        job = assignment(flow, event["lease"])
        require(instant(at) >= instant(job["until"]) and
                (event.get("task") == (job["slot"] if job["kind"] == "implementation" else None)),
                "expired lease and matching task required")
        notice(flow, "EXPIRED", job, at, "recovery")
        remove(flow, job)
        if not quarantine(flow, job, at):
            flow.update(reason=event["reason"], next_step="inspect old host before fresh assignment")
        return True
    return False
