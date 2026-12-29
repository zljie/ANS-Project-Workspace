"""Opt-in fixture verification through installed ANS tools, never a shell command from a document."""

from __future__ import annotations

import os
import socket
import sys
import tempfile
from pathlib import Path

from . import evidence, skills
from .ans import standard
from .audit import history
from .contracts import validate
from .framework import TOOLS, get_lock, installation, native
from .git import blob, git, snapshot
from .project import Workspace
from .records import by_task, task_candidate
from .storage import (
    Problem,
    clean_path,
    decode,
    digest,
    inventory,
    load,
    locked,
    now,
    read_bytes,
    require,
    safe,
    sensitive,
    sha,
    write,
)
from .view import inspect


def checkout(root, commit, dest):
    """Materialize only the committed fixture. Exclude native receipts from the temp Git diff."""
    entries = git(root, "ls-tree", "-r", "-z", commit, binary=True).split(b"\0")
    for entry in entries:
        if not entry:
            continue
        meta, _, path = entry.partition(b"\t")
        name = clean_path(path.decode("utf-8"))
        require(
            meta.startswith((b"100644 blob ", b"100755 blob "))
            and not sensitive(name)
            and not name.startswith("raw/evidence/"),
            "fixture has protected inputs, links or submodules",
        )
    dest.mkdir()
    git(dest, "init", "-q", "--template=")
    git(
        dest,
        "fetch",
        "-q",
        "--no-tags",
        "--no-recurse-submodules",
        "--depth=1",
        str(root),
        commit,
        local=True,
    )
    git(dest, "checkout", "-q", "--detach", commit)
    write(dest / ".git/info/exclude", b"/raw/evidence/\n")
    require(not snapshot(dest)["dirty"], "unclean temporary checkout")


def project_sources(ws, instance, task):
    """Bind the selected project files explicitly in the native pack, without embedding their bodies."""
    profile = "profiles/" + task["role"] + ".json"
    role = validate("profile", load(ws.module("ans", profile)))
    refs = [profile, "bindings/" + task["repo"] + ".json"]
    refs.extend("skills/" + name for name in role["extensions"])
    refs.extend("policies/" + name for name in inventory(ws.module("ans", "policies")))
    for name in refs:
        require(not sensitive(name), "sensitive project policy or extension")
        yield "ans/" + name, ws.module("ans", name)
    for name in instance["standards"]:
        yield "wiki/" + name, standard(ws, name)


def context(ws, temp, framework, candidate, goal, story, task, checkout_dir, state):
    directory = temp / "context"
    instance = state["ans"]["instance"]
    docs = {
        "goal.json": goal,
        "story.json": story,
        "task.json": task,
        "candidate.json": candidate,
        "instance.json": instance,
    }
    for name, data in docs.items():
        write(directory / name, data)
    groups = {
        "architecture": ["instance.json"],
        "database": [],
        "interfaces": [],
        "requirements": ["story.json", "candidate.json"],
        "tests": [],
        "implementation": [],
    }
    aligned = state.get("alignment")
    if aligned and aligned["status"] == "FROZEN" and aligned["goal"] == goal["id"]:
        data = read_bytes(safe(ws.root, aligned["contract"]))
        require(sha(data) == aligned["version"], "delivery contract changed while preparing context")
        write(directory / "delivery.json", data)
        groups["requirements"].append("delivery.json")
    for name, source in project_sources(ws, instance, task):
        write(safe(directory, name), read_bytes(source))
        groups["architecture"].append(name)
    for decision in state["records"]["decision"].values():
        if decision["goal"] == goal["id"]:
            name = "decisions/" + decision["id"] + ".json"
            write(safe(directory, name), decision)
            groups["requirements"].append(name)
    for group, names in (("tests", task["tests"]), ("implementation", task["inputs"])):
        for name in names:
            entry = "code/" + name
            write(safe(directory, entry), read_bytes(safe(checkout_dir, name)))
            groups[group].append(entry)
    write(
        directory / "request.json",
        {
            "schema": "project-context-request/v1",
            "goal_ref": "goal.json",
            "task_ref": "task.json",
            "sources": groups,
        },
    )
    cmd = [sys.executable, "-B", str(safe(framework, TOOLS[2]))]
    created = native(cmd + ["build", "--spec", "request.json", "--output", "pack.json"], directory, temp)
    require(created.returncode == 0, f"ANS context build failed ({created.returncode})")
    checked = native(cmd + ["check", "--pack", "pack.json"], directory, temp)
    require(
        checked.returncode == 0 and decode(checked.stdout, "context check").get("current") is True,
        "ANS context check failed",
    )
    return load(directory / "pack.json")


def identity(runner, version, task, lock):
    return {
        "kind": "local_process",
        "account": f"uid:{os.geteuid()}",
        "host": sha(socket.gethostname().encode()),
        "session": sha(os.urandom(32)),
        "role": task["role"],
        "tool": runner,
        "version": version,
        "adapter_sha256": lock["assets"][TOOLS[1]],
    }


def check_ready(state, key):
    require(not state["errors"] and not state["gaps"], " | ".join(state["errors"] + state["gaps"]))
    goal, story, task = by_task(state["records"], key)
    require(goal["status"] == "confirmed" and goal["authorization"], "Goal not authorized")
    require(not task["blockers"], "task has unresolved blockers")
    env = state["environments"][task["env"]]
    require(
        env["kind"] == "fixture" and env["authorization"] and not env["credential_ref"],
        "verification accepts credential-free authorized fixtures only",
    )
    return goal, story, task


def run(ws, state, key, runner, temp, assurance=False):
    goal, story, task = check_ready(state, key)
    command = evidence.command_for(runner, task["tests"])
    candidate = task_candidate(state, key)
    lock = get_lock(ws)
    framework = installation(ws, lock)
    methods = None
    if assurance:
        web_planned = any(item["repo"] == task["repo"] for item in state["quality_contract"]["web"])
        methods = skills.bind(ws, task, lock, framework, web_planned)
    repo = task["repo"]
    root = ws.location(ws.repos[repo])
    code = temp / "code"
    commit = candidate["commits"][repo]
    checkout(root, commit, code)
    artifact = {"schema": "awp-artifact/1", "project": ws.project["id"], "candidate": candidate, "repo": repo}
    for group in ("inputs", "tests"):
        artifact[group] = {}
        for name in task[group]:
            raw = blob(code, commit, name)
            require(
                read_bytes(safe(code, name)) == raw == read_bytes(safe(root, name)),
                f"{name}: file differs from the committed input",
            )
            artifact[group][name] = sha(raw)
    pack = context(ws, temp, framework, candidate, goal, story, task, code, state)
    tool = native([command[0], "--version"], temp, temp)
    require(tool.returncode == 0, "test tool not available")
    actor = identity(runner, tool.stdout.decode("utf-8").strip(), task, lock)
    covers = [story["id"] + "#" + ac for ac in task["ac"]]
    argv = [
        sys.executable,
        "-B",
        str(safe(framework, TOOLS[1])),
        "run",
        "--phase",
        "verify",
        "--task",
        key,
        "--tests",
        *task["tests"],
        "--covers",
        *covers,
        "--inputs",
        *task["inputs"],
        "--",
        *command,
    ]
    at = now()
    proc = native(argv, code, temp)
    directory = safe(code, "raw/evidence/" + key)
    receipts = list(directory.glob("*-verify.json"))
    require(len(receipts) <= 1, "ambiguous ANS verify receipts")
    record, output, exit_code = {}, b"", None
    if receipts:
        file = receipts[0]
        record = load(file)
        log = file.with_suffix(".log")
        require(
            isinstance(record, dict) and record.get("log") == log.relative_to(code).as_posix(),
            "ANS receipt points to unexpected log",
        )
        output = read_bytes(log)
        exit_code = record.get("exit_code")
    raw = evidence.sanitize(record, output, proc.stdout + proc.stderr, pack, temp)
    if methods:
        raw["skill_execution"] = skills.run(task, framework, actor, code, temp, command, methods, raw)
    current = snapshot(code)
    stable = not current["dirty"] and not current["unchecked_paths"] and current["commit"] == commit
    record_data = {
        "schema": "awp-run/1",
        "project": ws.project["id"],
        "task": key,
        "goal": goal["id"],
        "story": story["id"],
        "ac": task["ac"],
        "actor": actor,
        "at": at,
        "command": command,
        "exit_code": exit_code,
        "adapter_exit": proc.returncode,
        "stable": stable,
    }
    return artifact, record_data, raw


def verify(root, args):
    # No workspace lock while running tests. Freeze, run, then re-read before publication.
    with locked(root, shared=True):
        ws = Workspace(root)
        from .transactions import writable
        writable(ws)
        state = inspect(ws)
        check_ready(state, args.task)
        if getattr(args, "assurance", False):
            require(digest(state["candidate"]) == args.baseline, "candidate changed before task verification")
        # Missing local material or an interrupted run may be recovered by retesting.
        # Corrupt historical records must be investigated before extending the chain.
        history(ws, {**state, "gaps": []})
    with tempfile.TemporaryDirectory(prefix="awp-test-run-") as directory:
        artifact, record, raw = run(ws, state, args.task, args.runner, Path(directory).resolve(),
                                    getattr(args, "assurance", False))
    with locked(root):
        current = Workspace(root)
        require(current.project["id"] == ws.project["id"], "workspace identity changed during verification")
        writable(current)
        after = inspect(current)
        history(current, {**after, "gaps": []})
        try:
            check_ready(after, args.task)
            record["stable"] &= task_candidate(after, args.task) == artifact["candidate"]
        except Problem:
            record["stable"] = False
        return evidence.publish(current, artifact, record, raw)
