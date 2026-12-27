"""Public command entry point. Diagnostics and projections do not write project state."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

from . import VERSION
from .contracts import SCHEMAS, export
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
    cli.add_argument("--version", action="version", version=f"AWP {VERSION} (local candidate)")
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
        ("migrate", "onboard an external Git root or upgrade a 1.0 manager"),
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
    work.add_argument("--accept", help="current baseline or recovery fingerprint from resume")
    command("resume", "rebuild a read-only continuation packet").add_argument("task")
    board = command("board", "derive Goal evidence and handoff readiness")
    board.add_argument("--check", action="store_true", help="exit 1 unless all engineering gates pass")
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
            state = project_view(ws)
            if cmd == "resume":
                return resume(ws, state, args.task), int(bool(state["errors"]))
            from .dashboard import board
            data = board(state)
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

        report = project_view(ws)
        return report, int(bool(report["errors"]) or (cmd == "doctor" and not report["ready"]))


def main(argv=None):
    args = parser().parse_args(argv)
    as_json = getattr(args, "json", False)
    try:
        data, code = dispatch(args)
        if not as_json and args.command == "board":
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
        if as_json:
            print(json.dumps({"stage": args.command, "error": msg, "result": "BLOCKED"}, ensure_ascii=False))
        else:
            print(f"{args.command}: BLOCKED - {msg}", file=sys.stderr)
        return 1
