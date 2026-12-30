"""Immutable references for one integrated delivery, distinct from the existing engineering baseline."""
from __future__ import annotations

import copy

from . import code_index, evidence
from .contracts import validate
from .coordination import instant
from .storage import digest, require

KIND = "delivery-candidate"


def inputs(ws, state, tasks):
    repos, scopes, blobs = {}, {}, {}
    for task in sorted(tasks):
        binding, _ = code_index.scope(ws, state, task)
        repo = binding["repo"]
        snapshot = {k: binding[k] for k in ("commit", "tree", "branch", "repository", "worktree", "git_index")}
        require(repos.setdefault(repo, snapshot) == snapshot, "source moved while reading candidate")
        scopes[task] = digest(binding)
        blobs[task] = binding["files"]
    return repos, scopes, blobs


def homes(repos):
    return {k: digest([row["repository"], row["worktree"], row["branch"]]) for k, row in repos.items()}


def describe(ws, state, body, flow):
    bus = flow["bus"]
    intent = body["intent"]
    tasks = {s["task"] for s in intent["slices"]}
    require(tasks == set(flow["submitted"]), "candidate requires every submitted slice")
    repos, scopes, blobs = inputs(ws, state, tasks)
    require(homes(repos) == body["bus_homes"], "STALE: candidate repository or worktree changed")
    require(flow["commits"] == state["candidate"]["commits"], "STALE: selected commits changed")
    policy = intent["bus"]
    env = ws.envs[body["trace"][0]["environment"]]
    quality = state["quality"]
    proof = quality["receipt"]
    require(quality["qualified"] and proof and proof["baseline"] == state["baseline"],
            "run assure on the selected integration before final submit")
    latest = {row["task"]: row for row in state["evidence"]}
    for task, submission in flow["submitted"].items():
        require(proof["id"] != submission["prior_quality"] and task in latest
                and instant(submission["ack_at"]) <= instant(latest[task]["at"]) <= instant(proof["at"]),
                "self-test must follow the worker lease acknowledgement for " + task)
    return validate(KIND, dict(
        schema="awp-delivery-candidate/1", project=ws.project["id"], version=flow["version"],
        goal=intent["goal"], baseline=state["baseline"], sequence=bus["sequence"],
        submissions=digest(flow["submitted"]), quality=proof["id"], environment=env["id"],
        data_version=env["data_version"], environment_digest=digest(env),
        repositories=repos, scopes=scopes, trace=digest(body["trace"]),
        indexes=[dict(task=k, index=v) for k, v in sorted(flow.get("indexes", {}).items())],
        assets=[dict(id=a["id"], sha256=blobs[a["task"]][a["path"]]) for a in policy["assets"]],
        rules=body.get("semantic", {}).get("rules")))


def publish(ws, state, body, flow):
    bus = flow["bus"]
    bus["sequence"] += 1
    item = describe(ws, state, body, flow)
    ref = evidence.store(ws, KIND, item)
    bus.update(current=ref, failed=None, rejection=None, receipts=[], reviews={}, covered=[], qa_done=False)
    bus["registry"].append(ref)


def current(ws, state, body, flow):
    ref = flow["bus"]["current"]
    require(ref, "no integrated candidate")
    actual = evidence.read(ws, KIND, ref)
    require(actual == describe(ws, state, body, flow), "STALE: evidence belongs to another candidate")
    return actual


def changed(old, new):
    """Classify exact changes, never assume a stable filename means unchanged content."""
    def by_id(c):
        return {a["id"]: a["sha256"] for a in c["assets"]}
    before, after = by_id(old), by_id(new)
    return dict(assets=sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k)),
                tasks=sorted(k for k in old["scopes"] if old["scopes"][k] != new["scopes"].get(k)),
                environment=old["environment_digest"] != new["environment_digest"],
                invalidate="all prior acceptance for the superseded candidate")


def fields(asset):
    names = asset.get("fields", {})
    return names.get("path", "path"), names.get("sha256", "sha256")


def expected_cases(body, item):
    """Bind the sole supported placeholder to a selected digest, never to an observed response."""
    cases = copy.deepcopy(body["intent"]["cases"])
    by_id = {c["id"]: c for c in cases}
    hashes = {a["id"]: a["sha256"] for a in item["assets"]}
    for asset in body["intent"]["bus"]["assets"]:
        if "readback" in asset:
            target = by_id[asset["case"]]["steps"][asset["readback"] - 1]["expect"]
            name = fields(asset)[1]
            if target[name] == "$candidate":
                target[name] = hashes[asset["id"]]
    return cases


def readbacks(ws, body, raw, rows):
    """Recompute declared artifact path and content checks from actual isolated application responses."""
    ref = raw["candidate"]
    item = evidence.read(ws, KIND, ref)
    hashes = {asset["id"]: asset["sha256"] for asset in item["assets"]}
    cases = {row["case"]: row for row in rows}
    expected = {c["id"]: c for c in expected_cases(body, item)}
    assets = body["intent"]["bus"]["assets"]
    for asset in assets:
        key = asset["case"]
        if key not in cases or "readback" not in asset:
            continue
        row = cases[key]
        observations = raw["commands"][key]["observations"]
        offset = asset["readback"] - 1
        actual = observations[offset]["actual"] if len(observations) > offset else None
        loc, checksum = fields(asset)
        disk = raw["commands"][key].get("artifacts", {}).get(asset["id"], {})
        samples = [disk.get(when) for when in ("saved", "before", "after", "final")]
        mismatch = any(v is not None and v != hashes[asset["id"]] for v in samples)
        if isinstance(actual, dict):
            mismatch |= (loc in actual and actual[loc] != asset["path"]
                         or checksum in actual and actual[checksum] != hashes[asset["id"]])
        if mismatch or disk.get("path") != asset["path"]:
            status = "FAIL"
        elif None in samples or not isinstance(actual, dict) or not {loc, checksum} <= actual.keys():
            status = "UNKNOWN"
        else:
            status = "PASS"
        case = expected[key]
        saved = bool(disk.get("saved") and disk["saved"] != "MISSING"
                     and observations and observations[0]["exit"] == 0 and
                     observations[0]["actual"] == case["steps"][0]["expect"])
        reading = dict(asset=asset["id"], saved=saved, result=status, target_revision=asset["revision"], disk=disk,
                       path=asset["path"], expected=hashes[asset["id"]],
                       observed=actual.get(checksum) if isinstance(actual, dict) else None)
        row.setdefault("readbacks", []).append(reading)
        if status == "FAIL":
            row.update(result="FAIL", difference=("candidate artifact readback FAIL " + asset["path"]
                       + " · " + row["difference"])[:1200])
        elif status == "UNKNOWN" and len(observations) > offset and not any(
                r["result"] == "FAIL" for r in row["readbacks"]):
            # Only missing readback fields are inconclusive. Keep a known wrong count, value, exit or path.
            columns = {field for a in assets if a["case"] == key and a.get("readback") == offset + 1
                       for field in fields(a)}
            wanted = case["steps"][offset]["expect"]
            missing_only = (observations[offset]["exit"] == 0 and isinstance(actual, dict)
                            and wanted.keys() - actual.keys() <= columns
                            and all(k in wanted and wanted[k] == v for k, v in actual.items()))
            if missing_only and len(observations) == offset + 1:
                row.update(result="UNVERIFIED", difference="artifact path or content hash unavailable")


def registry(ws, body, flow, ref=None):
    """An old record is discoverable but can never contribute a current verdict."""
    bus = flow["bus"]
    results, prior = [], None
    for idx, key in enumerate(bus["registry"], 1):
        doc = evidence.read(ws, KIND, key)
        require(doc["version"] == flow["version"] and doc["sequence"] == idx
                and doc["trace"] == digest(body["trace"]), "candidate registry out of order")
        related = set()
        for row in body["trace"]:
            related.update(row[k] for k in ("goal", "story", "task", "ac", "case", "environment"))
        related.update([key, doc["quality"], doc["baseline"], doc["version"]])
        related.update(x["commit"] for x in doc["repositories"].values())
        related.update(x["index"] for x in doc["indexes"])
        related.update(x["sha256"] for x in doc["assets"])
        related.update(a[k] for a in body["intent"]["bus"]["assets"] for k in ("path", "id"))
        receipts = bus["history"].get(key, [])
        related.update(receipts)
        originals = {}
        for receipt in receipts:
            if evidence.filename(ws, "independent", receipt).is_file():
                row = evidence.read(ws, "independent", receipt)
                require(row["candidate"] == key, "historical observation belongs to another candidate")
                originals[receipt] = row["raw"]
        related.update(originals.values())
        if not ref or ref in related:
            present = key == bus["current"] and not set(flow["attention"]) - {"LEASE_EXPIRED", "EVIDENCE_MISSING"}
            results.append(dict(id=key, record=doc, receipts=receipts, originals=originals,
                                changes=changed(prior, doc) if prior else None,
                                currency="CURRENT" if present else "STALE"))
        prior = doc
    require(not ref or results, "identifier not found in this version")
    return dict(candidates=results, trace=body["trace"], assets=body["intent"]["bus"]["assets"])
