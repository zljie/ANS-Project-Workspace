"""Task views and traceability over the existing alignment, relay and evidence records."""
from __future__ import annotations

from . import alignment, code_index, evidence, semantic_rules, semantic_tests
from .contracts import validate
from .ontology import compile_model, propose, read_page
from .storage import Problem, digest, encode, require


def proposal(ws, state, intent, trace, prior):
    old = prior["intent"].get("semantics") if prior else None
    if "semantics" not in intent:
        require(not old, "cannot drop previously reviewed semantics, explicitly review disabled rules")
        return {}, {}
    model = compile_model(ws, state, intent, trace)
    semantic_rules.validate_policy(model, state["records"]["task"], old)
    pin = model["pin"]
    preview = dict(**pin, confirmation=digest(pin), policy=intent["semantics"]["rules"],
                   concepts=list(model["concepts"].values()),
                   mappings=[dict(binding=b["link"], symbols=b["symbols"]) for b in model["bindings"].values()])
    return {"semantic": pin}, {"semantic": preview}


def drift(ws, body):
    changed = []
    for path, checksum in body["semantic"]["pages"].items():
        try:
            if read_page(ws, path)[2] != checksum:
                changed.append(path)
        except Problem:
            changed.append(path)
    return changed


def reviewed(ws, state, body, indexes=None):
    model = compile_model(ws, state, body["intent"], body["trace"], indexes)
    require(model["pin"] == body["semantic"], "semantic source or policy drift")
    semantic_rules.validate_policy(model, state["records"]["task"])
    if indexes and indexes != model["spec"]["indexes"]:
        for task, ref in indexes.items():
            frozen = code_index.stored(ws, model["spec"]["indexes"][task])
            current = model["indexes"][task]
            code_index.same_workspace(frozen["binding"], current["binding"])
            require(current["adapter"] == frozen["adapter"], "changing adapters needs a new review")
    return model


def task_view(model, task, version):
    require(task in model["indexes"], "no reviewed binding for this task")
    links = [b for b in model["bindings"].values() if b["task"] == task]
    ids = {b["link"]["concept"] for b in links}
    ids |= {edge["target"] for key in ids for edge in model["concepts"][key]["relations"]}
    pages = [{k: c[k] for k in ("id", "name", "kind", "definition", "boundary", "wiki", "revision",
                               "decision", "source", "sha256", "relations", "source_sha256", "source_commit")}
             for code, c in model["concepts"].items() if code in ids]
    symbols = {s["id"]: s for b in links for s in b["symbols"]}
    checks = semantic_rules.evaluate(model, {"context"}, task=task)
    semantic_rules.enforce(checks)
    source = model["indexes"][task]["binding"]
    result = validate("semantic-context", dict(
        task=task, version=version, commit=source["commit"], tree=source["tree"], index=model["refs"][task],
        profile=model["pin"]["profile"], rules=model["pin"]["rules"], concepts=pages,
        bindings=[b["link"] for b in links], symbols=list(symbols.values()), check=checks,
        policy=[r for r in model["spec"]["rules"] if model["bindings"][(r["concept"], r["case"])]["task"] == task],
        scope="reviewed static mapping, no runtime result or permission"))
    require(len(encode(result)) <= 48_000, "reduce semantic context for this task")
    return result


def context(ws, state, body, task, indexes=None):
    require(not state["gaps"] and not state["errors"] and not state["loop"].get("attention"),
            "review current worktree, lease and prerequisites")
    return task_view(reviewed(ws, state, body, indexes), task, digest(body))


def packet(ws, state, body, task=None):
    if not body.get("semantic"):
        return {}
    model = reviewed(ws, state, body, state["loop"].get("indexes"))
    version = digest(body)
    return dict(semantic=task_view(model, task, version) if task else
                [task_view(model, t, version) for t in sorted(model["indexes"])])


def event_check(ws, state, body, flow, event):
    """Invoke only after all ordinary authority, lease and path checks have succeeded."""
    if not body.get("semantic"):
        require("indexes" not in event, "no reviewed index in this contract")
        return None
    spec = body["intent"]["semantics"]
    if event["action"] == "start":
        flow["indexes"] = spec["indexes"].copy()
    if event["action"] == "stop":
        return validate("semantic-report", dict(profile=body["semantic"]["profile"],
                        rules=body["semantic"]["rules"], indexes=flow["indexes"], result="N/A", checks=[]))
    updates = event.get("indexes", {})
    require(set(updates) <= flow["indexes"].keys(), "unexpected index task")
    if updates:
        task = state["records"]["task"][event["task"]]
        require(all(state["records"]["task"][k]["repo"] == task["repo"] for k in updates),
                "cannot rebind another repository")
        flow["indexes"].update(updates)
    model = reviewed(ws, state, body, flow["indexes"])
    action, key = event["action"], event.get("task")
    stages = {"claim": {"context", "pre_action"}, "submit": {"post_action"},
              "check": {"context", "post_action"}}.get(action, set())
    paths = next((s["paths"] for s in body["intent"]["slices"] if s["task"] == key), [])
    report = semantic_rules.evaluate(model, stages, task=key, paths=paths)
    semantic_rules.enforce(report)
    return report


def delivery_check(ws, state, body, flow, raw, ref):
    if not body.get("semantic"):
        return None
    model = reviewed(ws, state, body, flow["indexes"])
    result = semantic_rules.evaluate(model, {"delivery"}, raw=raw, ref=ref)
    result["executions"] = semantic_tests.executions(ws, state, model)
    if result["result"] != "FAIL" and any(x["result"] != "PASS" for x in result["executions"]):
        result["result"] = "UNKNOWN"
    return validate("semantic-report", result)


def affected(ws, state, result):
    body, version, _, _ = alignment.current(ws)
    if not body or not body.get("semantic"):
        return
    spec = body["intent"]["semantics"]
    refs = state["loop"].get("indexes", spec["indexes"])
    if result["index"] not in (spec["indexes"].get(result["task"]), refs.get(result["task"])):
        return
    symbols = {s["id"] for s in result["affected"]}
    task_cases = {case["id"] for case in body["intent"]["cases"] if case["task"] == result["task"]}
    projection = code_index.stored(ws, result["index"])
    # Changes to bound requirements, approval data or any non-symbol input affect the whole task.
    non_code = set(result["changed"]) - set(projection["covered"])
    links = [b for b in spec["bindings"] if b["case"] in task_cases
             and (non_code or symbols.intersection(b.values()))]
    result["changed_inputs"] = sorted(non_code)
    cases = {b["case"] for b in links}
    if "bus" in state["loop"]:
        registry = state["loop"]["bus"]
        result.update(delivery_candidate=registry["current"],
                      affected_assets=[a["id"] for a in body["intent"]["bus"]["assets"]
                                       if a["task"] == result["task"] and a["path"] in result["changed"]],
                      invalidate="all candidate evidence on a changed snapshot")
    result.update(version=version, mappings=links, rules=[r["id"] for r in spec["rules"] if r["case"] in cases],
                  evidence=state["loop"].get("evidence", []))


def trace(ws, state, ref):
    """One traversal in either direction. Runtime references come only from current audited records."""
    body, version, freeze, _ = alignment.current(ws)
    require(body and body.get("semantic") and state["alignment"]["status"] == "FROZEN"
            and not state["loop"]["attention"] and not state["gaps"], "no current frozen semantic graph")
    model = reviewed(ws, state, body, state["loop"].get("indexes"))
    report = state["delivery"]
    rows = []
    for (key, case), item in model["bindings"].items():
        task = item["task"]
        concept = model["concepts"][key]
        index = model["indexes"][task]
        binding = index["binding"]
        link = next(t for t in body["trace"] if t["case"] == case)
        ids = {s["id"] for s in item["symbols"]}
        edges = [e for e in index["edges"] if e["source"] in ids and e["target"] in ids]
        rules = [r for r in model["spec"]["rules"] if r["case"] == case and r["concept"] == key]
        actual = next((c for c in report["cases"] if c["case"] == case), None)
        methods = state["quality"].get("methods", {}).get(task, {})
        engineer = {k: methods.get(k) for k in ("verification", "raw")}
        observation = dict(independent=report.get("evidence") if actual else None,
                           raw=report.get("observation"), quality=report.get("quality_receipt"), **{
                               "test": engineer["verification"], "test_raw": engineer["raw"]})
        related = [model["concepts"][r["target"]] for r in concept["relations"]]
        actors = body["intent"]["actors"]
        matches = {key, concept["wiki"], concept["source"], concept["file"], concept["decision"],
                   concept["sha256"], concept["source_sha256"], concept["source_commit"],
                   actors["lead"], *actors["developers"], *actors["reviewers"],
                   *(c[k] for c in related for k in ("wiki", "source", "file", "sha256")),
                   model["refs"][task], link["ac"], link["goal"], link["gsc"], task, version, link["story"],
                   case, binding["commit"], binding["tree"], *ids, *observation.values(),
                   *(s["path"] for s in item["symbols"]), *(s["symbol"] for s in item["symbols"]),
                   *(r["id"] for r in rules), *(r["target"] for r in concept["relations"])}
        if body["intent"].get("bus"):
            from . import bus
            actor_map = bus.roles(body["intent"])
            matches.update(actor_map)
            assets = [a for a in body["intent"]["bus"]["assets"] if a["case"] == case]
            observation["delivery_candidate"] = report.get("delivery_candidate") or report.get("last_rejected")
            matches.add(observation["delivery_candidate"])
            matches.update(a[k] for a in assets for k in ("path", "id"))
        if actual:
            matches.add(actual["observation"])
        if ref not in matches:
            continue
        # Entity types point to authoritative records. They do not hold mutable workflow state.
        engineering = dict(Goal=link["goal"], Story=link["story"], Task=task,
                           Agent=body["intent"]["actors"], Decision=concept["decision"],
                           Commit=binding["commit"], Evidence=observation, Acceptance=case)
        if body["intent"].get("bus"):
            engineering.update(DeliveryCandidate=observation["delivery_candidate"], Assets=assets,
                               AgentRoles=actor_map)
        observed = []
        if actual and observation["raw"]:
            raw = evidence.read(ws, "raw", observation["raw"])
            observed = raw["commands"][case]["observations"]
        test = next((entry for entry in report.get("semantic", {}).get("executions", [])
                     if entry["case"] == case and entry["concept"] == key), None)
        rows.append(dict(engineering=engineering, requirement=link, concept=concept, related=related,
                         observations=observed, test_execution=test,
                         mapping=item["link"], baseline=binding, index=model["refs"][task],
                         adapter=index["adapter"], symbols=item["symbols"], dependencies=edges, rules=rules,
                         execution=actual, checks=[r for r in report.get("semantic", {}).get("checks", [])
                                                  if r["case"] == case and r["concept"] == key]))
    require(rows, "no current mapping or evidence for this identifier")
    return dict(project=ws.project["id"], version=version, query=ref, confirmed_by=freeze["actor"],
                status="CONFIRMED_MAPPING", paths=rows, qualified=report["qualified"],
                scope="static dependencies are not execution evidence or business approval")
