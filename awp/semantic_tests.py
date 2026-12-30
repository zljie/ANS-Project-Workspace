"""Correlate a reviewed Python symbol with the existing native run and assertion replay."""
from __future__ import annotations

import re

from . import evidence
from .storage import require


def identity(test):
    """Resolve the supported unittest subset without importing or executing project code."""
    label = test["symbol"]
    path = test["path"]
    require(path.endswith(".py"), "semantic execution needs a Python unittest, navigation only for this adapter")
    if label.startswith("python:"):
        local = label[len("python:"):]
    else:
        observed = re.fullmatch(r"scip-python .+ ([^ ]+)/(\w+)#(\w+)\(\)\.", label)
        require(observed and observed[1] == path[:-3], "unsupported SCIP test identity")
        local = observed[2] + "." + observed[3]
    require(re.fullmatch(r"\w+\.\w+", local) and local.split(".")[-1] == test["name"],
            "bind a named unittest class and method")
    return path[:-3].replace("/", ".") + "." + local


def exactly_once(output, method):
    # unittest -v uses module.Class or module.Class.method, depending on the Python version.
    owner, name = method.rsplit(".", 1)
    matches = re.findall("^" + re.escape(name) + r" \(([^)\n]+)\) \.\.\. ok$", output, re.M)
    return len(matches) == 1 and matches[0] in (owner, method)


def executions(ws, state, model):
    result = []
    seen = {}
    for (concept, case), link in model["bindings"].items():
        task, test = link["task"], link["symbols"][2]
        method = identity(test)
        proof = state["quality"].get("methods", {}).get(task, {})
        observed = "UNKNOWN"
        if proof:
            if task not in seen:
                seen[task] = evidence.read(ws, "raw", proof["raw"])
            raw = seen[task]
            replay = raw["skill_execution"]["replay"]
            if (exactly_once(raw["output"], method) and exactly_once(replay["output"], method)
                    and replay["assertions"].get(test["name"], 0) > 0):
                observed = "PASS"
        result.append(dict(concept=concept, case=case, task=task, test=test["id"], method=method,
                           raw=proof.get("raw"), verification=proof.get("verification"), result=observed))
    return result
