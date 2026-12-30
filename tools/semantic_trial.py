#!/usr/bin/env python3
"""Replay weekly reports using only public CLI calls in new disposable projects."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

from demo import Lab, ROOT, check, fresh_dir, read, save
from report_fixture import EXAMPLE, PAGE, configure, profile

BASELINE = "aa3b64d8077db50a4d8326cf61434b80ea9b1e9456167e37bec3ba764f55b9e3"
TASK = "TASK-1"


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


class ReportLab(Lab):
    def setup_report(self, project="weekly", policy="download", adapter=(), *, bus=False, **options):
        shutil.copytree(EXAMPLE / "code", self.code)
        if "approval_version" in options:
            file = self.code / "approval.json"
            save(file, dict(read(file), version=options["approval_version"]))
        self.git(self.code, "init", "-q", "--template=", "--initial-branch=fixture")
        self.head = self.commit(self.code, "synthetic weekly fixture")
        self.intent = configure(self.call, self.ws, self.code, self.head, self.ans, self.root, project, **options)
        save(self.root / "intent.json", self.intent)
        if policy:
            start = time.monotonic()
            self.index = self.call("semantic", "index", "--task", TASK, "--save", *adapter)
            self.index_ms = round((time.monotonic() - start) * 1000)
            proposal = self.call("semantic", "propose", "--task", TASK, "--index", self.index["index"],
                                 "--page", PAGE, "--file", "intent.json")
            check(not proposal["ambiguities"] and len(proposal["suggestions"]) == 1, "ambiguous lab")
            link = proposal["suggestions"][0]
            # The lab operator checks actual declaration sites independently of the proposed names.
            symbols = {s["id"]: s for s in self.index["symbols"]}
            self.verified = []
            for kind, name, path in (("implementation", "weekly_report", "report.py"),
                                     ("caller", "download", "report.py"), ("test", "test_download", "test_report.py")):
                item = symbols[link[kind]]
                text = (self.code / path).read_text().splitlines()[item["line"]-1]
                check(item["name"] == name and item["path"] == path and text.strip().startswith(f"def {name}("),
                      "incorrect symbol binding")
                self.verified.append(dict(kind=kind, name=name, path=path, line=item["line"], symbol=item["id"]))
            self.intent["semantics"] = profile(project, self.index["index"], link, policy)
            save(self.root / "intent.json", self.intent)
        if bus:
            from bus_fixture import Client, enable
            enable(self.intent)
            save(self.root / "intent.json", self.intent)
        self.preview = self.call("align", "preview", "--file", "intent.json")
        self.version = self.preview["version"]
        self.call("align", "draft", "--file", "intent.json", "--confirm", self.version,
                  *(["--actor", "designer"] if bus else []))
        confirmation = ["--confirm-semantics", self.preview["semantic"]["confirmation"]] if policy else []
        self.call("align", "freeze", "--actor", "owner-ref", "--authority", "fixture:semantic-review",
                  "--confirm", self.version, *confirmation)
        self.event("start", mode="delegated")
        if bus:
            self.bus_client = Client(lambda *a, code=0: self.call(*a, expected=code), self.version)
            self.worker = self.bus_client.take("implementation", "worker", ack=False)
            self.packet = self.bus_client.packet(self.worker)
        else:
            self.packet = self.take(TASK, "maker", "worker")

    def measure(self, modern, repeats=3):
        samples = []
        for _ in range(repeats):
            start = time.monotonic()
            extra = ["--task", TASK] if modern else []
            context = self.call("skill", "context", "--mode", "review", *extra)
            body, page, searches = packed(context), b"", []
            if not modern:
                # A deliberately explicit offline procedure, not an estimate of what a model would do.
                page = (self.ws / "Project-Wiki/wiki" / PAGE).read_bytes()
                for term in ("weekly_report", "download", "test_download"):
                    searches.append(self.git(self.code, "grep", "-n", "-F", term, "--",
                                             "report.py", "test_report.py").encode())
            samples.append(dict(elapsed_ms=round((time.monotonic() - start) * 1000),
                                context_bytes=len(body), wiki_bytes=len(page), git_grep=len(searches),
                                grep_bytes=sum(map(len, searches))))
        return dict(procedure="3 fresh lookups, no model, compact UTF-8 responses", samples=samples,
                    searches=sum(s["git_grep"] for s in samples), packet_bytes=len(packed(self.packet)),
                    initial_index_ms=self.index_ms if modern else None)

    def exercise(self, expected, measure=False, modern=True):
        measures = self.measure(modern) if measure else None
        self.deliver(self.packet)
        self.call("loop", "packet", "review")
        receipt = self.event("check", "checker", "qa")
        again = self.call("loop", "receipt", receipt["event"])
        check(again["receipt"] == receipt["receipt"] and again["duplicate"], "lost completion")
        exit_code = 0 if expected == "PASS" else 1
        report = self.call("delivery", "--check", expected=exit_code)
        board = self.call("board", "--check", expected=exit_code)
        check(board["qualified"] == report["qualified"] == (exit_code == 0)
              and report["independent"] == report["engineering"] == "PASS", "wrong gate")
        raw_path = self.ws / report["sources"]["raw"]
        raw = read(raw_path)
        check(checksum(raw_path.read_bytes()) == report["observation"], "raw evidence changed")
        facts = [r["actual"] for r in raw["commands"]["CASE-1"]["observations"]]
        result = dict(project=self.intent["project"], expected=expected, commit=self.head,
                      tree=self.git(self.code, "rev-parse", "HEAD^{tree}"), version=self.version,
                      engineering=report["engineering"], independent=report["independent"],
                      qualified=report["qualified"], phase=receipt["phase"], measures=measures,
                      evidence=report["evidence"], raw=report["observation"], facts=facts,
                      facts_sha256=checksum(packed(facts)), owner_acceptance=report["owner_acceptance"])
        if modern:
            forward = self.call("semantic", "trace", "BIZ-WeeklyReport")["paths"]
            reverse = self.call("semantic", "trace", receipt["evidence"])["paths"]
            check(forward == reverse and len(forward) == 1 and
                  forward[0]["engineering"]["Evidence"]["raw"] == report["observation"], "trace lost")
            observed = report["semantic"]
            check(observed == receipt["semantic"] == board["delivery"]["semantic"]
                  and observed["result"] == expected, "semantic result differs")
            result.update(index=self.index["index"], adapter=self.index["adapter"], matches=self.verified,
                          semantic=observed["result"], rules=observed["rules"],
                          checks={x["id"]: x["result"] for x in observed["checks"]},
                          reverse_trace=True, test_verification=forward[0]["engineering"]["Evidence"]["test"])
        result.update(cli_invocations=self.count, log_sha256=checksum((self.root / "calls.jsonl").read_bytes()))
        return result


def run(args):
    root = fresh_dir("semantic")
    print(root.relative_to(ROOT), flush=True)
    results = []
    cases = [("download", "download", "PASS", {}), ("strict", "published", "FAIL", {})]
    if args.matrix:
        cases += [("approved", "published", "PASS", dict(published=True)),
                  ("mismatch", "published", "FAIL", dict(published=True, approval_version="v2")),
                  ("missing", "published", "UNKNOWN", dict(published=True, readback=False)),
                  ("disabled", "download", "PASS", dict(readback=False))]
    if args.baseline:
        check(checksum(args.baseline.read_bytes()) == BASELINE, "need the published 2.0 zipapp")
        cases.insert(0, ("original", None, "PASS", {}))
    for name, policy, expected, options in cases:
        folder = root / name
        folder.mkdir()
        lab = ReportLab(folder, args.entry, args.ans_source)
        if not policy:
            lab.cli = args.baseline.resolve()
        lab.setup_report("weekly-" + name, policy, **options)
        result = lab.exercise(expected, measure=name in ("download", "original"), modern=bool(policy))
        results.append(result)
        save(folder / "result.json", result)
        print(name, result.get("semantic", "2.0"), result["phase"], result["facts_sha256"], flush=True)
    common = [x for x in results if x["project"] in ("weekly-original", "weekly-download", "weekly-strict")]
    for key in ("commit", "tree", "facts_sha256"):
        check(len({r[key] for r in common}) == 1, "comparison changed the code or observed facts")
    selected = [r for r in results if "semantic" in r]
    output = dict(entry=args.entry, runtime_zip_sha256=lab.summary()["runtime_zip_sha256"],
                  mode="offline, independent CLI replay per project, no model or upload",
                  cases=results, comparisons=len(selected), matched=sum(len(r["matches"]) for r in selected),
                  false_accepts=sum(r["qualified"] and r["expected"] != "PASS" for r in selected),
                  false_rejects=sum(not r["qualified"] and r["expected"] == "PASS" for r in selected))
    save(root / "result.json", output)
    print(json.dumps({k: v for k, v in output.items() if k != "cases"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), default="source")
    parser.add_argument("--ans-source", required=True, type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--matrix", action="store_true")
    run(parser.parse_args())
