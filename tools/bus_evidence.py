"""Offline release evidence join. No local HMAC keys, runtime imports, credentials or host calls."""
from __future__ import annotations

import json
import re
from datetime import datetime

from semantic_evidence import digest, read


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def timestamp(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def inspect(root, output, cache):
    key = output.get("delivery_candidate") or output.get("last_rejected")
    directory = root / "Evidence"
    item = read(directory / "candidates" / (key + ".json"), key)
    version = output["version"]
    if (root, version) not in cache:
        contract, = (root / "Control/contracts").glob("*-" + version + ".json")
        body = read(contract, version)
        frozen = read(contract.with_suffix(".freeze.json"))
        require(frozen["version"] == version and body["intent"]["bus"]["schema"] == "awp-bus/1", "control")
        history, previous = [], None
        for n, path in enumerate(sorted((root / "Scrum/loops" / version).glob("*.json")), 1):
            checksum = path.stem.split("-")[-1]
            record = read(path, checksum)
            event, ack = record["request"], record["receipt"]
            require(record["previous"] == previous and record["state"]["revision"] == ack["revision"] == n
                    and ack["request"] == digest(event) and event["version"] == ack["version"] == version
                    and event["id"] == ack["event"], "broken relay progression")
            history.append(record)
            previous = checksum
        cache[root, version] = body, history
    body, history = cache[root, version]
    intent, opt = body["intent"], body["intent"]["bus"]
    require(item["trace"] == digest(body["trace"]) and item["project"] == intent["project"]
            and item["version"] == version and item["quality"] == output["quality_receipt"]
            and item["rules"] == body.get("semantic", {}).get("rules"), "candidate binding")
    submitted, = [row for row in history if row["request"]["action"] == "submit"
                  and row["receipt"].get("candidate") == key]
    state = submitted["state"]
    require(item["submissions"] == digest(state["submitted"]) and
            state["bus"]["registry"][item["sequence"] - 1] == key, "submission binding")
    for name, repo in item["repositories"].items():
        require(repo["commit"] == state["commits"][name] and body["bus_homes"][name] ==
                digest([repo["repository"], repo["worktree"], repo["branch"]]), "source identity")
    quality, = (directory / "checks").glob("*-" + item["quality"] + ".json")
    q = read(quality, item["quality"])
    require(q["baseline"] == item["baseline"], "assurance")
    original = read(directory / "raw" / (q["raw"] + ".json"), q["raw"])
    require(set(state["submitted"]) <= set(original["verifications"]), "self-test coverage")
    for task in state["submitted"]:
        verification = original["verifications"][task]
        v = read(directory / "verifications" / (verification + ".json"), verification)
        run = read(directory / "runs" / (v["run"] + ".json"), v["run"])
        sub = state["submitted"][task]
        require(v["result"] == "PASS" and run["task"] == task and item["quality"] != sub["prior_quality"]
                and timestamp(sub["ack_at"]) <= timestamp(run["at"]) <= timestamp(q["at"]),
                "self-test must follow each assignment")
        read(directory / "raw" / (run["raw"] + ".json"), run["raw"])
    observed = {row["case"]: row for row in output["cases"]}
    require(len(observed) == len(output["cases"]), "duplicate case")
    cases, refs = set(), set()
    for entry in output["observations"]:
        ref = entry["receipt"]
        receipt = read(directory / "independent" / (ref + ".json"), ref)
        raw = read(directory / "raw" / (entry["raw"] + ".json"), entry["raw"])
        start, = [r for r in history if r["stage"] == "begin" and r["receipt"]["request"] == receipt["event"]]
        finish, = [r for r in history if r["stage"] == "finish" and r["receipt"]["evidence"] == ref]
        lease = start["state"]["verification"]
        require(lease["ack_at"] and lease["kind"] == "qa" and lease["actor"] in intent["actors"]["reviewers"]
                and start["request"] == finish["request"] and raw["review_packet"] == lease["review"]
                and raw["selection"] == lease["selection"] and receipt["session"] == lease["session"]
                and start["request"]["lease"] == lease["id"]
                and timestamp(finish["receipt"]["received_at"]) < timestamp(lease["until"]), "reservation")
        require(lease["candidate"] == raw["candidate"] == receipt["candidate"] == start["request"]["candidate"] == key
                and raw["quality"] == receipt["quality"] == item["quality"]
                and item["baseline"] == raw["baseline"] == receipt["baseline"]
                and receipt["raw"] == entry["raw"] and receipt["version"] == version
                and receipt["actor"] == entry["reviewer"] == lease["actor"], "independent evidence")
        selected = set(raw["selection"])
        require(not (selected & cases) and ref not in refs and selected == set(entry["cases"]), "spliced cases")
        for case in selected:
            require(observed[case]["evidence"] == ref, "wrong case receipt")
            spec, = [row for row in intent["cases"] if row["id"] == case]
            if spec["driver"] == "browser":
                require(raw["browser"], "browser readback")
                continue
            answers = raw["commands"][case]["observations"]
            if observed[case]["result"] == "PASS":
                require(len(spec["steps"]) == len(answers), "missing application step")
                for step, response in zip(spec["steps"], answers):
                    require(response["exit"] == 0 and digest(step["send"]) == response["send"], "wrong operation")
                    check = dict(step["expect"])
                    for asset in opt["assets"]:
                        if asset["case"] == case and "readback" in asset:
                            column = asset.get("fields", {}).get("sha256", "sha256")
                            if check.get(column) == "$candidate":
                                check[column], = [a["sha256"] for a in item["assets"] if a["id"] == asset["id"]]
                    require(response["actual"] == check, "wrong application result")
                for asset in opt["assets"]:
                    if asset["case"] == case and "readback" in asset:
                        fields = asset.get("fields", {})
                        result = answers[asset["readback"] - 1]["actual"]
                        checksum, = [a["sha256"] for a in item["assets"] if a["id"] == asset["id"]]
                        disk = raw["commands"][case]["artifacts"][asset["id"]]
                        require(disk == dict(path=asset["path"], saved=checksum, before=checksum,
                                             after=checksum, final=checksum)
                                and result[fields.get("sha256", "sha256")] == checksum
                                and result[fields.get("path", "path")] == asset["path"], "asset differs")
        cases.update(selected)
        refs.add(ref)
    require(set(observed) == cases, "unexpected cases")
    if output["qualified"]:
        require(output["delivery_candidate"] == key and cases == {r["id"] for r in intent["cases"]}
                and all(c["result"] == "PASS" for c in observed.values())
                and output["independent"] == "PASS" and digest(output["candidate"]) == item["baseline"],
                "incorrect approval")
        accepted = next(row["state"] for row in history if row["state"]["phase"] == "CANDIDATE"
                        and row["state"]["bus"]["current"] == key)
        require(set(accepted["bus"]["history"][key]) == refs, "missing acceptance history")
        reviews = [accepted["bus"]["reviews"][x["actor"]] for x in opt["experts"]]
        for review in [accepted["bus"]["plan"], *reviews]:
            event, = [r["request"] for r in history if r["request"]["id"] == review["event"]]
            require(review["result"] == event["result"] == "PASS" and digest(event) == review["receipt_ref"]
                    and event["binding"] == review["binding"], "unconfirmed review")
        require(all(x["binding"] == key for x in reviews), "review for another build")
    return key, refs, item["project"]


def summary(out):
    root = out / "relay"
    log = root / "observations.jsonl"
    results, refs, errors, tested, cache = set(), set(), [], set(), {}
    for line in log.read_text().splitlines() if log.is_file() else []:
        entry = json.loads(line)
        row = entry["observed"]
        if not row.get("observations") or not (row.get("delivery_candidate") or row.get("last_rejected")):
            continue
        try:
            require(re.fullmatch(r"\w+(\.\w+)+", entry["test"]), "invalid fixture reference")
            key, receipts, project = inspect(root / entry["test"], row, cache)
            tested.add(key)
            refs.update(receipts)
            outcome = "accepted" if row["qualified"] else row["independent"]
            results.add(project + "/" + outcome)
            if row["qualified"] and len(receipts) > 1:
                results.add(project + "/disjoint")
        except (ValueError, OSError, KeyError, TypeError, IndexError, StopIteration) as exc:
            errors.append(entry["test"] + ": " + str(exc)[:130])
    required = {"configuration/FAIL", "configuration/PARTIAL", "configuration/disjoint", "configuration/accepted",
                "timeline/FAIL", "timeline/accepted", "canvas/accepted", "weekly/accepted"}
    return dict(complete=not errors and required <= results, receipts=sorted(refs), candidates=sorted(tested),
                outcomes=sorted(results), errors=errors)
