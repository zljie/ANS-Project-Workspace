"""Fixed Agent Collaboration Bus commands, using the existing relay lock and receipts."""
from __future__ import annotations

from . import VERSION, alignment, bus, candidates, loop, relay
from .project import Workspace
from .storage import digest, locked, now, require, token
from .view import project_view

READS = {"inbox", "packet", "trace"}
SEAT = ("host", "thread", "turn", "room", "member", "invocation")
FIELDS = ("actor", "session", "id", "kind", "message", "lease", "task", "commit", "candidate", "binding",
          "result", "category", "finding", "dispatch", "response", "host_state", "reason")


def register(parser):
    parser.add_argument("operation", choices=sorted(READS | bus.ROLE_ACTIONS))
    parser.add_argument("subject", nargs="?", help="packet LEASE or trace [ID, path or digest]")
    for name in (*FIELDS, *SEAT, "contract"):
        parser.add_argument("--" + name.replace("_", "-"))
    parser.add_argument("--revision", type=int, help="exact current relay revision")
    parser.add_argument("--case", dest="selection", action="append", help="check a remaining JSON case")
    parser.add_argument("--index", action="append", help="submit with TASK-ID=INDEX")
    parser.add_argument("--playwright", help="trusted local playwright-core for check")
    parser.add_argument("--browser-cache", help="trusted local browser cache for check")


def request(project, args):
    require(args.actor and args.session and args.contract and args.revision is not None and not args.subject,
            "send with --actor --session --contract --revision and no positional subject")
    event = dict(schema="awp-event/1", project=project, action=args.operation, version=args.contract,
                 revision=args.revision)
    event.update({k: getattr(args, k) for k in (*FIELDS, "selection") if getattr(args, k) is not None})
    seat = {k: getattr(args, k) for k in SEAT if getattr(args, k) is not None}
    if seat:
        event["seat"] = seat
    if args.index:
        indexes = {}
        for pair in args.index:
            name, sep, ref = pair.partition("=")
            require(sep and name not in indexes, "supply each TASK-ID=INDEX exactly once")
            indexes[token(name)] = ref
        event["indexes"] = indexes
    if "id" not in event:
        event["id"] = digest(event)
    event["expires_at"] = relay.plus(now(), 300)
    return relay.request(event)


def dispatch(root, args):
    op = args.operation
    with locked(root, shared=True):
        ws = Workspace(root)
        require(ws.data["awp_version"] == VERSION, "migrate before using the Agent Collaboration Bus")
        body, _, _, _ = alignment.current(ws)
        require(body and "bus" in body["intent"], "align a project with an Agent Collaboration Bus profile")
        if op in READS:
            require(all(getattr(args, k) is None for k in (*FIELDS, *SEAT, "selection", "index", "playwright",
                        "browser_cache", "contract", "revision") if k != "actor" or op != "inbox"),
                    "send options do not apply to reads")
            state = project_view(ws)
            require(not state["errors"], " | ".join(state["errors"]))
            flow = state["loop"]
            if op == "inbox":
                require(args.subject is None, "use inbox [--actor ID]")
                from .delivery_board import inbox
                return inbox(ws, state, body, args.actor), 0
            require("bus" in flow, "start the frozen project loop first")
            if op == "packet":
                require(args.subject, "use packet LEASE")
                return bus.packet(ws, state, body, args.subject), 0
            return candidates.registry(ws, body, flow, args.subject), 0
        event = request(ws.project["id"], args)
    # send_event validates the project, version and revision again under the exclusive lock.
    return loop.send_event(root, event, args, immediate=True), 0
