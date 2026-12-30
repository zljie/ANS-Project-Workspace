"""Portable requests and durable receipts. The only dispatch boundary is a local directory lock."""
from __future__ import annotations

import hmac
import uuid
from datetime import datetime, timedelta, timezone

from . import evidence
from .contracts import validate
from .coordination import instant
from .storage import (digest, encode, load, now, read_bytes, require, safe, sha, token, write)

FIELDS = {
    "start": {"mode"}, "approve": {"reason"}, "trigger": {"reason"}, "tick": set(),
    "claim": {"task"}, "submit": {"task", "lease", "commit"}, "check": set(),
    "wait": {"reason", "next_step"}, "pause": {"reason", "next_step"}, "resume": {"reason"},
    "recover": {"lease", "reason"}, "stop": {"reason"},
    "receive": {"kind"}, "take": {"message"}, "ack": {"lease"}, "complete": {"lease", "binding", "result", "finding"},
    "dispatch": {"lease"}, "observe": {"lease", "dispatch", "host_state"}, "revoke": {"lease", "reason"},
}
BASE = {"schema", "project", "id", "version", "revision", "actor", "session", "expires_at", "action"}


def request(event):
    validate("event", event)
    keys = BASE | FIELDS[event["action"]]
    op = event["action"]
    optional = {"receive": {"candidate", "message", "task"}, "take": {"candidate"}, "ack": {"candidate"}, "submit": {"message"},
                "check": {"lease", "selection", "candidate"}, "complete": {"candidate", "category"},
                "dispatch": {"candidate"}, "observe": {"candidate", "seat", "response"}}
    keys.update(event.keys() & optional.get(op, set()))
    if op == "complete" and "finding" in event:
        require(8 <= len(event["finding"].strip()) <= 400 and "://" not in event["finding"],
                "use a short review finding without links")
    if event["action"] == "submit" and "indexes" in event:
        keys.add("indexes")
    if event.get("mode") == "scheduled":
        keys.add("due")
    if event["action"] == "recover" and "task" in event:
        keys.add("task")
    require(set(event) == keys, "event expects exactly " + ", ".join(sorted(keys)))
    require(len(encode(event)) <= 4096 and not evidence.SECRET.search(encode(event).decode()),
            "event too large or contains possible credentials")
    return event


def prepare(state, args):
    event = {"schema": "awp-event/1", "project": state["project"]["id"],
             "id": args.id or uuid.uuid4().hex, "version": state["alignment"]["version"],
             "revision": state["loop"]["revision"], "actor": args.actor, "session": args.session,
             "action": args.subject,
             "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()}
    for key in ("mode", "due", "task", "lease", "commit", "reason", "next_step"):
        if getattr(args, key) is not None:
            event[key] = getattr(args, key)
    if args.index:
        require(args.subject == "submit", "--index applies only to submit")
        indexes = {}
        for pair in args.index:
            key, sep, ref = pair.partition("=")
            require(sep and key not in indexes, "supply each TASK-ID=INDEX exactly once")
            indexes[token(key)] = ref
        event["indexes"] = indexes
    return request(event)


def plus(value, seconds):
    return (instant(value) + timedelta(seconds=seconds)).isoformat()


def initial(version):
    return dict(phase="NOT_STARTED", version=version, revision=0, attempts=0, dispatches=0, leases={},
                verification=None, submitted={}, sessions=[], evidence=[], repair=[], reason="", next_step="")


def ledger(ws, version):
    """Verify the complete sequence before trusting any field or processing a duplicate.

    A local high-water mark also detects truncation of an otherwise valid prefix.
    A crash after appending but before advancing the mark is safe: the signed tail wins.
    """
    root = ws.module("scrum", "loops/" + token(version))
    head = ws.local("loop-heads/" + version + ".json")
    mark = load(head) if head.exists() else {"revision": 0, "last": None}
    require(isinstance(mark, dict) and set(mark) == {"revision", "last"}
            and type(mark["revision"]) is int and mark["revision"] >= 0, "invalid relay high-water mark")
    rows, seen, last = [], {}, None
    if root.exists():
        require(root.is_dir(), "expected a relay directory")
        for revision, path in enumerate(sorted(root.iterdir()), 1):
            row = load(path)
            require(isinstance(row, dict) and isinstance(row.get("proof"), str), "missing relay proof")
            ref = digest(row)
            seal = evidence.proof(ws, "relay:" + digest({k: v for k, v in row.items() if k != "proof"}))
            require(path.name == f"{revision:06d}-{ref}.json" and sha(read_bytes(path)) == ref
                    and seal and hmac.compare_digest(seal.encode(), row["proof"].encode()),
                    "invalid relay receipt, restore the original on its issuing host")
            require(row["previous"] == last and row["state"]["revision"] == revision
                    and row["state"]["version"] == version and row["request"]["version"] == version
                    and row["request"]["project"] == ws.project["id"], "broken relay history")
            if revision == mark["revision"]:
                require(mark["last"] == ref, "relay history diverged from the local mark")
            event = row["request"]
            old = seen.get(event["id"])
            require((old is None and row["stage"] != "finish") or
                    (old and old["stage"] == "begin" and row["stage"] == "finish"
                     and old["request"] == event), "duplicate event ID in relay history")
            seen[event["id"]] = row
            rows.append(row)
            last = ref
    require(len(rows) >= mark["revision"], "truncated relay history, restore original receipts")
    return rows, seen, last


def acknowledgement(row, duplicate):
    return validate("ack", {**row["receipt"], "duplicate": duplicate, "receipt": digest(row)})


def lookup(ws, version, event_id):
    _, seen, _ = ledger(ws, version)
    require(token(event_id) in seen, "no accepted event with that ID for this version")
    return acknowledgement(seen[event_id], True)


def timely(begin, at):
    state = begin["state"]
    return (instant(begin["receipt"]["received_at"]) <= instant(at) < instant(state["verification"]["until"])
            and instant(at) < instant(state["deadline"]))


def append(ws, event, flow, previous, stage="ack", lease=None, reservation=None, semantic=None, submit_until=None):
    at = now()
    observed = None
    if stage == "finish":
        require(reservation and reservation["stage"] == "begin" and reservation["request"] == event,
                "completion must refer to the original reservation")
        started = reservation["state"]
        if not timely(reservation, at):
            # Publication time includes saving and re-reading observations. Never promote a late result.
            semantic = None
            # A concurrent, independent expert may have added a receipt after this reservation.
            previous_state = ledger(ws, event["version"])[0][-1]["state"] if "bus" in started else started
            flow = dict(previous_state, phase="BLOCKED", verification=None, repair=[],
                        reason="verification lease, deadline or clock changed before completion",
                        next_step="review the late result and agree a new run")
            if "bus" in started:
                from .bus import route
                route(flow, "environment", at, flow["reason"])
        elif len(flow["evidence"]) > len(started["evidence"]):
            observed = flow["evidence"][-1]
    elif event["action"] != "stop":
        require(instant(at) < instant(flow["deadline"]), "run deadline elapsed before receipt")
        if stage == "begin":
            require(instant(at) < instant(flow["verification"]["until"]), "check lease expired before dispatch")
        if event["action"] == "submit" or submit_until:
            require(submit_until and instant(at) < instant(submit_until),
                    "submission lease expired before receipt" if event["action"] == "submit" else "role lease expired")
        if event["action"] == "claim":
            require(instant(at) < instant(flow["leases"][event["task"]]["until"]),
                    "worker lease expired before dispatch")
    flow["revision"] += 1
    revision, version = flow["revision"], flow["version"]
    require(revision <= 256, "relay history limit reached")
    receipt = dict(schema="awp-ack/1", event=event["id"], request=digest(event), version=version,
                   revision=revision, phase=flow["phase"], received_at=at, stage=stage, lease=lease,
                   evidence=observed,
                   reason=flow["reason"], next_step=flow["next_step"])
    if "bus" in flow:
        candidate = event.get("candidate") or flow["bus"]["current"]
        if candidate:
            receipt["candidate"] = candidate
        if event["action"] == "receive":
            from .bus import assignment
            receipt["message"] = assignment(flow, lease)["message"]
        elif event.get("message"):
            receipt["message"] = event["message"]
        if event["action"] == "dispatch":
            receipt["dispatch"] = digest(event)
    if semantic:
        receipt["semantic"] = semantic
    row = {"schema": "awp-relay/1", "previous": previous, "request": event, "receipt": receipt,
           "stage": stage, "state": flow}
    row["proof"] = evidence.proof(ws, "relay:" + digest(row), create=True)
    require(len(encode(row)) <= 1_000_000, "relay receipt too large")
    ref = digest(row)
    name = f"loops/{version}/{revision:06d}-{ref}.json"
    write(ws.module("scrum", name), row)
    head = ws.local("loop-heads/" + version + ".json")
    write(head, {"revision": revision, "last": ref}, previous=read_bytes(head) if head.exists() else None)
    return acknowledgement(row, False)
