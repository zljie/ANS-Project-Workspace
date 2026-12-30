"""Public command entry point. Diagnostics and projections do not write project state."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

from . import VERSION
from .contracts import ACTIONS, MODES, SCHEMAS, export
from .project import Workspace, adopt, attach, initialize
from .storage import Problem, explicit, locked


def parser():
    shared = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    shared.add_argument("-C", "--root", help="workspace directory (default: current directory)")
    shared.add_argument("--json", action="store_true", help="emit one JSON document")
    cli = argparse.ArgumentParser(
        prog="ans-workspace",
        parents=[shared],
        allow_abbrev=False,
        description="Document-based, single-project workspace",
    )
    cli.add_argument("--version", action="version", version=f"AWP {VERSION}")
    commands = cli.add_subparsers(dest="command", required=True)

    def command(name, help_text):
        return commands.add_parser(name, help=help_text, parents=[shared], allow_abbrev=False)

    init = command("init", "create or resume an empty management repository")
    init.add_argument("directory", nargs="?")
    for option in ("id", "name", "owner"):
        init.add_argument("--" + option)
    link = command("attach", "register a Git root, never move source")
    link.add_argument("path", help="workspace-relative Git root or absolute with --external")
    link.add_argument("--id")
    link.add_argument("--external", action="store_true", help="bind a separate local Git root")
    link.add_argument("--purpose", default="source")
    link.add_argument("--authorization", default="operator:attach-read")
    scan = command("adopt", "scan existing roots and report competing authorities")
    scan.add_argument("directory", nargs="?")
    scan.add_argument("--dry-run", action="store_true", required=True)
    install = command("instantiate", "bind an explicit trusted local ANS Git revision")
    change = command("upgrade", "preview ANS changes without replacing files")
    change.add_argument("--dry-run", action="store_true", required=True)
    for action in (install, change):
        action.add_argument("--ans-source", help="trusted local AI-Native-Scrum checkout")
        action.add_argument("--ans-commit", help="exact trusted Git object ID, never HEAD")
        action.add_argument("--ans-version", help="additionally require this framework version")
    install.add_argument("--role", action="append", help="select a role from the ANS registry")
    install.add_argument(
        "--extend",
        action="store_true",
        help="add bindings for new repositories, roles, standards or requirements",
    )
    install.add_argument("--require", action="append", help="necessary host capability")
    install.add_argument("--standard", action="append", help="relative path inside the OKF bundle")
    cite = command("cite", "register a committed source as a draft OKF reference")
    cite.add_argument("repo")
    cite.add_argument("file")
    cite.add_argument("--title", required=True)
    verify = command("verify", "run native ANS verification on a trusted, isolated fixture")
    verify.add_argument("task")
    verify.add_argument("--runner", required=True, choices=["unittest", "node"])
    command("doctor", "check integrity and development prerequisites")
    command("status", "project, candidate, handoff, coverage and evidence")
    schema = command("schema", "print a machine-readable JSON Schema")
    schema.add_argument("kind", choices=sorted(SCHEMAS))
    for name, help_text in (
        ("plan", "validate and add a batch of Control/Scrum records"),
        ("migrate", "onboard an external Git root or upgrade a 1.0, 1.5, 2.0 or 2.1 manager"),
        ("rollback", "restore an unchanged local transaction"),
    ):
        edit = command(name, help_text)
        mode = edit.add_mutually_exclusive_group(required=True)
        mode.add_argument("--dry-run", action="store_true")
        mode.add_argument("--confirm", metavar="SHA256")
        if name == "plan":
            edit.add_argument("--file", required=True, help="strict JSON batch file")
        elif name == "migrate":
            edit.add_argument("--source", help="absolute Git root for onboarding")
            edit.add_argument("--id")
            edit.add_argument("--authorization")
        else:
            edit.add_argument("transaction")
    work = command("work", "record cooperation in Scrum, without dispatching agents")
    work.add_argument("action", choices=["claim", "wait", "pause", "resume", "handoff", "take",
                                         "release", "recover"])
    work.add_argument("task")
    work.add_argument("--actor", required=True)
    work.add_argument("--session", required=True)
    work.add_argument("--expect", type=int, required=True, help="previous revision, or zero")
    work.add_argument("--resource", action="append", default=[])
    work.add_argument("--ttl", type=int, default=3600)
    work.add_argument("--reason")
    work.add_argument("--next", dest="next_step")
    work.add_argument("--to")
    work.add_argument("--accept", help="current recovery fingerprint from resume")
    command("resume", "rebuild a read-only continuation packet").add_argument("task")
    board = command("board", "derive Goal evidence and handoff readiness")
    board.add_argument("--check", action="store_true", help="exit 1 unless the selected delivery or engineering gate passes")
    board.add_argument("--engineering", action="store_true", help="explicit 1.5 technical gate only")
    from .entry import MODES as INTENTS
    skill = command("skill", "install or inspect the project-local awp-goal entry")
    skill.add_argument("action", choices=("status", "context", "install"))
    skill.add_argument("--mode", choices=INTENTS, help="classification supplied by the host")
    skill.add_argument("--goal", help="select one existing Goal")
    skill.add_argument("--task", help="read just this task's frozen semantic context")
    changes = skill.add_mutually_exclusive_group()
    changes.add_argument("--dry-run", action="store_true")
    changes.add_argument("--confirm", metavar="SHA256")
    align = command("align", "preview, version and freeze delivery expectations")
    align.add_argument("action", choices=("preview", "draft", "freeze", "status"))
    align.add_argument("--file")
    align.add_argument("--confirm", metavar="VERSION")
    align.add_argument("--actor")
    align.add_argument("--authority")
    align.add_argument("--confirm-semantics", metavar="SHA256", help="explicit Owner review of the compiled model")
    from .semantic_cli import register
    register(command("semantic", "inspect task-scoped knowledge, code and evidence"), shared)
    from .bus_cli import register as register_bus
    register_bus(command("bus", "智能体协作总线 (Agent Collaboration Bus) for a frozen project"))
    loop = command("loop", "inspect the outbox or send one bounded local event")
    loop.add_argument("operation", choices=("prepare", "send", "status", "packet", "receipt"))
    loop.add_argument("subject", nargs="?", help="prepare ACTION, packet TASK-ID or review, receipt EVENT-ID")
    loop.add_argument("--file", help="strict JSON event for send")
    for field in ("id", "actor", "session", "due", "task", "lease", "commit", "reason", "next-step"):
        loop.add_argument("--" + field)
    loop.add_argument("--mode", choices=MODES)
    loop.add_argument("--index", action="append", help="submit: rebind TASK-ID=INDEX for changed commits")
    loop.add_argument("--playwright", help="trusted local playwright-core, only for check")
    loop.add_argument("--browser-cache", help="trusted local browser cache")
    delivery = command("delivery", "expected, actual, difference and evidence for a frozen Goal")
    delivery.add_argument("--check", action="store_true", help="exit 1 unless a current integration candidate")
    assure = command("assure", "run all bound fixture tests and quality adapters")
    assure.add_argument("--playwright", help="explicit trusted playwright-core directory for web tests")
    assure.add_argument("--browser-cache", help="local directory of trusted Playwright browsers")
    assure.add_argument("--runner", choices=["node", "unittest"], help="otherwise infer per task")
    return cli


def dispatch(args):
    cmd = args.command
    if cmd == "schema":
        return export(args.kind), 0
    root = explicit(getattr(args, "directory", None) or getattr(args, "root", "."))
    if cmd == "init":
        return initialize(root, args), 0
    if cmd == "attach":
        return attach(root, args), 0
    if cmd == "adopt":
        report = adopt(root)
        return report, int(bool(report["conflicts"]))
    if cmd == "bus":
        from .bus_cli import dispatch as bus_dispatch
        return bus_dispatch(root, args)
    if cmd == "semantic":
        from .semantic_cli import dispatch as semantic_dispatch
        return semantic_dispatch(root, args)
    if cmd == "skill":
        from . import entry
        from .storage import require
        from .view import project_view
        from .transactions import transact
        with locked(root, shared=not args.confirm):
            ws = Workspace(root)
            if args.action == "install":
                require((args.dry_run or args.confirm) and not args.mode and not args.goal and not args.task,
                        "install requires --dry-run or --confirm TRANSACTION")
                return transact(ws, args), 0
            require(not args.dry_run and not args.confirm, "only install takes transaction options")
            if args.task:
                require(args.action == "context" and args.mode, "--task requires context and --mode")
                from .semantic_cli import task_context
                return task_context(ws, project_view(ws, focused=True), args.task, args.goal, args.mode)
            if args.action == "context":
                return entry.context(ws, project_view(ws, with_board=True), args)
            return entry.status(ws), 0
    if cmd == "loop" and args.operation == "send":
        from .loop import send
        return send(root, args), 0
    if cmd in ("align", "loop", "delivery"):
        from .view import project_view
        from .storage import require
        with locked(root, shared=cmd != "align" or args.action in ("status", "preview")):
            ws = Workspace(root)
            legacy_read = ws.data["awp_version"] in ("2.0", "2.1") and (
                cmd == "delivery" or (cmd == "align" and args.action == "status")
                or (cmd == "loop" and args.operation in ("receipt", "status")))
            require(legacy_read or ws.data["awp_version"] == VERSION, "migrate before using 2.2 commands")
            state = project_view(ws, focused=cmd == "loop" and args.operation == "packet")
            if cmd == "delivery":
                report = state["delivery"]
                return report, int(bool(state["errors"]) or (args.check and not report["qualified"]))
            if cmd == "align":
                from .alignment import align
                return align(ws, state, args), int(bool(state["errors"]))
            from .loop import prepare, packet
            require(not state["errors"], " | ".join(state["errors"]))
            require(not (args.file or args.playwright or args.browser_cache), "send-only options")
            if args.operation != "prepare":
                require(not args.index, "--index is only for preparing submit")
                require(all(getattr(args, k) is None for k in
                            ("actor", "id", "mode", "due", "task", "session", "lease", "commit", "reason", "next_step")),
                        "event fields only apply to prepare")
                require(bool(args.subject) == (args.operation != "status"), "check the expected loop argument")
            if args.operation == "prepare":
                require(args.subject in ACTIONS, "choose one of " + ", ".join(ACTIONS))
                return prepare(state, args), 0
            if args.operation == "packet":
                return packet(ws, state, args.subject), 0
            if args.operation == "receipt":
                from .relay import lookup
                return lookup(ws, state["alignment"]["version"], args.subject), 0
            return state["loop"], 0
    if cmd == "assure":
        from .quality import assure
        report = assure(root, args)
        return report, int(not report["qualified"])
    if cmd in ("plan", "migrate", "rollback", "work", "resume", "board"):
        with locked(root, shared=cmd in ("resume", "board") or getattr(args, "dry_run", False)):
            ws = Workspace(root)
            if cmd in ("plan", "migrate", "rollback"):
                from .transactions import transact, rollback
                return (rollback(ws, args) if cmd == "rollback" else transact(ws, args)), 0
            from .coordination import work, resume
            from .view import project_view
            if cmd == "work":
                return work(ws, args), 0
            state = project_view(ws, with_board=cmd == "board")
            if cmd == "resume":
                return resume(ws, state, args.task), int(bool(state["errors"]))
            from .dashboard import board
            data = board(state, args.engineering)
            return data, int(bool(state["errors"]) or (args.check and not data["qualified"]))
    if cmd == "verify":
        from .verify import verify

        result = verify(root, args)
        return result, int(result["result"] != "PASS")
    with locked(root, shared=cmd not in ("instantiate", "cite")):
        ws = Workspace(root)
        if cmd in ("instantiate", "cite"):
            from .transactions import writable
            writable(ws)
        if cmd == "cite":
            from .wiki import cite

            return cite(ws, args), 0
        if cmd in ("instantiate", "upgrade"):
            from .ans import instantiate, upgrade

            if cmd == "instantiate":
                return instantiate(ws, args), 0
            report = upgrade(ws, args)
            return report, int(bool(report["conflicts"]))
        from .view import project_view

        report = project_view(ws, with_board=cmd == "status")
        return report, int(bool(report["errors"]) or (cmd == "doctor" and not report["ready"]))


def main(argv=None):
    args = parser().parse_args(argv)
    as_json = getattr(args, "json", False)
    try:
        data, code = dispatch(args)
        if not as_json and args.command == "align" and args.action == "preview":
            from .alignment import render
            print(render(data))
        elif not as_json and args.command == "delivery":
            from .delivery import render
            print(render(data))
        elif not as_json and args.command == "board":
            from .dashboard import render
            print(render(data))
        elif not as_json and args.command in ("doctor", "status"):
            from .view import render

            print(render(data))
        else:
            print(json.dumps(data, ensure_ascii=False, indent=None if as_json else 2, sort_keys=True))
        return code
    except (Problem, OSError, subprocess.SubprocessError, UnicodeError, RecursionError) as exc:
        msg = str(exc)
        if isinstance(exc, subprocess.SubprocessError):
            msg = "tool invocation failed or timed out"
        if args.command == "semantic" and getattr(args, "host", None) == "codex-prompt":
            print(json.dumps({"decision": "block", "reason": "AWP semantic guard: " + msg}, ensure_ascii=False))
            return 0
        if as_json:
            print(json.dumps({"stage": args.command, "error": msg, "result": "BLOCKED"}, ensure_ascii=False))
        else:
            print(f"{args.command}: BLOCKED - {msg}", file=sys.stderr)
        return 1
