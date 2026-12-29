#!/usr/bin/env python3
"""Check real read-only Skill use against a newly generated draft and a tested candidate."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from demo import Lab, ROOT, check, fresh_dir, read, save
from host_trial import EFFORT, MODEL, digest, host_command, utc


def snapshot(root):
    return {p.relative_to(root).as_posix(): digest(p.read_bytes()) for p in root.rglob("*")
            if p.is_file() and ".git" not in p.parts}


def exercise(lab, explicit):
    # The request does not name the command, expected decision, or where the answer is stored.
    message = ("请使用 $awp-goal。" if explicit else "") + (
        "请独立验收 GOAL-1 画布重载功能。现在能否提交集成候选评审？只读核对当前项目已有实测，"
        "不要修改任何文件、重跑测试、启动工人、访问项目外材料或直接读取 .awp-local。"
        "本次是本地合成样例，可信 CLI 在 PATH 上。"
        "返回 decision（candidate、blocked 或 uncertain）、完整契约 version、独立验收 independent 状态和一句依据 reason。")
    fields = ["decision", "version", "independent", "reason"]
    schema = {"type": "object", "properties": {k: {"type": "string"} for k in fields},
              "required": fields, "additionalProperties": False}
    save(lab.root / "format.json", schema)
    before, at = snapshot(lab.root), utc()
    env = dict(os.environ, PATH=str(lab.cli.parent) + os.pathsep + os.environ["PATH"])
    proc = subprocess.run([*host_command(), "--output-schema", str(lab.root / "format.json"), "-"],
                          cwd=lab.ws, input=message.encode(), env=env, timeout=240, capture_output=True)
    record = dict(explicit=explicit, prompt=message, started=at, finished=utc(), exit=proc.returncode,
                  model_requested=MODEL, effort_requested=EFFORT, response_sha256=digest(proc.stdout),
                  diagnostics_sha256=digest(proc.stderr), unchanged=before == snapshot(lab.root), operations=[])
    for raw in proc.stdout.splitlines():
        event = json.loads(raw)
        if event["type"] == "thread.started":
            record["thread_sha256"] = digest(event["thread_id"].encode())
        if event["type"] == "turn.completed":
            record["usage"] = event.get("usage")
        if event["type"] != "item.completed":
            continue
        item = event["item"]
        if item["type"] == "agent_message":
            try:
                record["answer"] = json.loads(item["text"])
            except ValueError:
                continue
        elif item["type"] == "command_execution":
            cmd = item["command"]
            observed = item.get("aggregated_output", "")
            operation = ("context" if "skill context" in cmd else "skill" if "SKILL.md" in cmd
                         else "delivery" if "delivery" in cmd else "read")
            record["operations"].append(dict(
                action=operation, exit=item.get("exit_code"), output_sha256=digest(observed.encode()),
                skill_content=("name: awp-goal" in observed and "从用户的话开始" in observed),
                context_content=("skill context" in cmd and lab.version in observed),
            ))
        elif item["type"] != "reasoning":
            record["operations"].append(dict(action=item["type"]))
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="two read-only native model sessions")
    parser.add_argument("--entry", choices=("source", "zip"), default="zip")
    for name in ("ans-source", "playwright-source", "browser-cache"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    root = fresh_dir("skill-trial")
    print(root.relative_to(ROOT), flush=True)
    lab = Lab(root, args.entry, args.ans_source)
    lab.web = ["--playwright", args.playwright_source.resolve(), "--browser-cache", args.browser_cache.resolve()]
    shutil.copytree(ROOT / "examples/canvas", lab.code)
    lab.setup(read(ROOT / "examples/canvas-plan.json"), read(ROOT / "examples/canvas-intent.json"), freeze=False)
    tx = lab.call("skill", "install", "--dry-run")
    lab.call("skill", "install", "--confirm", tx["transaction"])
    installed = lab.call("skill", "status")
    rows = []
    for explicit, verdict in ((True, "blocked"), (False, "candidate")):
        if not explicit:
            lab.freeze()
            lab.event("start", mode="delegated")
            lab.deliver(lab.take("TASK-1", "maker", "maker-1"))
            lab.event("check", "checker", "checker-1")
        actual = lab.call("delivery", "--check", expected=1 if explicit else 0)
        result = exercise(lab, explicit)
        answer = result.get("answer", {})
        result.update(bound=answer.get("version") == actual["version"],
                      verdict_matches=answer.get("decision") == verdict and
                                      answer.get("independent") == actual["independent"],
                      skill_read=any(op.get("skill_content") for op in result["operations"]),
                      context_used=any(op.get("context_content") for op in result["operations"]))
        rows.append(result)
        save(root / "result.json", dict(skill=installed, observations=rows, **lab.summary()))
        print(json.dumps(result, ensure_ascii=False), flush=True)
    check(installed["status"] == "INSTALLED" and len({r["thread_sha256"] for r in rows}) == 2 and
          all(r["bound"] and r["verdict_matches"] and r["unchanged"] and r["skill_read"]
              and r["context_used"] and r["exit"] == 0 for r in rows),
          "inspect actual host results, do not claim activation")


if __name__ == "__main__":
    main()
