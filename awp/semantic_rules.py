"""Closed predicates over validated relations and independent JSON observations."""
from __future__ import annotations

import json

from .contracts import validate
from .storage import digest, require, unique_ids

FORMS = {
    "mapped": ("context", set()),
    "paths_within": ("pre_action", {"paths"}),
    "depends_on": ("post_action", set()),
    "equals": ("delivery", {"step", "field", "value"}),
    "same": ("delivery", {"step", "field", "other_step", "other_field"}),
    "readback": ("delivery", {"step", "other_step", "keys", "operation"}),
}
BASE = {"id", "version", "enabled", "hook", "relation", "case", "concept"}


def validate_policy(model, tasks, previous=None):
    spec = model["spec"]
    rules = unique_ids(spec["rules"], "rule")
    if previous and previous != spec:
        require(spec["revision"] > previous["revision"], "changed semantics require a higher revision")
        for old in previous["rules"]:
            new = rules.get(old["id"])
            require(new, "retain rule IDs and explicitly disable retired rules")
            if new != old:
                require(new["version"] > old["version"], "bump the changed rule version: " + old["id"])
    for rule in rules.values():
        key = (rule["concept"], rule["case"])
        require(key in model["bindings"], "rule lacks an exact reviewed mapping: " + rule["id"])
        hook, fields = FORMS[rule["relation"]]
        allowed = [BASE | fields]
        if rule["relation"] in ("equals", "same"):
            allowed.append(BASE | fields | {"operation"})
        require(set(rule) in allowed and rule["hook"] == hook, "invalid rule or hook: " + rule["id"])
        if "paths" in rule:
            task = model["bindings"][key]["task"]
            require(set(rule["paths"]) <= set(tasks[task]["inputs"]), "rule cannot grant additional paths")
        if "other_step" in rule:
            require(rule["other_step"] > rule["step"], "independent comparison requires a later operation")


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))[:600]


def compare(rule, case, raw):
    """Never pass an expected value, checklist, worker claim or static edge as an actual result."""
    actual = raw["commands"][case["id"]]["observations"] if raw else []
    steps = case["steps"]
    keys = [rule[k] - 1 for k in ("step", "other_step") if k in rule]
    if any(i >= len(actual) or i >= len(steps) for i in keys):
        return "UNKNOWN", "missing independent step"
    for i in keys:
        row = actual[i]
        if row["exit"] or row["send"] != digest(steps[i]["send"]) or not isinstance(row["actual"], dict):
            return "UNKNOWN", "step did not return bound facts"
    first = actual[keys[0]]["actual"]
    relation = rule["relation"]
    if "operation" in rule and steps[keys[-1]]["send"] != {"op": rule["operation"]}:
        return "UNKNOWN", "expected a distinct payload-free observation operation"
    if relation == "readback":
        second = actual[keys[1]]["actual"]
        request = steps[keys[1]]["send"]
        # Each dispatch is a fresh OS process. Only the case's temporary data directory survives.
        # A read must not simply echo report fields supplied in its request.
        if request != {"op": rule["operation"]} or steps[keys[0]]["send"].get("op") == rule["operation"]:
            return "UNKNOWN", "no distinct, payload-free read operation"
        pairs = [(first.get(k), second.get(k)) for k in rule["keys"]]
    elif relation == "same":
        second = actual[keys[1]]["actual"]
        if steps[keys[0]]["send"] == steps[keys[1]]["send"]:
            return "UNKNOWN", "identical observation requests"
        pairs = [(first.get(rule["field"]), second.get(rule["other_field"]))]
    else:
        pairs = [(first.get(rule["field"]), rule["value"])]
    if any(not isinstance(v, str) or not v.strip() for pair in pairs for v in pair):
        return "UNKNOWN", "missing, empty or non-string business field"
    return ("PASS" if all(a == b for a, b in pairs) else "FAIL"), compact(pairs)


def evaluate(model, hooks, *, task=None, paths=(), raw=None, ref=None):
    results = []
    for rule in model["spec"]["rules"]:
        link = model["bindings"][(rule["concept"], rule["case"])]
        if rule["hook"] not in hooks or (task and task != link["task"]):
            continue
        relation = rule["relation"]
        value = {k: v for k, v in rule.items() if k not in BASE}
        expected = compact(value) if value else compact(link["link"])
        refs = [model["refs"][link["task"]], model["concepts"][rule["concept"]]["sha256"]]
        if not rule["enabled"]:
            result, actual = "N/A", "disabled by reviewed policy"
        elif relation == "paths_within":
            result = "PASS" if set(paths) <= set(rule["paths"]) else "FAIL"
            actual = compact(sorted(paths))
        elif relation in ("mapped", "depends_on"):
            # resolve() has already checked exact endpoints and both dependency edges.
            result = "PASS"
            actual = compact([dict(path=s["path"], line=s["line"], symbol=s["symbol"]) for s in link["symbols"]])
        else:
            result, actual = compare(rule, link["case"], raw)
            if ref:
                refs.append(ref + "#" + rule["case"])
        results.append(dict(**{k: rule[k] for k in BASE - {"enabled"}}, expected=expected, actual=actual,
                            evidence=refs, result=result))
    verdicts = {x["result"] for x in results}
    outcome = next((v for v in ("FAIL", "UNKNOWN", "PASS") if v in verdicts), "N/A")
    return validate("semantic-report", dict(profile=model["pin"]["profile"], rules=model["pin"]["rules"],
                    indexes={k: v for k, v in model["refs"].items() if not task or k == task},
                    result=outcome, checks=results))


def enforce(report):
    for row in report["checks"]:
        require(row["result"] in ("PASS", "N/A"),
                f"{row['id']} v{row['version']} {row['result']}: {row['expected']} observed {row['actual']}")


def differences(report, ref):
    details = [dict(case=x["case"], expected=x["expected"], actual=x["actual"],
                    difference=f"{x['id']} v{x['version']} {x['result']} ({x['relation']})", evidence=ref)
               for x in report["checks"] if x["result"] not in ("PASS", "N/A")]
    details.extend(dict(case=x["case"], expected=x["method"], actual=x["result"], evidence=ref,
                        difference="unconfirmed test identity or assertion replay")
                   for x in report.get("executions", []) if x["result"] != "PASS")
    return details
