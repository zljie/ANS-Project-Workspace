"""Read-only host adapters. These checks can refuse an action, never grant a lease."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import alignment, semantic_rules, semantics
from .coordination import instant
from .git import git, repository
from .storage import decode, now, require, safe


def guard(ws, state, args):
    flow = state["loop"]
    body, version, _, _ = alignment.current(ws)
    require(body and body.get("semantic") and version == args.version and state["alignment"]["status"] == "FROZEN",
            "AWP contract is absent or superseded")
    lease = flow["leases"].get(args.task)
    require(lease and (lease["id"], lease["actor"], lease["session"]) == (args.lease, args.actor, args.session)
            and not flow["attention"] and flow["phase"] in ("RUNNING", "REPAIR")
            and not state["gaps"], "AWP lease is inactive or outside this session")
    require("bus" not in flow or lease.get("ack_at"), "acknowledge the role packet before acting")
    worker = safe(ws.root, lease["checkout"])
    require(Path.cwd().resolve() == worker, "hook must run in the leased checkout")
    repository(worker)
    model = semantics.reviewed(ws, state, body, flow["indexes"])
    spec = next(x for x in body["intent"]["slices"] if x["task"] == args.task)
    task = state["records"]["task"][args.task]
    require(lease["commits"][task["repo"]] == flow["commits"][task["repo"]],
            "worker snapshot has moved, request a new checkout")
    if args.host == "git-pre-commit":
        # An alternate temporary index (e.g. a partial commit) is not checked here.
        actual = Path(os.environ.get("GIT_INDEX_FILE", ".git/index")).resolve()
        require(actual == worker / ".git/index", "alternate Git index is outside this adapter")
        base = lease["commits"][task["repo"]]
        require(git(worker, "merge-base", "--is-ancestor", base, "HEAD", optional=True) is not None,
                "worker history diverged from lease")
        changed = git(worker, "diff", "--cached", "--no-ext-diff", "--no-renames", "--name-only",
                      "-z", base, "--", binary=True)
        paths = [p.decode() for p in changed.split(b"\0") if p]
        require(set(paths) <= set(spec["paths"]), "staged path outside leased scope")
        for path in paths:
            row = git(worker, "--literal-pathspecs", "ls-files", "--stage", "-z", "--", path, binary=True)
            require(row.startswith((b"100644 ", b"100755 ")), "expected a regular staged file")
        result = semantic_rules.evaluate(model, {"pre_action"}, task=args.task, paths=paths)
        semantic_rules.enforce(result)
    else:
        raw = sys.stdin.buffer.read(65537)
        require(len(raw) <= 65536, "prompt hook input too large")
        payload = decode(raw, "Codex hook")
        require(isinstance(payload, dict) and payload.get("hook_event_name") == "UserPromptSubmit"
                and payload.get("cwd") == str(worker), "expected a Codex UserPromptSubmit in this checkout")
        context = semantics.task_view(model, args.task, version)
        result = {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "AWP reviewed task data only. No permissions granted.\n" +
                                 json.dumps(context, ensure_ascii=False, sort_keys=True)}}
    require(instant(now()) < instant(lease["until"]), "AWP lease expired during hook")
    return result, 0
