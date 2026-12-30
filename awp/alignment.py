"""A frozen intent is a versioned Control document, not a new source of Goal or Task state."""
from __future__ import annotations

import hmac
import json

from . import VERSION, evidence, web
from .contracts import DEFAULT_LIMITS, REF, check, validate
from .coordination import resources
from .git import blob
from .records import by_task
from .storage import (Problem, clean_path, digest, encode, explicit, load, now, read_bytes,
                      require, safe, sensitive, sha, token, unique_ids, write)
from .transactions import writable


def current(ws, *, latest=None):
    """Read the append-only proposal chain. Only the newest version can be frozen."""
    directory = ws.module("control", "contracts")
    checkpoint = ws.local("contract-head.json")
    mark = load(checkpoint) if checkpoint.exists() else None
    require(mark is None or isinstance(mark, dict) and set(mark) == {"version", "serial", "approval"}
            and type(mark["serial"]) is int and mark["serial"] > 0, "invalid contract checkpoint")
    if mark:
        require(directory.is_dir(), "contract history missing")
    if not directory.exists():
        return None, None, None, None
    require(directory.is_dir(), "invalid contracts directory")
    body = version = freeze = name = None
    approved = {}
    files = {p.name for p in directory.iterdir()}
    proposals = sorted(n for n in files if not n.endswith(".freeze.json"))
    for n, filename in enumerate(proposals, 1):
        path = safe(directory, filename)
        body = validate("contract", load(path))
        require("limits" in body["intent"], "missing normalized budget")
        require(("bus" in body["intent"]) == ("bus_homes" in body), "incomplete collaboration contract")
        spec = body["intent"].get("semantics")
        pin = body.get("semantic")
        require(bool(spec) == bool(pin) and (not spec or (
            pin["profile"] == digest(spec) and pin["rules"] == digest(spec["rules"])
            and pin["revision"] == spec["revision"] and set(pin["pages"]) == set(spec["pages"])
            and body["basis"] is None)), "inconsistent semantic pin")
        if body["basis"]:
            basis = body["basis"]
            require(approved.get(basis["version"]) == (body["intent"]["goal"], basis["approval"]),
                    "missing or changed previous decision approval")
        ref = digest(body)
        require(filename == f"{n:06d}-{ref}.json" and sha(read_bytes(path)) == ref
                and body["project"] == body["intent"]["project"] == ws.project["id"]
                and body["previous"] == version, "broken delivery contract chain")
        version, name = ref, path.relative_to(ws.root).as_posix()
        if latest is not None:
            latest[body["intent"]["goal"]] = body
        files.remove(filename)
        approval = filename[:-5] + ".freeze.json"
        freeze = None
        if approval in files:
            freeze = validate("freeze", load(safe(directory, approval)))
            require(freeze["version"] == ref and freeze["project"] == ws.project["id"],
                    "freeze belongs to a different version")
            require(freeze.get("semantic") == (digest(pin) if pin else None),
                    "missing or changed semantic confirmation")
            if not body["basis"] and (body["material_decisions"] or body.get("bus_homes")):
                approved[ref] = (body["intent"]["goal"], digest(freeze))
            files.remove(approval)
        if mark and mark["serial"] == n:
            require(mark["version"] == ref and (not mark["approval"] or mark["approval"] == digest(freeze)),
                    "contract diverged from the last local approval")
    require(not mark or mark["serial"] <= len(proposals), "truncated delivery contract history")
    require(not files, "orphan freeze or unknown file in contracts")
    return body, version, freeze, name


def checkpoint(ws, version, serial, approval=None):
    path = ws.local("contract-head.json")
    write(path, {"version": version, "serial": serial, "approval": digest(approval) if approval else None},
          previous=read_bytes(path) if path.exists() else None)


def feature_map(intent, rows, trace):
    """Derive the user's path from the frozen examples and existing canonical Task references."""
    cases = {case["id"]: case for case in intent["cases"]}
    result = []
    for item in trace:
        case, task = cases[item["case"]], rows["task"].get(item["task"])
        if task:
            result.append(dict(case=case["id"], ac=case["ac"], task=task["id"], repo=task["repo"],
                               entry=case["entry"], application=item["application"],
                               journey=case.get("journey"), given=case["given"],
                               action=case["when"], expected=case["then"], files=task["inputs"],
                               tests=task["tests"], probes=[item["positive"], item["negative"]]))
    return result


def glossary(intent, features):
    """An OKF knowledge page, cited by digest. No workflow state lives in the Wiki."""
    origin = digest([intent["goal"], intent["terms"], features])
    fields = {"type": "Glossary", "title": "业务术语 · " + intent["goal"], "status": "draft",
              "sources": [{"id": "intent", "resource": "urn:awp:intent:" + origin}],
              "x-awp-project": intent["project"], "x-awp-source-revision": origin}
    header = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items())
    blocks = [f"---\n{header}\n---\n# 业务术语\n\n适用范围见 {intent['goal']} 的交付契约。[^intent]"]
    for term in intent["terms"]:
        blocks.append(f"## {term['name']}\n\n{term['definition']}\n\n边界　{term['boundary']}")
    blocks.append("## 功能地图")
    for feature in features:
        route = feature["entry"] + ("#" + feature["journey"] if feature["journey"] else "")
        blocks.append(f"### {feature['case']} · {feature['task']} / {feature['ac']}\n\n"
                      f"{feature['given']} → {feature['action']} → {feature['expected']}\n\n"
                      f"入口 `{feature['repo']}/{feature['application']}`，路径 `{route}`。"
                      f"涉及 {', '.join(feature['files'])}。"
                      f"验证 {', '.join(feature['tests'])}，正反例 {' / '.join(feature['probes'])}。")
    blocks.append("[^intent]: " + origin)
    return ("\n\n".join(blocks) + "\n").encode()


def glossary_name(key):
    return "wiki/business/intent-" + key + ".md"


def impact(body, refs=()):
    if not body:
        return {"tasks": [], "decisions": [], "evidence": []}
    intent = body["intent"]
    return {"tasks": sorted(x["task"] for x in intent["slices"]),
            "decisions": body["material_decisions"],
            "evidence": sorted(set(refs))}


def approval_seal(ws, record, create=False):
    unsigned = {k: v for k, v in record.items() if k != "proof"}
    return evidence.proof(ws, "freeze:" + digest(unsigned), create=create)


def observe(ws, context, repos):
    body, version, freeze, name = current(ws)
    if not body:
        return {"status": "UNFROZEN", "version": None, "impact": impact(None)}
    intent = body["intent"]
    changed = []
    if context != body["context"]:
        changed.append("Goal, charter, guide, ADR, risk, AC, task, quality, authority or ANS context")
    if body.get("semantic"):
        from .semantics import drift
        changed.extend(drift(ws, body))
    if body["glossary"]:
        path = ws.module("wiki", glossary_name(body["glossary"]))
        if not path.is_file() or sha(read_bytes(path)) != body["glossary"]:
            changed.append("Wiki glossary")
    for pin in body["protected"]:
        repo, filename = pin["repo"], pin["path"]
        try:
            require(repo in repos, "repository unavailable")
            source = ws.location(ws.repos[repo])
            raw = read_bytes(safe(source, filename))
            require(sha(raw) == pin["sha256"] and raw == blob(source, repos[repo]["commit"], filename),
                    "protected test or acceptance plan changed")
        except Problem:
            changed.append(repo + "/" + filename)
    status = "DRAFT"
    if freeze:
        seal = approval_seal(ws, freeze)
        status = "FROZEN" if seal and hmac.compare_digest(seal, freeze["proof"]) else "UNVERIFIED"
    locally_proven = status == "FROZEN"
    if locally_proven:
        marker = ws.local("contract-head.json")
        # A portable history alone cannot activate authorization on another clone.
        if not marker.exists() or load(marker)["version"] != version:
            status = "UNVERIFIED"
    if changed and status != "UNVERIFIED":
        status = "DRIFT"
    return {"status": status, "goal": intent["goal"], "version": version, "contract": name,
            **({"semantic": body["semantic"]} if body.get("semantic") else {}),
            **({"bus": intent["bus"]} if intent.get("bus") else {}),
            "authority": freeze["authority"] if freeze else None, "locally_proven": locally_proven,
            "track": intent["track"], "limits": intent["limits"], "trace": body["trace"],
            "superseded": body["superseded"], "approval": approval(body), "basis": body["basis"],
            "open": [x["decision"] for x in intent["questions"] if x["selected"] is None],
            "changed": changed, "impact": impact(body if status != "FROZEN" else None)}


def approval(body):
    return "owner" if body.get("semantic") or ((body["material_decisions"] or body.get("bus_homes")) and not body["basis"]) else "goal"


def prior_approval(intent, previous, parent, freeze, state, trace, pins):
    """Retain an already validated product choice only for unchanged or narrower engineering work."""
    if (not previous or not freeze or not (previous["material_decisions"] or previous.get("bus_homes"))
            or state["alignment"]["status"] != "FROZEN" or not state["delivery"]["qualified"]
            or state["base_context"] != previous["context"]
            or trace != previous["trace"] or pins != previous["protected"]):
        return None
    old = previous["intent"]
    if old.get("bus") != intent.get("bus"):
        return None
    # The fast path has already checked its one-file subset and unchanged cases/roles.
    if intent["track"] == "full":
        if (any(old[k] != intent[k] for k in
                ("goal", "track", "brief", "terms", "frames", "questions", "cases", "slices", "actors"))
                or any(v > old["limits"][k] for k, v in intent["limits"].items())):
            return None
    return previous["basis"] or dict(version=parent, approval=digest(freeze))


def review_choices(intent, rows, previous, state):
    questions = intent["questions"]
    terms = [t["name"].strip().casefold() for t in intent["terms"]]
    require(len(set(terms)) == len(terms), "duplicate glossary term")
    require(len({x["decision"] for x in questions}) == len(questions), "duplicate decision")
    superseded = {d["supersedes"] for d in rows["decision"].values()}
    covered = set()
    for q in questions:
        decision = rows["decision"].get(q["decision"])
        require(decision and decision["goal"] == intent["goal"] and q["decision"] not in superseded,
                "question must cite an active Decision for this Goal")
        options = unique_ids(q["options"], "option")
        require(len(options) <= 3 and q["recommended"] in options
                and (q["selected"] is None or q["selected"] in options), "invalid decision options")
        if q["kind"] != "engineering":
            if q["selected"]:
                require(decision["authority"], "important decision missing authority")
            # The current active ADR may explicitly replace an older product choice.
            while decision:
                covered.add(decision["id"])
                decision = rows["decision"].get(decision["supersedes"])
    if intent["track"] == "full":
        require(terms and 3 <= len(intent["frames"]) <= 6 and questions,
                "full alignment requires terms, 3–6 storyboard frames and questions")
        if previous:
            require(set(previous["material_decisions"]) <= covered,
                    "carry forward material product decisions or their replacements into full review")
    else:
        require(len(intent["slices"]) == 1 and len(intent["slices"][0]["paths"]) == 1
                and not intent["frames"] and not questions and not terms,
                "fast path covers one reversible file with no product decision")
        if previous and previous["intent"]["goal"] == intent["goal"]:
            old = previous["intent"]
            new_slice = intent["slices"][0]
            require(state["alignment"]["status"] == "FROZEN" and state["delivery"]["qualified"]
                    and intent["actors"] == old["actors"] and intent["cases"] == old["cases"]
                    and len(old["slices"]) == 1 and old["slices"][0]["task"] == new_slice["task"]
                    and set(new_slice["paths"]) <= set(old["slices"][0]["paths"])
                    and set(new_slice["resources"]) <= set(old["slices"][0]["resources"])
                    and all(v <= old["limits"][k] for k, v in intent["limits"].items()),
                    "cannot reclassify an unaccepted product choice or change scope via fast path")


def graph(intent, rows):
    slices = {s["task"]: s for s in intent["slices"]}
    tasks = {k: t for k, t in rows["task"].items() if rows["story"][t["story"]]["goal"] == intent["goal"]}
    require(0 < len(slices) == len(intent["slices"]) <= 32 and tasks.keys() == slices.keys(),
            "cover every Goal task exactly once")
    for key, item in slices.items():
        task = tasks[key]
        require(set(item["paths"]) <= set(task["inputs"]), "write paths must be exact task inputs")
        require(all(r.startswith(("port:", "db:")) for r in item["resources"]),
                "use only port or db labels in addition to declared paths")
        resources(item["resources"], task["repo"])
    done = set()
    while len(done) < len(tasks):
        ready = {k for k, spec in slices.items() if k not in done and set(spec["depends"]) <= done}
        require(ready, "unknown dependency or cycle")
        done.update(ready)
    return tasks


def pinned_checks(ws, state, intent, tasks):
    rows, policy = state["records"], state["quality_contract"]
    require(policy, "plan a quality contract first")
    probes = {(p["task"], p["ac"]): p for p in policy["probes"]}
    expected = {(k, ac) for k, task in tasks.items() for ac in task["ac"]}
    cases = unique_ids(intent["cases"], "case")
    require({(c["task"], c["ac"]) for c in cases.values()} == expected <= probes.keys(),
            "each Task / AC needs named probes and independent acceptance")
    if intent["frames"]:
        mapped = {key for frame in intent["frames"] for key in [frame["case"], *frame.get("also", [])]}
        require(mapped == cases.keys(), "each case needs a storyboard frame and each reference must resolve")
    pins, plans, trace, seen = {}, {}, [], set()

    def pin(repo, name):
        key = (repo, name)
        if key not in pins:
            root = ws.location(ws.repos[repo])
            value = blob(root, state["candidate"]["commits"][repo], name)
            require(value == read_bytes(safe(root, name)), "committed test input differs")
            pins[key] = value
        return pins[key]

    def recipe(repo, name):
        if (repo, name) not in plans:
            plans[(repo, name)] = web.parse(pin(repo, name))
        return plans[(repo, name)]

    def actions(repo, plan, journey):
        # A different assertion or name alone does not create an independent journey.
        steps = [s for s in journey["steps"] if "expect" not in s]
        return digest([repo, plan["entry"], journey["query"], steps])

    for task in rows["task"].values():
        for path in task["tests"]:
            pin(task["repo"], path)
    for row in policy["web"]:
        plan = recipe(row["repo"], row["plan"])
        for flow in plan["journeys"]:
            seen.add(actions(row["repo"], plan, flow))
    journeys = {}
    for case in cases.values():
        key, ac = case["task"], case["ac"]
        goal, story, task = by_task(rows, key)
        repo, entry = task["repo"], clean_path(case["entry"])
        require(entry in task["inputs"] and not sensitive(entry), "acceptance entry must be a task input")
        application = entry
        if case["driver"] == "browser":
            require("steps" not in case and "journey" in case and entry.endswith(".json"),
                    "browser case needs a recipe and journey")
            plan = recipe(repo, entry)
            application = plan["entry"]
            flow = unique_ids(plan["journeys"], "journey").get(case["journey"])
            require(flow and plan["entry"] in task["inputs"], "unknown journey or unbound HTML")
            group = journeys.setdefault(repo, (entry, set()))
            require(group[0] == entry, "one independent browser plan per repository")
            group[1].add(case["journey"])
            fingerprint = actions(repo, plan, flow)
        else:
            suffixes = (".py",) if case["driver"] == "python-json" else (".js", ".cjs", ".mjs")
            require("journey" not in case and "steps" in case and len(case["steps"]) <= 16
                    and entry.endswith(suffixes), "JSON fixture needs 1–16 steps and a matching local entry")
            fingerprint = digest([repo, entry, [s["send"] for s in case["steps"]]])
        require(fingerprint not in seen, "same execution cannot independently prove multiple cases")
        seen.add(fingerprint)
        probe = probes[(key, ac)]
        criterion = next(x for x in story["criteria"] if x["id"] == ac)
        trace.append(dict(goal=goal["id"], gsc=criterion["gsc"], story=story["id"], task=key, ac=ac,
                          case=case["id"], expected=criterion["expected"], repo=repo, environment=task["env"],
                          positive=probe["positive"], negative=probe["negative"], application=application, check=fingerprint))
    for repo, (entry, names) in journeys.items():
        require(names == {x["id"] for x in plans[(repo, entry)]["journeys"]},
                "all independent journeys must be mapped exactly once")
    require({x["gsc"] for x in trace} == {x["id"] for x in rows["goal"][intent["goal"]]["criteria"]},
            "uncovered Goal criterion")
    for spec in intent["slices"]:
        repo = tasks[spec["task"]]["repo"]
        require(not any((repo, name) in pins for name in spec["paths"]), "cannot write protected tests or plans")
    return trace, [{"repo": r, "path": p, "sha256": sha(raw)} for (r, p), raw in sorted(pins.items())]


def references(state):
    ids = [x["id"] for x in state["evidence"]]
    quality = state.get("quality", {}).get("receipt")
    if quality:
        ids.append(quality["id"])
    ids.extend(state.get("loop", {}).get("evidence", []))
    ids.extend(state.get("loop", {}).get("bus", {}).get("registry", []))
    return ids


def propose(ws, state, path):
    intent = validate("intent", load(explicit(path)))
    intent.setdefault("limits", dict(DEFAULT_LIMITS))
    require(len(encode(intent)) <= 120_000 and not evidence.SECRET.search(encode(intent).decode()),
            "intent too large or contains possible credentials")
    latest = {}
    previous, parent, frozen, _ = current(ws, latest=latest)
    prior_goal = latest.get(intent["goal"])
    rows = state["records"]
    goal = rows["goal"].get(intent["goal"])
    require(goal and intent["project"] == ws.project["id"], "wrong Goal or project")
    require(goal["status"] == "confirmed" and goal["authorization"] and ws.project["owner"],
            "confirm Goal, authority and project Owner first")
    actors = intent["actors"]
    ids = [actors["lead"], *actors["developers"], *actors["reviewers"]]
    require(len(set(x.casefold() for x in ids)) == len(ids), "separate lead, developers and reviewers required")
    require(intent["limits"]["lease_seconds"] <= intent["limits"]["seconds"], "lease exceeds time budget")
    require({"test_agent", "developer_agent"} <= set(state["ans"]["instance"].get("roles", [])),
            "bind both developer_agent and test_agent")
    if intent["track"] == "fast" and prior_goal is not None:
        require(prior_goal is previous, "re-align a superseded Goal before making reversible changes")
    review_choices(intent, rows, prior_goal, state)
    tasks = graph(intent, rows)
    require(not any(t["blockers"] for t in tasks.values()), "resolve task blockers first")
    require(len(tasks) + 1 <= intent["limits"]["dispatches"], "budget cannot cover one attempt")
    require(len({t["env"] for t in rows["task"].values()}) == 1, "one fixture environment required")
    if previous and intent["track"] == "fast":
        require(state["base_context"] == previous["context"], "changed intent requires review")
    trace, pins = pinned_checks(ws, state, intent, tasks)
    page = glossary(intent, feature_map(intent, rows, trace))
    if previous and previous["intent"]["goal"] == intent["goal"] and intent["track"] == "fast":
        require(pins == previous["protected"] and trace == previous["trace"],
                "fast path cannot change acceptance inputs")
        page = read_bytes(ws.module("wiki", glossary_name(previous["glossary"])))
    material = sorted(q["decision"] for q in intent["questions"] if q["kind"] != "engineering")
    if intent["track"] == "fast" and previous and previous["intent"]["goal"] == intent["goal"]:
        material = previous["material_decisions"]
    superseded = impact(previous, references(state))
    if prior_goal is not None and prior_goal is not previous:
        from .relay import ledger
        old_version = digest(prior_goal)
        earlier = []
        if ws.local("loop-heads/" + old_version + ".json").exists():
            rows_then, _, _ = ledger(ws, old_version)
            if rows_then:
                prior = rows_then[-1]["state"]
                earlier = prior["evidence"] + prior.get("bus", {}).get("registry", [])
        for key, values in impact(prior_goal, earlier).items():
            superseded[key] = sorted(set(superseded[key]).union(values))
    from .semantics import proposal
    extra, review = proposal(ws, state, intent, trace, prior_goal)
    from . import bus
    pins22, review22 = bus.proposal(ws, state, intent, tasks, prior_goal)
    basis = None if extra else prior_approval(
        intent, prior_goal if prior_goal is previous else None, parent, frozen, state, trace, pins)
    if intent.get("bus") and intent["track"] == "fast":
        require(basis, "fast path must reuse a validated Owner decision")
    if basis:
        superseded["decisions"] = []
    body = validate("contract", dict(
        schema="awp-contract/1", project=intent["project"], previous=parent, intent=intent,
        context=state["base_context"], commits=state["candidate"]["commits"],
        branches={k: repo["branch"] for k, repo in state["repositories"].items()},
        trace=trace, glossary=sha(page) if page else None, protected=pins,
        material_decisions=material, superseded=superseded, basis=basis, **extra, **pins22,
    ))
    require(len(encode(body)) <= 500_000, "contract exceeds 500KB")
    pending = [q for q in intent["questions"] if q["selected"] is None]
    important = [q for kind in ("irreversible", "product") for q in pending if q["kind"] == kind]
    preview = dict(status="PREVIEW", version=digest(body), previous=parent, brief=intent["brief"],
                   goal=goal, track=intent["track"], terms=intent["terms"], frames=intent["frames"],
                   next_question=next(iter(important), None), open=[q["decision"] for q in pending],
                   decisions=[rows["decision"][q["decision"]] for q in intent["questions"]],
                   choices=intent["questions"], trace=trace, limits=intent["limits"], actors=actors,
                   slices=intent["slices"], cases=intent["cases"], commits=body["commits"],
                   protected=pins, impact=superseded, approval=approval(body), basis=basis, **review, **review22)
    return body, page, preview


def align(ws, state, args):
    require(ws.data["awp_version"] == VERSION or args.action == "status", "migrate before alignment")
    require(args.action == "freeze" or not args.confirm_semantics, "semantic confirmation only applies to freeze")
    if args.action == "status":
        require(not (args.file or args.confirm or args.actor or args.authority), "status takes no change options")
        return state["alignment"]
    writable(ws)
    require(not state["errors"] and not state["gaps"], " | ".join(state["errors"] + state["gaps"]))
    if args.action in ("draft", "preview"):
        require(args.file and not args.authority, "use --file for preview or draft")
        body, page, preview = propose(ws, state, args.file)
        if "bus" in preview and args.action == "draft":
            expected = preview["bus"]["designer"] if preview["track"] == "full" else preview["actors"]["lead"]
            require(args.actor == expected, "design draft must identify the registered product actor or fast-path lead")
        else:
            require(not args.actor, "unexpected actor")
        if args.action == "preview":
            require(not args.confirm, "preview takes no confirmation")
            return preview
        require(args.confirm == preview["version"], "stale draft, repeat align preview")
        loop = state.get("loop", {})
        require(loop.get("phase") in (None, "NOT_STARTED", "CANDIDATE", "STOPPED", "BLOCKED")
                and not loop.get("leases") and not loop.get("verification") and not loop.get("bus", {}).get("jobs"),
                "stop and isolate running work before replacing the contract")
        if page:
            write(ws.module("wiki", glossary_name(body["glossary"])), page, reuse=True)
        # Publishing the Control record is the only activation point. A leftover page is inert.
        root = ws.module("control", "contracts")
        n = sum(not p.name.endswith(".freeze.json") for p in root.glob("*.json")) + 1
        filename = f"contracts/{n:06d}-{preview['version']}.json"
        write(ws.module("control", filename), body)
        checkpoint(ws, preview["version"], n)
        return {**preview, "status": "DRAFT"}
    body, version, frozen, name = current(ws)
    require(body and not frozen and args.confirm == version and not args.file,
            "freeze must identify the latest unapproved draft")
    view = state["alignment"]
    require(view["status"] == "DRAFT" and not view["open"], "resolve drift and all open choices first")
    require(body["commits"] == state["candidate"]["commits"] and
            body["branches"] == {k: v["branch"] for k, v in state["repositories"].items()},
            "candidate moved since preview, draft again")
    marker = ws.local("contract-head.json")
    require(marker.exists() and load(marker)["version"] == version,
            "draft is not registered on this host, review and draft locally")
    tasks = graph(body["intent"], state["records"])
    require(not any(t["blockers"] for t in tasks.values()), "resolve task blockers before approval")
    trace, pins = pinned_checks(ws, state, body["intent"], tasks)
    require(trace == body["trace"] and pins == body["protected"], "approval inputs changed")
    if "bus_homes" in body:
        from .candidates import homes, inputs
        require(homes(inputs(ws, state, tasks)[0]) == body["bus_homes"], "delivery worktree changed before approval")
    actor = token(args.actor, "approver")
    check(REF, args.authority, "authority")
    require(not evidence.SECRET.search(args.authority), "never pass credentials")
    intent = body["intent"]
    if approval(body) == "owner":
        require(actor == ws.project["owner"], "important decisions require the registered Owner's reference")
    else:
        goal = state["records"]["goal"][intent["goal"]]
        require(actor == intent["actors"]["lead"] and args.authority == goal["authorization"],
                "reversible engineering must reuse the confirmed Goal authority")
    record = dict(schema="awp-freeze/1", project=ws.project["id"], version=version,
                  actor=actor, authority=args.authority, at=now())
    if body.get("semantic"):
        from .semantics import reviewed, task_view
        model = reviewed(ws, state, body)
        require(args.confirm_semantics == digest(model["pin"]),
                "review terms, mappings and rules, then supply --confirm-semantics from preview")
        for task in model["indexes"]:
            task_view(model, task, version)
        record["semantic"] = args.confirm_semantics
    else:
        require(not args.confirm_semantics, "no semantic review for this draft")
    record["proof"] = approval_seal(ws, record, create=True)
    write(safe(ws.root, name[:-5] + ".freeze.json"), validate("freeze", record))
    checkpoint(ws, version, load(marker)["serial"], record)
    return {**view, "status": "FROZEN", "authority": args.authority, "actor": actor,
            "impact": impact(None), "identity": "operator-supplied reference, not a verified signature"}

def render(preview):
    """Show the proposed user journey before anyone freezes a version."""
    goal = preview["goal"]
    lines = [f"{goal['id']} · {goal['title']}  [{preview['track']}]", goal["value"], preview["brief"],
             "预演版本  " + preview["version"], "确认依据  " +
             ("Owner 的重要选择" if preview["approval"] == "owner" else "已确认的 Goal 授权")]
    if preview["basis"]:
        lines.append("沿用决定  " + preview["basis"]["version"])
    for label, values in (("约束", goal["constraints"]), ("范围外", goal["non_goals"])):
        if values:
            lines.append(label + "  " + " / ".join(values))
    for term in preview["terms"]:
        lines.append(f"术语  {term['name']} · {term['definition']} · {term['boundary']}")
    if preview.get("bus"):
        policy = preview["bus"]
        lines.append("智能体协作总线  " + policy["risk"] + " · " +
                     " / ".join(f"{k}={v}" for k, v in policy["roles"].items()))
        lines.append("设计会话  " + policy["design_session"] + "  重型任务  " + (", ".join(policy["heavy"]) or "—"))
        for asset in policy["assets"]:
            where = f"第 {asset['readback']} 步读回" if "readback" in asset else "仅输入"
            lines.append(f"  {asset['kind']}  {asset['path']}@{asset['revision']}  {asset['case']} · {where}")
    if preview.get("semantic"):
        model = preview["semantic"]
        lines.append("语义复核  " + model["confirmation"])
        for row in model["mappings"]:
            where = [s["path"] + ":" + str(s["line"]) + " " + s["name"] for s in row["symbols"]]
            lines.append("  " + row["binding"]["concept"] + "  实现 / 调用 / 测试  " + " → ".join(where))
        for rule in model["policy"]:
            lines.append(f"  {rule['id']} v{rule['version']} · {rule['hook']} · {rule['relation']}  "
                         + ("启用" if rule["enabled"] else "N/A"))
    for i, frame in enumerate(preview["frames"], 1):
        cases = ", ".join([frame["case"], *frame.get("also", [])])
        lines.extend([f"{i}. {frame['role']} · {frame['trigger']} · {cases}",
                      f"   看到{frame['see']}，执行{frame['action']}。{frame['before']} → {frame['after']}"])
    for q, decision in zip(preview["choices"], preview["decisions"]):
        lines.append(f"{q['decision']}  {q['question']}  [{q['selected'] or '待确认'}]")
        for option in q["options"]:
            mark = "（建议）" if q["recommended"] == option["id"] else ""
            lines.append(f"   {option['id']}{mark}  {option['outcome']}")
        lines.append("   依据  " + decision["rationale"])
        if q == preview["next_question"]:
            lines.append("   待确认，可另提方案或暂不决定。")
    for case in preview["cases"]:
        lines.append(f"{case['id']}  {case['task']} / {case['ac']}  {case['given']} → {case['when']} → {case['then']}")
    for name, items in preview["impact"].items():
        if items:
            lines.append("受影响 " + name + "  " + ", ".join(items))
    lines.append("预演未写入项目。冻结前请从 --json 核对角色、提交、路径、依赖与预算。")
    return "\n".join(lines)
