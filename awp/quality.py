"""Local, reproducible engineering gates. Never create release or business receipts."""

from __future__ import annotations

import hmac
import subprocess
from types import SimpleNamespace

from . import evidence, skills, web
from .contracts import validate
from .project import Workspace
from .storage import Problem, digest, load, locked, now, require, sha, read_bytes, write
from .transactions import writable
from .verify import check_ready, verify


def history(ws):
    root = ws.module("evidence", "checks")
    if not root.exists():
        return []
    require(root.is_dir(), "invalid checks directory")
    entries, previous = [], None
    for n, path in enumerate(sorted(root.iterdir()), 1):
        require(not path.is_symlink(), "unsafe quality receipt")
        raw = read_bytes(path)
        ref = sha(raw)
        item = validate("quality-run", load(path))
        require(path.name == f"{n:06d}-{ref}.json" and ref == digest(item)
                and item["project"] == ws.project["id"] and item["previous"] == previous,
                "broken quality chain")
        body = {k: v for k, v in item.items() if k != "proof"}
        seal = evidence.proof(ws, "assure:" + digest(body))
        local = bool(seal and hmac.compare_digest(seal, item["proof"]))
        available = evidence.filename(ws, "raw", item["raw"]).is_file()
        if available:
            evidence.read(ws, "raw", item["raw"])
        entries.append({**body, "id": ref, "verified": local and available})
        previous = ref
    return entries


def publish(ws, state, payload, images, prior):
    items = history(ws)
    require((items[-1]["id"] if items else None) == prior, "another assurance finished, rerun")
    for key, data in images.items():
        require(sha(data) == key, "image digest mismatch")
        ws.protect_raw(key + ".png")
        write(ws.module("evidence", "raw/" + key + ".png"), data, reuse=True)
    ws.protect_raw(digest(payload) + ".json")
    ref = evidence.store(ws, "raw", payload)
    body = {"schema": "awp-quality-run/1", "project": ws.project["id"], "at": now(),
            "previous": prior, "baseline": state["baseline"], "raw": ref}
    item = validate("quality-run", {**body, "proof": evidence.proof(ws, "assure:" + digest(body), create=True)})
    write(ws.module("evidence", f"checks/{len(items)+1:06d}-{digest(item)}.json"), item)


def projection(state, status, reason, entry=None):
    rows = [{"goal": x["goal"], "gsc": x["gsc"], "expected": x["expected"], "verified": False,
             "reasons": [reason] if reason else [], "probes": []} for x in state["coverage"]]
    return {
        "status": status, "qualified": False, "verified": 0, "total": len(rows),
        "criteria": rows, "reasons": [reason] if reason else [],
        "receipt": entry, "checks": {k: "UNVERIFIED" for k in ("skill", "business", "ui", "security", "regression")},
        "scope": "locally replayed engineering checks only, visual judgment and Owner acceptance separate",
    }


def eligible(ws, state, payload, out):
    tests = {}
    out["methods"] = {}
    latest = {r["task"]: r for r in state["evidence"]}
    tasks = state["records"]["task"]
    for key, task in tasks.items():
        row = latest.get(key)
        if (not row or row["id"] != payload["verifications"].get(key)
                or row["currency"] != "CURRENT" or row["result"] != "PASS"
                or state["results"][key] != "PASS" or task["blockers"]):
            out["reasons"].append(key + ": no matching current passing verification, repeat assure")
            continue
        raw = evidence.read(ws, "raw", row["raw"])
        cases = skills.audit(row, raw)
        if not cases:
            out["reasons"].append(key + ": no current method execution with observable assertions")
            continue
        step = raw["skill_execution"]
        out["methods"][key] = {
            "assets": dict(step["methods"]), "verification": row["id"], "raw": row["raw"],
            "browser_binding": step.get("browser_binding"),
            "execution": ["bound native verify", "current input recheck", "assertion replay"],
            "observed_case_count": len(cases),
        }
        tests[key] = cases
    return tests


def browser_checks(ws, state, policy, payload, out):
    bound = {item["repo"]: item["plan"] for item in policy["web"]}
    required = set(payload["scan"]["web"]) | set(bound)
    flows = {}
    out["browser"] = {}
    for repo in sorted(required):
        report = payload["browser"].get(repo)
        seen = web.audit(ws, state, repo, bound[repo], report) if repo in bound else set()
        if not seen:
            out["reasons"].append(f"{repo}: missing or incomplete web replay, check plan, assertions and screenshots")
        flows[repo] = seen
        out["browser"][repo] = {
            "journeys": sorted(seen), "errors": report.get("errors", []) if report else ["unbound browser plan"],
            "version": report.get("browser") if report else None,
            "playwright": report.get("playwright") if report else None,
            "observations": [
                {k: row[k] for k in ("id", "width", "height", "actions", "complete", "before", "after") if k in row}
                for row in report.get("observations", [])
            ] if report else [],
        }
    return flows


def credit_methods(out, tasks, tests, flows, policy):
    """A frontend binding never grants credit without the same run's audited images and actions."""
    complete = bool(tasks and tests.keys() == tasks.keys())
    for key, method in out["methods"].items():
        task = tasks[key]
        if task["role"] != "developer_agent" or task["repo"] not in flows:
            continue
        expected = skills.METHODS[task["role"]]["frontend-engineering"]
        requested = {p["ac"]: set(p["journeys"]) for p in policy["probes"] if p["task"] == key}
        observed = flows[task["repo"]]
        if (not all(requested.get(ac) and requested[ac] <= observed for ac in task["ac"])
                or method["browser_binding"] != expected):
            out["reasons"].append(key + ": frontend method lacks complete browser evidence")
            complete = False
            continue
        method["assets"]["frontend-engineering"] = expected
        method["execution"].append("audited browser actions, assertions and screenshots at both sizes")
        method["browser_evidence"] = out["receipt"]["raw"]
        method["journeys"] = sorted(set.union(*requested.values()))
    return complete


def measures(state, out, policy, tests, flows):
    by_ref = {(p["task"], p["ac"]): p for p in policy["probes"]}
    web_ok = all(flows.values())
    business_ok = True
    for source, row in zip(state["coverage"], out["criteria"]):
        if not source["links"]:
            row["reasons"].append("missing Story or acceptance criterion")
        for link in source["links"]:
            if not link["tasks"]:
                row["reasons"].append(link["story"] + " / " + link["ac"] + ": no linked task")
            for key in link["tasks"]:
                repo = state["records"]["task"][key]["repo"]
                probe = by_ref.get((key, link["ac"]))
                label = key + " / " + link["ac"]
                if not probe:
                    row["reasons"].append(label + ": missing named positive and negative cases")
                    business_ok = False
                    if repo in flows:
                        web_ok = False
                    continue
                absent = sorted({probe["positive"], probe["negative"]} - tests.get(key, set()))
                if absent:
                    row["reasons"].append(label + ": missing observed assertions " + ", ".join(absent))
                    business_ok = False
                requested = set(probe["journeys"])
                if (repo in flows and not requested) or requested - flows.get(repo, set()):
                    row["reasons"].append(label + ": no matching browser path at both sizes")
                    web_ok = False
                row["probes"].append({**probe, "missing_cases": absent})
        if source["result"] != "PASS":
            row["reasons"].append("fixture result " + source["result"])
            business_ok = False
        if not source["links"] or any(not x["tasks"] for x in source["links"]):
            business_ok = False
    return business_ok, web_ok



def evaluate(ws, state):
    items = history(ws)
    last = items[-1] if items else None
    policy = state.get("quality_contract")
    if not policy:
        return projection(state, "UNVERIFIED", "set Project-Control/quality.json with named checks", last)
    if not last or not last["verified"]:
        return projection(state, "UNVERIFIED", "no locally verifiable quality receipt, run assure", last)
    if state["baseline"] != last["baseline"]:
        return projection(state, "STALE", "candidate changed, repeat assure", last)
    if not state["ready"]:
        return projection(state, "BLOCKED", "resolve local prerequisite or integrity gaps", last)
    data = evidence.read(ws, "raw", last["raw"])
    out = projection(state, "BLOCKED", None, last)
    tasks = state["records"]["task"]
    tests = eligible(ws, state, data, out)
    flows = browser_checks(ws, state, policy, data, out)
    skill_ok = credit_methods(out, tasks, tests, flows, policy)
    business_ok, web_ok = measures(state, out, policy, tests, flows)
    secured = set()
    missing = []
    for item in policy["security"]:
        if item["test"] in tests.get(item["task"], set()):
            secured.add(tasks[item["task"]]["repo"])
        else:
            missing.append(item)
    unbound = sorted(set(state["candidate"]["commits"]) - secured)
    scan = data["scan"]
    out["security"] = {"scan": scan, "missing": missing, "unbound": unbound}
    secure = bool(not unbound and not missing and not scan["risks"] and scan["checked"])
    if not secure:
        out["reasons"].append("security: review committed sources and require a passing named guard per repository")
    regression = bool(tasks and all(v == "PASS" for v in state["results"].values())
                      and all(not t["blockers"] for t in tasks.values())
                      and {r["task"]: r["id"] for r in state["evidence"] if r["task"] in tasks}
                          == data["verifications"])
    out["checks"] = {
        "skill": "PASS" if skill_ok else "BLOCKED",
        "business": "PASS" if business_ok and out["total"] else "BLOCKED",
        "ui": ("PASS" if web_ok else "BLOCKED") if flows or not web_ok else "NOT_APPLICABLE",
        "security": "PASS" if secure else "BLOCKED",
        "regression": "PASS" if regression else "BLOCKED",
    }
    for row in out["criteria"]:
        if not secure:
            row["reasons"].append("project security gate unresolved")
        row["verified"] = not row["reasons"]
    out["verified"] = sum(x["verified"] for x in out["criteria"])
    out["qualified"] = (out["total"] > 0 and out["verified"] == out["total"]
                        and "BLOCKED" not in out["checks"].values())
    if out["qualified"]:
        out["status"] = "PASS"
    return out


def assure(root, args):
    from .view import project_view
    with locked(root, shared=True):
        ws = Workspace(root)
        writable(ws)
        state = project_view(ws)
        require(not state["errors"], " | ".join(state["errors"]))
        require(getattr(args, "expected_baseline", state["baseline"]) == state["baseline"],
                "candidate changed before quality checks")
        policy = state.get("quality_contract")
        require(policy and state["records"]["task"], "define named checks in Control and at least one Task")
        initial = state["quality"]["receipt"]
        prior = initial["id"] if initial else None
        # Missing private material from a clone may be repaired by a fresh verification.
        from .view import inspect
        clean = inspect(ws)
        for key in state["records"]["task"]:
            check_ready(clean, key)
        require(len({t["env"] for t in state["records"]["task"].values()}) == 1,
                "assurance requires a single fixture environment")
    scan = web.inspect_sources(ws, state)
    checks = {}
    for key, task in state["records"]["task"].items():
        runner = args.runner or ("unittest" if all(x.endswith(".py") for x in task["tests"]) else "node")
        row = verify(root, SimpleNamespace(task=key, runner=runner, assurance=True, baseline=state["baseline"]))
        checks[key] = row["id"]
    reports, images = {}, {}
    for item in policy["web"]:
        repo = item["repo"]
        try:
            result, files = web.run(ws, state, repo, item["plan"], args)
            images.update(files)
        except (Problem, OSError, subprocess.SubprocessError) as exc:
            result = {"errors": [str(exc) if isinstance(exc, Problem) else "web execution unavailable"]}
        reports[repo] = result
    payload = {"verifications": checks, "browser": reports, "scan": scan}
    with locked(root):
        current = Workspace(root)
        writable(current)
        after = project_view(current)
        require(not after["errors"] and after["baseline"] == state["baseline"]
                and not any(x["dirty"] or x["unchecked_paths"] for x in after["repositories"].values()),
                "candidate changed during assurance, review files and rerun")
        observed = {r["task"]: r["id"] for r in after["evidence"] if r["task"] in checks}
        require(observed == checks, "a concurrent verification superseded this run, recheck the candidate")
        publish(current, after, payload, images, prior)
        return evaluate(current, after)
