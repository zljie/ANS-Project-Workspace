"""Fresh business journeys and a read-only delivery projection, separate from technical assurance."""
from __future__ import annotations

import hmac
import json
import os
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from . import alignment, bus, candidates, evidence, quality, relay, web, semantic_rules, semantics
from .coordination import instant
from .git import blob, environment, snapshot
from .storage import (Problem, decode, digest, encode, load, now, read_bytes, require, safe, sha, timeout, write)
from .verify import checkout


def read_artifact(data, path):
    """Read actual isolated output at the contracted relative path, outside the application."""
    require(data.resolve() == data and data.is_dir(), "isolated data directory moved")
    file = safe(data, path)
    if not file.exists():
        return "MISSING"
    require(file.resolve() == file and file.lstat().st_nlink == 1, "expected independent output file")
    return sha(read_bytes(file, limit=1_000_000))


def dispatch_json(ws, state, repo, case, until, *, semantic=False, assets=()):
    """Every action starts a fresh local program. Only its isolated data directory survives."""
    root = ws.location(ws.repos[repo])
    commit = state["candidate"]["commits"][repo]
    with tempfile.TemporaryDirectory(prefix="awp-journey-") as name:
        temp = Path(name).resolve()
        code, data = temp / "code", temp / "state"
        checkout(root, commit, code)
        data.mkdir()
        entry = safe(code, case["entry"])
        require(entry.is_file(), "JSON fixture entry missing")
        command = ["python3", "-I", "-B"] if case["driver"] == "python-json" else ["node"]
        env = dict(environment(), HOME=str(temp), TMPDIR=str(temp), PYTHONNOUSERSITE="1", PYTHONUTF8="1")
        observations, files = [], {a["id"]: {"path": a["path"]} for a in assets}
        for index, step in enumerate(case["steps"], 1):
            for a in assets:
                if index == a["readback"]:
                    files[a["id"]]["before"] = read_artifact(data, a["path"])
            remaining = (instant(until) - datetime.now(timezone.utc)).total_seconds()
            require(remaining > 0, "test time budget exhausted")
            proc = subprocess.run([*command, str(entry)], cwd=data, env=env, input=encode(step["send"]),
                                  timeout=timeout(min(10, remaining)), capture_output=True, check=False)
            for a in assets:
                if index in (1, a["readback"]):
                    files[a["id"]]["saved" if index == 1 else "after"] = read_artifact(data, a["path"])
            require(len(proc.stdout) <= 4096 and len(proc.stderr) <= 4096
                    and not evidence.SECRET.search((proc.stdout + proc.stderr).decode(errors="replace")),
                    "sensitive or oversized fixture output")
            try:
                result = decode(proc.stdout, "JSON fixture response") if proc.returncode == 0 else None
            except Problem:
                if not semantic:
                    raise
                observations.append(dict(send=digest(step["send"]), exit=proc.returncode, actual=None,
                                         invalid_output=sha(proc.stdout), stderr=sha(proc.stderr)))
                break
            observations.append(dict(send=digest(step["send"]), exit=proc.returncode, actual=result,
                                     stderr=sha(proc.stderr)))
            if proc.returncode or result != step["expect"]:
                break
        for asset in assets:
            files[asset["id"]]["final"] = read_artifact(data, asset["path"])
        after = snapshot(code)
        require(after["commit"] == commit and not after["dirty"] and not after["unchecked_paths"],
                "fixture modified its checkout")
        return dict(driver=case["driver"], entry=sha(read_bytes(entry)), observations=observations,
                    **({"artifacts": files} if files else {}))


def run(ws, state, body, event, flow, args):
    """Replay the application independently. A bus candidate already pins its self-test receipt."""
    v = flow["verification"]
    started = time.monotonic()
    options = SimpleNamespace(playwright=args.playwright, browser_cache=args.browser_cache,
                              runner=None, expected_baseline=state["baseline"], until=v["until"])
    cases = body["intent"]["cases"]
    extra = {}
    if "bus" in flow:
        candidate = candidates.current(ws, state, body, flow)
        require(candidate["quality"] == state["quality"]["receipt"]["id"], "integration assurance changed")
        result = state["quality"]
        cases = candidates.expected_cases(body, candidate)
        extra.update(candidate=v["candidate"], selection=v["selection"])
    else:
        result = quality.assure(ws.root, options)
    options.observations = True
    images, browser, commands = {}, {}, {}
    for case in cases:
        if extra and case["id"] not in extra["selection"]:
            continue
        require(instant(now()) < instant(v["until"]), "test lease expired")
        repo = state["records"]["task"][case["task"]]["repo"]
        if case["driver"] == "browser":
            if repo not in browser:
                observed, files = web.run(ws, state, repo, case["entry"], options)
                browser[repo] = observed
                images.update(files)
        else:
            targets = [a for a in body["intent"].get("bus", {}).get("assets", [])
                       if a["case"] == case["id"] and "readback" in a]
            commands[case["id"]] = dispatch_json(ws, state, repo, case, v["until"],
                                                 semantic=bool(body.get("semantic")), assets=targets)
    return dict(images=images, payload=dict(
        schema="awp-observations/1", event=digest(event), version=event["version"], baseline=state["baseline"],
        project=ws.project["id"], process=sha(os.urandom(32)), quality=result["receipt"]["id"],
        review_packet=v["review"], browser=browser, commands=commands, **extra,
        duration_ms=round(1000 * (time.monotonic() - started)),
    ))


def browser_result(ws, state, repo, case, raw):
    observed = raw["browser"][repo]
    journey = case["journey"]
    errors = [x for x in observed["errors"] if x.get("id") in (None, journey)]
    if errors:
        reason = ", ".join(f"{x.get('width', '?')}×{x.get('height', '?')} step {x.get('index', '?')} "
                           f"{x['reason']} {x.get('observed', '')}".strip() for x in errors)
        return "FAIL", reason, "replay " + case["entry"] + " / " + journey
    if journey not in web.audit(ws, state, repo, case["entry"], observed, only=journey):
        return "UNVERIFIED", "missing or stale browser observations", "repeat both viewports"
    summaries = []
    for item in observed["observations"]:
        if item["id"] == journey:
            values = [a.get("text", "sha256=" + a["hash"][:12]) for a in item["assertions"]]
            summaries.append(f"{item['width']}×{item['height']} · " + " / ".join(values))
    return "PASS", " | ".join(summaries), ""


def json_result(ws, state, repo, case, raw):
    data = raw["commands"][case["id"]]
    source = ws.location(ws.repos[repo])
    ref = state["candidate"]["commits"][repo]
    require(data["driver"] == case["driver"] and data["entry"] == sha(blob(source, ref, case["entry"])),
            "independent program changed")
    def compact(item):
        return json.dumps(item, ensure_ascii=False, sort_keys=True)[:360]
    rows = data["observations"]
    for i, (step, row) in enumerate(zip(case["steps"], rows), 1):
        require(digest(step["send"]) == row["send"], "case inputs do not match")
        if row["exit"] != 0 or row["actual"] != step["expect"]:
            return "FAIL", f"step {i}, exit {row['exit']}, {compact(row['actual'])}", "expected " + compact(step["expect"])
    require(len(rows) == len(case["steps"]), "missing independent steps")
    return "PASS", compact([r["actual"] for r in rows]), ""


def observations(ws, state, body, raw, ref):
    rows = []
    cases = body["intent"]["cases"]
    if body["intent"].get("bus"):
        cases = candidates.expected_cases(body, evidence.read(ws, candidates.KIND, raw["candidate"]))
        cases = [c for c in cases if c["id"] in raw["selection"]]
        require(cases and len(cases) == len(raw["selection"]), "wrong candidate case selection")
    for case in cases:
        repo = state["records"]["task"][case["task"]]["repo"]
        check = browser_result if case["driver"] == "browser" else json_result
        result, actual, difference = check(ws, state, repo, case, raw)
        if case["driver"] == "browser":
            observation = [{k: v for k, v in r.items() if k != "id"}
                           for r in raw["browser"][repo]["observations"] if r["id"] == case["journey"]]
        else:
            observation = raw["commands"][case["id"]]
        # Distinguish separate journeys in one envelope. A new case label isn't independent evidence.
        fingerprint = digest([raw["process"], repo, observation])
        if result == "PASS":
            require(not any(x["observation"] == fingerprint for x in rows), "duplicate independent observation")
        rows.append(dict(case=case["id"], task=case["task"], ac=case["ac"], driver=case["driver"], given=case["given"],
                         observation=fingerprint,
                         action=case["when"], expected=case["then"], actual=actual[:1200],
                         difference=difference, result=result, evidence=ref))
    if body["intent"].get("bus"):
        candidates.readbacks(ws, body, raw, rows)
    return rows


def verdict(rows):
    outcomes = {row["result"] for row in rows}
    if outcomes == {"PASS"}:
        return "PASS"
    return "FAIL" if "FAIL" in outcomes else "UNVERIFIED"


def feedback(state, rows, ref):
    details = [{k: row[k] for k in ("case", "expected", "actual", "difference", "evidence")}
               for row in rows if row["result"] != "PASS"]
    q = state["quality"]
    if not q["qualified"]:
        reasons = q["reasons"] + [r for x in q["criteria"] for r in x["reasons"]]
        details.append(dict(case="engineering", expected="all technical checks PASS",
                            actual=str(q["checks"]), difference=(" | ".join(reasons) or "inspect assure")[:1200],
                            evidence=ref))
    return details


def finish(ws, state, body, flow, event, outcome):
    flow["verification"] = None
    current = state["quality"]["receipt"]
    if "blocked" not in outcome and (not current or outcome["payload"]["quality"] != current["id"]):
        outcome = {"blocked": "assurance was superseded before delivery"}
    if "blocked" in outcome:
        flow.update(phase="BLOCKED", repair=[], reason=outcome["blocked"],
                    next_step="review host and inputs before replanning")
        return
    data = outcome["payload"]
    for key, image in outcome["images"].items():
        require(sha(image) == key, "independent screenshot mismatch")
        ws.protect_raw(key + ".png")
        write(ws.module("evidence", "raw/" + key + ".png"), image, reuse=True)
    require(len(encode(data)) <= 4_000_000, "independent observation exceeds size limit")
    ws.protect_raw(digest(data) + ".json")
    raw = evidence.store(ws, "raw", data)
    record = dict(schema="awp-independent/1", project=ws.project["id"], version=flow["version"],
                  baseline=state["baseline"], event=digest(event), attempt=flow["attempts"],
                  actor=event["actor"], session=event["session"], process=data["process"],
                  quality=data["quality"], raw=raw, at=now())
    if "bus" in flow:
        require(data["candidate"] == flow["bus"]["current"], "candidate changed during replay")
        record["candidate"] = data["candidate"]
    semantic = semantics.delivery_check(ws, state, body, flow, data, raw)
    if semantic:
        record["semantic"] = semantic
    record["proof"] = evidence.proof(ws, "independent:" + digest(record), create=True)
    ref = evidence.store(ws, "independent", record)
    require(ref not in flow["evidence"], "duplicate independent receipt")
    rows = observations(ws, state, body, data, ref)
    flow["evidence"].append(ref)
    flow["repair"] = feedback(state, rows, ref)
    if semantic:
        flow["repair"].extend(semantic_rules.differences(semantic, ref))
    if semantic and semantic["result"] in ("FAIL", "UNKNOWN"):
        flow.update(phase="BLOCKED", reason="semantic " + semantic["result"],
                    next_step="review observed facts, mappings and policy before another attempt")
    elif verdict(rows) == "PASS" and state["quality"]["qualified"]:
        flow.update(phase="CANDIDATE", reason="current independent journeys and technical checks passed",
                    next_step="review delivery differences and obtain any required Owner acceptance")
    elif verdict(rows) == "UNVERIFIED":
        flow.update(phase="BLOCKED", reason="independent evidence unavailable", next_step="inspect original files")
    else:
        affected = {x["task"] for x in rows if x["result"] != "PASS"}
        if not state["quality"]["qualified"]:
            # Technical regression can span repositories. Require a full resubmission.
            affected.update(flow["submitted"])
        else:
            while True:
                consumers = {s["task"] for s in body["intent"]["slices"] if affected.intersection(s["depends"])}
                if consumers <= affected:
                    break
                affected.update(consumers)
        retained = {k: v for k, v in flow["submitted"].items() if k not in affected}
        flow.update(phase="REPAIR", submitted=retained, reason="failed checks",
                    next_step="repair against the recorded expected result, resubmit, then retest")
    return semantic


def read_current(ws, state, body, flow, ref, ledger=None):
    receipt = evidence.read(ws, "independent", ref)
    seal = evidence.proof(ws, "independent:" + digest({k: v for k, v in receipt.items() if k != "proof"}))
    require(seal and hmac.compare_digest(seal, receipt["proof"]), "invalid independent proof")
    require(receipt["version"] == flow["version"] and receipt["baseline"] == state["baseline"]
            and receipt["actor"] in body["intent"]["actors"]["reviewers"]
            and receipt["session"].casefold() in flow["sessions"]
            and receipt["quality"] == state["quality"]["receipt"]["id"], "independent receipt no longer current")
    raw = evidence.read(ws, "raw", receipt["raw"])
    rows = ledger if ledger is not None else relay.ledger(ws, flow["version"])[0]
    matching = [row for row in rows if row["stage"] == "begin" and digest(row["request"]) == receipt["event"]]
    require(len(matching) == 1, "missing independent verification reservation")
    reservation = matching[0]["state"]
    lease = reservation["verification"]
    require(reservation["attempts"] == receipt["attempt"] and lease["review"] == raw["review_packet"]
            and all(lease[k] == receipt[k] for k in ("actor", "session", "baseline"))
            and any(row["stage"] == "finish" and row["request"] == matching[0]["request"]
                    and row["receipt"]["evidence"] == ref
                    and relay.timely(matching[0], row["receipt"]["received_at"]) for row in rows),
            "independent check not bound to its reserved review and completion")
    require(all(raw[k] == receipt[k] for k in ("event", "version", "baseline", "project", "process", "quality")),
            "independent observations do not match their receipt")
    if "bus" in flow:
        key = flow["bus"]["current"] or flow["bus"].get("failed")
        require(key and receipt.get("candidate") == raw.get("candidate") == lease["candidate"] == key
                and matching[0]["request"]["candidate"] == key and raw.get("selection") == lease["selection"]
                and ref in flow["bus"]["history"].get(key, []), "candidate, lease or cases differ")
    measured = observations(ws, state, body, raw, ref)
    semantic = semantics.delivery_check(ws, state, body, flow, raw, receipt["raw"])
    require(semantic == receipt.get("semantic") and any(
            row["stage"] == "finish" and row["receipt"]["evidence"] == ref
            and row["receipt"].get("semantic") == semantic for row in rows),
            "delivery semantic verification differs from the original receipts")
    return measured


def report(ws, state, ledger=None):
    aligned, flow = state["alignment"], state["loop"]
    technical = state["quality"]
    out = dict(status=aligned["status"], version=aligned["version"], qualified=False,
               goal=aligned.get("goal"), trace=aligned.get("trace", []), phase=flow["phase"],
               engineering=technical["status"], independent="NOT_RUN", cases=[], differences=[],
               candidate=None, evidence=None, owner_acceptance=state["facts"]["business_acceptance"],
               deployment=state["facts"]["deployed"], unit=state["facts"]["tested"],
               review="NOT_RUN", scope="authorized local fixture only, no merge, deployment or Owner sign-off")
    if aligned["status"] != "FROZEN":
        out["impact"] = aligned.get("impact", {})
        return out
    out.update(status=flow["phase"], reason=flow["reason"], attention=flow["attention"])
    if "bus" in flow:
        return aggregate(ws, state, alignment.current(ws)[0], flow, out, ledger)
    if not flow["evidence"]:
        return out
    body, _, _, _ = alignment.current(ws)
    ref = flow["evidence"][-1]
    out["evidence"] = ref
    if flow["attention"] or not technical["receipt"]:
        out.update(status="STALE", independent="STALE",
                   reason="review current inputs and refresh engineering evidence before replay")
        return out
    if not evidence.filename(ws, "independent", ref).is_file():
        out.update(status="UNVERIFIED", independent="UNVERIFIED", reason="missing independent receipt")
        return out
    record = evidence.read(ws, "independent", ref)
    if record["baseline"] != state["baseline"] or record["quality"] != technical["receipt"]["id"]:
        out.update(status="STALE", independent="STALE",
                   reason="independent receipt is for a different baseline or engineering check")
        return out
    if not evidence.filename(ws, "raw", record["raw"]).is_file():
        out.update(status="UNVERIFIED", independent="UNVERIFIED", reason="missing original observations")
        return out
    rows = read_current(ws, state, body, flow, ref)
    independent = verdict(rows)
    out.update(cases=rows, differences=feedback(state, rows, ref), independent=independent,
               quality_receipt=record["quality"], observation=record["raw"], reviewer=record["actor"],
               sources={"receipt": str(evidence.filename(ws, "independent", ref).relative_to(ws.root)),
                        "raw": str(evidence.filename(ws, "raw", record["raw"]).relative_to(ws.root))},
               evidence_level="local process and isolated checkout, host identity is declared")
    semantic = record.get("semantic")
    if semantic:
        out["semantic"] = semantic
        out["differences"].extend(semantic_rules.differences(semantic, ref))
    if (flow["phase"] == "CANDIDATE" and technical["qualified"] and independent == "PASS"
            and (not semantic or semantic["result"] in ("PASS", "N/A"))
            and state["ready"] and record["attempt"] == flow["attempts"]):
        out.update(qualified=True, candidate=state["candidate"])
    elif flow["phase"] == "CANDIDATE":
        out.update(status="UNVERIFIED", reason="one or more fresh observations unavailable")
    return out


def render(report):
    lines = [f"{report.get('goal') or '—'} · {report['status']}  " +
             ("可评审集成候选" if report["qualified"] else "未放行"),
             "契约  " + (report.get("version") or "—")]
    if report.get("reason"):
        lines.append("原因  " + report["reason"])
    if report.get("attention"):
        lines.append("需核对  " + " / ".join(report["attention"]))
    if report.get("engineering"):
        review_label = "风险复核" if "delivery_candidate" in report else "人工评审"
        lines.append(f"单任务 {report['unit']}  工程 {report['engineering']}  独立端到端 {report['independent']}  "
                     f"{review_label} {report['review']}  Owner 签收 {report['owner_acceptance']}  部署 {report['deployment']}")
    for case in report.get("cases", []):
        actual = case["actual"]
        if case["driver"] == "browser":
            # Keep raw DOM text in JSON. Present each viewport on its own line to the Owner.
            actual = "\n        ".join(" ".join(item.split()) for item in actual.split(" | "))
        lines.extend([f"{case['case']}  {case['task']} / {case['ac']}  [{case['result']}]",
                      f"  操作  {case['given']} → {case['action']}", "  预期  " + case["expected"],
                      "  实际  " + actual, "  差异  " + (case["difference"] or "无"),
                      "  观察  " + case["observation"]])
    if report.get("semantic"):
        lines.append("语义规则  " + report["semantic"]["rules"])
        for check in report["semantic"]["checks"]:
            lines.append(f"  {check['id']} v{check['version']}  {check['result']}  {check['relation']}  "
                         f"期望 {check['expected']}  实际 {check['actual']}")
    for issue in report.get("differences", []):
        if issue["case"] == "engineering":
            lines.append(f"工程差异  {issue['actual']} · {issue['difference']}")
    if report.get("delivery_candidate"):
        lines.append("交付候选  " + report["delivery_candidate"])
    if report.get("rejection"):
        lines.append("复核意见  " + report["rejection"]["finding"])
    for item in report.get("observations", []):
        lines.append(f"证据  {item['receipt']}  原始观察 {item['raw']}  {', '.join(item['cases'])}")
    if report.get("candidate"):
        for repo, commit in report["candidate"]["commits"].items():
            lines.append(f"候选  {repo} @ {commit}")
    for name in report.get("sources", {}).values():
        lines.append("证据  " + name)
    return "\n".join(lines)


def aggregate(ws, state, body, flow, out, ledger):
    """Join disjoint original observations only within a single frozen candidate and environment."""
    registry = flow["bus"]
    active = registry["current"]
    key = active or registry.get("failed")
    out.update(delivery_candidate=active, last_rejected=registry.get("failed"), observations=[],
               reviews=registry["reviews"], review="N/A" if not body["intent"]["bus"]["experts"] else "NOT_RUN")
    rejected = registry.get("rejection")
    if rejected:
        out["rejection"] = rejected
        if rejected["kind"] == "review":
            out["review"] = rejected["result"]
    if not key:
        return out
    policy = body["intent"]["bus"]
    if policy["experts"] and all(x["actor"] in registry["reviews"] for x in policy["experts"]):
        out["review"] = "PASS" if all(
            r["binding"] == key and r["result"] == "PASS" for r in registry["reviews"].values()) else "FAIL"
    technical = state["quality"]
    if set(flow["attention"]) - {"LEASE_EXPIRED"} or not technical["receipt"]:
        out.update(status="STALE", independent="STALE", reason="restore exact candidate, quality and environment")
        return out
    doc = evidence.read(ws, candidates.KIND, key)
    out.update(environment=doc["environment"], data_version=doc["data_version"], quality_receipt=doc["quality"])
    if doc["baseline"] != state["baseline"] or doc["quality"] != technical["receipt"]["id"]:
        out.update(status="STALE", independent="STALE", reason="candidate no longer matches its original checks")
        return out
    refs = registry["history"].get(key, [])
    if not refs:
        return out
    ledger = ledger if ledger is not None else relay.ledger(ws, flow["version"])[0]
    out["evidence"] = refs[-1]
    seen, missing, attempts = set(), [], []
    semantic = None
    for ref in refs:
        if not evidence.filename(ws, "independent", ref).is_file():
            missing.append(ref)
            continue
        record = evidence.read(ws, "independent", ref)
        if not evidence.filename(ws, "raw", record["raw"]).is_file():
            missing.append(ref)
            continue
        rows = read_current(ws, state, body, flow, ref, ledger)
        for row in rows:
            require(row["case"] not in seen, "repeated case for the same delivery candidate")
            seen.add(row["case"])
        out["cases"].extend(rows)
        out["differences"].extend(feedback(state, rows, ref))
        if len(refs) == 1:
            out.update(observation=record["raw"], reviewer=record["actor"])
        attempts.append(record["attempt"])
        raw = evidence.read(ws, "raw", record["raw"])
        out["observations"].append(dict(receipt=ref, raw=record["raw"], reviewer=record["actor"],
                                         duration_ms=raw["duration_ms"],
                                         cases=[row["case"] for row in rows]))
        semantic = record.get("semantic")
        if semantic:
            require(len(refs) == 1, "cannot splice semantic checks")
            out["semantic"] = semantic
            out["differences"].extend(semantic_rules.differences(semantic, ref))
    if missing:
        requests = {row["receipt"]["request"] for row in ledger
                    if row["stage"] == "finish" and row["receipt"]["evidence"] in missing}
        selected = {case for row in ledger if row["stage"] == "begin" and row["receipt"]["request"] in requests
                    for case in row["state"]["verification"]["selection"]}
        out.update(status="UNVERIFIED", independent="FAIL" if verdict(out["cases"]) == "FAIL" else "UNKNOWN",
                   missing=missing, missing_cases=sorted(selected),
                   reason="one or more signed receipts or original observations missing")
        return out
    independent = verdict(out["cases"])
    if independent == "PASS" and seen != {c["id"] for c in body["intent"]["cases"]}:
        independent = "PARTIAL"
    if independent == "UNVERIFIED":
        independent = "UNKNOWN"
    out["independent"] = independent
    if (active and flow["phase"] == "CANDIDATE" and technical["qualified"] and independent == "PASS"
            and bus.settled(flow, body["intent"]) and out["review"] in ("PASS", "N/A")
            and (not semantic or semantic["result"] in ("PASS", "N/A"))
            and state["ready"] and attempts[-1] == flow["attempts"]):
        out.update(qualified=True, candidate=state["candidate"])
    elif flow["phase"] == "CANDIDATE":
        out.update(status="UNVERIFIED", reason="candidate no longer satisfies all required checks")
    return out
