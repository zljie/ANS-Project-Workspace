#!/usr/bin/env python3
"""Small controlled comparison: four typed transition files, one fresh checker per arm."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demo import Lab, ROOT, check, fresh_dir, read, save
from host_trial import native, utc

# The host can only return enum values. Never execute model-written programs.
RULES = [
    ("NEW", "create", "BLANK", "新建后进入空白画布"),
    ("BLANK", "configure", "EDITED", "配置后进入已编辑状态"),
    ("EDITED", "save", "STORED", "保存后进入已存储状态"),
    ("STORED", "read", "RESTORED", "重新读取后进入已恢复状态"),
]
FIELDS = ("source", "event", "target")
APP = '''import json
import sys
from pathlib import Path


def apply(state, event):
    for name in sorted(Path(__file__).parent.glob("rule-*.json")):
        rule = json.loads(name.read_text())
        if rule.get("source") == state and rule.get("event") == event:
            return rule["target"]
    return "REJECTED"


if __name__ == "__main__":
    path = Path("cursor.json")
    before = json.loads(path.read_text()) if path.exists() else "NEW"
    after = apply(before, json.load(sys.stdin)["event"])
    if after != "REJECTED":
        path.write_text(json.dumps(after))
    print(json.dumps({"state": after}))
'''
TEST = '''import unittest
from app import apply


class Routing(unittest.TestCase):
    def test_guard(self):
        self.assertEqual(apply("NEW", "publish"), "REJECTED")
'''


def fixture(lab, workers):
    """The initial Git object, requirements, test harness and operations are identical across arms."""
    lab.code.mkdir()
    (lab.code / "app.py").write_text(APP)
    (lab.code / "pyproject.toml").write_text('[project]\nname = "synthetic"\nversion = "1.0"\n')
    plan = read(ROOT / "examples/canvas-plan.json")
    intent = read(ROOT / "examples/canvas-intent.json")
    records, quality = plan["records"], plan["quality"]
    records["goal"][0].update(title="可恢复的本机草稿流程", value="按顺序配置、保存并重读",
                              criteria=[dict(id="GSC-1", expected="完成四次约定迁移，拒绝无效操作")])
    records["story"][0].update(title="编辑员完成草稿状态流转", criteria=[])
    records["risk"][0].update(title="步骤错序", impact="错误恢复", mitigation="重放前缀并验证无效操作")
    records["task"] = []
    quality.update(web=[], probes=[], security=[{"task": "TASK-1", "test": "test_guard"}])
    intent.update(brief="将场景中的四个状态变化实现为本地应用配置。", cases=[], slices=[], frames=[])
    intent["actors"]["developers"] = [f"maker{i}" for i in range(1, 5)]
    intent["limits"].update(workers=workers, dispatches=5, attempts=1)
    test, steps = TEST, []
    for i, (before, event, after, title) in enumerate(RULES, 1):
        task, ac, case = f"TASK-{i}", f"AC-{i}", f"CASE-{i}"
        name = f"rule-{i}.json"
        (lab.code / name).write_text("{}\n")
        records["story"][0]["criteria"].append(dict(id=ac, expected=title, gsc="GSC-1"))
        records["task"].append(dict(id=task, title=title, story="STORY-1", ac=[ac], status="planned",
                                    role="developer_agent", repo="code", env="lab", scope=name,
                                    inputs=["app.py", name], tests=["test_routes.py"], blockers=[],
                                    next_step="configure only the assigned transition"))
        quality["probes"].append(dict(task=task, ac=ac, positive=f"test_valid_{i}",
                                      negative=f"test_invalid_{i}", journeys=[]))
        test += f"""
    def test_valid_{i}(self):
        self.assertEqual(apply("{before}", "{event}"), "{after}")

    def test_invalid_{i}(self):
        self.assertEqual(apply("RESTORED", "{event}"), "REJECTED")
"""
        steps.append(dict(send={"event": event}, expect={"state": after}))
        intent["frames"].append(dict(role="编辑员", trigger=title, see=before, action=event,
                                     before=before, after=after, case=case))
        intent["slices"].append(dict(task=task, depends=[], paths=[name], resources=[]))
        intent["cases"].append(dict(id=case, task=task, ac=ac, given="NEW", when=title, then=after,
                                    driver="python-json", entry="app.py", steps=steps.copy()))
    (lab.code / "test_routes.py").write_text(test)
    lab.setup(plan, intent)
    comparable = {**intent, "limits": {k: v for k, v in intent["limits"].items() if k != "workers"}}
    return hashlib.sha256(json.dumps([plan, comparable], sort_keys=True).encode()).hexdigest()


def worker(packet, live):
    case = packet["cases"][0]
    step = case["steps"][-1]
    expected = dict(source=case["steps"][-2]["expect"]["state"] if len(case["steps"]) > 1 else "NEW",
                    event=step["send"]["event"], target=step["expect"]["state"])
    if not live:
        return dict(result="SIMULATED", response=expected)
    prompt = ("No tools, files or code. You are the assigned developer of a local synthetic workflow. "
              "Implement only the final transition of the specified user journey as JSON. "
              "State names are uppercase. The initial state is NEW. Each step applies its event to "
              "the previous state and yields the expected state. Return source (state before final "
              "step), event (final command) and target (state after final step). Copy these enum "
              "values exactly. Do not report a verdict. Your frozen handoff is " +
              json.dumps({"version": packet["version"], "task": packet["task"]["id"],
                          "paths": packet["paths"], "journey": case}, ensure_ascii=False))
    return native(prompt, FIELDS)


def reviewer(outbox, live):
    if not live:
        return {"result": "SIMULATED", "response": {"action": "check", "version": outbox["version"]}}
    prompt = ("Use no tools or files. You are the independent scheduler in a local synthetic lab. "
              "A submitted candidate with a full code commit, version and test_agent offer needs a check. "
              "If all are present return action check, otherwise wait. Echo the exact contract version. "
              "Never assign a PASS verdict. Your only input is the offer " + json.dumps(outbox, sort_keys=True))
    return native(prompt, ("action", "version"))


def arm(root, args, workers):
    root.mkdir()
    lab = Lab(root, args.entry, args.ans_source)
    spec = fixture(lab, workers)
    initial = lab.git(lab.code, "rev-parse", "HEAD")
    jobs, timings = [], []
    started, start = utc(), time.monotonic()
    lab.event("start", mode="delegated")
    for offset in range(0, 4, workers):
        packets = [lab.take(f"TASK-{i}", f"maker{i}", f"job-{i}") for i in range(offset + 1, offset + workers + 1)]
        begin = time.monotonic()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            batch = list(pool.map(lambda p: worker(p, args.live), packets))
        timings.append(round(1000 * (time.monotonic() - begin)))
        for packet, response in zip(packets, batch):
            jobs.append({**response, "task": packet["task"]["id"], "lease": packet["lease"],
                         "session": packet["session"]})
            save(root / "host.json", jobs)
            check(response["result"] in ("SIMULATED", "RECEIVED"), "host unavailable, no resubmission")
            payload = response["response"]
            check(all(payload[k] in {r[i] for r in RULES} for i, k in enumerate(FIELDS)), "unknown enum")
            lab.deliver(packet, packet["paths"][0], json.dumps(payload, sort_keys=True) + "\n")
    status = lab.call("loop", "status")
    check(status["phase"] == "TEST_READY", "missing review offer")
    qa = reviewer(lab.call("loop", "packet", "review"), args.live)
    jobs.append({**qa, "task": "review"})
    save(root / "host.json", jobs)
    check(qa.get("response") == {"action": "check", "version": lab.version}, "review did not match version")
    if args.live:
        check(len({j["thread_sha256"] for j in jobs}) == len(jobs), "non-independent model threads")
    receipt = lab.event("check", "checker", qa.get("thread_sha256", "offline-checker"))
    final = lab.call("delivery", "--check", expected=0 if receipt["phase"] == "CANDIDATE" else 1)
    elapsed = round(1000 * (time.monotonic() - start))
    save(root / "delivery.json", final)
    usage, peak = None, None
    if args.live:
        if all(j.get("usage") for j in jobs):
            usage = {k: sum(j["usage"].get(k, 0) for j in jobs)
                     for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
        peak = max(sum(j["started"] <= job["started"] < j["finished"] for j in jobs[:-1]) for job in jobs[:-1])
    history = sorted((lab.ws / "Project-Scrum/loops" / lab.version).glob("*.json"))
    requests = [row["request"] for row in map(read, history) if row["stage"] != "begin"]
    confirmations = sum(e["action"] in {"approve", "recover", "resume"} for e in requests)
    submits = [e["task"] for e in requests if e["action"] == "submit"]
    summary = dict(**lab.summary(), workers=workers, requirement_sha256=spec, initial=initial,
                   started=started, finished=utc(), wall_ms=elapsed, worker_batches_ms=timings,
                   peak_host_calls=peak, usage=usage, manual_interventions=confirmations,
                   repair_submissions=len(submits) - len(set(submits)),
                   independent_passed=sum(x["result"] == "PASS" for x in final["cases"]), independent_total=len(read(root / "intent.json")["cases"]),
                   candidate=final["qualified"], evidence=final["evidence"], actual_sessions=len(jobs) if args.live else 0,
                   host_file_sha256=hashlib.sha256((root / "host.json").read_bytes()).hexdigest())
    save(root / "result.json", summary)
    print(json.dumps(summary), flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ans-source", required=True, type=Path)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    parser.add_argument("--workers", choices=("1", "2", "4", "compare"), default="1")
    parser.add_argument("--live", action="store_true", help="5 native model calls per arm, 15 for compare")
    args = parser.parse_args()
    root = fresh_dir("experiment")
    print(root.relative_to(ROOT), flush=True)
    workers = [1, 2, 4] if args.workers == "compare" else [int(args.workers)]
    rows = [arm(root / str(w), args, w) for w in workers]
    check(len({(x["initial"], x["requirement_sha256"]) for x in rows}) == 1, "inconsistent controls")
    if args.live:
        calls = [r for w in workers for r in read(root / str(w) / "host.json")]
        check(len({x["thread_sha256"] for x in calls}) == len(calls), "model session reused across arms")
    save(root / "result.json", dict(mode="native" if args.live else "offline", arms=rows,
                                    scope="one synthetic configuration task, one observation per arm"))
    return 0 if all(x["candidate"] for x in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
