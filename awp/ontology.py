"""Compile reviewed OKF annotations into a bounded projection of canonical records."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import unquote

from . import code_index, evidence, semantic_tests, wiki
from .contracts import validate
from .git import blob, commit_id, git
from .records import by_task
from .storage import (Problem, clean_path, digest, encode, explicit, load, read_bytes, require,
                      safe, sensitive, sha, unique_ids)


def normalized(name):
    return unicodedata.normalize("NFKC", name).strip().casefold()


def read_page(ws, path):
    require(clean_path(path).endswith(".md") and not sensitive(path), "expected an OKF page")
    raw = read_bytes(ws.module("wiki", "wiki/" + path), limit=128_000)
    fields, body = wiki.frontmatter(raw.decode("utf-8"))
    require(fields.get("x-awp-project") == ws.project["id"], "foreign knowledge")
    require(not evidence.SECRET.search(raw.decode("utf-8")), "possible credential in knowledge")
    return fields, body, sha(raw)


def approved(ws, state, intent, path):
    fields, _, checksum = read_page(ws, path)
    require(fields.get("type") == "Concept" and fields.get("status") == "stable"
            and fields.get("x-awp-review") == "approved"
            and fields.get("x-awp-reviewed-by") == ws.project["owner"] and ws.project["owner"],
            "draft or unreviewed OKF concept: " + path)
    require("superseded_by" not in fields, "superseded Wiki source requires review: " + path)
    concept = validate("concept", fields.get("x-awp-concept"))
    require(any(all(t[k] == concept[k] for k in ("name", "definition", "boundary")) for t in intent["terms"]),
            "concept differs from reviewed term: " + path)
    decisions = state["records"]["decision"]
    decision = decisions.get(concept["decision"])
    require(decision and decision["goal"] == intent["goal"] and decision["authority"]
            and not any(d["supersedes"] == decision["id"] for d in decisions.values())
            and any(q["decision"] == decision["id"] and q["kind"] == "product" and q["selected"]
                    for q in intent["questions"]), "concept needs an active, answered product Decision")
    sources = fields.get("sources")
    require(isinstance(sources, list) and len(sources) == 1 and isinstance(sources[0], dict),
            "one exact committed source per concept required")
    source = sources[0].get("resource")
    parts = source.split(":", 2) if isinstance(source, str) else []
    require(len(parts) == 3 and parts[0] == "awp" and parts[1] in ws.repos, "unbound Wiki source")
    repo, file = parts[1], clean_path(unquote(parts[2]))
    require(not sensitive(file), "protected knowledge source")
    root = ws.location(ws.repos[repo])
    commit = commit_id(fields.get("x-awp-source-revision"))
    current = state["candidate"]["commits"].get(repo)
    require(current and git(root, "merge-base", "--is-ancestor", commit, current, optional=True) is not None,
            "source is outside current history")
    raw = blob(root, commit, file)
    require(sha(raw) == fields.get("x-awp-source-sha256")
            and raw == blob(root, current, file) == read_bytes(safe(root, file)), "STALE: review changed Wiki source")
    return dict(**concept, wiki=path, sha256=checksum, source=source, source_commit=commit,
                source_sha256=sha(raw), repo=repo, file=file)


def conflicts(concepts):
    owners, problems = {}, set()
    for item in concepts:
        for name in [item["id"], item["name"], *item["aliases"]]:
            previous = owners.setdefault(normalized(name), item["wiki"])
            if previous != item["wiki"]:
                problems.add(f"{name}: {previous} / {item['wiki']}")
    return sorted(problems)


def vocabulary(ws, state, intent, pages):
    require(len(pages) <= 32 and len(set(map(normalized, pages))) == len(pages), "duplicate or excess OKF pages")
    terms = [approved(ws, state, intent, page) for page in pages]
    problems = conflicts(terms)
    require(not problems, "ambiguous concepts: " + ", ".join(problems))
    concepts = unique_ids(terms, "concept")
    parents = {}
    for key, item in concepts.items():
        parents[key] = set()
        for link in item["relations"]:
            target = link["target"]
            require(target in concepts and target != key, "unknown or self-referencing concept")
            if link["relation"] == "is_a":
                parents[key].add(target)
    while parents:
        roots = {k for k, v in parents.items() if not v}
        require(roots, "cycle in concept taxonomy")
        parents = {k: v - roots for k, v in parents.items() if k not in roots}
    return concepts


def edges_for(index):
    return {(e["source"], e["target"]) for e in index["edges"]}


def resolve(index, link, case, task, positive):
    symbols = {s["id"]: s for s in index["symbols"]}
    keys = [link[k] for k in ("implementation", "caller", "test")]
    require(len(set(keys)) == 3 and set(keys) <= symbols.keys(), "missing, duplicate or wrong symbol ID")
    implementation, caller, test = [symbols[k] for k in keys]
    require(len([s for s in symbols.values() if s["path"] in task["tests"] and s["name"] == positive]) == 1,
            "ambiguous test name in bound sources")
    require(implementation["path"] in task["inputs"] and caller["path"] == case["entry"]
            and test["path"] in task["tests"] and test["name"] == positive,
            "wrong implementation, application entry or test for this AC")
    edges = edges_for(index)
    require((keys[1], keys[0]) in edges and any((keys[2], x) in edges for x in keys[:2]),
            "index does not establish the declared dependency and test reference")
    return [implementation, caller, test]


def compile_model(ws, state, intent, trace, indexes=None):
    spec = intent["semantics"]
    require(intent["track"] == "full" and spec["project"] == intent["project"] == ws.project["id"]
            and spec["goal"] == intent["goal"], "semantics require full alignment in the same project and Goal")
    require(len(spec["bindings"]) <= 64 and len(spec["rules"]) <= 64, "split this semantic scope")
    concepts = vocabulary(ws, state, intent, spec["pages"])
    cases = unique_ids(intent["cases"], "case")
    probes = {t["case"]: t["positive"] for t in trace}
    refs = spec["indexes"] if indexes is None else indexes
    require(set(refs) == set(spec["indexes"]) == {s["task"] for s in intent["slices"]},
            "one bound index per task in the Goal required")
    indices = {key: code_index.current(ws, state, key, ref) for key, ref in refs.items()}
    bindings, covered = {}, set()
    for link in spec["bindings"]:
        concept, case = concepts.get(link["concept"]), cases.get(link["case"])
        pair = (link["concept"], link["case"])
        require(concept and case and pair not in bindings, "ambiguous or unknown concept / case binding")
        task = state["records"]["task"][case["task"]]
        require(concept["repo"] == task["repo"] and concept["file"] in task["inputs"],
                "Wiki source must be a bound Task input")
        require(case["driver"] == "python-json", "semantic execution supports Python JSON and unittest only")
        symbols = resolve(indices[task["id"]], link, case, task, probes[case["id"]])
        semantic_tests.identity(symbols[2])
        bindings[pair] = dict(task=task["id"], link=link, symbols=symbols, case=case)
        covered.add(task["id"])
    require(covered == refs.keys(), "each indexed task needs a reviewed binding")
    pin = dict(profile=digest(spec), revision=spec["revision"], rules=digest(spec["rules"]),
               pages={c["wiki"]: c["sha256"] for c in concepts.values()})
    return dict(concepts=concepts, bindings=bindings, indexes=indices, refs=refs, pin=pin, spec=spec)


def propose(ws, state, args):
    """An annotation and even a unique string match remain review candidates."""
    intent = validate("intent", load(explicit(args.file)))
    goal, story, task = by_task(state["records"], args.task)
    require(intent["project"] == ws.project["id"] and intent["goal"] == goal["id"], "foreign intent")
    index = code_index.current(ws, state, args.task, args.index)
    candidates, unresolved, suggestions = [], [], []
    require(len(args.page) <= 32, "too many pages")
    for path in args.page:
        fields, text, checksum = read_page(ws, path)
        try:
            item = approved(ws, state, intent, path)
            candidates.append(dict(**item, review="APPROVED_SOURCE"))
        except Problem as exc:
            unresolved.append(f"{path}: {exc}")
            # Existing 2.0 glossaries and unannotated pages can seed a proposal only.
            for term in intent["terms"]:
                if term["name"] in text or term["name"] == fields.get("title"):
                    stable = digest([intent["project"], path, normalized(term["name"])])[:20]
                    candidates.append(dict(**term, id="BIZ-" + stable, aliases=[], wiki=path,
                                           sha256=checksum, review="DRAFT"))
    unresolved += conflicts(candidates)
    probes = {(p["task"], p["ac"]): p["positive"] for p in (state["quality_contract"] or {}).get("probes", [])}
    symbols = {s["id"]: s for s in index["symbols"]}
    references = {}
    for source, target in edges_for(index):
        references.setdefault(target, set()).add(source)
    for concept in candidates:
        names = {normalized(x) for x in [concept["name"], *concept["aliases"]]}
        matches = [s for s in symbols.values() if normalized(s["name"]) in names and s["path"] in task["inputs"]]
        if len(matches) != 1:
            unresolved.append(f"{concept['id']}: {len(matches)} name candidates")
        for case in intent["cases"]:
            if case["task"] != task["id"]:
                continue
            found = []
            if sum(s["path"] in task["tests"] and s["name"] == probes.get((args.task, case["ac"]))
                   for s in symbols.values()) > 1:
                unresolved.append(case["id"] + ": ambiguous test name")
            for item in matches:
                for caller in sorted(references.get(item["id"], set())):
                    if symbols[caller]["path"] != case["entry"]:
                        continue
                    for test in sorted(references.get(caller, set()) | references.get(item["id"], set())):
                        if (symbols[test]["path"] in task["tests"]
                                and symbols[test]["name"] == probes.get((args.task, case["ac"]))):
                            found.append(dict(concept=concept["id"], case=case["id"],
                                              implementation=item["id"], caller=caller, test=test))
                            require(len(found) <= 64, "narrow ambiguous mapping scope")
            if len(found) != 1:
                unresolved.append(f"{concept['id']} / {case['id']}: {len(found)} matching paths")
            suggestions.extend(found)
    report = dict(status="PROPOSED", project=ws.project["id"], task=args.task, goal=goal["id"],
                  story=story["id"], index=args.index, concepts=candidates, ambiguities=sorted(set(unresolved)),
                  suggestions=suggestions, application=[dict(case=c["id"], ac=c["ac"], entry=c["entry"])
                                                       for c in intent["cases"] if c["task"] == args.task],
                  scope="candidate only, review exact symbols and rules before Owner freeze")
    require(len(encode(report)) <= 1_000_000, "proposal too large")
    return report
