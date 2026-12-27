"""Machine contracts, exported as JSON Schema and checked without a runtime dependency.

Only the keywords used below are interpreted. Cross-document invariants live with
their owners. The CLI never evaluates third-party schemas or resolves remote refs.
"""

from __future__ import annotations

import re
from datetime import datetime

from . import VERSION
from .storage import Problem, require

MODULES = {
    key: "Project-" + ("ANS" if key == "ans" else key.title())
    for key in ("control", "scrum", "ans", "wiki", "evidence")
}
TEXT = {"type": "string", "minLength": 1, "pattern": r"\S"}
ID = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$"}
SHA = {"type": "string", "pattern": "^[a-f0-9]{64}$"}
COMMIT = {"type": "string", "pattern": "^[a-f0-9]{40}([a-f0-9]{24})?$"}
TIME = {"type": "string", "format": "date-time"}
BOOL = {"type": "boolean"}
INT = {"type": "integer"}
REF = {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9_.:/#@-]{0,199}$"}


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def array(item, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum, "uniqueItems": True}


def one(*values):
    return {"type": "string", "enum": list(values)}


def maybe(schema):
    return {**schema, "type": [schema["type"], "null"]}


def mapping(item):
    return {"type": "object", "additionalProperties": item, "minProperties": 1}


def identifier(prefix):
    return {"type": "string", "pattern": "^" + prefix + "-[a-zA-Z0-9][a-zA-Z0-9_-]{0,69}$"}


def record(prefix, **fields):
    return obj(
        id=identifier(prefix),
        project=ID,
        revision={"type": "integer", "minimum": 1},
        author=ID,
        updated_at=TIME,
        title=TEXT,
        **fields,
    )


ENV = obj(
    id=ID,
    kind=one("fixture", "local", "test", "staging", "production"),
    scope=TEXT,
    data_version=ID,
    authorization=maybe(REF),
    credential_ref=maybe(REF),
)
REPO = obj(id=ID, location=TEXT, purpose=TEXT, authorization=REF, branch=maybe(TEXT), commit=COMMIT)
SCHEMAS = {
    "project": obj(
        awp_version=one("1.0", VERSION),
        project=obj(id=ID, name=TEXT, owner=maybe(ID)),
        modules=obj(**{key: TEXT for key in MODULES}),
        repositories=array(REPO),
        environments=array(ENV),
    ),
    "environment": ENV,
    "goal": record(
        "GOAL",
        value=TEXT,
        status=one("draft", "confirmed", "closed", "paused"),
        authorization=maybe(REF),
        constraints=array(TEXT),
        non_goals=array(TEXT),
        criteria=array(obj(id=identifier("GSC"), expected=TEXT), 1),
    ),
    "decision": record(
        "DEC",
        goal=identifier("GOAL"),
        scope=TEXT,
        rationale=TEXT,
        authority=maybe(REF),
        supersedes=maybe(identifier("DEC")),
    ),
    "risk": record("RISK", goal=identifier("GOAL"), impact=TEXT, mitigation=TEXT, owner=ID),
    "story": record(
        "STORY",
        goal=identifier("GOAL"),
        scope=TEXT,
        criteria=array(obj(id=identifier("AC"), gsc=identifier("GSC"), expected=TEXT), 1),
    ),
    "sprint": record("SPRINT", stories=array(identifier("STORY"), 1), timebox=TEXT, review=maybe(REF)),
    "task": record(
        "TASK",
        story=identifier("STORY"),
        ac=array(identifier("AC"), 1),
        status=TEXT,
        role=ID,
        repo=ID,
        env=ID,
        scope=TEXT,
        inputs=array(TEXT, 1),
        tests=array(TEXT, 1),
        blockers=array(TEXT),
        next_step=TEXT,
    ),
    "lock": obj(
        schema=one("awp-ans-lock/1"),
        source=TEXT,
        commit=COMMIT,
        version=TEXT,
        bootstrap=mapping(SHA),
        framework_manifest=SHA,
        assets=mapping(SHA),
        executable=array(TEXT),
        compatibility=one("initdir/framework-version-v1"),
    ),
    "instance": obj(
        schema=one("awp-instance/1"),
        project=ID,
        mode=TEXT,
        repos=array(ID),
        roles=array(ID),
        standards=array(TEXT),
        required_capabilities=array(ID),
    ),
    "profile": obj(
        role=ID, contract=TEXT, profile=TEXT, skills=array(TEXT), extensions=array(TEXT), boundary=TEXT
    ),
    "binding": obj(repo=ID, markers=array(TEXT), test_hint=maybe(TEXT)),
}


# Content-addressed records. The filename is the stable ID of the complete payload.
CANDIDATE = obj(commits=mapping(COMMIT), context=SHA, framework=COMMIT, environment=ENV)
ACTOR = obj(
    kind=one("local_process"),
    account=TEXT,
    host=SHA,
    session=SHA,
    role=ID,
    tool=one("node", "unittest"),
    version=TEXT,
    adapter_sha256=SHA,
)
RESULT = one("PASS", "FAIL", "BLOCKED", "NOT_RUN")
RECEIPT = {
    "project": ID,
    "goal": identifier("GOAL"),
    "gsc": array(identifier("GSC"), 1),
    "candidate": CANDIDATE,
    "actor": ID,
    "at": TIME,
    "decision": identifier("DEC"),
    "scope": TEXT,
    "raw": SHA,
}
SCHEMAS.update(
    {
        "artifact": obj(
            schema=one("awp-artifact/1"),
            project=ID,
            candidate=CANDIDATE,
            repo=ID,
            inputs=mapping(SHA),
            tests=mapping(SHA),
        ),
        "run": obj(
            schema=one("awp-run/1"),
            project=ID,
            artifact=SHA,
            task=identifier("TASK"),
            story=identifier("STORY"),
            goal=identifier("GOAL"),
            ac=array(identifier("AC"), 1),
            actor=ACTOR,
            at=TIME,
            published_at=TIME,
            command=array(TEXT, 1),
            exit_code=maybe(INT),
            adapter_exit=INT,
            raw=SHA,
            stable=BOOL,
            previous=maybe(SHA),
        ),
        "verification": obj(
            schema=one("awp-verification/1"), project=ID, run=SHA, result=RESULT, reason=TEXT, proof=SHA
        ),
        "release": obj(
            schema=one("awp-release/1"), **RECEIPT, outcome=one("DEPLOYED", "FAILED"), readback=SHA
        ),
        "acceptance": obj(
            schema=one("awp-acceptance/1"),
            **RECEIPT,
            outcome=one("ACCEPTED", "CONDITIONAL", "REJECTED", "REVOKED"),
        ),
    }
)


def export(name):
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": f"AWP {VERSION} " + name,
        **SCHEMAS[name],
    }


TYPES = {"object": dict, "string": str, "boolean": bool, "array": list, "integer": int, "null": type(None)}


def validate(name, value):
    check(SCHEMAS[name], value, name)
    return value


def check(spec, value, path):
    kinds = spec["type"]
    if isinstance(kinds, str):
        kinds = [kinds]
    require(any(type(value) is TYPES[k] for k in kinds), f"{path}: expected {' or '.join(kinds)}")
    if value is None:
        return
    if "enum" in spec:
        require(value in spec["enum"], f"{path}: expected {' | '.join(spec['enum'])}")
    if isinstance(value, dict):
        fields = spec.get("properties", {})
        missing = set(spec.get("required", ())) - value.keys()
        require(not missing, f"{path}: missing {', '.join(sorted(missing))}")
        require(len(value) >= spec.get("minProperties", 0), f"{path}: empty mapping")
        for key, item in value.items():
            sub = fields.get(key, spec["additionalProperties"])
            require(sub is not False, f"{path}: unknown field")
            check(sub, item, f"{path}.{key}")
    elif isinstance(value, list):
        require(len(value) >= spec["minItems"], f"{path}: empty list")
        for i, item in enumerate(value):
            require(item not in value[:i], f"{path}: duplicate entry")
            check(spec["items"], item, f"{path}[{i}]")
    elif isinstance(value, str):
        require(len(value) >= spec.get("minLength", 0) and "\0" not in value, f"{path}: invalid text")
        if "pattern" in spec:
            require(re.search(spec["pattern"], value) and not value.endswith("\n"), f"{path}: invalid format")
        if spec.get("format") == "date-time":
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                raise Problem(f"{path}: invalid timestamp") from exc
            require("T" in value and parsed.tzinfo is not None, f"{path}: timezone required")
    elif "minimum" in spec:
        require(value >= spec["minimum"], f"{path}: below minimum")


# The quality contract is Control's interpretation of an AC, not a report of outcomes.
SCHEMAS["quality"] = obj(
    schema=one("awp-quality/1"),
    project=ID,
    probes=array(obj(task=identifier("TASK"), ac=identifier("AC"), positive=TEXT, negative=TEXT,
                     journeys=array(ID)), 1),
    security=array(obj(task=identifier("TASK"), test=TEXT), 1),
    web=array(obj(repo=ID, plan=TEXT)),
)


def check_quality(ws, rows, data):
    validate("quality", data)
    require(data["project"] == ws.project["id"], "foreign quality contract")
    tasks = rows["task"]
    seen, pairs = set(), {}
    for probe in data["probes"]:
        ref = (probe["task"], probe["ac"])
        task = tasks.get(probe["task"])
        require(task and probe["ac"] in task["ac"], "quality probe: unknown task or AC")
        require(ref not in seen, "duplicate quality mapping")
        require(probe["positive"] != probe["negative"], "two distinct positive and negative cases required")
        for file in task["tests"]:
            signature = (task["repo"], file, *sorted((probe["positive"], probe["negative"])))
            target = (task["story"], probe["ac"])
            require(pairs.setdefault(signature, target) == target,
                    "same test pair cannot independently establish distinct ACs in overlapping files")
        seen.add(ref)
    for guard in data["security"]:
        require(guard["task"] in tasks, "security: unknown task")
    web = {}
    from .storage import clean_path, sensitive
    for entry in data["web"]:
        repo, name = entry["repo"], clean_path(entry["plan"])
        require(repo in ws.repos and repo not in web and not sensitive(name), "invalid web binding")
        require(name.endswith(".json"), "a web plan must be a JSON document")
        web[repo] = name
    return data


SCHEMAS["handoff"] = obj(
    schema=one("awp-handoff/1"), project=ID, task=identifier("TASK"),
    revision={"type": "integer", "minimum": 1}, previous=maybe(SHA),
    action=one("claim", "wait", "pause", "resume", "handoff", "take", "release", "recover"),
    actor=ID, session=ID, to=maybe(ID), role=ID, at=TIME, until=TIME,
    repo=ID, commits=mapping(COMMIT), baseline=SHA, branch=maybe(TEXT), dirty=BOOL,
    resources=array(TEXT, 1), reason=TEXT, next_step=TEXT, evidence=array(SHA),
)

SCHEMAS["quality-run"] = obj(
    schema=one("awp-quality-run/1"), project=ID, at=TIME, previous=maybe(SHA),
    baseline=SHA, raw=SHA, proof=SHA,
)
