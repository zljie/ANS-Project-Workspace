"""Shared synthetic inputs. No AWP imports, real project state or issuing of real approvals."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/reports"
PAGE = "business/weekly.md"
ANS_COMMIT = "b275e31047344843c6d75ce40ab542b775cd4eaa"


def read(name):
    return json.loads((EXAMPLE / (name + ".json")).read_text(encoding="utf-8"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def wiki_page(manager, code, head, project, *, concept=None, page=PAGE, status="stable", source="requirements.md"):
    """A deliberate Owner decision reference in the disposable lab, never a CLI-generated approval."""
    concept = concept or read("concept")
    body = (code / source).read_bytes()
    data = {"type": "Concept", "title": concept["name"], "status": status,
            "sources": [{"id": "req", "resource": "awp:code:" + source}],
            "x-awp-review": "approved" if status == "stable" else "pending",
            "x-awp-project": project, "x-awp-source-revision": head, "x-awp-reviewed-by": "owner-ref",
            "x-awp-source-sha256": hashlib.sha256(body).hexdigest(), "x-awp-concept": concept}
    header = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in data.items())
    path = manager / "Project-Wiki/wiki" / page
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{header}\n---\n# {concept['name']}\n\n" + concept["definition"] +
                    "。[^req]\n\n" + concept["boundary"] + "。\n\n[^req]: " + head + "。\n", encoding="utf-8")
    return path


def configure(call, manager, code, head, ans, folder, project="weekly", *, published=False,
              approval_version="v1", readback=True):
    plan, intent = read("plan"), read("intent")
    plan["project"] = plan["quality"]["project"] = intent["project"] = project
    steps = intent["cases"][0]["steps"]
    if published:
        steps[0]["send"]["state"] = steps[0]["expect"]["state"] = steps[2]["expect"]["state"] = "published"
    steps[1]["expect"]["version"] = approval_version
    if not readback:
        steps.pop()
    call("init", "--id", project, "--owner", "owner-ref")
    call("attach", code, "--external", "--id", "code", "--authorization", "fixture:read")
    call("instantiate", "--ans-source", ans, "--ans-commit", ANS_COMMIT,
         "--role", "developer_agent", "--role", "test_agent")
    file = folder / "plan.json"
    save(file, plan)
    preview = call("plan", "--file", file, "--dry-run")
    call("plan", "--file", file, "--confirm", preview["transaction"])
    wiki_page(manager, code, head, project)
    return intent


def profile(project, index, binding, policy="download", revision=1):
    rules = [dict(rule, version=revision) for rule in read("rules-" + policy)]
    return dict(schema="awp-semantics/1", project=project, goal="GOAL-1", revision=revision, pages=[PAGE],
                indexes={"TASK-1": index}, bindings=[binding], rules=rules)
