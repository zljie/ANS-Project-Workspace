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
        awp_version=one("1.0", "1.5", "2.0", "2.1", VERSION),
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
    elif type(value) is int:
        require(value >= spec.get("minimum", value), f"{path}: below minimum")
        require(value <= spec.get("maximum", value), f"{path}: above maximum")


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


# AWP 2.0. A host transports these JSON documents. No document can specify a shell command.
def bounds(minimum, maximum):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def optional(schema, *names):
    return {**schema, "required": [key for key in schema["required"] if key not in names]}


TASK = identifier("TASK")
CASE = identifier("CASE")
LIMITS = obj(workers=bounds(1, 4), attempts=bounds(1, 4), dispatches=bounds(2, 64),
             seconds=bounds(1, 86400), lease_seconds=bounds(1, 3600))
DEFAULT_LIMITS = dict(workers=1, attempts=2, dispatches=8, seconds=1800, lease_seconds=600)
ACCEPTANCE_CASE = optional(obj(
    id=CASE, task=TASK, ac=identifier("AC"), given=TEXT, when=TEXT, then=TEXT,
    driver=one("browser", "python-json", "node-json"), entry=TEXT,
    journey=ID, steps=array(obj(send=mapping(TEXT), expect=mapping(TEXT)), 1),
), "steps", "journey")
QUESTION = obj(decision=identifier("DEC"), kind=one("product", "irreversible", "engineering"),
               question=TEXT, options=array(obj(id=ID, outcome=TEXT), 2), recommended=ID, selected=maybe(ID))
SCHEMAS["intent"] = optional(obj(
    schema=one("awp-intent/1"), project=ID, goal=identifier("GOAL"), track=one("full", "fast"), brief=TEXT,
    terms=array(obj(name=TEXT, definition=TEXT, boundary=TEXT)),
    frames=array(optional(obj(role=TEXT, trigger=TEXT, see=TEXT, action=TEXT, before=TEXT, after=TEXT,
                              case=CASE, also=array(CASE, 1)), "also")),
    questions=array(QUESTION), cases=array(ACCEPTANCE_CASE, 1),
    slices=array(obj(task=TASK, depends=array(TASK), paths=array(TEXT, 1), resources=array(TEXT)), 1),
    actors=obj(lead=ID, developers=array(ID, 1), reviewers=array(ID, 1)), limits=LIMITS,
), "limits")
TRACE = obj(goal=identifier("GOAL"), gsc=identifier("GSC"), story=identifier("STORY"),
            task=TASK, ac=identifier("AC"), case=CASE, positive=TEXT, negative=TEXT,
            expected=TEXT, repo=ID, environment=ID, application=TEXT, check=SHA)
SCHEMAS["contract"] = obj(
    schema=one("awp-contract/1"), project=ID, previous=maybe(SHA), intent=SCHEMAS["intent"],
    context=SHA, commits=mapping(COMMIT), branches=mapping(maybe(TEXT)), trace=array(TRACE, 1),
    glossary=maybe(SHA), protected=array(obj(repo=ID, path=TEXT, sha256=SHA)),
    material_decisions=array(identifier("DEC")), basis=maybe(obj(version=SHA, approval=SHA)),
    superseded=obj(tasks=array(TASK), decisions=array(identifier("DEC")), evidence=array(SHA)),
)
SCHEMAS["freeze"] = obj(
    schema=one("awp-freeze/1"), project=ID, version=SHA, actor=ID, authority=REF, at=TIME, proof=SHA,
)
ACTIONS = ("start", "approve", "trigger", "tick", "claim", "submit", "check", "wait", "pause",
           "resume", "recover", "stop", "take", "receive", "ack", "complete", "dispatch", "observe", "revoke")
MODES = ("interactive", "delegated", "scheduled", "event")
SCHEMAS["event"] = optional(obj(
    schema=one("awp-event/1"), project=ID, id=ID, version=SHA, revision=bounds(0, 256),
    actor=ID, session=ID, expires_at=TIME, action=one(*ACTIONS), mode=one(*MODES), due=TIME,
    task=TASK, lease=SHA, commit=COMMIT, reason=TEXT, next_step=TEXT,
), "mode", "due", "task", "lease", "commit", "reason", "next_step")
DIFFERENCE = obj(case=ID, expected=TEXT, actual=TEXT, difference=TEXT, evidence=SHA)
SCHEMAS["packet"] = obj(
    schema=one("awp-packet/1"), project=ID, version=SHA, revision=INT, lease=SHA,
    actor=ID, session=ID, until=TIME, checkout=TEXT, repo=ID, commits=mapping(COMMIT),
    goal=SCHEMAS["goal"], task=SCHEMAS["task"], story=SCHEMAS["story"],
    authority=obj(goal=REF, repo=REF, environment=REF, freeze=REF),
    paths=array(TEXT, 1), resources=array(TEXT, 1), depends=array(TASK),
    cases=array(ACCEPTANCE_CASE, 1), trace=array(TRACE, 1),
    repair=array(DIFFERENCE), next_step=TEXT, limits=LIMITS, deadline=TIME,
    contract=TEXT, context=SHA, adapter=one("local-checkout/1"),
)
SCHEMAS["independent"] = obj(
    schema=one("awp-independent/1"), project=ID, version=SHA, baseline=SHA, event=SHA, attempt=INT,
    actor=ID, session=ID, process=SHA, quality=maybe(SHA), raw=SHA, at=TIME, proof=SHA,
)

SCHEMAS["review-packet"] = obj(
    schema=one("awp-review/1"), project=ID, version=SHA, revision=INT, role=one("test_agent"),
    goal=SCHEMAS["goal"], cases=array(ACCEPTANCE_CASE, 1), trace=array(TRACE, 1),
    commits=mapping(COMMIT), baseline=SHA, contract=TEXT, attempt=INT,
    authority=obj(goal=REF, freeze=REF, environment=REF, repositories=mapping(REF)),
    deadline=TIME, limits=LIMITS, action=one("check"),
)
SCHEMAS["ack"] = obj(
    schema=one("awp-ack/1"), event=ID, request=SHA, version=SHA, revision=INT,
    phase=one("NEEDS_APPROVAL", "ARMED", "SCHEDULED", "READY", "RUNNING", "WAITING", "PAUSED",
              "TEST_READY", "VERIFYING", "REPAIR", "BLOCKED", "STOPPED", "CANDIDATE"),
    received_at=TIME, stage=one("begin", "finish", "ack"), lease=maybe(SHA), evidence=maybe(SHA),
    reason={"type": "string"}, next_step={"type": "string"}, duplicate=BOOL, receipt=SHA,
)

# Optional 2.1 extensions. Documents from 2.0 retain their original bytes and proof.
BIZ = identifier("BIZ")
RULE_ID = identifier("RULE")
VERSION_NUMBER = bounds(1, 1_000_000)
HOOK = one("context", "pre_action", "post_action", "delivery")
RELATION = one("mapped", "paths_within", "depends_on", "equals", "same", "readback")
BIZ_RELATIONS = array(obj(relation=one("is_a", "uses", "has_state", "depends_on"), target=BIZ))
SCHEMAS["concept"] = obj(id=BIZ, name=TEXT, kind=ID, definition=TEXT, boundary=TEXT,
                         aliases=array(TEXT), revision=VERSION_NUMBER, decision=identifier("DEC"),
                         relations=BIZ_RELATIONS)
RULE = optional(obj(id=RULE_ID, version=VERSION_NUMBER, case=CASE, concept=BIZ, hook=HOOK,
                    relation=RELATION, enabled=BOOL, paths=array(TEXT, 1),
                    step=bounds(1, 16), other_step=bounds(1, 16), field=ID, other_field=ID,
                    value=TEXT, keys=array(ID, 1), operation=ID),
                "paths", "step", "other_step", "field", "other_field", "value", "keys", "operation")
LINK = obj(concept=BIZ, case=CASE, implementation=SHA, caller=SHA, test=SHA)
SCHEMAS["semantics"] = obj(schema=one("awp-semantics/1"), project=ID, goal=identifier("GOAL"),
                           revision=VERSION_NUMBER, pages=array(TEXT, 1), indexes=mapping(SHA),
                           bindings=array(LINK, 1), rules=array(RULE, 1))
SEMANTIC_PIN = obj(profile=SHA, rules=SHA, pages=mapping(SHA), revision=VERSION_NUMBER)
SEMANTIC_RESULT = one("PASS", "FAIL", "UNKNOWN", "N/A")
SEMANTIC_CHECK = obj(id=RULE_ID, version=VERSION_NUMBER, concept=BIZ, case=CASE, hook=HOOK, relation=RELATION,
                     expected=TEXT, actual=TEXT, evidence=array(TEXT), result=SEMANTIC_RESULT)
TEST_EXECUTION = obj(task=TASK, case=CASE, concept=BIZ, test=SHA, method=TEXT, raw=maybe(SHA),
                     verification=maybe(SHA), result=one("PASS", "UNKNOWN"))
SCHEMAS["semantic-report"] = optional(obj(profile=SHA, rules=SHA, indexes=mapping(SHA), result=SEMANTIC_RESULT,
                                          checks=array(SEMANTIC_CHECK), executions=array(TEST_EXECUTION, 1)),
                                      "executions")
SYMBOL = obj(id=SHA, path=TEXT, name=TEXT, symbol=TEXT, line=INT, end=INT)
SCHEMAS["semantic-context"] = obj(
    task=TASK, version=SHA, index=SHA, commit=COMMIT, tree=COMMIT, profile=SHA, rules=SHA,
    concepts=array(obj(id=BIZ, name=TEXT, kind=ID, definition=TEXT, boundary=TEXT, wiki=TEXT, revision=INT,
                       decision=identifier("DEC"), source=TEXT, sha256=SHA, source_sha256=SHA,
                       source_commit=COMMIT, relations=BIZ_RELATIONS), 1),
    bindings=array(LINK, 1), symbols=array(SYMBOL, 1), policy=array(RULE),
    check=SCHEMAS["semantic-report"], scope=TEXT)


def extension(name, field, schema):
    SCHEMAS[name]["properties"][field] = schema


extension("intent", "semantics", SCHEMAS["semantics"])
extension("contract", "semantic", SEMANTIC_PIN)
extension("freeze", "semantic", SHA)
extension("packet", "semantic", SCHEMAS["semantic-context"])
extension("review-packet", "semantic", array(SCHEMAS["semantic-context"], 1))
extension("event", "indexes", mapping(SHA))
for _kind in ("ack", "independent"):
    extension(_kind, "semantic", SCHEMAS["semantic-report"])

# Agent Collaboration Bus. Extensions of the original contract, relay, and evidence documents.
# The profile declares stable identities. Sessions, host observations and leases are runtime events.
EXPERT = one("reviewer", "ans-architect", "ans-database", "frontend-designer", "ans-ops", "media-producer")
ASSET = optional(obj(id=ID, task=TASK, path=TEXT, revision=ID, case=CASE,
                     kind=one("skill", "schema", "configuration", "release", "data", "document",
                              "video", "audio", "metadata"), readback=bounds(2, 16),
                     fields=obj(path=ID, sha256=ID)), "readback", "fields")
SCHEMAS["bus"] = obj(schema=one("awp-bus/1"), product=ID, design_session=ID,
                     risk=one("standard", "high"), experts=array(obj(actor=ID, role=EXPERT)),
                     heavy=array(TASK), assets=array(ASSET))
extension("intent", "bus", SCHEMAS["bus"])
SCHEMAS["delivery-candidate"] = obj(
    schema=one("awp-delivery-candidate/1"), project=ID, version=SHA, goal=identifier("GOAL"), baseline=SHA,
    sequence=INT, submissions=SHA, quality=SHA, environment=ID, data_version=ID, environment_digest=SHA,
    repositories=mapping(obj(commit=COMMIT, tree=COMMIT, repository=SHA, worktree=SHA,
                             branch=maybe(TEXT), git_index=SHA)),
    scopes=mapping(SHA), indexes=array(obj(task=TASK, index=SHA)),
    trace=SHA, assets=array(obj(id=ID, sha256=SHA)), rules=maybe(SHA),
)
SCHEMAS["seat"] = optional(obj(host=ID, thread=ID, turn=ID, room=ID, member=ID, invocation=SHA),
                           "turn", "room", "member", "invocation")
HOST_STATES = ("started", "mailbox", "completed", "unknown", "failed", "needs_input")
for _field, _schema in {
    "message": SHA, "candidate": SHA, "selection": array(CASE, 1), "binding": SHA,
    "kind": one("implementation", "qa", "plan", "review"),
    "result": one("PASS", "FAIL", "UNKNOWN"), "category": one("design", "implementation", "evidence",
        "environment", "approval", "review"), "seat": SCHEMAS["seat"], "host_state": one(*HOST_STATES),
    "response": SHA, "finding": TEXT
}.items():
    extension("event", _field, _schema)
extension("independent", "candidate", SHA)
extension("ack", "candidate", SHA)
extension("ack", "message", SHA)
extension("ack", "dispatch", SHA)
extension("review-packet", "candidate", SHA)
extension("review-packet", "selection", array(CASE, 1))
extension("contract", "bus_homes", mapping(SHA))
extension("event", "dispatch", SHA)
