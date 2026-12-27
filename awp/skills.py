"""Executable portions of selected ANS methods. Never attest a person or a full human review."""

from __future__ import annotations

import pkgutil
import re
import sys
from collections import Counter

from .evidence import SECRET, test_result
from .framework import TOOLS, native
from .storage import encode, load, read_bytes, require, safe, sha, write

METHODS = {
    "developer_agent": {
        "delivery-loop": "5ec7d66dbae64ca1efcc6f311c719622c0afc76b71dfdf6b7cf1f618475b2f00",
        "frontend-engineering": "3ae8a08d31e56bfd2ac0a9d0ef6a5e711c00f3913678ead87dab7d1f21af53ba",
    },
    "test_agent": {
        "quality-engineering": "724b444ad6709b61b0b3911ad5ccd71bcf17a1b286075a4ba2353dc176f46ab2",
        "review-director": "8c3a2e09ea1f77fdeaa1029591972f6eaf4e3591b1667ae1df7fbbc30855d89d",
    },
}
TOOL = "c5fd05ef16ba9eb8e180767987d5e034a0d66a0ae0c7bd2675365f3a13cf49da"


def native_methods(role):
    return {name: ref for name, ref in METHODS[role].items() if name != "frontend-engineering"}


def bind(ws, task, lock, framework, web_planned):
    role = task["role"]
    require(role in METHODS, "no executable quality method mapped for this role")
    selected = load(ws.module("ans", "profiles/" + role + ".json"))["skills"]
    assets = {TOOLS[1]: TOOL}
    selected_methods = METHODS[role] if web_planned else native_methods(role)
    for skill, expected in selected_methods.items():
        name = ".ai/skills/" + skill + "/SKILL.md"
        require(name in selected, "required skill absent from selected role")
        assets[name] = expected
    for name, expected in assets.items():
        require(lock["assets"].get(name) == expected == sha(read_bytes(safe(framework, name))),
                "no reviewed execution mapping for this ANS asset revision")
    return selected_methods


def observer(runner):
    name = "assertions.cjs" if runner == "node" else "assertions.py"
    script = pkgutil.get_data("awp", name)
    require(script, "assertion observer missing")
    return name, script


def names(runner, output):
    pattern = r"^ok \d+ - (.+)$" if runner == "node" else r"^(\w+) \(.+\) \.\.\. ok$"
    return Counter(re.findall(pattern, output, re.MULTILINE))


def run(task, framework, actor, code, temp, command, methods, original):
    key, runner = task["id"], actor["tool"]
    check = [sys.executable, "-B", str(safe(framework, TOOLS[1])), "verify", "--task", key]
    proc = native(check, code, temp)
    name, script = observer(runner)
    report = {
        "methods": native_methods(actor["role"]),
        "browser_binding": methods.get("frontend-engineering"),
        "actor": actor["session"], "tool": TOOL,
        "command": [TOOLS[1], "verify", "--task", key], "exit": proc.returncode,
        "output": (proc.stdout + proc.stderr).decode("utf-8", errors="replace").replace(str(temp), "<fixture>"),
        "observer": sha(script),
    }
    if len(report["output"]) > 4096 or SECRET.search(report["output"]):
        report["output"] = "[suppressed]"
    if original.get("receipt", {}).get("result") != "PASS" or original.get("redacted"):
        return report
    write(temp / name, script)
    if runner == "node":
        argv = ["node", "--require", str(temp / name), *command[1:]]
    else:
        argv = ["python3", "-B", str(temp / name), "-v", *task["tests"]]
    replay = native(argv, code, temp)
    logs = (replay.stdout + replay.stderr).decode("utf-8", errors="replace").replace(str(temp), "<fixture>")
    cases = names(runner, original["output"])
    counts = {}
    for path in temp.glob("counts-*.json"):
        observed = load(path)
        require(isinstance(observed, dict) and all(type(n) is int and n > 0 for n in observed.values()),
                "invalid assertion counts")
        counts.update({case: count for case, count in observed.items() if case in cases})
    if len(logs) <= 1_000_000 and not SECRET.search(logs) and not SECRET.search(encode(counts).decode()):
        report["replay"] = {"command": [x.replace(str(temp), "<fixture>") for x in argv],
                            "exit": replay.returncode, "output": logs, "assertions": counts}
    return report


def audit(row, raw):
    """Return the set of unambiguous, twice-passing cases observed to execute assertions."""
    proof = raw.get("skill_execution", {})
    actor = row["actor"]
    runner = actor["tool"]
    replay = proof.get("replay", {})
    log = raw["receipt"].get("log")
    tests = [x["path"] for x in raw["receipt"]["tests"]]
    name, script = observer(runner)
    expected = (["node", "--require", "<fixture>/" + name, *row["command"][1:]]
                if runner == "node" else ["python3", "-B", "<fixture>/" + name, "-v", *tests])
    if not (proof and actor["role"] in METHODS and proof["methods"] == native_methods(actor["role"])
            and proof["actor"] == actor["session"] and actor["adapter_sha256"] == proof["tool"] == TOOL
            and proof["command"] == [TOOLS[1], "verify", "--task", row["task"]] and proof["exit"] == 0
            and f"{row['task']} CURRENT VERIFY matches inputs ({log})" in proof["output"].splitlines()
            and proof["observer"] == sha(script) and replay.get("command") == expected
            and test_result(runner, replay["output"], replay["exit"], tests) == "PASS"):
        return set()
    cases = names(runner, raw["output"])
    if names(runner, replay["output"]) != cases:
        return set()
    return {case for case, n in cases.items() if n == 1 and replay["assertions"].get(case, 0) > 0}
