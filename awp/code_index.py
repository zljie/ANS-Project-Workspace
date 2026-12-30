"""Small, local, content-addressed indexes. Navigation never establishes execution."""
from __future__ import annotations

import ast
import hmac
import sys
import symtable
from pathlib import Path

from . import evidence
from .contracts import SHA, check
from .git import blob, git, repository, snapshot
from .records import by_task
from .storage import (Problem, digest, encode, load, read_bytes, require, safe, sha,
                      token, write)
from .transactions import writable

ADAPTERS = {"python-ast": (".py",), "scip-python": (".py",),
            "scip-typescript": (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"),
            "scip-java": (".java",)}
# Keep AST and SCIP in the same adapter contract. A change in resolution semantics
# also invalidates old caches, even if source and machine identity are unchanged.
FORMAT = "awp-index/1"


def ast_adapter():
    return dict(name="python-ast", version="2", grammar=f"{sys.version_info.major}.{sys.version_info.minor}")


def location(path):
    st = path.stat()
    return digest([str(path), st.st_dev, st.st_ino])


def scope(ws, state, key):
    goal, _, task = by_task(state["records"], token(key, "task"))
    require(goal["status"] == "confirmed" and goal["authorization"], "confirm Goal before indexing")
    repo = task["repo"]
    root = ws.location(ws.repos[repo])
    common = repository(root)
    gitdir = Path(git(root, "rev-parse", "--absolute-git-dir")).resolve()
    snap = snapshot(root)
    require(not snap["dirty"] and not snap["unchecked_paths"], "STALE: dirty or incomplete worktree")
    head = snap["commit"]
    require(head == state["candidate"]["commits"].get(repo)
            and snap["branch"] == state["repositories"][repo]["branch"], "candidate moved during index read")
    paths = sorted(task["inputs"] + task["tests"])
    require(len(paths) <= 128, "index at most 128 declared files per task")
    files = {}
    for name in paths:
        content = read_bytes(safe(root, name), limit=1_000_000)
        require(content == blob(root, head, name), "STALE: source differs from Git blob")
        files[name] = content
    require(sum(map(len, files.values())) <= 8_000_000, "task exceeds local index limit")
    stage = git(root, "ls-files", "--stage", "-z", binary=True)
    binding = dict(project=ws.project["id"], task=key, repo=repo, repository=location(common),
                   worktree=digest([location(root), location(gitdir)]), branch=snap["branch"],
                   commit=head, tree=git(root, "rev-parse", head + "^{tree}"), git_index=sha(stage),
                   files={n: sha(raw) for n, raw in files.items()}, tests=sorted(task["tests"]))
    return binding, files


def symbol(repo, path, name, key, line, end):
    return dict(id=digest([repo, path, key]), name=name, symbol=key, path=path, line=line, end=end)


def python_file(repo, path, content):
    """Conservative subset: module functions, class methods, direct calls and absolute imports."""
    try:
        tree = ast.parse(content, filename=path)
        root = symtable.symtable(content, path, "exec")
    except (ValueError, SyntaxError, RecursionError) as exc:
        raise Problem(f"{path}: cannot index with this Python grammar") from exc
    # CPython classifies imports, class names, exception names, patterns, closures and parameters.
    scopes, todo = {}, [root]
    while todo:
        table = todo.pop()
        if table.get_type() == "function":
            scopes[(table.get_name(), table.get_lineno())] = {
                x.get_name() for x in table.get_symbols() if x.is_global() and not x.is_assigned()
                and not x.is_imported()}
        todo.extend(table.get_children())
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    imports, definitions, conflicts = {}, {}, set()
    symbols, calls = [], []

    def declare(name):
        if name in definitions:
            conflicts.add(name)
        definitions[name] = True

    for row in tree.body:
        if isinstance(row, ast.ImportFrom) and row.module and not row.level:
            for alias in row.names:
                name = alias.asname or alias.name
                declare(name)
                imports[name] = [row.module, alias.name]
        elif isinstance(row, ast.Import):
            for alias in row.names:
                name = alias.asname or alias.name.split(".")[0]
                declare(name)
                imports[name] = [alias.name if alias.asname else name, None]
        elif isinstance(row, functions + (ast.ClassDef,)):
            declare(row.name)
        elif isinstance(row, (ast.Assign, ast.AnnAssign)):
            for target in (row.targets if isinstance(row, ast.Assign) else [row.target]):
                if isinstance(target, ast.Name):
                    declare(target.id)
    for row in tree.body:
        group = [(row, row.name)] if isinstance(row, functions) else []
        if isinstance(row, ast.ClassDef):
            group = [(fn, row.name + "." + fn.name) for fn in row.body if isinstance(fn, functions)]
        for fn, qualified in group:
            item = symbol(repo, path, fn.name, "python:" + qualified, fn.lineno, fn.end_lineno)
            symbols.append(item)
            # Never resolve a shadowed global, a nested function body or a dynamic receiver.
            globals_used = scopes.get((fn.name, fn.lineno), set())
            todo = list(fn.body)
            while todo:
                node = todo.pop()
                if isinstance(node, functions + (ast.ClassDef, ast.Lambda, ast.ListComp, ast.SetComp,
                                                  ast.DictComp, ast.GeneratorExp)):
                    continue
                todo.extend(ast.iter_child_nodes(node))
                if not isinstance(node, ast.Call):
                    continue
                expr = node.func
                if isinstance(expr, ast.Name):
                    if expr.id not in globals_used or expr.id in conflicts:
                        continue
                    module, name = imports.get(expr.id, (None, expr.id))
                elif isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
                    label = expr.value.id
                    if label not in globals_used or label in conflicts or imports.get(label, [None, True])[1] is not None:
                        continue
                    module, name = imports[label][0], expr.attr
                else:
                    continue
                if name:
                    calls.append(dict(caller=item["id"], module=module, name=name, line=node.lineno))
    return dict(symbols=symbols, calls=calls, ambiguous=sorted(conflicts))


def python_graph(repo, files, previous, reused):
    shards = {}
    for path, content in files.items():
        if (previous and path in previous["shards"]
                and previous["binding"]["files"][path] == sha(content)):
            shards[path] = previous["shards"][path]
            reused.append(path)
        else:
            shards[path] = python_file(repo, path, content)
    symbols = [s for part in shards.values() for s in part["symbols"]]
    conflicts = [p + ":" + name for p, v in shards.items() for name in v["ambiguous"]]
    edges = []
    for path, part in shards.items():
        for call in part["calls"]:
            module = call["module"]
            target = module.replace(".", "/") + ".py" if module else path
            matches = [s for s in symbols if s["path"] == target and s["symbol"] == "python:" + call["name"]]
            if len(matches) == 1:
                edges.append(dict(source=call["caller"], target=matches[0]["id"], line=call["line"],
                                  path=path, relation="calls"))
    return symbols, edges, conflicts, shards


def stored(ws, ref):
    check(SHA, ref, "index")
    path = ws.local("code-index/" + ref + ".json")
    require(path.is_file(), "index unavailable: rebuild in this manager")
    record = load(path)
    require(isinstance(record, dict) and set(record) == {"index", "proof"} and
            isinstance(record["proof"], str) and digest(record["index"]) == ref, "index digest mismatch")
    expected = evidence.proof(ws, "code-index:" + ref)
    require(expected and hmac.compare_digest(record["proof"].encode(), expected.encode()),
            "unverified local index: rebuild and review")
    data = record["index"]
    require(data["schema"] == FORMAT and data["binding"]["project"] == ws.project["id"],
            "foreign or unsupported index")
    return data


def same_workspace(old, new):
    for field in ("project", "task", "repo", "repository", "worktree", "branch"):
        require(old[field] == new[field], "STALE: different " + field + ", rebuild first")


def current(ws, state, task, ref):
    data = stored(ws, ref)
    binding, inputs = scope(ws, state, task)
    same_workspace(data["binding"], binding)
    require(binding == data["binding"], "STALE: commit, tree, index or files changed, rebuild first")
    if data["adapter"]["name"] == "python-ast":
        require(data["adapter"] == ast_adapter(), "STALE: Python grammar or adapter changed, rebuild first")
    if data["adapter"]["name"] == "scip-typescript":
        from .tsconfig import project
        meta = project(ws.location(ws.repos[binding["repo"]]), inputs, data["covered"])[1]
        require(data["adapter"].get("configuration") == meta, "STALE: TypeScript configuration changed")
    require(not data["ambiguous"], "ambiguous index, review symbols first")
    return data


def build(ws, state, args):
    adapter = args.adapter
    binding, inputs = scope(ws, state, args.task)
    files = {k: v for k, v in inputs.items() if k.endswith(ADAPTERS[adapter])}
    require(files, "no supported files in task for " + adapter + ": choose a supported local adapter")
    old = stored(ws, args.previous) if args.previous else None
    if old:
        same_workspace(old["binding"], binding)
        require(old["adapter"]["name"] == adapter, "choose the previous adapter or rebuild without --previous")
    reused = []
    if adapter == "python-ast":
        require(not (args.scip or args.indexer or args.scip_sha256), "SCIP options require an explicit SCIP adapter")
        meta = ast_adapter()
        if old and old["adapter"] != meta:
            old = None
        symbols, edges, conflicts, shards = python_graph(binding["repo"], files, old, reused)
    else:
        from .scip import execute
        configs, config = None, None
        if adapter == "scip-typescript":
            from .tsconfig import project
            configs, config = project(ws.location(ws.repos[binding["repo"]]), inputs, files)
        meta, symbols, edges, conflicts = execute(adapter, binding, files, args, configs)
        if config:
            meta["configuration"] = config
        shards = {}
    ids = set()
    for item in symbols:
        if item["id"] in ids:
            conflicts.append(item["path"] + ":" + item["symbol"])
        ids.add(item["id"])
    # A deterministic ID never depends on whether the local cache was warm.
    data = dict(schema=FORMAT, binding=binding, adapter=meta, shards=shards,
                symbols=sorted(symbols, key=lambda s: (s["path"], s["line"], s["id"])),
                edges=sorted(edges, key=lambda e: (e["path"], e["line"], e["source"], e["target"])),
                ambiguous=sorted(set(conflicts)), covered=sorted(files),
                excluded=sorted(inputs.keys() - files.keys() - meta.get("configuration", {}).get("inputs", {}).keys()))
    require(len(encode(data)) <= 3_000_000 and not evidence.SECRET.search(encode(data).decode()),
            "sensitive or oversized index")
    require(scope(ws, state, args.task)[0] == binding, "candidate changed while indexing")
    ref = digest(data)
    if args.save:
        writable(ws)
        write(ws.local("code-index/" + ref + ".json"),
              dict(index=data, proof=evidence.proof(ws, "code-index:" + ref, create=True)), reuse=True)
    return dict(**{k: v for k, v in data.items() if k != "shards"}, index=ref, saved=args.save,
                reused=reused, parsed=sorted(files.keys() - set(reused)), kind="static navigation only")


def impact(ws, state, ref):
    """Compute a conservative reverse closure over the old graph, never a new approval."""
    old = stored(ws, ref)
    before = old["binding"]
    key = before["task"]
    after, inputs = scope(ws, state, key)
    same_workspace(before, after)
    changed = sorted(p for p in before["files"].keys() | after["files"].keys()
                     if before["files"].get(p) != after["files"].get(p))
    reached = {s["id"] for s in old["symbols"] if s["path"] in changed}
    stale, extra = before != after, {}
    if old["adapter"]["name"] == "python-ast" and old["adapter"] != ast_adapter():
        stale = True
        reached = {s["id"] for s in old["symbols"]}
        extra.update(resolution="UNKNOWN", rebuild="Python grammar or adapter changed")
    if old["adapter"]["name"] == "scip-typescript":
        from .tsconfig import project
        config = old["adapter"].get("configuration")
        try:
            current_config = project(ws.location(ws.repos[before["repo"]]), inputs, old["covered"])[1]
        except Problem:
            current_config = None
        stale |= current_config is None or config != current_config
        if stale:
            # A tsconfig-only change can alter any old edge, even when every source hash is unchanged.
            reached = {s["id"] for s in old["symbols"]}
            extra.update(resolution="UNKNOWN", rebuild="full declared TypeScript program",
                         configuration_changed=current_config is None or config != current_config)
    while True:
        consumers = {e["source"] for e in old["edges"] if e["target"] in reached}
        if consumers <= reached:
            break
        reached.update(consumers)
    return dict(status="STALE" if stale else "CURRENT", task=key, index=ref, changed=changed, **extra,
                before=before, after=after, affected=[s for s in old["symbols"] if s["id"] in reached],
                scope="previous static references, not observed execution")
