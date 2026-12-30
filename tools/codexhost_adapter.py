"""Optional local CLI adapter for the controlled synthetic handoff. No chats, shell or remote endpoints."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

PIN = "0.67.0"
ROLES = {"implementation": "ans-developer", "qa": "ans-test"}
MODEL = ("codex", "gpt-6.3-astra", "max")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def identifier(text):
    require(isinstance(text, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", text),
            "unsupported host identifier, reconcile the local Thread")
    return text


class CodexHost:
    """Only the installed, version-pinned and explicitly opted-in local CodexHost transport."""

    def __init__(self):
        command = os.environ.get("CODEXHOST_CLI_PATH") or shutil.which("codexhost")
        require(command and Path(command).is_absolute(), "no installed local CodexHost CLI")
        self.command = command
        version = subprocess.check_output([self.command, "--version"], text=True, timeout=10).strip()
        require(version == PIN, "CodexHost CLI version not qualified for this demonstration")
        directory = self._call(["role", "check"])
        require(directory["ok"], "CodexHost role catalog invalid")
        by_slug = {role["slug"]: role for role in directory["valid"]}
        for key in ROLES.values():
            row = by_slug[key]
            require((row["harnessId"], row["model"], row["thinkingOptionId"]) == MODEL,
                    "changed role defaults, review before using the sample")
        self.used = set()

    def _call(self, args, *, task=None, cwd=None, timeout=35):
        proc = subprocess.run([self.command, *args, "--format", "json"], text=True, cwd=cwd,
                              input=task, capture_output=True, timeout=timeout, check=False)
        if proc.returncode:
            # Never infer that a timed out or failed operation did not reach the host.
            try:
                error = json.loads(proc.stderr)["error"]
                code = identifier(error["code"])
                message = "no unique owning session" if code == "PARENT_THREAD_AMBIGUOUS" else "operation unavailable"
            except (KeyError, ValueError, TypeError):
                code, message = "UNKNOWN", "No compatible error response"
            raise RuntimeError(f"CodexHost {code}: {message}. Reconcile the reserved dispatch before acting.")
        return json.loads(proc.stdout)

    def launch(self, kind, cwd, dispatch, text):
        require(kind in ROLES and kind not in self.used and len(self.used) < 2, "one turn per role")
        require(cwd.is_absolute() and cwd.resolve() == cwd and not list(cwd.iterdir()), "empty synthetic cwd required")
        require(re.fullmatch("[0-9a-f]{64}", dispatch) and len(text.encode()) < 2000, "bounded input required")
        self.used.add(kind)
        return self._call(["delegate", "start", "--role", ROLES[kind], "--task-name", "AWP 2.2 · " + ROLES[kind],
                           "--cwd", str(cwd), "--task-file", "-", "--request-id", dispatch, "--watch", "false"],
                          task=text, cwd=cwd, timeout=75)

    def wait(self, thread):
        return self._call(["thread", "wait", identifier(thread), "--timeout-ms", "60000", "--view", "result"],
                          timeout=70)

    def read(self, thread):
        return self._call(["thread", "read", identifier(thread), "--view", "messages", "--from", "1", "--to", "1"])


def correlate(kind, cwd, task, started, waited, snapshot):
    """Check v0.67.0 DelegationStartResult and a single DelegationMessageTurn. No inferred IDs."""
    thread = identifier(started["threadId"])
    turn = identifier(started["turnId"])
    host = identifier(started.get("hostId", "local"))
    require(host == "local" and started["harnessId"] == "codex" and Path(started["cwd"]).resolve() == cwd,
            "unexpected host, harness or workspace")
    for view in (waited, snapshot):
        require(view["threadId"] == thread and view.get("hostId", "local") == host
                and view.get("roleSlug") == ROLES[kind] and view["harnessId"] == "codex"
                and Path(view["cwd"]).resolve() == cwd and view["status"] == "completed"
                and not view.get("pendingQuestions") and not view.get("timedOut")
                and (view.get("turn") or {}).get("turnId") == turn
                and view["turn"].get("status") == "completed", "unconfirmed role Turn")
    require(snapshot.get("totalTurns") == 1 and len(snapshot["turns"]) == 1, "not one isolated Turn")
    item = snapshot["turns"][0]
    require(item["turnId"] == turn and item["turnNumber"] == 1 and item["status"] == "completed",
            "wrong native Turn")
    users = [m["text"] for m in item["messages"] if m["role"] == "user"]
    finals = [m["text"] for m in item["messages"] if m["role"] == "agent" and m.get("phase") == "final"]
    require(users == [task] and len(finals) == 1
            and all(v["result"].get("availability") == "available" and v["result"].get("text") == finals[0]
                    for v in (waited, snapshot)), "missing task or final response")
    return dict(result="RECEIVED", thread_sha256=sha(thread), turn_sha256=sha(turn),
                response=json.loads(finals[0]), prompt_sha256=sha(task), response_sha256=sha(finals[0]), usage=None)
