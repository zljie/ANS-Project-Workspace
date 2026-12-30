"""Public semantic commands. Only an explicit index --save persists derived data."""
from __future__ import annotations

from . import VERSION, alignment, code_index
from .project import Workspace
from .storage import locked, require
from .view import project_view


def register(parser, shared):
    commands = parser.add_subparsers(dest="operation", required=True)

    def command(name, help_text):
        return commands.add_parser(name, help=help_text, parents=[shared], allow_abbrev=False)

    index = command("index", "derive a local static index from exact Task inputs and tests")
    index.add_argument("--task", required=True)
    index.add_argument("--adapter", choices=sorted(code_index.ADAPTERS), default="python-ast")
    index.add_argument("--previous", help="reuse unchanged Python AST files from a local index")
    index.add_argument("--scip", help="explicit trusted scip v0.10.0 executable")
    index.add_argument("--scip-sha256", help="reviewed binary digest on another platform")
    index.add_argument("--indexer", help="trusted pinned entry JS file or scip-java JAR")
    index.add_argument("--save", action="store_true", help="store only in .awp-local/code-index")
    suggest = command("propose", "derive review candidates, never approve a match")
    suggest.add_argument("--file", required=True, help="existing alignment intent")
    suggest.add_argument("--task", required=True)
    suggest.add_argument("--page", required=True, action="append", help="OKF bundle-relative concept page")
    suggest.add_argument("--index", required=True)
    command("context", "minimal frozen semantic context").add_argument("--task", required=True)
    command("trace", "query an ID or exact relative path in either direction").add_argument("ref")
    command("impact", "report stale identity and affected mappings").add_argument("--index", required=True)
    hook = command("guard", "read-only check for a leased checkout, no installation or grant")
    hook.add_argument("--host", required=True, choices=("git-pre-commit", "codex-prompt"))
    for name in ("task", "version", "lease", "actor", "session"):
        hook.add_argument("--" + name, required=True)


def task_context(ws, state, task, goal=None, mode=None):
    from .semantics import context
    from .entry import route
    body = alignment.current(ws)[0]
    require(body and body.get("semantic") and state["alignment"]["status"] == "FROZEN",
            "a current frozen semantic contract is required")
    key = body["intent"]["goal"]
    require(not goal or key == goal, "task outside requested Goal")
    picked, issues = route(mode or "review", state, state["records"]["goal"][key], state["loop"], state["delivery"])
    result = context(ws, state, body, task, state["loop"].get("indexes"))
    return dict(goal=key, mode=mode, route=picked, read_only=True, semantic=result,
                blockers=issues, authority="no permission granted"), int(bool(issues))


def dispatch(root, args):
    op = args.operation
    with locked(root, shared=not getattr(args, "save", False)):
        ws = Workspace(root)
        require(ws.data["awp_version"] == VERSION or (ws.data["awp_version"] == "2.1" and
                op in ("context", "impact", "trace")), "migrate before using semantic commands")
        state = project_view(ws, focused=op == "context")
        require(not state["errors"], " | ".join(state["errors"]))
        if op == "index":
            result = code_index.build(ws, state, args)
            return result, int(bool(result["ambiguous"]))
        if op == "context":
            return task_context(ws, state, args.task)
        if op == "guard":
            from .host_hooks import guard
            return guard(ws, state, args)
        from . import semantics
        if op == "propose":
            return semantics.propose(ws, state, args), 0
        if op == "trace":
            return semantics.trace(ws, state, args.ref), 0
        result = code_index.impact(ws, state, args.index)
        semantics.affected(ws, state, result)
        return result, int(result["status"] == "STALE")
