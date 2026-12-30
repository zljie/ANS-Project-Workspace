#!/usr/bin/env python3
"""Optional, explicitly pinned local SCIP trial, no tool downloads or installation."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from demo import ROOT, check, fresh_dir, save
from report_fixture import read
from semantic_trial import ReportLab

# The companion TS + JS and Java probes exercise navigation only. There is no test execution claim here.
SAMPLES = {
    "scip-typescript": {
        "report.ts": 'export function weeklyReport(version: string) { return version; }\n'
                     'export function download() { return weeklyReport("v1"); }\n',
        "report.test.js": 'import { download } from "./report";\n'
                          'export function testDownload() { return download() === "v1"; }\n'},
    "scip-java": {
        "Report.java": 'public class Report {\n'
                       '    public static String weeklyReport(String label) { return label; }\n'
                       '    public static String download() { return weeklyReport("v1"); }\n}\n',
        "ReportTest.java": 'public class ReportTest {\n'
                           '    public static boolean testDownload() { return Report.download().equals("v1"); }\n}\n'}
}


def snapshot(base):
    return {p.relative_to(base).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(base.rglob("*")) if p.is_file()}


def static_index(lab, name, flags):
    lab.code.mkdir()
    source, test = SAMPLES[name].keys()
    for filename, data in SAMPLES[name].items():
        (lab.code / filename).write_text(data)
    plan = read("plan")
    plan["records"]["task"][0].update(inputs=[source], tests=[test])
    lab.bootstrap(plan)
    lab.version = None  # Static-only probes have no frozen contract.
    before = snapshot(lab.code)
    idx = lab.call("semantic", "index", "--task", "TASK-1", "--save", *flags)
    again = lab.call("semantic", "index", "--task", "TASK-1", *flags)
    check(before == snapshot(lab.code) and again["index"] == idx["index"], "source mutated or unstable index")
    symbols = {s["id"]: s["name"] for s in idx["symbols"]}
    refs = {(symbols[x["source"]], symbols[x["target"]]) for x in idx["edges"]}
    check({("testDownload", "download"), ("download", "weeklyReport")} <= refs,
          "definition or in-scope reference not observed")
    return dict(adapter=idx["adapter"], covered=idx["covered"], index=idx["index"], binding=idx["binding"],
                references=sorted(refs), read_only=True, rebuilt_same=True, runtime="NOT_RUN", **lab.summary())


def paths_trial(lab, options):
    """Change one inherited alias, keeping every source, test and the child tsconfig byte-identical."""
    lab.code.mkdir()
    paths = {"a.ts": 'export function weeklyReport() { return "A"; }\n',
             "b.ts": 'export function weeklyReport() { return "B"; }\n',
             "report.ts": 'import { weeklyReport } from "@weekly/current";\n'
                          'export function download() { return weeklyReport(); }\n',
             "report.test.js": SAMPLES["scip-typescript"]["report.test.js"]}
    for name, text in paths.items():
        (lab.code / name).write_text(text)
    base = "tsconfig.base.json"
    save(lab.code / "tsconfig.json", {"extends": "./" + base, "files": sorted(paths), "compilerOptions": {
        "module": "ESNext", "moduleResolution": "bundler", "allowJs": True, "checkJs": True, "types": []}})

    def select(module):
        save(lab.code / base, {"compilerOptions": {"paths": {"@weekly/current": ["./" + module]}}})

    def target(index):
        symbols = {s["id"]: s for s in index["symbols"]}
        link, = [e for e in index["edges"] if symbols[e["source"]]["name"] == "download"
                 and symbols[e["target"]]["name"] == "weeklyReport"]
        return dict(source=symbols[link["source"]], target=symbols[link["target"]], line=link["line"])

    select("a")
    plan = read("plan")
    plan["records"]["task"][0].update(inputs=["a.ts", "b.ts", "report.ts", base, "tsconfig.json"],
                                      tests=["report.test.js"])
    lab.bootstrap(plan)
    lab.version = None
    before = snapshot(lab.code)
    initial = lab.call("semantic", "index", "--task", "TASK-1", "--save", *options)
    check(before == snapshot(lab.code) and target(initial)["target"]["path"] == "a.ts", "missing alias A")
    retained = lab.ws / ".awp-local/code-index" / (initial["index"] + ".json")
    first = retained.read_bytes()
    select("b")
    # A dirty worktree must never be treated as current.
    dirty = lab.call("semantic", "impact", "--index", initial["index"], expected=1)
    check("STALE" in dirty["error"], "dirty tsconfig not invalidated")
    lab.commit(lab.code, "change inherited TypeScript paths only")
    before = snapshot(lab.code)
    delta = lab.call("semantic", "impact", "--index", initial["index"], expected=1)
    check(delta["status"] == "STALE" and delta["resolution"] == "UNKNOWN" and delta["configuration_changed"]
          and delta["changed"] == [base] and any(s["name"] == "download" for s in delta["affected"]),
          "config-only edit must invalidate all import assumptions")
    save(lab.root / "intent.json", read("intent"))
    stale = lab.call("semantic", "propose", "--file", "intent.json", "--task", "TASK-1", "--page", "weekly.md",
                     "--index", initial["index"], expected=1)
    check("STALE" in stale["error"], "proposal reused a stale alias")
    rebuilt = lab.call("semantic", "index", "--task", "TASK-1", "--previous", initial["index"], "--save", *options)
    clean = lab.call("semantic", "index", "--task", "TASK-1", *options)
    check(before == snapshot(lab.code) and retained.read_bytes() == first and not rebuilt["reused"]
          and sorted(rebuilt["parsed"]) == sorted(paths) and target(rebuilt)["target"]["path"] == "b.ts"
          and target(rebuilt) == target(clean) and initial["index"] != rebuilt["index"] == clean["index"]
          and target(rebuilt)["source"]["id"] == target(initial)["source"]["id"]
          and target(rebuilt)["target"]["id"] != target(initial)["target"]["id"], "unstable alias result")
    current = lab.call("semantic", "impact", "--index", rebuilt["index"])
    check(current["status"] == "CURRENT", "rebuilt configuration not current")
    return dict(status="PASS", adapter=rebuilt["adapter"], reference="@weekly/current", changed=delta["changed"],
                old=initial["index"], previous=rebuilt["index"], clean=clean["index"],
                before=initial["binding"], after=rebuilt["binding"], old_edge=target(initial),
                new_edge=target(rebuilt), clean_edge=target(clean), prior=delta["status"],
                resolution_before_rebuild=delta["resolution"], reused=rebuilt["reused"], parsed=rebuilt["parsed"],
                old_record_unchanged=True, runtime="NOT_RUN", **lab.summary())


def run(args):
    folder = fresh_dir("scip")
    print(folder.relative_to(ROOT), flush=True)
    output = {}
    for language in ("python", "typescript", "java"):
        indexer = getattr(args, language)
        if not indexer:
            output[language] = dict(status="NOT_RUN")
            continue
        name = "scip-" + language
        options = ["--adapter", name, "--scip", args.scip.resolve(), "--indexer", indexer.resolve()]
        if args.scip_sha256:
            options += ["--scip-sha256", args.scip_sha256]
        path = folder / language
        path.mkdir()
        lab = ReportLab(path, args.entry, args.ans_source)
        if language == "python":
            lab.setup_report(adapter=options)
            result = lab.exercise("PASS")
            check(result["reverse_trace"], "missing recorded trace")
            result.update(covered=lab.index["covered"], binding=lab.index["binding"],
                          references=lab.index["edges"], runtime="independent CLI readback")
        else:
            result = static_index(lab, name, options)
        if language == "typescript":
            alternate = folder / "typescript-paths"
            alternate.mkdir()
            output["typescript-paths"] = paths_trial(ReportLab(alternate, args.entry, args.ans_source), options)
        output[language] = dict(status="PASS", **result)
        print(name, result["adapter"]["version"], result["covered"], result["index"], flush=True)
    (folder / "result.json").write_text(json.dumps(dict(entry=args.entry, adapters=output),
                                                   indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    parser.add_argument("--ans-source", required=True, type=Path)
    parser.add_argument("--scip", required=True, type=Path)
    parser.add_argument("--scip-sha256")
    parser.add_argument("--python", type=Path, help="scip-python index.js")
    parser.add_argument("--typescript", type=Path, help="scip-typescript dist/src/main.js")
    parser.add_argument("--java", type=Path, help="scip-java v0.14.2 distribution file")
    run(parser.parse_args())
