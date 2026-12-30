"""Evidence is append-only. Recompute the verdict from a native receipt and output on every read."""

from __future__ import annotations

import hmac
import os
import re

from .contracts import validate
from .storage import decode, digest, encode, now, read_bytes, require, sha, write

FOLDERS = {
    "artifact": "artifacts",
    "run": "runs",
    "verification": "verifications",
    "release": "releases",
    "acceptance": "acceptance",
    "raw": "raw",
    "independent": "independent",
    "delivery-candidate": "candidates",
}
SECRET = re.compile(
    r"(?i)(?:-----BEGIN .*PRIVATE KEY|(?:password|passwd|secret|token|api[-_]?key)"
    r"\s*[:=]\s*\S+|bearer\s+\S+|(?:sk-|gh[pousr]_)[a-z0-9_-]{15,}|"
    r"://[^/\s]+:[^/\s]+@)"
)


def command_for(runner, tests):
    pattern = r"[\w./-]+\.py" if runner == "unittest" else r"[\w./-]+\.[cm]?js"
    require(
        all(not name.startswith("-") and re.fullmatch(pattern, name) for name in tests),
        "test file type or path does not match the selected runner",
    )
    prefix = (
        ["python3", "-B", "-m", "unittest", "-v"]
        if runner == "unittest"
        else ["node", "--test", "--test-reporter=tap"]
    )
    return prefix + tests


def sanitize(record, output, adapter, pack, temp):
    """Keep fixture logs private. Suppress the entire output on common credential patterns."""
    result = {"receipt": record, "pack": pack, "redacted": False}
    for key, raw in (("output", output), ("adapter", adapter)):
        text = raw.decode("utf-8", errors="replace").replace(str(temp), "<fixture>")
        if SECRET.search(text) or len(raw) > 1_000_000:
            text = f"[suppressed, sha256={sha(raw)}]"
            result["redacted"] = True
        result[key] = text
    if SECRET.search(encode(record).decode("utf-8")):
        result.update(receipt={}, redacted=True)
    return result


def test_result(runner, output, code, tests):
    """Exit 0 alone cannot establish that a test ran. Setup failures are not assertions."""
    if runner == "unittest":
        summary = re.findall(r"^Ran (\d+) tests? in ", output, re.MULTILINE)
        if len(summary) == 1 and int(summary[0]) > 0:
            if code == 0 and output.rstrip().endswith("\nOK"):
                return "PASS"
            if code == 1 and re.search(r"^FAILED \(failures=\d+\)\s*\Z", output, re.MULTILINE):
                return "FAIL"
    else:
        totals = dict(re.findall(r"^# (tests|pass|fail|skipped|cancelled|todo) (\d+)$", output, re.MULTILINE))
        if any(f"# Subtest: {name}\n" in output for name in tests):
            return "BLOCKED"  # Node can count an empty file as a passing test.
        if totals.get("tests", "0") != "0" and all(
            totals.get(k) == "0" for k in ("skipped", "cancelled", "todo")
        ):
            if code == 0 and totals["tests"] == totals.get("pass") and totals.get("fail") == "0":
                return "PASS"
            if code == 1 and "ERR_ASSERTION" in output and totals.get("fail", "0") != "0":
                return "FAIL"
    return "BLOCKED"


def check_pack(pack, artifact):
    """Cross-check the native snapshot against this exact artifact, including the other repositories."""
    sources = pack.get("sources")
    require(isinstance(sources, dict), "missing Context Pack sources")
    for group, expected in (
        ("requirements", {"candidate.json": digest(artifact["candidate"])}),
        ("implementation", {"code/" + k: v for k, v in artifact["inputs"].items()}),
        ("tests", {"code/" + k: v for k, v in artifact["tests"].items()}),
    ):
        entries = sources.get(group)
        require(
            isinstance(entries, list)
            and all(isinstance(e, dict) and isinstance(e.get("ref"), str) for e in entries),
            f"invalid Context Pack {group}",
        )
        actual = {e["ref"]: e.get("sha256") for e in entries}
        require(
            len(actual) == len(entries)
            and all(actual.get(k) == v for k, v in expected.items())
            and (group == "requirements" or actual == expected),
            f"Context Pack {group} mismatch",
        )


def verdict(artifact, run, raw):
    require(
        isinstance(raw, dict)
        and isinstance(raw.get("output"), str)
        and isinstance(raw.get("receipt"), dict)
        and isinstance(raw.get("pack"), dict),
        "invalid raw evidence",
    )
    if not run["stable"]:
        return "BLOCKED", "inputs or context changed during execution"
    if raw.get("redacted") is not False:
        return "BLOCKED", "log suppressed for confidentiality or size"
    if run["exit_code"] is None:
        return "BLOCKED", "ANS did not return a complete execution receipt"
    record, pack = raw["receipt"], raw["pack"]
    require(
        pack.get("schema") == "project-context-pack/v1"
        and pack.get("authorization") == "not_granted"
        and pack.get("agent_dispatch") == "not_performed",
        "invalid ANS Context Pack",
    )
    check_pack(pack, artifact)
    command = run["command"]
    covers = [run["story"] + "#" + ac for ac in run["ac"]]
    candidate = artifact["candidate"]
    require(
        artifact["repo"] in candidate["commits"] and candidate["environment"]["kind"] == "fixture",
        "invalid verification scope",
    )
    revision = {"vcs": "git", "commit": candidate["commits"][artifact["repo"]], "dirty": False}
    require(
        record.get("task") == run["task"]
        and record.get("command") == command
        and record.get("covers") == covers
        and record.get("phase") == "verify"
        and record.get("mode") == "post_dev_verify"
        and record.get("revision") == revision
        and record.get("exit_code") == run["exit_code"],
        "ANS execution receipt mismatch",
    )
    test_files, files = artifact["tests"], {**artifact["inputs"], **artifact["tests"]}
    for name, expected in (("inputs", files), ("tests", test_files)):
        values = record.get(name)
        require(
            isinstance(values, list)
            and len(values) == len(expected)
            and all(isinstance(x, dict) and isinstance(x.get("path"), str) for x in values),
            f"invalid native {name}",
        )
        require({v["path"]: v.get("sha256") for v in values} == expected, f"ANS {name} mismatch")
    tests = [entry["path"] for entry in record["tests"]]
    runner = run["actor"]["tool"]
    require(command == command_for(runner, tests), "test command does not match bound tests")
    outcome = test_result(runner, raw["output"], run["exit_code"], tests)
    if (
        outcome == "PASS"
        and record.get("valid") is True
        and record.get("result") == "PASS"
        and not record.get("problems")
        and run["adapter_exit"] == 0
    ):
        return "PASS", "native verification and test summary agree (fixture)"
    if outcome == "FAIL" and record.get("result") == "FAIL" and run["adapter_exit"] == 1:
        return "FAIL", "fixture assertion failed"
    return "BLOCKED", "setup, skipped, absent or unrecognized test outcome"


def filename(ws, kind, key):
    require(isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key), "invalid evidence ID")
    return ws.module("evidence", f"{FOLDERS[kind]}/{key}.json")


def store(ws, kind, data):
    if kind != "raw":
        validate(kind, data)
    key = digest(data)
    write(filename(ws, kind, key), data, reuse=True)
    return key


def read(ws, kind, key):
    raw = read_bytes(filename(ws, kind, key))
    require(sha(raw) == key, f"{kind} digest mismatch: {key}")
    data = decode(raw, kind)
    if kind != "raw":
        validate(kind, data)
        require(data["project"] == ws.project["id"], f"foreign {kind}")
    return data


def ids(ws, kind):
    root = ws.module("evidence", FOLDERS[kind])
    require(root.is_dir(), f"missing evidence folder: {kind}")
    for path in sorted(root.iterdir()):
        if path.name == ".gitkeep":
            continue
        require(path.suffix == ".json" and not path.is_symlink(), f"unmapped or unsafe {kind}")
        yield path.stem


def proof(ws, run_id, create=False):
    """Local origin check only. A workspace writer is not an authenticated business signer."""
    path = ws.local("receipt.key")
    if not path.exists():
        if not create:
            return None
        write(path, os.urandom(32))
    key = read_bytes(path)
    require(len(key) == 32 and not (path.stat().st_mode & 0o077), "unprotected local receipt key")
    return hmac.digest(key, run_id.encode("ascii"), "sha256").hex()


def publish(ws, artifact, run, raw):
    ws.protect_raw(digest(raw) + ".json")
    previous = None
    for verification_id in ids(ws, "verification"):
        item = read(ws, "verification", verification_id)
        earlier = read(ws, "run", item["run"])
        if earlier["task"] == run["task"]:
            candidate = (earlier["published_at"], verification_id)
            previous = max(candidate, previous) if previous else candidate
    run.update(
        artifact=digest(artifact),
        raw=digest(raw),
        published_at=now(),
        previous=previous[1] if previous else None,
    )
    result, reason = verdict(artifact, run, raw)
    # The verification is the publication point. Interrupted earlier files grant no coverage.
    store(ws, "raw", raw)
    store(ws, "artifact", artifact)
    ref = store(ws, "run", run)
    record = {
        "schema": "awp-verification/1",
        "project": ws.project["id"],
        "run": ref,
        "result": result,
        "reason": reason,
        "proof": proof(ws, ref, create=True),
    }
    key = store(ws, "verification", record)
    return summary(key, record, run, artifact)


def summary(key, item, run, artifact):
    return {
        "id": key,
        "run": item["run"],
        "result": item["result"],
        "reason": item["reason"],
        "candidate": artifact["candidate"],
        **{
            k: run[k]
            for k in (
                "task",
                "story",
                "goal",
                "ac",
                "actor",
                "at",
                "published_at",
                "command",
                "exit_code",
                "adapter_exit",
                "raw",
                "previous",
                "artifact",
            )
        },
    }
