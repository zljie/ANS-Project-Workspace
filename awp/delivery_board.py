"""Project the existing contract, local relay and actual checks. No second status database."""
from __future__ import annotations

from . import bus
from .coordination import collision, instant
from .storage import digest, require


def elapsed(start, stop):
    return max(0, round((instant(stop) - instant(start)).total_seconds() * 1000))


def inbox(ws, state, body, actor=None):
    flow, aligned, stamp = state["loop"], state["alignment"], state["generated_at"]
    intent = body["intent"]
    lead, owner = intent["actors"]["lead"], ws.project["owner"]
    roles = bus.roles(intent)
    require(not actor or actor in roles or actor == owner, "unknown project identity")
    registry = flow.get("bus", {})
    active = bus.active(flow) if registry else []
    if flow.get("verification"):
        active.append(flow["verification"])
    offered, notices = flow["outbox"], []

    def notify(kind, recipient, key, **details):
        if actor is None or recipient == actor:
            message = digest([flow["version"], kind, recipient, key])
            notices.append(dict(kind=kind, actor=recipient, message=message, **details))

    if aligned["status"] == "DRAFT":
        for row in intent["questions"]:
            if row["selected"] is None:
                recipient = lead if row["kind"] == "engineering" else owner
                notify("DECISION_NEEDED", recipient, row["decision"], decision=row["decision"],
                       question=row["question"], source=state["sources"][row["decision"]])
        if not aligned["open"]:
            notify("FREEZE_NEEDED", owner if aligned["approval"] == "owner" else lead, flow["version"],
                   contract=aligned["contract"])
    for job in active:
        if instant(stamp) >= instant(job["until"]):
            notify("LEASE_EXPIRED", lead, job["id"], lease=job["id"], worker=job["actor"])
    for entry in registry.get("notices", []):
        notify(entry["kind"], entry["actor"], entry["lease"], original=entry)
    category = registry.get("route")
    if category:
        recipient = {"design": intent["bus"]["product"], "approval": owner}.get(category, lead)
        notify("ACTION_REQUIRED", recipient, [category, registry["generation"]], category=category,
               reason=flow["reason"], next_step=flow["next_step"], rejection=registry.get("rejection"))
    if registry.get("failed"):
        for worker in intent["actors"]["developers"]:
            notify("ACCEPTANCE_FAILED", worker, registry["failed"], candidate=registry["failed"],
                   differences=flow["repair"], rejection=registry.get("rejection"))
    if registry.get("current"):
        notify("CANDIDATE_SUBMITTED", lead, registry["current"], candidate=registry["current"])
    if state["delivery"]["qualified"]:
        notify("OWNER_REVIEW", owner, registry["current"], candidate=registry["current"])
    return dict(schema="awp-inbox/1", project=ws.project["id"], version=aligned["version"], roles=roles,
                owner=owner, revision=flow["revision"], phase=flow["phase"], contract=aligned["contract"],
                candidate=registry.get("current"), attention=flow["attention"], next_step=flow["next_step"],
                notifications=notices, outbox=[r for r in offered if actor is None or r["actor"] == actor],
                active=[j for j in active if actor is None or j["actor"] == actor])


def history(state, ledger):
    """Timing is from received events and observed eligibility. Never infer CPU or model execution time."""
    flow = state["loop"]
    if "bus" not in flow:
        return []
    jobs = {}
    for row in ledger:
        snapshot, ack = row["state"], row["receipt"]
        leases = bus.active(snapshot) + ([snapshot["verification"]] if snapshot["verification"] else [])
        active = set()
        for job in leases:
            lease = job["id"]
            active.add(lease)
            jobs[lease] = dict(lease=lease, **{k: job[k] for k in ("actor", "role", "session", "kind", "slot", "message",
                               "candidate", "queued_at", "claimed_at", "until", "ack_at", "resources", "host")},
                               wait_ms=elapsed(job["queued_at"], job["claimed_at"]), finished_at=None)
        for key, item in jobs.items():
            if not item["finished_at"] and key not in active:
                item.update(finished_at=ack["received_at"], end_event=ack["event"], receipt=digest(row),
                            evidence=ack.get("evidence") if ack["lease"] == key else None)
                if row["request"]["action"] == "complete" and row["request"]["lease"] == key:
                    item.update(finding=row["request"]["finding"], result=row["request"]["result"])
    for job in jobs.values():
        end = job["finished_at"] or state["generated_at"]
        job["lease_ms"] = elapsed(job["claimed_at"], end)
        job["acknowledged_ms"] = elapsed(job["ack_at"], end) if job["ack_at"] else None
    return list(jobs.values())


def waiting(state, intent, messages):
    """Explain absent implementation offers. Only the actual outbox is claimable."""
    from .loop import requested, WORKING
    flow = state["loop"]
    if flow["phase"] not in WORKING or flow["attention"]:
        return []
    offered = {o["task"] for o in messages["outbox"]}
    held = messages["active"]
    limits = intent["limits"]
    result = []
    for spec in intent["slices"]:
        key = spec["task"]
        if key in flow["submitted"] or key in flow["leases"] or key in offered:
            continue
        task = state["records"]["task"][key]
        needs = requested(task, spec)
        if key in intent["bus"]["heavy"]:
            needs.append("heavy:local")
        dependencies = sorted(set(spec["depends"]) - flow["submitted"].keys())
        conflicts = []
        for job in held:
            busy = [r for r in needs if any(collision(r, a) for a in job["resources"])]
            if (intent.get("semantics") and job["kind"] == "implementation" and
                    state["records"]["task"][job["slot"]]["repo"] == task["repo"]):
                busy.append("index:" + task["repo"])
            if busy:
                conflicts.append(dict(lease=job["id"], actor=job["actor"], resources=busy, until=job["until"]))
        limits_hit = []
        if flow["dispatches"] >= limits["dispatches"]:
            limits_hit.append("dispatches")
        if len(held) >= limits["workers"]:
            limits_hit.append("workers")
        if set(intent["actors"]["developers"]) <= {job["actor"] for job in held}:
            limits_hit.append("developers")
        result.append(dict(task=key, dependencies=dependencies, conflicts=conflicts, limits=limits_hit))
    return result


def progress(ws, state, body, ledger):
    flow, alignment, delivery = state["loop"], state["alignment"], state["delivery"]
    registry = flow.get("bus", {})
    messages = inbox(ws, state, body)
    candidate = registry.get("current")
    observed = {o["case"]: o for o in delivery.get("cases", [])}
    stale = bool((set(flow["attention"]) - {"EVIDENCE_MISSING", "LEASE_EXPIRED"}) or alignment["status"] in ("DRIFT", "UNVERIFIED")
                 or delivery["independent"] == "STALE")
    semantic = delivery.get("semantic", {})
    cases, grouped = [], {}
    for r in body["trace"]:
        key = r["case"]
        row = observed.get(key, {})
        if stale:
            result = "stale"
        elif not row:
            result = "unknown" if key in delivery.get("missing_cases", []) else "not_run"
        else:
            result = {"PASS": "valid", "FAIL": "fail"}.get(row["result"], "unknown")
            if semantic.get("result") in ("FAIL", "UNKNOWN"):
                applicable = [c for c in semantic["checks"] if c.get("case") == key]
                if any(c["result"] == "FAIL" for c in applicable):
                    result = "fail"
                elif result == "valid" and (not applicable or any(c["result"] == "UNKNOWN" for c in applicable)
                                            or any(x["result"] != "PASS" for x in semantic["executions"])):
                    result = "unknown"
        # Once rejected, a passing observation is historical even if the integration has not changed yet.
        if not candidate and registry.get("failed") and result == "valid":
            result = "stale"
        env = ws.envs.get(r["environment"], {})
        case = dict(story=r["story"], ac=r["ac"], case=key, task=r["task"], candidate=candidate,
                    rejected=registry.get("failed"), environment=r["environment"], data_version=env.get("data_version"),
                    status=result, difference=row.get("difference"), evidence=row.get("evidence"),
                    observation=row.get("observation"))
        cases.append(case)
        grouped.setdefault((r["story"], r["ac"]), []).append(case)
    criteria = []
    for (story, ac), items in grouped.items():
        status = next(k for k in ("fail", "unknown", "stale", "not_run", "valid")
                      if any(c["status"] == k for c in items))
        criteria.append(dict(story=story, ac=ac, status=status, cases=[c["case"] for c in items]))
    reads = [r for o in observed.values() for r in o.get("readbacks", [])]
    expected = sum("readback" in a for a in body["intent"]["bus"]["assets"])
    milestones = dict(saved="NOT_RUN", readback="NOT_RUN", independent_verified=delivery["independent"],
                      candidate="READY" if delivery["qualified"] else "WITHHELD",
                      owner_accepted=delivery["owner_acceptance"], released=delivery["deployment"])
    if not expected:
        milestones.update(saved="N/A", readback="N/A")
    elif stale:
        milestones.update(saved="STALE", readback="STALE")
    elif reads:
        milestones.update(saved="FAIL" if any(r["disk"].get("saved") == "MISSING" for r in reads) else
                          "PASS" if len(reads) == expected and all(x["saved"] for x in reads) else "UNKNOWN",
                          readback="FAIL" if any(x["result"] == "FAIL" for x in reads) else
                          "PASS" if len(reads) == expected and all(x["result"] == "PASS" for x in reads) else "UNKNOWN")
    elif delivery.get("missing"):
        milestones.update(saved="UNKNOWN", readback="UNKNOWN")
    valid = sum(c["status"] == "valid" for c in criteria) if candidate else 0
    return dict(schema="awp-delivery-board/1", goal=body["intent"]["goal"], version=flow["version"],
                candidate=candidate, last_rejected=registry.get("failed"), risk=body["intent"]["bus"]["risk"],
                stages=milestones, valid_ac=valid, total_ac=len(criteria), criteria=criteria, cases=cases,
                decisions=[dict(id=k, source=state["sources"].get(k)) for k in body["material_decisions"]],
                route=registry.get("route"), review=delivery["review"], rejection=registry.get("rejection"),
                reason=delivery.get("reason") or flow["reason"],
                independent_observations=delivery.get("observations", []), readbacks=reads,
                observed_candidate=(candidate or registry.get("failed")) if observed else None,
                external_reports=[r for r in state["receipts"] if r.get("goal") == body["intent"]["goal"]],
                assignments=history(state, ledger), inbox=messages, waiting=waiting(state, body["intent"], messages),
                budget=dict(limits=body["intent"]["limits"], dispatches=flow["dispatches"],
                            attempts=flow["attempts"], deadline=flow.get("deadline")),
                scope="Observed relay timing. Declared identities and tool results do not grant approval or OS isolation.")


def render(board):
    messages = board["inbox"]
    lines = [f"智能体协作总线 · {messages['phase']}  业务 AC {board['valid_ac']}/{board['total_ac']}",
             "交付候选  " + (board["candidate"] or "—"),
             "  ".join(k + "=" + v for k, v in board["stages"].items())]
    for row in board["cases"]:
        lines.append(f"{row['story']} / {row['ac']} / {row['case']}  {row['status']}  "
                     f"{row['environment']}@{row['data_version']}  {row['evidence'] or '—'}")
    for job in board["assignments"]:
        host = (job["host"] or {}).get("state", "NOT_RUN")
        lines.append(f"{job['role']} · {job['actor']}@{job['session']}  {job['slot']}  "
                     f"等待 {job['wait_ms']} ms  租约 {job['lease_ms']} ms  宿主 {host}  "
                     f"{'结束' if job['finished_at'] else job['until']}")
    for item in board["external_reports"]:
        lines.append(f"外部声明  {item['kind']}  {item['reported']}  {item['currency']}  {item['id']}")
    for job in messages["outbox"]:
        lines.append(f"待领取  {job['actor']}  {job['kind']}  {job['task'] or '—'}  {job['message']}")
    for item in board["waiting"]:
        reasons = item["limits"] + item["dependencies"]
        for held in item["conflicts"]:
            reasons.append(", ".join(held["resources"]) + " @ " + held["actor"] + " · " + held["until"])
        lines.append(f"等待  {item['task']}  " + " / ".join(reasons))
    for issue in messages["notifications"]:
        lines.append(f"通知  {issue['actor']}  {issue['kind']}")
    if messages["attention"] or board["reason"]:
        lines.append("核对  " + " · ".join(messages["attention"] or [board["reason"]]))
    lines.append("下一步  " + messages["next_step"])
    return lines
