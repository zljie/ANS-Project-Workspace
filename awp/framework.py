"""ANS adapter. Execute only an operator-selected Git object in a disposable directory."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .contracts import validate
from .git import blob, commit_id, environment, git, repository
from .storage import (
    clean_path,
    decode,
    digest,
    explicit,
    inventory,
    load,
    read_bytes,
    require,
    safe,
    sha,
    timeout,
    write,
)

BOOTSTRAP = ("initdir.sh", "00_AI_WARMUP.md")
MANIFEST = ".ai/framework-version"
REGISTRY = "schema/collaboration/registry.json"
TOOLS = (".ai/tools/check_framework.py", ".ai/tools/evidence.py", ".ai/tools/project_context.py")
LOCK = "ans.lock.yaml"


def source_identity(root, commit):
    url = git(root, "config", "--get", "remote.origin.url", optional=True) or ""
    match = re.fullmatch(r"(?:https://|git@|ssh://git@)github\.com[/:]([\w.-]+/[\w.-]+)", url)
    if match:
        return "github.com/" + match[1].removesuffix(".git")
    roots = git(root, "rev-list", "--max-parents=0", commit).splitlines()
    return "local-git:" + digest(sorted(roots))


def source(path, commit):
    require(path and commit, "supply --ans-source and --ans-commit for a trusted local checkout")
    root = explicit(path)
    commit_id(commit)
    repository(root)
    require(git(root, "cat-file", "-t", commit, optional=True) == "commit", "ANS commit unavailable")
    files = {}
    for name in BOOTSTRAP:
        entry = git(root, "ls-tree", commit, "--", name)
        require(entry.startswith(("100644 blob ", "100755 blob ")), f"missing ANS bootstrap: {name}")
        files[name] = blob(root, commit, name)
    return root, source_identity(root, commit), files


def native(argv, cwd, temp):
    env = dict(environment(), HOME=str(temp), TMPDIR=str(temp), PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True, timeout=timeout(90), check=False)


def version_file(raw, *, preview_bootstrap=None):
    lines = raw.decode("utf-8").splitlines()
    headers, files = {}, {}
    in_files = False
    for line in lines:
        if not line or line.startswith("#"):
            continue
        if line == "files:":
            require(not in_files, "duplicate framework file list")
            in_files = True
        elif not in_files:
            field, sep, value = line.partition(": ")
            require(sep and field not in headers, "invalid framework version metadata")
            headers[field] = value
        else:
            value, sep, name = line.partition("  ")
            require(
                sep and re.fullmatch("[a-f0-9]{64}", value) and name not in files,
                "invalid framework file digest",
            )
            files[clean_path(name)] = value
    # ANS --upgrade compares bootstrap files outside its generated reference tree.
    if preview_bootstrap is not None:
        for name, value in preview_bootstrap.items():
            require(name not in files or files[name] == value, "upgrade bootstrap digest mismatch")
        script_hash = preview_bootstrap["initdir.sh"]
    else:
        require(all(k in files for k in BOOTSTRAP), "missing installed ANS bootstrap")
        script_hash = files["initdir.sh"]
    require(
        headers.get("framework_version") and all(k in files for k in (REGISTRY, *TOOLS)),
        "incomplete ANS framework-version or missing required native tool",
    )
    require(
        headers.get("initialized_by") == headers.get("last_run_by") == script_hash,
        "framework initializer identity mismatch",
    )
    return headers["framework_version"], files


def executable(root, assets):
    return sorted(name for name in assets if safe(root, name).stat().st_mode & 0o100)


def build(temp, files, origin, args):
    stage = temp / "reference"
    for name, raw in files.items():
        write(stage / name, raw)
    result = native(["bash", "./initdir.sh"], stage, temp)
    require(result.returncode == 0, f"ANS initdir.sh exit {result.returncode}, lock unchanged")
    assets = inventory(stage)
    version, recorded = version_file(read_bytes(safe(stage, MANIFEST)))
    require(not args.ans_version or version == args.ans_version, "ANS version mismatch")
    require(all(assets.get(n) == value for n, value in recorded.items()), "installed asset digest mismatch")
    bootstrap = {name: sha(raw) for name, raw in files.items()}
    require(all(assets.get(n) == v for n, v in bootstrap.items()), "bootstrap changed during installation")
    check = native([sys.executable, "-B", TOOLS[0], "--json"], stage, temp)
    require(check.returncode == 0, f"ANS check_framework.py exit {check.returncode}")
    report = decode(check.stdout, "ANS check_framework")
    require(
        isinstance(report, dict)
        and isinstance(report.get("summary"), dict)
        and report["summary"].get("errors") == 0,
        "invalid ANS framework report",
    )
    lock = validate(
        "lock",
        {
            "schema": "awp-ans-lock/1",
            "version": version,
            "source": origin,
            "commit": args.ans_commit,
            "bootstrap": bootstrap,
            "framework_manifest": assets[MANIFEST],
            "assets": assets,
            "executable": executable(stage, assets),
            "compatibility": "initdir/framework-version-v1",
        },
    )
    return lock, stage, report["summary"]


def get_lock(ws):
    lock = validate("lock", load(ws.module("ans", LOCK)))
    require(
        set(lock["bootstrap"]) == set(BOOTSTRAP)
        and all(lock["assets"].get(n) == h for n, h in lock["bootstrap"].items())
        and lock["assets"].get(MANIFEST) == lock["framework_manifest"],
        "lock inconsistent",
    )
    for name in lock["assets"]:
        clean_path(name)
    return lock


def installation(ws, lock):
    return ws.local("ans/" + lock["commit"])


def provenance(ws, lock):
    """A local binding anchors a portable lock to the source used on this host."""
    path = ws.local("framework-source.json")
    binding = load(path)
    require(
        isinstance(binding, dict)
        and binding.get("lock") == digest(lock)
        and isinstance(binding.get("path"), str)
        and Path(binding["path"]).is_absolute(),
        "ANS source binding or lock changed",
    )
    root, name, files = source(binding["path"], lock["commit"])
    require(
        str(root) == binding["path"]
        and name == lock["source"]
        and {n: sha(raw) for n, raw in files.items()} == lock["bootstrap"],
        "ANS Git source mismatch",
    )


def drift(ws, lock):
    root = installation(ws, lock)
    files = inventory(root)
    original = lock["assets"]
    changes = {n for n in set(files) | set(original) if original.get(n) != files.get(n)}
    changes.update(set(executable(root, files)) ^ set(lock["executable"]))
    if MANIFEST not in changes:
        version, recorded = version_file(read_bytes(safe(root, MANIFEST)))
        require(
            lock["version"] == version and all(original.get(n) == h for n, h in recorded.items()),
            "framework-version disagrees with the lock",
        )
    return sorted(changes)


def verify_installation(ws):
    lock = get_lock(ws)
    provenance(ws, lock)
    changes = drift(ws, lock)
    require(not changes, "ANS asset drift: " + ", ".join(changes[:10]))
    return lock


def native_preview(ws, lock, args):
    """Run ANS's own three-way classification against an isolated snapshot, never --apply."""
    _, origin, files = source(args.ans_source, args.ans_commit)
    base = installation(ws, lock)
    require(
        sha(read_bytes(safe(base, MANIFEST))) == lock["framework_manifest"],
        "framework-version changed, restore before preview",
    )
    with tempfile.TemporaryDirectory(prefix="awp-upgrade-") as temp:
        temp = Path(temp).resolve()
        mirror = temp / "current"
        for name in lock["assets"]:
            path = safe(base, name)
            if path.exists():
                write(safe(mirror, name), read_bytes(path))
        for name, raw in files.items():
            write(temp / name, raw)
        result = native(["bash", str(temp / "initdir.sh"), "--upgrade"], mirror, temp)
        require(result.returncode == 0, f"ANS upgrade analysis exit {result.returncode}")
        reports = list(temp.glob("ai-scrum-upgrade.*/report.md"))
        require(len(reports) == 1, "unsupported ANS upgrade report")
        ref = reports[0].parent / "ref"
        bootstrap = {name: sha(content) for name, content in files.items()}
        version, recorded = version_file(read_bytes(safe(ref, MANIFEST)), preview_bootstrap=bootstrap)
        generated = inventory(ref)
        require(
            all(generated.get(name) == h for name, h in recorded.items()),
            "ANS upgrade target asset digest mismatch",
        )
        require(
            all(sha(read_bytes(safe(temp, name))) == h for name, h in bootstrap.items()),
            "ANS upgrade bootstrap changed",
        )
        require(not args.ans_version or version == args.ans_version, "upgrade target version mismatch")
        changes = parse_report(read_bytes(reports[0]).decode("utf-8"), result.stdout.decode("utf-8"))
        return {
            "source": origin,
            "commit": args.ans_commit,
            "version": version,
            "bootstrap": bootstrap,
            "verified_reference_assets": len(recorded),
        }, changes


def parse_report(text, output):
    counts = re.search(r"^UPGRADE_ANALYSIS (.+)$", output, re.MULTILINE)
    require(counts, "missing ANS upgrade counts")
    expected = {k.upper(): int(v) for k, v in re.findall(r"(\w+)=(\d+)", counts[1])}
    result = {key: [] for key in ("NEW", "UPDATE", "MERGE", "REVIEW", "LOCAL", "OBSOLETE", "CURRENT")}
    section = None
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:]
        if line.startswith("### "):
            section = None
        match = re.fullmatch(r"- `(.+)`", line)
        if section in result and match:
            result[section].append(clean_path(match[1]))
    require({k: len(v) for k, v in result.items()} == expected, "unrecognized ANS upgrade classification")
    return result
