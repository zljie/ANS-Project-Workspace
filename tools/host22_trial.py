#!/usr/bin/env python3
"""Explicit two-turn Agent Collaboration Bus experiment, exclusively on the fixed synthetic configuration."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from codexhost_adapter import CodexHost, MODEL, PIN, ROLES, correlate, identifier, sha
from demo import Lab, check, fresh_dir, save
from host_trial import native
from orchestration_trial import BASE, perform


def compact(record):
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def evidence(lab, head):
    """Capture the actual bytes locally in two separate application processes."""
    check(lab.git(lab.code, "rev-parse", "HEAD") == head and not lab.git(lab.code, "status", "--porcelain"),
          "head changed before observation")
    source = lab.code / "app.py"
    check(source.read_bytes() == (BASE / "app.py").read_bytes(), "use only the synthetic application")
    with tempfile.TemporaryDirectory(prefix="awp-host-observation-", dir=lab.root) as tmp:
        results = []
        for op in ("save", "read"):
            out = subprocess.check_output([sys.executable, "-I", "-B", str(source)], input=compact({"op": op}),
                                          text=True, cwd=tmp, timeout=5, env=lab.env)
            results.append(json.loads(out))
        stored = (Path(tmp) / "rules.json").read_bytes()
        check(results[0] == {"status": "200"} and results[1]["sha256"] == hashlib.sha256(stored).hexdigest()
              and len(json.loads(stored)) == int(results[1]["count"]), "synthetic readback mismatch")
        return results


class Live:
    def __init__(self, kind):
        self.kind = kind
        self.events = []
        self.transport = CodexHost() if kind == "codexhost" else None
        self.version = PIN if self.transport else subprocess.check_output(["codex", "--version"], text=True).strip()
        check(self.transport or self.version == "codex-cli 0.180.0", "review CLI version before running")

    def host_turn(self, kind, text, dispatch, lab):
        """Never default to another host, post to a room, adopt a parent or resend on uncertainty."""
        cwd = Path(tempfile.mkdtemp(prefix="awp22-offline-role-")).resolve()
        receipt = self.transport.launch(kind, cwd, dispatch, text)
        thread = identifier(receipt["threadId"])
        save(lab.root / (kind + "-started.json"), dict(thread=thread, dispatch=dispatch))
        check(Path(receipt["cwd"]).resolve() == cwd, "unexpected Thread workspace")
        answer = self.transport.wait(thread)
        check(not answer.get("timedOut") and answer.get("status") == "completed"
              and not answer.get("pendingQuestions"), "no confirmed host terminal result")
        read = self.transport.read(thread)
        check(not list(cwd.iterdir()), "unexpected output from a read-only role")
        return correlate(kind, cwd, text, receipt, answer, read)

    def assign(self, client, job, head, lab):
        kind = "qa" if job.get("candidate") else "implementation"
        check(len(self.events) == int(kind == "qa"), "one implementation followed by one QA only")
        info = client.call("bus", "packet", job["lease"])["assignment"]
        check(info["role"] == ROLES[kind] and info["kind"] == kind and info["commits"]["code"] == head
              and not info["ack_at"] and not info["host"], "wrong or reused host assignment")
        booking = client.send("dispatch", job)
        check(not booking["duplicate"], "reconcile the reserved operation without launching it again")
        dispatch = booking["dispatch"]
        row = dict(role=info["role"], event=booking["event"], message=job["message"], head=head,
                   candidate=job.get("candidate"), lease=job["lease"], dispatch=dispatch)
        save(lab.root / (kind + "-reserved.json"), row)
        directive = ("Isolated synthetic AWP 2.2 exercise. One reply only. Use no files, tools, commands, internet, "
                     "memory or other agents. Return one JSON object, string fields only. No markdown. ")
        if kind == "implementation":
            self.actual = evidence(lab, head)
            text = (directive + "Act as the implementation engineer. rules.json must contain 9 rules on disk. "
                    "The save returned HTTP " + self.actual[0]["status"] + ". Select next from read or accept. "
                    "Return head copied exactly, path of the file and next. head=" + head)
            expected = dict(head=head, path="rules.json", next="read")
        else:
            handoff = self.events[0]["response"]
            actual = evidence(lab, head)
            check(actual == self.actual and handoff == dict(head=head, path="rules.json", next="read"),
                  "untrusted handoff or changed result")
            text = (directive + "Act as independent QA. A correct deployment persists 9 rules. "
                    "The only worker handoff is " + compact(handoff) + ". Independent fresh readback: "
                    + compact({k: actual[1][k] for k in ("path", "count", "sha256")})
                    + ". Return gate (PASS or FAIL), reason (count-match or count-mismatch), "
                      "persisted and expected (the two decimal counts as strings).")
            expected = dict(gate="FAIL", reason="count-mismatch", persisted="8", expected="9")
        start = time.monotonic()
        try:
            result = (self.host_turn(kind, text, dispatch, lab) if self.transport else
                      native(text, list(expected), effort=MODEL[2]))
            check(result.get("result") == "RECEIVED", result.get("reason", "host unavailable"))
            check(self.transport or (result["model_requested"], result["effort_requested"]) == MODEL[1:],
                  "model request mismatch")
            check(result.get("response") == expected and not any(
                  e["thread_sha256"] == result["thread_sha256"] for e in self.events),
                  "different or unbound answer")
        except Exception:
            client.send("observe", job, dispatch=dispatch, host_state="unknown")
            client.send("revoke", dict(actor="lead", session="control", lease=job["lease"]),
                        reason="unresolved host, quarantine without retry")
            raise
        turn = {"turn": result["turn_sha256"]} if self.transport else {"invocation": result["response_sha256"]}
        response = sha(compact(result["response"]))
        ack = client.send("observe", job, dispatch=dispatch, host_state="completed", host=self.kind,
                          thread=result["thread_sha256"], response=response, **turn)
        row.update(result, observation=ack["receipt"], answer_digest=response,
                   elapsed_ms=round((time.monotonic() - start) * 1000))
        self.events.append(row)
        save(lab.root / (kind + "-observed.json"), row)
        print(kind, result["response"], result.get("usage"), flush=True)

    def report(self):
        return dict(transport=self.kind, cli_version=self.version, events=self.events, actual=self.actual,
                    requested_model=MODEL[1], requested_effort=MODEL[2], human_relays=0,
                    server_route="UNVERIFIED", scope="ephemeral responses, not approval or authorization")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ans-source", type=Path, required=True)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    parser.add_argument("--transport", choices=("codex-cli", "codexhost"), required=True)
    parser.add_argument("--live", action="store_true", required=True, help="spend up to two native model turns")
    args = parser.parse_args()
    root = fresh_dir("host22")
    print(root, flush=True)
    lab = Lab(root, args.entry, args.ans_source)
    result = perform(lab, "configuration", host=Live(args.transport))
    host = result["host"]
    first = result["checkpoints"][0]
    check(first["candidate"] == host["events"][1]["candidate"] and not first["gate"]
          and [o["actual"] for o in first["observations"][0]["commands"]["CASE-1"]["observations"]]
          == host["actual"], "actual independent AWP result differs from handoff")
    print("Candidate rejected and repaired, new candidate verified", result["metrics"])


if __name__ == "__main__":
    main()
