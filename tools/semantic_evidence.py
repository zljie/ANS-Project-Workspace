"""Recheck the qualification artifacts independently of the running manager and its private keys."""
from __future__ import annotations

import hashlib
import json
import re


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(data):
    return sha((json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())


def coverage(suite):
    # Fingerprint of the 116 passing IDs in the unmodified 8ac73c8 Git archive, source and zip.
    legacy = "55b5e317d742e523e12532b2679f5faab803898a90430a9f03f4e2325838a8c3"
    rows = sorted(name if name.endswith("." + method) else name + "." + method
                  for method, name in re.findall(r"^(test\w+) \(([^)]+)\) \.\.\. ok$", suite, re.M))
    previous = [key for key in rows if not key.partition(".")[0].endswith("22")]
    original = [key for key in previous if not key.startswith("test_semantic")]
    prior = "3eebae5b8178e5b1b7a15c932b0147559227ac259ded384ebbcc707d5d2e781f"
    current = "6bfa2a77a66d203632991fe6f6571f1e74307b4771b98ec8d5bad10bae44904c"
    return dict(historical=len(previous), added=len(rows) - len(previous), names_sha256=sha("\n".join(rows).encode()),
                complete=len(set(rows)) == len(rows) and len(original) == 116 and len(previous) == 145
                and sha("\n".join(rows).encode()) == current and sha("\n".join(previous).encode()) == prior
                and sha("\n".join(original).encode()) == legacy)


def ensure(valid):
    if not valid:
        raise ValueError("semantic evidence mismatch")


def read(path, expected=None):
    ensure(path.resolve() == path)
    raw = path.read_bytes()
    ensure(expected is None or sha(raw) == expected)
    return json.loads(raw)


def check_delivery(base, row):
    """Join reviewed contract, actual index, assertion replay, independently observed steps and final ack."""
    ref, version = row["evidence"], row["version"]
    evidence = base / "Evidence"
    receipt = read(evidence / "independent" / (ref + ".json"), ref)
    report = receipt["semantic"]
    ensure(report == row["semantic"] and receipt["version"] == version and receipt["raw"] == row["observation"]
           and receipt["quality"] == row["quality_receipt"])
    quality_file, = (evidence / "checks").glob("*-" + receipt["quality"] + ".json")
    quality = read(quality_file, receipt["quality"])
    ensure(quality["baseline"] == receipt["baseline"])
    tested = read(evidence / "raw" / (quality["raw"] + ".json"), quality["raw"])
    ensure(bool(row["candidate"]) == row["qualified"])
    if row["qualified"]:
        ensure(receipt["baseline"] == digest(row["candidate"]))
    raw = read(evidence / "raw" / (receipt["raw"] + ".json"), receipt["raw"])
    ensure(raw["version"] == version and raw["event"] == receipt["event"])
    path, = (base / "Control/contracts").glob("*-" + version + ".json")
    body = read(path, version)
    freeze = read(path.with_suffix(".freeze.json"))
    spec, pin = body["intent"]["semantics"], body["semantic"]
    ensure(freeze["version"] == version and freeze["semantic"] == digest(pin)
           and report["rules"] == pin["rules"] == digest(spec["rules"])
           and report["profile"] == pin["profile"] == digest(spec))
    for checksum in pin["pages"].values():
        ensure(sha((base / "Projection" / (checksum + ".md")).read_bytes()) == checksum)
    records = [read(p, p.stem.split("-")[-1]) for p in sorted((base / "Scrum/loops" / version).glob("*.json"))]
    ack, = [r for r in records if r["stage"] == "finish" and r["receipt"]["evidence"] == ref]
    ensure(ack["receipt"]["semantic"] == report and ack["state"]["indexes"] == report["indexes"]
           and digest(ack["request"]) == receipt["event"])
    indexes = {}
    for task, identity in report["indexes"].items():
        item = read(base / "Projection" / (identity + ".json"), identity)
        binding = item["binding"]
        ensure(binding["project"] == spec["project"] and binding["task"] == task
               and ack["state"]["commits"][binding["repo"]] == binding["commit"])
        indexes[task] = {symbol["id"] for symbol in item["symbols"]}
    ensure(len(report["executions"]) == len(spec["bindings"]))
    for item in report["executions"]:
        ensure(item["test"] in indexes[item["task"]] and any(
            (link["case"], link["concept"], link["test"]) == (item["case"], item["concept"], item["test"])
            for link in spec["bindings"]))
        if item["result"] == "PASS":
            proof = read(evidence / "verifications" / (item["verification"] + ".json"), item["verification"])
            run = read(evidence / "runs" / (proof["run"] + ".json"), proof["run"])
            original = read(evidence / "raw" / (item["raw"] + ".json"), item["raw"])
            ensure(tested["verifications"][item["task"]] == item["verification"]
                   and proof["result"] == "PASS" and run["raw"] == item["raw"] and run["task"] == item["task"]
                   and original["skill_execution"]["replay"]["assertions"][item["method"].split(".")[-1]] > 0)
    policies = [x for x in spec["rules"] if x["hook"] == "delivery"]
    ensure(len(policies) == len(report["checks"]))
    for rule, actual in zip(policies, report["checks"]):
        ensure(all(rule[k] == actual[k] for k in ("id", "version", "case", "concept", "relation", "hook")))
        ensure((actual["result"] == "N/A") == (not rule["enabled"]))
        if rule["enabled"]:
            ensure(receipt["raw"] + "#" + rule["case"] in actual["evidence"]
                   and rule["case"] in raw["commands"])
    outcomes = {x["result"] for x in report["checks"]}
    verdict = next((v for v in ("FAIL", "UNKNOWN", "PASS") if v in outcomes), "N/A")
    if verdict != "FAIL" and any(x["result"] != "PASS" for x in report["executions"]):
        verdict = "UNKNOWN"
    ensure(report["result"] == verdict and (not row["qualified"] or verdict in ("PASS", "N/A")))
    hooks = set()
    for record in records:
        if "semantic" in record["receipt"]:
            semantic = record["receipt"]["semantic"]
            ensure(semantic["rules"] == pin["rules"] and semantic["profile"] == pin["profile"])
            hooks.update(check["hook"] for check in semantic["checks"])
    return ref, verdict, outcomes, hooks


def summary(out):
    root = out / "relay"
    log = root / "observations.jsonl"
    unique, outcomes, hooks, errors = {}, set(), set(), []
    for line in log.read_text().splitlines() if log.is_file() else []:
        record = json.loads(line)
        row = record["observed"]
        if "qualified" not in row or "semantic" not in row:
            continue
        try:
            ensure(re.fullmatch(r"\w+(\.\w+)+", record["test"]))
            key, verdict, checks, stages = check_delivery(root / record["test"], row)
            ensure(unique.setdefault(key, verdict) == verdict)
            outcomes.update(checks)
            hooks.update(stages)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            errors.append(record["test"] + ": " + str(exc)[:160])
    complete = (set(unique.values()) >= {"PASS", "FAIL", "UNKNOWN"}
                and outcomes == {"PASS", "FAIL", "UNKNOWN", "N/A"}
                and hooks == {"context", "pre_action", "post_action", "delivery"} and not errors)
    return dict(complete=complete, receipts=unique, checks=sorted(outcomes), hooks=sorted(hooks), errors=errors)
