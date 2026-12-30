"""Bounded TypeScript config inputs. Let the pinned compiler resolve aliases, never emulate it."""
from __future__ import annotations

import re
from pathlib import Path

from .storage import Problem, clean_path, decode, require, safe, sha

OPTIONS = {"paths", "baseUrl", "moduleResolution", "module", "target", "strict", "allowJs", "checkJs",
           "skipLibCheck", "noEmit", "types", "ignoreDeprecations"}


def project(root, inputs, sources):
    """One project, strict JSON and a chain of explicitly selected sibling files."""
    try:
        return _project(root, inputs, sources)
    except Problem as exc:
        raise Problem("UNKNOWN: TypeScript configuration: " + str(exc)) from exc


def _project(root, inputs, sources):
    for source in sources:
        for parent in Path(source).parents:
            for name in ("tsconfig.json", "jsconfig.json"):
                other = (parent / name).as_posix()
                if other != "tsconfig.json":
                    require(not safe(root, other).exists(), "split nested or JS project first")
    if not safe(root, "tsconfig.json").exists():
        require(not any(re.fullmatch(r"tsconfig.*\.json", k) for k in inputs),
                "select a root tsconfig.json")
        return {}, dict(mode="isolated defaults", inputs={}, scope="declared sources only")
    configs, path = {}, "tsconfig.json"
    while path:
        require(path in inputs, "add " + path + " to the Task inputs before indexing")
        require(len(configs) < 8 and path not in configs, "cyclic or excessive extends chain")
        data = decode(inputs[path], path)
        require(isinstance(data, dict) and set(data) <= {"extends", "compilerOptions", "files"},
                "unsupported keys in " + path)
        configs[path] = data
        if "files" in data:
            require(isinstance(data["files"], list) and all(isinstance(p, str) for p in data["files"])
                    and sorted(p.removeprefix("./") for p in data["files"]) == sorted(sources),
                    "files must match declared sources")
        opts = data.get("compilerOptions", {})
        require(isinstance(opts, dict) and set(opts) <= OPTIONS and opts.get("types", []) == [],
                "unsupported compiler options")
        for key in ("strict", "checkJs", "allowJs", "noEmit", "skipLibCheck"):
            require(isinstance(opts.get(key, False), bool), "invalid " + key)
        for key in ("moduleResolution", "module", "target", "ignoreDeprecations"):
            require(isinstance(opts.get(key, ""), str), "invalid " + key)
        require(opts.get("baseUrl", ".") in (".", "./"), "only a local root baseUrl is supported")
        paths = opts.get("paths", {})
        require(isinstance(paths, dict) and len(paths) <= 64, "invalid or excessive paths")
        for name, targets in paths.items():
            require(name and name.count("*") <= 1 and isinstance(targets, list) and 0 < len(targets) <= 16,
                    "expected local alias targets")
            for target in targets:
                require(isinstance(target, str) and target.startswith("./") and target.count("*") <= 1,
                        "alias target must start with ./")
                relative = clean_path(target[2:])
                require("node_modules" not in relative.split("/") and "$" not in relative,
                        "unsupported path substitution")
        parent = data.get("extends")
        if "extends" in data:
            require(isinstance(parent, str) and re.fullmatch(r"\./tsconfig[\w.-]*\.json", parent),
                    "extends must name a local sibling tsconfig*.json")
        path = parent[2:] if parent else None
    # Limit the disposable program to declared sources. Inheritance and paths remain with TypeScript.
    configs["tsconfig.json"]["files"] = sorted(sources)
    return configs, dict(mode="declared tsconfig", scope="selected files, no project package resolution",
                         inputs={k: sha(inputs[k]) for k in configs})
