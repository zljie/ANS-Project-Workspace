"""Resolve work from the registered document roots. No workflow transition engine."""
from __future__ import annotations

from .contracts import validate
from .storage import load, require, safe, sensitive, unique_ids

LOCATIONS = {
    "goal": ("control", "goals"),
    "decision": ("control", "decisions"),
    "risk": ("control", "risks"),
    "story": ("scrum", "stories"),
    "sprint": ("scrum", "sprints"),
    "task": ("scrum", "tasks"),
}


def read_records(ws):
    records, paths = {}, {}
    for kind, (domain, folder) in LOCATIONS.items():
        base = ws.module(domain, folder)
        require(base.is_dir(), f"missing {folder}/")
        records[kind] = {}
        for path in sorted(base.iterdir()):
            require(not path.is_symlink(), f"unsafe reference in {folder}")
            if path.name == ".gitkeep":
                continue
            require(path.suffix == ".json" and path.is_file(),
                    f"unmapped record in {folder}: review {path.name} before using")
            record = validate(kind, load(path))
            key = record["id"]
            require(path.name == key + ".json", f"{folder}: filename must equal record ID")
            require(record["project"] == ws.project["id"], f"{key}: foreign project")
            require(key.casefold() not in {k.casefold() for k in paths}, f"duplicate ID: {key}")
            records[kind][key] = record
            paths[key] = path.relative_to(ws.root).as_posix()
    check_links(ws, records)
    return records, paths


def check_links(ws, rows):
    goals, stories = rows["goal"], rows["story"]
    gsc = {k: unique_ids(g["criteria"], "GSC") for k, g in goals.items()}
    ac = {k: unique_ids(s["criteria"], "AC") for k, s in stories.items()}
    for goal in goals.values():
        if goal["status"] == "confirmed":
            require(goal["authorization"], f"{goal['id']}: confirmation lacks authorization reference")
    for kind in ("decision", "risk", "story"):
        for key, row in rows[kind].items():
            require(row["goal"] in goals, f"{key}: unknown Goal")
    for key, row in rows["decision"].items():
        seen = {key}
        while row["supersedes"]:
            parent = row["supersedes"]
            require(parent not in seen and parent in rows["decision"]
                    and rows["decision"][parent]["goal"] == row["goal"], f"{key}: invalid supersession")
            seen.add(parent)
            row = rows["decision"][parent]
    for key, row in stories.items():
        for item in row["criteria"]:
            require(item["gsc"] in gsc[row["goal"]], f"{key}: unknown GSC")
    for key, row in rows["sprint"].items():
        require(set(row["stories"]) <= stories.keys(), f"{key}: unknown Story")
    for key, row in rows["task"].items():
        require(row["story"] in stories and set(row["ac"]) <= ac[row["story"]].keys(),
                f"{key}: unknown Story or AC")
        require(row["env"] in ws.envs and row["repo"] in ws.repos, f"{key}: unknown environment or repo")
        require(not set(row["inputs"]) & set(row["tests"]), f"{key}: tests and inputs must differ")
        for name in row["inputs"] + row["tests"]:
            require(not sensitive(name), f"{key}: sensitive path")
            safe(ws.location(ws.repos[row["repo"]]), name)


def by_task(rows, key):
    require(key in rows["task"], f"unknown task {key}")
    task = rows["task"][key]
    story = rows["story"][task["story"]]
    return rows["goal"][story["goal"]], story, task


def coverage(rows, outcomes):
    result = []
    for goal in rows["goal"].values():
        for item in goal["criteria"]:
            links = []
            for story in rows["story"].values():
                if story["goal"] != goal["id"]:
                    continue
                for ac in story["criteria"]:
                    if ac["gsc"] != item["id"]:
                        continue
                    tasks = [t["id"] for t in rows["task"].values()
                             if t["story"] == story["id"] and ac["id"] in t["ac"]]
                    links.append({"story": story["id"], "ac": ac["id"], "tasks": tasks,
                                  "result": combined([outcomes[k] for k in tasks])})
            result.append({"goal": goal["id"], "gsc": item["id"], "links": links,
                           "result": combined([link["result"] for link in links])})
    return result


def combined(results):
    if not results:
        return "NOT_RUN"
    for failure in ("FAIL", "BLOCKED", "NOT_RUN"):
        if failure in results:
            return failure
    return "PASS" if all(r == "PASS" for r in results) else "BLOCKED"


def task_candidate(state, key):
    _, _, task = by_task(state["records"], key)
    return {**state["candidate"], "environment": state["environments"][task["env"]]}
