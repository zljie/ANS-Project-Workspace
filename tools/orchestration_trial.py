#!/usr/bin/env python3
"""Two isolated public-CLI trials. No host calls, network or external project writes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import shutil
import sys
import time
from pathlib import Path

from bus_fixture import Client
from demo import Lab, ROOT, check, fresh_dir, read, save

BASE = ROOT / "examples/orchestration"
V21 = "6241f54432a1df56a1bb6fd88c3677ac06bf02fe5454635c9dbc0d22c9623a2c"


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def setup_files(code, folder):
    code.mkdir()
    for path in [BASE / "app.py", BASE / "test_app.py", *sorted((folder / "initial").iterdir())]:
        check(path.is_file() and not path.is_symlink(), "unexpected fixture input")
        shutil.copyfile(path, code / path.name)


def select_fix(lab, packet, folder):
    """Explicit fixture integrator. Copy only these constant synthetic outputs to the two lab roots."""
    worker = lab.ws / packet["checkout"]
    check(lab.ws / ".awp-local/workers" in worker.resolve().parents, "wrong worker home")
    patches = sorted((folder / "fix").iterdir())
    check([p.name for p in patches] == sorted(packet["paths"]), "wrong path grant")
    for path in patches:
        check(path.is_file() and not path.is_symlink(), "unexpected patch")
        for target in (worker, lab.code):
            out = target / path.name
            check(out.resolve().parent == target, "escaped fixture root")
            shutil.copyfile(path, out)
    lab.commit(worker, "correct synthetic output")
    return lab.commit(lab.code, "select corrected output")


def start(lab, name, legacy):
    folder = BASE / name
    setup_files(lab.code, folder)
    lab.bootstrap(read(folder / "plan.json"))
    entry = lab.call("skill", "install", "--dry-run")
    lab.call("skill", "install", "--confirm", entry["transaction"])
    installed = lab.call("skill", "status")
    check(installed["status"] == "INSTALLED" and installed["actual"] == installed["expected"], "wrong Skill")
    intent = read(folder / "intent.json")
    designer = []
    if legacy:
        intent.pop("bus")
    else:
        designer = ["--actor", "designer"]
    save(lab.root / "intent.json", intent)
    preview = lab.call("align", "preview", "--file", "intent.json")
    save(lab.root / "preview.json", preview)
    lab.version = preview["version"]
    lab.call("align", "draft", "--file", "intent.json", "--confirm", lab.version, *designer)
    lab.freeze()
    lab.event("start", mode="delegated")
    return Client(lambda *a, code=0: lab.call(*a, expected=code), lab.version)


def perform(lab, name, legacy=False, host=None):
    start_clock = time.monotonic()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    client = start(lab, name, legacy)
    case = BASE / name
    high = name == "configuration"
    if not legacy:
        plan, planned = client.receive("plan", "preparation")
    checkpoints, heads, raw, partial = [], [], [], None
    for attempt in (1, 2):
        first = attempt == 1
        session = "dev" + str(attempt)
        if legacy:
            packet = lab.take("TASK-1", "maker", session)
        else:
            if host and first:
                job = client.take("implementation", session, ack=False)
                packet = client.packet(job)
            else:
                job, packet = client.receive("implementation", session, task="TASK-1")
            if first:
                client.send("complete", plan, binding=planned["binding"], result="PASS",
                            finding="Positive and negative checks plus the independent readback reserved")
        head = lab.git(lab.code, "rev-parse", "HEAD") if first else select_fix(lab, packet, case)
        heads.append(head)
        if host and first:
            host.assign(client, job, head, lab)
            client.send("ack", job)
        lab.call("assure")
        if legacy:
            lab.deliver(packet)
            lab.event("check", "checker", "qa" + str(attempt))
        else:
            receipt = client.submit(job, head)
            check(receipt.get("candidate"), "no registry entry")
            key = receipt["candidate"]
            if host and first:
                qa = client.take("qa", "qa" + str(attempt), ack=False)
                host.assign(client, qa, head, lab)
                client.send("ack", qa)
            else:
                qa, _ = client.receive("qa", "qa" + str(attempt), candidate=key)
            if high:
                review, inspect = client.receive("review", "review" + str(attempt), candidate=key)
                manifest = inspect["manifest"]
                check(manifest["repositories"]["code"]["commit"] == head, "reviewed different code")
                if not first:
                    client.complete(review, finding="Checked schema, Skill and selected Git manifest together")
            if first:
                client.send("check", qa)
            else:
                client.send("check", qa, case="CASE-2")
                pending = lab.call("delivery", "--check", expected=1)
                check(pending["independent"] == "PARTIAL" and not pending["qualified"], "partial admitted")
                next_job, next_packet = client.receive("qa", "qa3", candidate=key)
                remainder = next_packet["selection"]
                check(remainder == ["CASE-1"], "already observed case requeued")
                partial = dict(result=pending["independent"], covered=["CASE-2"], remaining=remainder)
                client.send("check", next_job)
        delivery = lab.call("delivery", "--check", expected=int(first))
        board = lab.call("board", "--check", expected=int(first))
        check(delivery["engineering"] == "PASS" and delivery["independent"] == ("FAIL" if first else "PASS"),
              "wrong independent result")
        check(delivery["qualified"] == board["qualified"] == (not first)
              and delivery["owner_acceptance"] == delivery["deployment"] == "NOT_RUN", "wrong candidate gate")
        cases = {row["case"]: row for row in delivery["cases"]}
        check(set(cases) == {"CASE-1", "CASE-2"} and cases["CASE-2"]["result"] == "PASS", "lost case")
        observations = []
        for ref in sorted({row["evidence"] for row in cases.values()}):
            root = lab.ws / "Project-Evidence"
            receipt = read(root / "independent" / (ref + ".json"))
            payload = read(root / "raw" / (receipt["raw"] + ".json"))
            observations.append(dict(receipt=ref, raw=receipt["raw"], commands=payload["commands"],
                                     duration_ms=payload["duration_ms"]))
            raw.extend(payload["commands"].keys())
        checkpoint = dict(head=head, gate=delivery["qualified"], independent=delivery["independent"],
                          engineering=delivery["engineering"], observations=observations)
        if not legacy:
            dashboard = board["delivery_board"]
            check(dashboard["valid_ac"] == int(not first), "progress drift")
            checkpoint.update(candidate=dashboard["last_rejected"] if first else dashboard["candidate"],
                              stages=dashboard["stages"], criteria=dashboard["criteria"])
        checkpoints.append(checkpoint)
    guide = lab.call("skill", "context", "--mode", "accept", "--goal", "GOAL-1")
    check(guide["route"] == "READ_DELIVERY" and guide["delivery"]["qualified"]
          and guide["delivery"]["version"] == lab.version, "Skill context does not match the candidate")
    trace = None
    if not legacy:
        check(guide["delivery_board"] == board["delivery_board"], "Skill did not read the same delivery board")
        trace = client.call("bus", "trace")
        check([x["currency"] for x in trace["candidates"]] == ["STALE", "CURRENT"], "mixed evidence")
        check(set(x["id"] for x in trace["candidates"]) == {x["candidate"] for x in checkpoints},
              "unbound deliveries")
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    duration = round(1000 * (time.monotonic() - start_clock))
    quality = list((lab.ws / "Project-Evidence/checks").glob("*.json"))
    duplicates = len(quality) - len({read(x)["baseline"] for x in quality})
    check(duplicates == (2 if legacy else 0), "unexpected repeated self-test count")
    calls = [json.loads(x) for x in (lab.root / "calls.jsonl").read_text().splitlines()]
    prepared = sum("prepare" in x["argv"] for x in calls)
    jobs = [] if legacy else dashboard["assignments"]
    if legacy:
        # 2.1 has no eligibility timestamps. Do not infer a zero wait time.
        waiting = None
    else:
        waiting = [x["wait_ms"] for x in jobs]
    verdicts = [r["gate"] for r in checkpoints]
    check(verdicts == [False, True] and len(set(heads)) == 2, "wrong repair trial")
    metrics = dict(wall_ms=duration, cli_invocations=lab.count, relay_request_files=prepared,
                   real_human_relays=0, model_tokens=None, lease_wait_ms=waiting,
                   repairs=len(heads) - 1, first_independent_passes=int(checkpoints[0]["independent"] == "PASS"),
                   first_independent_trials=1,
                   duplicate_quality_runs=duplicates, assurance_runs=len(quality),
                   case_executions=len(raw), false_accepts=int(verdicts[0]), false_rejects=int(not verdicts[1]),
                   gates=len(verdicts),
                   child_cpu_ms=round(1000 * (after.ru_stime + after.ru_utime - before.ru_stime - before.ru_utime)),
                   cumulative_child_peak_rss_bytes=after.ru_maxrss * (1 if sys.platform == "darwin" else 1024))
    result = dict(schema="awp-orchestration-trial/1", project=name, mode="host" if host else "offline",
                  version="2.1" if legacy else "2.2", heads=heads, checkpoints=checkpoints, metrics=metrics,
                  partial=partial, registry=trace, roles=jobs, runtime=lab.summary(),
                  skill=dict(sha256=guide["skill"]["actual"], route=guide["route"],
                             host_activation=guide["skill"]["host_activation"]),
                  scope="Scripted lab. Human time not sampled. Child peak is process-wide, not a per-case sum.")
    if host:
        result["host"] = host.report()
        usage = [e.get("usage") for e in result["host"]["events"]]
        if usage and all(usage):
            common = set.intersection(*(set(u) for u in usage))
            metrics["model_tokens"] = {k: sum(u[k] for u in usage) for k in sorted(common)
                                       if k.endswith("_tokens") and all(type(u[k]) is int for u in usage)}
    save(lab.root / "result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ans-source", type=Path, required=True)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    parser.add_argument("--baseline", type=Path, help="exact 2.1 zipapp for a matched comparison")
    parser.add_argument("--case", choices=("configuration", "timeline"))
    args = parser.parse_args()
    if args.baseline:
        check(sha(args.baseline) == V21, "use only the verified d7cc139c05b5 2.1 executable")
    results = []
    for name in ([args.case] if args.case else ["configuration", "timeline"]):
        prior = None
        for legacy in ([True, False] if args.baseline else [False]):
            root = fresh_dir("orchestration")
            print(root, flush=True)
            lab = Lab(root, args.entry, args.ans_source)
            if legacy:
                lab.cli = args.baseline.resolve()
            result = perform(lab, name, legacy)
            if prior:
                check(result["heads"] == prior["heads"], "not the same source comparison")
                for old, new in zip(prior["checkpoints"], result["checkpoints"]):
                    def responses(row):
                        return {k: (v["driver"], v["entry"], v["observations"]) for x in row["observations"]
                                for k, v in x["commands"].items()}
                    check(responses(old) == responses(new), "not the same observations")
            prior = result
            results.append(dict(folder=root.name, project=name, version=result["version"], metrics=result["metrics"],
                                result_sha256=sha(root / "result.json")))
            print(json.dumps(results[-1]), flush=True)


if __name__ == "__main__":
    main()
