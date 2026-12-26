"""Project-owned overlays reference the native ANS registry, never rewrite it."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .contracts import validate
from .framework import (
    LOCK,
    REGISTRY,
    build,
    drift,
    get_lock,
    installation,
    native_preview,
    provenance,
    source,
    verify_installation,
)
from .git import git, repository
from .storage import (
    Problem,
    digest,
    encode,
    inventory,
    load,
    read_bytes,
    require,
    safe,
    sensitive,
    token,
    write,
)

INSTANCE = "instance.yaml"
MARKERS = {
    "pyproject.toml": "python3 -m unittest",
    "package.json": "node --test",
    "go.mod": "go test ./...",
    "Cargo.toml": "cargo test",
    "pom.xml": "mvn test",
}


def registry(directory):
    data = load(safe(directory, REGISTRY))
    require(
        isinstance(data, dict)
        and data.get("schema") == "agent-capabilities/v1"
        and isinstance(data.get("roles"), dict),
        "invalid ANS registry",
    )
    return data["roles"]


def profile(roles, role, assets):
    native = roles.get(token(role, "role"))
    require(
        isinstance(native, dict) and native.get("enabled") is True, f"role not enabled in pinned ANS: {role}"
    )
    data = validate(
        "profile",
        {
            "role": role,
            "contract": native.get("contract_ref"),
            "profile": native.get("profile_ref"),
            "skills": native.get("skill_refs"),
            "extensions": [],
            "boundary": "Project policies, Goal constraints and explicit task authorization apply.",
        },
    )
    for name in [data["contract"], data["profile"], *data["skills"]]:
        require(name in assets, f"unbound native role or skill: {name}")
    return data


def binding(ws, key):
    root = ws.location(ws.repos[key])
    repository(root)
    markers = [
        m
        for m in MARKERS
        if safe(root, m).is_file() and git(root, "cat-file", "-t", "HEAD:" + m, optional=True) == "blob"
    ]
    return {"repo": key, "markers": markers, "test_hint": MARKERS[markers[0]] if len(markers) == 1 else None}


def standard(ws, name):
    require(name.endswith(".md") and not sensitive(name), "expected an OKF Markdown standard")
    path = safe(ws.module("wiki", "wiki"), name)
    require(path.is_file(), f"missing project standard: {name}")
    return path


def settings(ws, args):
    instance = ws.module("ans", INSTANCE)
    if instance.exists():
        config = validate("instance", load(instance))
        require(config["project"] == ws.project["id"], "ANS instance refers to another project")
        for option, key in [
            (args.role, "roles"),
            (args.require, "required_capabilities"),
            (args.standard, "standards"),
        ]:
            if args.extend:
                config[key].extend(value for value in option or [] if value not in config[key])
            else:
                require(
                    option is None or option == config[key], f"existing {key} differ, review or use --extend"
                )
        if args.extend:
            config["repos"].extend(sorted(set(ws.repos) - set(config["repos"])))
            validate("instance", config)
        return config
    return validate(
        "instance",
        {
            "schema": "awp-instance/1",
            "project": ws.project["id"],
            "mode": "local",
            "repos": sorted(ws.repos),
            "roles": args.role or [],
            "standards": args.standard or [],
            "required_capabilities": args.require or ["git", "python"],
        },
    )


def planned_overlays(ws, instance, stage, lock):
    roles = registry(stage)
    plan = {INSTANCE: instance}
    for name in instance["standards"]:
        standard(ws, name)
    require(
        set(instance["repos"]) == set(ws.repos), "repo IDs changed, review bindings or instantiate --extend"
    )
    for role in instance["roles"]:
        plan[f"profiles/{role}.json"] = profile(roles, role, lock["assets"])
    for key in instance["repos"]:
        plan[f"bindings/{key}.json"] = binding(ws, key)
    return plan


def check_overlay(ws, name, wanted):
    path = ws.module("ans", name)
    if name == INSTANCE:
        require(load(path) == wanted, "instance changed during inspection")
    elif name.startswith("profiles/"):
        actual = validate("profile", load(path))
        for key in ("role", "contract", "profile", "skills"):
            require(actual[key] == wanted[key], f"{name}: native contract drift in {key}")
        for ref in actual["extensions"]:
            require(
                not sensitive(ref) and safe(ws.module("ans", "skills"), ref).is_file(),
                f"{name}: invalid local skill",
            )
    else:
        actual = validate("binding", load(path))
        require(
            actual["repo"] == wanted["repo"] and actual["markers"] == wanted["markers"],
            f"{name}: repository stack changed, review binding",
        )


def check_instance(ws, lock):
    instance = validate("instance", load(ws.module("ans", INSTANCE)))
    require(instance["project"] == ws.project["id"], "instance project mismatch")
    plan = planned_overlays(ws, instance, installation(ws, lock), lock)
    for name, value in plan.items():
        check_overlay(ws, name, value)
    return instance


def overlays(ws):
    return {
        f"{kind}/{name}": value
        for kind in ("profiles", "policies", "skills", "bindings")
        for name, value in inventory(ws.module("ans", kind)).items()
    }


def missing_overlays(ws, plan, extending=False):
    """Preflight all new files before publishing any. Local customizations stay in place."""
    missing = {}
    for name, data in plan.items():
        if extending and name == INSTANCE:
            continue
        dest = ws.module("ans", name)
        if dest.exists():
            check_overlay(ws, name, data)
        else:
            missing[dest] = data
    return missing


def instantiate(ws, args):
    lock_file = ws.module("ans", LOCK)
    original = read_bytes(ws.module("ans", INSTANCE)) if args.extend else None
    instance = settings(ws, args)
    old = get_lock(ws) if lock_file.exists() else None
    require(
        not args.extend or (old and ws.local("framework-source.json").exists()),
        "restore the current installation before extending the instance",
    )
    if old:
        require(not args.ans_commit or args.ans_commit == old["commit"], "use upgrade --dry-run to compare")
        require(not args.ans_version or args.ans_version == old["version"], "ANS version differs")
        if ws.local("framework-source.json").exists():
            verify_installation(ws)
            if args.ans_source:
                path, origin, _ = source(args.ans_source, old["commit"])
                require(
                    str(path) == load(ws.local("framework-source.json"))["path"] and origin == old["source"],
                    "different source binding",
                )
            action = "unchanged"
            if args.extend:
                plan = planned_overlays(ws, instance, installation(ws, old), old)
                additions = missing_overlays(ws, plan, extending=True)
                for target, value in additions.items():
                    write(target, value)
                if load(ws.module("ans", INSTANCE)) != instance:
                    write(ws.module("ans", INSTANCE), instance, previous=original)
                    action = "extended"
                elif additions:
                    action = "restored"
            check_instance(ws, old)
            return {"action": action, "commit": old["commit"], "roles": instance["roles"]}
    path, origin, files = source(args.ans_source, args.ans_commit)
    with tempfile.TemporaryDirectory(prefix="awp-init-") as temp:
        lock, stage, summary = build(Path(temp).resolve(), files, origin, args)
        require(not old or lock == old, "regenerated ANS differs from the existing lock")
        plan = planned_overlays(ws, instance, stage, lock)
        pending = missing_overlays(ws, plan)
        local = installation(ws, lock)
        binding_path = ws.local("framework-source.json")
        identity = {"path": str(path), "lock": digest(lock)}
        if binding_path.exists():
            require(load(binding_path) == identity, "different framework binding, review before recovery")
        if local.exists():
            require(
                all(lock["assets"].get(n) == h for n, h in inventory(local).items()),
                "conflicting partial ANS install, preserve before recovery",
            )
        # Publish the lock last. A retry may only reuse matching files.
        try:
            for name in lock["assets"]:
                dest = safe(local, name)
                if write(dest, read_bytes(safe(stage, name)), reuse=True) and name in lock["executable"]:
                    dest.chmod(0o700)
            require(not drift(ws, lock), "installation drift before publication")
            for dest, data in pending.items():
                write(dest, data)
            write(binding_path, identity, reuse=True)
            write(lock_file, encode(lock), reuse=True)
        except (Problem, OSError) as exc:
            raise Problem(
                f"ANS publication stopped: {exc}. Keep existing files, retry same revision"
            ) from exc
        return {
            "action": "instantiated",
            "source": origin,
            "commit": lock["commit"],
            "version": lock["version"],
            "assets": len(lock["assets"]),
            "framework_check": summary,
            "roles": instance["roles"],
            "agent_execution": "NOT_RUN",
        }


def upgrade(ws, args):
    lock = get_lock(ws)
    provenance(ws, lock)
    changes = drift(ws, lock)
    report = {
        "dry_run": True,
        "current": lock["commit"],
        "conflicts": changes,
        "preserved": [INSTANCE, *overlays(ws)],
        "target": None,
        "in_flight": sorted(p.name for p in ws.module("scrum", "tasks").glob("*.json")),
        "compatibility": "UNVERIFIED",
    }
    if not args.ans_source and not args.ans_commit and not args.ans_version:
        report["next_step"] = "Supply --ans-source and --ans-commit to compare a trusted target"
        return report
    target, analysis = native_preview(ws, lock, args)
    conflicts = sorted(set(changes + analysis["MERGE"] + analysis["REVIEW"]))
    if target["source"] != lock["source"]:
        conflicts.append("different source identity")
    report.update(
        target=target,
        commit_changed=target["commit"] != lock["commit"],
        changes=analysis,
        conflicts=conflicts,
        next_step="Review changes and in-flight work. Test in isolation before any lock change.",
    )
    return report
