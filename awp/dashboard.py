"""Pure projection. No state cache, approvals, scheduling or delivery claims."""

from __future__ import annotations


def board(state, engineering=False):
    from .quality import projection

    gates = state.get("quality") or projection(state, "UNVERIFIED", "1.0 requires an explicit migration")
    work, pending = [], []
    for key, task in state["records"]["task"].items():
        health = state["coordination"].get(key, {})
        event = health.get("event", {})
        step = event.get("action", "unassigned")
        if step in ("wait", "pause", "handoff") or health.get("expired") or task["blockers"]:
            pending.append(key)
        work.append({
            "task": key, "story": task["story"], "role": task["role"], "status": task["status"],
            "action": step, "actor": event.get("actor"), "session": event.get("session"),
            "revision": event.get("revision", 0), "resources": event.get("resources", []),
            "next": event.get("next_step", task["next_step"]), "blockers": task["blockers"],
            "conflicts": health.get("conflicts", []), "expired": health.get("expired", False),
            "drift": health.get("drift", False), "source": state["sources"][key],
            "fixture": state["results"][key],
        })
    technical = gates["qualified"] and not pending and state["ready"]
    delivery = state.get("delivery")
    use_delivery = delivery is not None and not engineering
    return {
        **({"delivery_board": state["delivery_board"]} if state.get("delivery_board") else {}),
        "scope": "integration candidate" if use_delivery else "engineering only",
        "engineering_qualified": technical,
        "alignment": state.get("alignment"), "loop": state.get("loop"), "delivery": delivery,
        "project": state["project"], "baseline": state["baseline"], "commits": state["candidate"]["commits"],
        "generated_at": state["generated_at"], "prerequisites": state["ready"],
        "qualified": technical and (not use_delivery or delivery["qualified"]), "pending": pending,
        "goals": [{"id": key, "title": item["title"], "source": state["sources"][key],
                   "verified": sum(x["verified"] for x in gates["criteria"] if x["goal"] == key),
                   "total": len(item["criteria"])} for key, item in state["records"]["goal"].items()],
        "quality": gates, "work": work, "risks": list(state["records"]["risk"].values()),
        "facts": state["facts"], "errors": state["errors"], "gaps": state["gaps"],
        "review": state["wiki"]["review"], "authority": state["authority"],
    }


def render(data):
    q, facts = data["quality"], data["facts"]
    lines = [
        f"{data['project']['name']}  {q['verified']}/{q['total']} conditions verified  "
        + (("INTEGRATION CANDIDATE" if data["scope"] == "integration candidate" else "ENGINEERING READY")
           if data["qualified"] else "REVIEW REQUIRED"),
        "Baseline " + data["baseline"],
        "  ".join(f"{repo}@{rev}" for repo, rev in data["commits"].items()),
        "  ".join(f"{key}={result}" for key, result in q["checks"].items()),
    ]
    if data.get("delivery_board"):
        from .delivery_board import render as render_delivery
        lines.extend(render_delivery(data["delivery_board"]))
    if data["delivery"]:
        lines.append("Gate " + data["scope"] + "  |  " + data["delivery"]["status"]
                     + "  |  loop " + data["loop"]["phase"])
    if data["delivery"] and data["delivery"].get("semantic"):
        semantic = data["delivery"]["semantic"]
        lines.append("Semantic " + semantic["result"] + "  " + semantic["rules"])
    if q["receipt"]:
        lines.append("Quality receipt " + q["receipt"]["id"])
    lines += [f"{row['id']}  {row['title']}  {row['verified']}/{row['total']}" for row in data["goals"]]
    for task, method in q.get("methods", {}).items():
        lines.append(f"{task}  {', '.join(method['assets'])}  {method['observed_case_count']} observed cases  "
                     + method["verification"])
    for row in q["criteria"]:
        marker = "[x]" if row["verified"] else "[ ]"
        lines.append(f"{marker} {row['goal']} / {row['gsc']}  {row['expected']}")
        lines.extend("    " + issue for issue in row["reasons"])
    for task in data["work"]:
        owner = (task["actor"] or "-") + "@" + (task["session"] or "-")
        flags = [k.upper() for k in ("expired", "drift") if task[k]]
        lines += [f"{task['task']} {task['role']}  {task['action']} r{task['revision']}  {owner}  "
                  + ", ".join(task["resources"]) + "  " + " ".join(flags),
                  "    Next  " + task["next"]]
        lines.extend("    Blocked  " + s for s in task["blockers"])
        lines.extend(f"    Waiting  {c['task']}  {c['actor']}  {c['resources']}" for c in task["conflicts"])
    lines.extend(f"RISK  {r['title']}  {r['mitigation']}" for r in data["risks"])
    for label, issues in (("ERROR", data["errors"]), ("GAP", data["gaps"]),
                          ("REVIEW", data["review"]), ("CHECK", q["reasons"])):
        lines.extend(f"{label}  {reason}" for reason in issues)
    lines.append("  ".join(f"{k}={facts[k]}" for k in ("tested", "deployed", "business_acceptance")))
    lines.append(q["scope"])
    return "\n".join(lines)
