"""Git inspection with optional writes, hooks, replacement objects and network disabled."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .storage import Problem, require, sha, timeout


def environment():
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "LC_ALL": "C",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def git(root, *args, optional=False, binary=False, local=False):
    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.untrackedCache=false",
        "-c",
        "submodule.recurse=false",
        *args,
    ]
    env = environment()
    if local:
        env["GIT_ALLOW_PROTOCOL"] = "file"
    proc = subprocess.run(cmd, cwd=root, env=env, capture_output=True, timeout=timeout(30), check=False)
    if proc.returncode:
        if optional:
            return None
        raise Problem(f"git {args[0]} failed ({proc.returncode}) in {root.name}")
    return proc.stdout if binary else proc.stdout.decode("utf-8").rstrip("\n")


def repository(root: Path):
    require(root.is_dir() and not root.is_symlink(), "not a local repository root")
    marker = root / ".git"
    require(marker.exists() and not marker.is_symlink(), f"{root.name}: missing or unsafe .git")
    top = git(root, "rev-parse", "--show-toplevel")
    require(Path(top).resolve() == root, "expected the repository root")
    # A local clean filter is executable. Read-only inspection must not invoke it.
    filters = git(
        root, "config", "--includes", "--get-regexp", r"^filter\..*\.(clean|process)$", optional=True
    )
    require(not filters, "local filters require separate review")
    return (root / git(root, "rev-parse", "--git-common-dir")).resolve()


def commit_id(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", value),
        "full lowercase Git commit required",
    )
    return value


def snapshot(root):
    repository(root)
    commit = git(root, "rev-parse", "--verify", "HEAD^{commit}", optional=True)
    require(commit, f"{root.name}: no committed HEAD, commit in the source repository first")
    state = git(
        root,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--ignore-submodules=none",
        binary=True,
    )
    branch = git(root, "symbolic-ref", "--short", "-q", "HEAD", optional=True)
    # Porcelain alone omits assume-unchanged and skip-worktree entries, including
    # files outside the declared task inputs in other members of the candidate.
    tracked = git(root, "ls-files", "-v", "-z", binary=True).split(b"\0")
    unchecked = sum(row[:1] == b"S" or row[:1].islower() for row in tracked)
    return {
        "commit": commit_id(commit),
        "branch": branch,
        "dirty": bool(state),
        "unchecked_paths": unchecked,
        "changes": state.count(b"\0"),
        "porcelain_sha256": sha(state) if state else None,
    }


def blob(root, commit, name):
    ref = f"{commit_id(commit)}:{name}"
    require(git(root, "cat-file", "-t", ref, optional=True) == "blob", f"missing committed file: {name}")
    require(int(git(root, "cat-file", "-s", ref)) <= 4_000_000, f"oversize: {name}")
    return git(root, "cat-file", "blob", ref, binary=True)
