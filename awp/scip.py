"""Explicit, fixed-version SCIP navigation over a disposable copy of declared text.
No downloads, project builds, package scripts, external uploads or automatic discovery.
"""
from __future__ import annotations

import io
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from .code_index import symbol
from .git import environment
from .storage import Problem, decode, digest, explicit, read_bytes, require, safe, sha, timeout, write

SCIP_ARM64 = "dccbb02acf6ca860101cbedef3c12f88b33d6a3df2c6c256f5c1a14f3b61108e"
PINS = {
    "scip-python": ("0.6.8", "435d7e3551109627316e1ff4311a2cbe792f4ccfedb06ccbc0a049576e4aa03b"),
    "scip-typescript": ("0.6.2", "b231df77b769e83e298a6d5b09000562134a4a08d5589da7a61ad29f011f4c5d"),
    "scip-java": ("0.14.2", "6620a8f2af822ccfa23fbf8a852560edd05c3834dc8cf779ca507abce71586dc"),
}


def tools(adapter, args, temp):
    require(args.scip and args.indexer, "SCIP requires reviewed --scip and --indexer files, no auto-install")
    printer, tool = explicit(args.scip), explicit(args.indexer)
    binary = sha(read_bytes(printer, 80_000_000))
    require(binary == (args.scip_sha256 or SCIP_ARM64), "verify the local scip v0.10.0 binary digest")
    version, expected = PINS[adapter]
    extra = {}
    if adapter == "scip-java":
        jar = read_bytes(tool, 100_000_000)
        require(sha(jar) == expected, "unexpected scip-java distribution")
        with zipfile.ZipFile(io.BytesIO(jar)) as z:
            write(temp / "scip-plugin.jar", z.read("scip-plugin.jar"))
    else:
        if adapter == "scip-python":
            base, patterns = tool.parent, ["index.js", "dist/*.js", "package.json"]
            require(tool.name == "index.js", "expected scip-python index.js")
        else:
            base, patterns = tool.parents[2], ["dist/src/*.js", "dist/package.json", "package.json"]
            require(tool == base / "dist/src/main.js", "expected scip-typescript dist/src/main.js")
            require(base.parent.name == "@sourcegraph" and base.parent.parent.name == "node_modules"
                    and not (base / "node_modules").exists() and not (base.parent / "node_modules").exists(),
                    "expected a reviewed flat npm dependency tree")
            compiler = safe(base.parent.parent, "typescript/lib/typescript.js")
            fingerprint = sha(read_bytes(compiler, 20_000_000))
            require(fingerprint == "569177652966bd528c319171c7dd22860dbf72bde116cbc4f644f1d02bb12e39"
                    and sha(read_bytes(safe(base.parent.parent, "typescript/package.json"))) ==
                    "9332e97c30d3e53ed54910b89207ed657fb444066484df6e5b6965bf130865e9",
                    "verify the reviewed TypeScript 6.0.3 compiler")
            extra = dict(typescript="6.0.3", compiler_sha256=fingerprint)
        fingerprint = {p.relative_to(base).as_posix(): sha(read_bytes(safe(base, p.relative_to(base).as_posix()),
                                                                  25_000_000))
                       for pattern in patterns for p in base.glob(pattern)}
        require(digest(fingerprint) == expected, "unexpected indexer scripts or version")
    return printer, tool, dict(name=adapter, version=version, indexer_sha256=expected,
                               printer_sha256=binary, printer="scip v0.10.0", **extra)


def position(row, enclosing=False):
    """Support the legacy packed range and v0.10 typed ranges, both zero-based."""
    values = row.get("enclosing_range" if enclosing else "range")
    if values:
        require(len(values) in (3, 4), "invalid SCIP range")
        return (values[0], values[1], values[-2] if len(values) == 4 else values[0], values[-1])
    typed = row.get("TypedEnclosingRange" if enclosing else "TypedRange")
    if not typed:
        return None
    data = next(iter(typed.values()))
    return (data.get("line", data.get("start_line", 0)), data.get("start_character", 0),
            data.get("line", data.get("end_line", 0)), data.get("end_character", 0))


def normalize(data, repo, files):
    """Keep only resolved function/method definitions and enclosed in-scope references."""
    docs = data["documents"]
    require(len(docs) == len(files) and {d["relative_path"] for d in docs} == files.keys(),
            "SCIP partial coverage: check task files and external dependencies")
    symbols, ranges, refs, ambiguous = {}, {}, [], []
    for doc in docs:
        path = doc["relative_path"]
        lines = files[path].decode("utf-8").splitlines()
        # Both reviewed JS indexers and the Java plugin count UTF-16 code units.
        encoding = {0: "utf-16-le", 1: "utf-8", 2: "utf-16-le", 3: "utf-32-le"}.get(doc.get("position_encoding", 0))
        require(encoding, "unsupported position encoding")
        unit = {"utf-8": 1, "utf-16-le": 2, "utf-32-le": 4}[encoding]
        for row in doc.get("occurrences", []):
            key = row.get("symbol", "")
            if not key.endswith(").") or "<init>" in key:
                continue
            span = position(row)
            require(span and span[0] == span[2] and 0 <= span[0] < len(lines), "unresolved SCIP definition")
            start, col, _, end = span
            if not row.get("symbol_roles", 0) & 1:
                refs.append((path, key, span))
                continue
            text = lines[start].encode(encoding)[col * unit:end * unit].decode(encoding)
            extent = position(row, True)
            if not extent or not text or text not in key:
                ambiguous.append(f"{path}:{start+1}: unresolved function extent or name")
                continue
            if key in symbols:
                ambiguous.append(key)
            symbols[key] = symbol(repo, path, text, key, start + 1, extent[2] + 1)
            ranges.setdefault(path, []).append((extent[:2], extent[2:], key))
    edges = []
    for path, target, span in refs:
        if target not in symbols:
            continue
        owners = [key for start, end, key in ranges.get(path, []) if start <= span[:2] and span[2:] <= end]
        if len(owners) == 1:
            # Occurrences need not be invocations. Do not infer execution or promote them to calls.
            edges.append(dict(source=symbols[owners[0]]["id"], target=symbols[target]["id"],
                              path=path, line=span[0]+1, relation="references"))
        elif len(owners) > 1:
            ambiguous.append(f"{path}:{span[0]+1}: nested owners")
    return list(symbols.values()), edges, ambiguous


def execute(adapter, binding, files, args, configs=None):
    with tempfile.TemporaryDirectory(prefix="awp-scip-") as folder:
        temp = Path(folder).resolve()
        printer, tool, meta = tools(adapter, args, temp)
        root = temp / "src"
        env = dict(environment(), HOME=str(temp), TMPDIR=str(temp), PYTHONNOUSERSITE="1",
                   PIP_NO_INDEX="1", PYTHONUTF8="1")
        for path, data in files.items():
            require("node_modules" not in Path(path).parts, "disallow dependency trees")
            write(safe(root, path), data, mode=0o400)
        out = temp / "index.scip"

        def run(argv):
            proc = subprocess.run([str(a) for a in argv], cwd=root, env=env, timeout=timeout(60),
                                  capture_output=True, check=False)
            require(proc.returncode == 0, f"{Path(argv[0]).name} failed ({proc.returncode}), "
                    "verify pinned tools, runtime and declared local sources")
            return proc.stdout

        require(run([printer, "--version"]).strip() == b"scip version v0.10.0", "unexpected SCIP version")
        if adapter == "scip-java":
            require(all(re.fullmatch(r"[\w./-]+\.java", p) for p in files), "unsupported Java filename")
            classes, shards = temp / "classes", temp / "shards"
            classes.mkdir()
            opts = ["-Duser.home=" + str(temp), "-XX:ActiveProcessorCount=2", "-Xmx384m"]
            run(["javac", *("-J" + x for x in opts), "-proc:none", "-classpath", temp / "scip-plugin.jar",
                 f"-Xplugin:scip -sourceroot:{root} -targetroot:{shards}", "-d", classes, *(root / p for p in sorted(files))])
            run(["java", *opts, "-jar", tool, "aggregate", "--no-parallel", "--output=" + str(out), shards])
        else:
            argv = ["node", "--max-old-space-size=512", tool, "index", "--cwd", root, "--output", out]
            if adapter == "scip-python":
                write(temp / "env.json", [])
                argv += ["--project-name", binding["repo"], "--project-version", "local",
                         "--environment", temp / "env.json", "--quiet"]
            else:
                write(root / "package.json", dict(name="awp-local", version="1.0.0", private=True))
                if configs:
                    for path, config in configs.items():
                        write(safe(root, path), config)
                else:
                    write(root / "tsconfig.json", dict(compilerOptions=dict(
                        allowJs=True, checkJs=True, target="ES2022", module="commonjs",
                        skipLibCheck=True, noEmit=True, types=[]), files=sorted(files)))
                argv += ["--no-global-caches", "--no-progress-bar"]
            run(argv)
        require(out.is_file() and out.stat().st_size <= 16_000_000, "missing or oversized SCIP file")
        data = decode(run([printer, "print", "--json", out]), "SCIP")
        try:
            source = data["metadata"]
            version = source["tool_info"]["version"]
            require(source["project_root"].rstrip("/") == root.as_uri() and source["tool_info"]["name"] == adapter
                    and (version == meta["version"] or (adapter == "scip-java" and version == "0.0.0-SNAPSHOT")),
                    "SCIP root or producer mismatch")
            meta["reported"] = version
            return (meta, *normalize(data, binding["repo"], files))
        except (TypeError, ValueError, IndexError, KeyError, AttributeError, StopIteration) as exc:
            raise Problem("unsupported SCIP document, verify pinned tools") from exc
