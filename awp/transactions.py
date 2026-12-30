"""Confirmed changes to registered project files. No source edits, branch moves or ANS replacement."""
from __future__ import annotations

import copy
import hmac
import stat
from pathlib import Path

from . import VERSION
from .contracts import check_quality, validate
from .evidence import SECRET, proof
from .git import repository, snapshot
from .project import MANIFEST, check_manifest, external_root, legacy
from .records import LOCATIONS, check_links, read_records
from .storage import (
    digest, encode, explicit, inventory, load, read_bytes, require,
    safe, sha, token, unique_ids, write,
)

PENDING = "transactions/pending.json"


def pending(ws):
    path = safe(ws.root, ".awp-local/" + PENDING)
    if path.exists():
        marker = load(path)
        require(isinstance(marker, dict) and set(marker) == {"id"}, "invalid recovery marker")
        return token(marker["id"], "pending transaction")
    return None


def writable(ws, legacy_ok=False):
    key = pending(ws)
    require(not key, f"incomplete transaction {key}, inspect rollback {key} --dry-run")
    require(legacy_ok or ws.data["awp_version"] == VERSION,
            "old workspace is read-only here; use the pinned CLI for restore or migrate --dry-run")


def _batch(ws, args):
    """Validate the proposed union, including links, without publishing intermediate rows."""
    spec = load(explicit(args.file))
    allowed = {"project", "author", "at", "environments", "records", "quality"}
    require(isinstance(spec, dict) and set(spec) <= allowed
            and spec.get("project") == ws.project["id"], "invalid batch or foreign project")
    author = token(spec.get("author"), "author")
    records = spec.get("records", {})
    require(isinstance(records, dict) and set(records) <= LOCATIONS.keys(), "unknown batch record kind")
    rows, existing = read_records(ws)
    ids = {k.casefold() for k in existing}
    shadow = copy.copy(ws)
    shadow.data = copy.deepcopy(ws.data)
    changes = {}
    envs = spec.get("environments", [])
    require(isinstance(envs, list), "environments must be a list")
    if envs:
        for env in envs:
            validate("environment", env)
            require(env["kind"] == "fixture" and env["authorization"] and not env["credential_ref"],
                    "batch only registers authorized credential-free fixtures")
        shadow.data["environments"].extend(envs)
        check_manifest(shadow.data)
        shadow.envs = unique_ids(shadow.data["environments"], "environment")
        changes[MANIFEST] = shadow.data
    for kind, items in records.items():
        require(isinstance(items, list), f"{kind}: list required")
        domain, folder = LOCATIONS[kind]
        for item in items:
            fixed = dict(project=spec["project"], author=author, revision=1, updated_at=spec.get("at"))
            require(isinstance(item, dict) and not fixed.keys() & item.keys(), "reserved batch fields")
            row = validate(kind, {**fixed, **item})
            key = row["id"]
            require(key.casefold() not in ids, f"already exists: {key}")
            ids.add(key.casefold())
            rows[kind][key] = row
            changes[f"{ws.data['modules'][domain]}/{folder}/{key}.json"] = row
    check_links(shadow, rows)
    policy = ws.data["modules"]["control"] + "/quality.json"
    if "quality" in spec:
        changes[policy] = check_quality(shadow, rows, spec["quality"])
    elif safe(ws.root, policy).exists():
        check_quality(shadow, rows, load(safe(ws.root, policy)))
    require(changes, "nothing to add")
    return "plan", changes, {"updated_at": spec.get("at"), "author": author}


def _migration(ws, args):
    data = copy.deepcopy(ws.data)
    if not args.source:
        old = data["awp_version"]
        require(old in ("1.0", "1.5", "2.0", "2.1") and not (args.id or args.authorization),
                "expected a 1.0/1.5/2.0/2.1 workspace, or specify --source, --id and --authorization")
        from .view import project_view
        state = project_view(ws)
        require(not state["errors"], "resolve integrity or binding errors before upgrade: "
                + " | ".join(state["errors"]))
        require(not any(x["holds"] or x["event"]["action"] == "wait"
                        for x in state["coordination"].values()), "resolve 1.5 handoffs before upgrade")
        for repo in state["repositories"].values():
            require(not repo["dirty"] and not repo["unchecked_paths"], "source must be clean")
        require(not any(x["in_flight"] or x["conflicts"] for x in state["legacy_review"].values()),
                "resolve legacy ownership first")
        # Older projects may already use these names for unrelated custom documents.
        reserved = [("evidence", "candidates")]
        if old in ("2.0", "2.1"):
            from .loop import inactive
            require(inactive(state["loop"]), f"stop open {old} relay work and resolve leases before upgrading")
        else:
            reserved += [("control", "contracts"), ("scrum", "loops"), ("evidence", "independent")]
        cache = ws.local("code-index")
        if cache.exists():
            # A rollback leaves only rebuildable local projections. Never adopt arbitrary user files.
            from .code_index import stored
            require(cache.is_dir(), "reserved local index in use, review explicitly")
            for item in cache.iterdir():
                require(item.is_file() and not item.is_symlink() and item.suffix == ".json",
                        "reserved local index in use, review explicitly")
                stored(ws, item.stem)
        if old == "1.0":
            reserved += [("control", "quality.json"), ("scrum", "handoffs"), ("evidence", "checks")]
        for domain, name in reserved:
            target = ws.module(domain, name)
            require(not target.exists(), f"reserved path already in use: {domain}/{name}, review explicitly")
        data["awp_version"] = VERSION
        return "upgrade", {MANIFEST: check_manifest(data)}, {
            "from": old, "to": VERSION, "ans_commit": state["ans"]["commit"],
            "commits": state["candidate"]["commits"], "gaps": state["gaps"],
        }
    require(data["awp_version"] == VERSION, "upgrade the manager before onboarding")
    require(Path(args.source).is_absolute(), "external source must be an absolute Git root")
    source = explicit(args.source)
    external_root(ws.root, source)
    key = token(args.id, "repo ID")
    require(args.authorization and key not in ws.repos, "explicit authorization reference and new ID required")
    require(not safe(source, MANIFEST).exists(), "cannot adopt another manager")
    common = repository(source)
    for repo in ws.repos.values():
        require(repository(ws.location(repo)) != common, "repository already registered")
    snap = snapshot(source)
    scan = legacy(source)
    require(not snap["dirty"] and not snap["unchecked_paths"], "only a clean full checkout may be bound")
    require(not scan["conflicts"] and not scan["in_flight"], "review legacy conflicts or in-flight work")
    data["repositories"].append(dict(id=key, purpose="source", authorization=args.authorization,
                                     location="local:" + key, branch=snap["branch"], commit=snap["commit"]))
    binding = f".awp-local/repos/{key}.json"
    changes = {binding: {"project": ws.project["id"], "path": str(source)},
               MANIFEST: check_manifest(data)}
    return "onboard", changes, {"id": key, "commit": snap["commit"], "legacy": scan}


def _witness(ws, ignore):
    """Do not publish or undo against a changed authority, even if the manifest itself still matches."""
    pins = {}
    for key, prefix in ws.data["modules"].items():
        for name, value in inventory(ws.module(key)).items():
            path = f"{prefix}/{name}"
            if path not in ignore:
                pins[path] = [value, stat.S_IMODE(safe(ws.root, path).stat().st_mode)]
    names = [MANIFEST, "AGENTS.md", "PROJECT.md", ".gitignore"]
    from .entry import TARGET
    # The optional skill is never an input from an external, symlinked skill store.
    here = ws.root
    for segment in TARGET.split("/"):
        here = here / segment
        if here.is_symlink() or not here.exists():
            break
    else:
        if here.is_file():
            names.append(TARGET)
    for name in names:
        if name not in ignore:
            path = safe(ws.root, name)
            pins[name] = [sha(read_bytes(path)), stat.S_IMODE(path.stat().st_mode)]
    return digest(pins)


def _active(ws, entry):
    path = safe(ws.root, entry["path"])
    if not path.exists():
        return None
    return {"hash": sha(read_bytes(path)), "mode": stat.S_IMODE(path.stat().st_mode)}


def _previous(entry):
    if entry["before"] is None:
        return None
    return {"hash": sha(entry["before"].encode()), "mode": entry["mode"]}


def _envelope(ws, kind, changes, detail):
    require(len(changes) <= 256, "batch too large")
    entries = []
    for name, value in changes.items():
        path = safe(ws.root, name)
        old = ws.raw if name == MANIFEST else None
        require(old is not None or not path.exists(), f"conflict at {name}, original retained")
        if old is not None:
            require(path.stat().st_nlink == 1, "manifest has hard links")
        mode = stat.S_IMODE(path.stat().st_mode) if old else 0o600
        require(mode <= 0o777, "unsupported mode")
        body = value if isinstance(value, bytes) else encode(value)
        require(not SECRET.search(body.decode()), "possible credential in proposed document")
        entries.append({"path": name, "mode": mode, "before": old.decode() if old else None,
                        "after": {"hash": sha(body), "mode": mode}})
    folder = ws.local("transactions")
    generation = len(list(folder.glob("*.backup.json"))) if folder.exists() else 0
    return dict(kind=kind, generation=generation, project=ws.project["id"],
                root=digest(str(ws.root)), witness=_witness(ws, changes), detail=detail, entries=entries)


def _marker(ws, key, suffix):
    return ws.local("transactions/" + token(key) + "." + suffix + ".json")


def transact(ws, args):
    writable(ws, legacy_ok=args.command == "migrate")
    if args.command == "skill":
        from .entry import install
        kind, changes, detail = install(ws)
    else:
        kind, changes, detail = _batch(ws, args) if args.command == "plan" else _migration(ws, args)
    intent = _envelope(ws, kind, changes, detail)
    ref = digest(intent)
    public = dict(transaction=ref, kind=kind, detail=detail, writes=list(changes),
                  changes=[{"path": e["path"], "before": _previous(e), "after": e["after"]}
                           for e in intent["entries"]],
                  policy="project documents only, no ANS switch or source edits")
    if args.dry_run:
        return {**public, "action": "preview"}
    require(args.confirm == ref, "stale or wrong confirmation, repeat --dry-run")
    backup = dict(intent=intent, proof=proof(ws, "transaction:" + ref, create=True))
    require(len(encode(backup)) <= 4_000_000, "transaction backup too large")
    # First persist the recovery point. Interrupted publication blocks other writers.
    write(_marker(ws, ref, "backup"), backup)
    pointer = ws.local(PENDING)
    write(pointer, {"id": ref})
    try:
        for entry in intent["entries"]:
            name = entry["path"]
            require(_active(ws, entry) == _previous(entry), f"input changed: {name}")
            before = entry["before"].encode() if entry["before"] is not None else None
            write(safe(ws.root, name), changes[name], previous=before, mode=entry["mode"])
        require(_witness(ws, changes) == intent["witness"], "unrelated project changes during publication")
        require(all(_active(ws, e) == e["after"] for e in intent["entries"]), "readback failed")
        pointer.unlink()
    except Exception as exc:
        from .storage import Problem
        raise Problem(f"publication interrupted: {exc}. Inspect rollback {ref} --dry-run") from exc
    return {**public, "action": "applied"}


def rollback(ws, args):
    key = token(args.transaction)
    require(pending(ws) in (None, key), "another interrupted transaction needs recovery first")
    backup = load(_marker(ws, key, "backup"))
    expected = proof(ws, "transaction:" + key)
    require(isinstance(backup, dict) and digest(backup.get("intent")) == key
            and expected and isinstance(backup.get("proof"), str)
            and hmac.compare_digest(backup["proof"].encode(), expected.encode()), "untrusted recovery point")
    intent = backup["intent"]
    require(intent["root"] == digest(str(ws.root)) and intent["project"] == ws.project["id"],
            "backup belongs to another project or root")
    completed = _marker(ws, key, "restored")
    if completed.exists():
        require(pending(ws) == key and load(completed) == {"id": key}, "already restored")
    entries = intent["entries"]
    names = [e["path"] for e in entries]
    require(_witness(ws, names) == intent["witness"], "dependent documents changed; review before rollback")
    active = [_active(ws, e) for e in entries]
    for current, entry in zip(active, entries):
        require(current in (entry["after"], _previous(entry)), f"changed after publication: {entry['path']}")
    confirm = digest({"rollback": key, "current": active, "witness": intent["witness"]})
    result = dict(transaction=key, writes=names, confirmation=confirm,
                  changes=[{"path": e["path"], "before": state, "after": _previous(e)}
                           for e, state in zip(entries, active)])
    if args.dry_run:
        return {**result, "action": "rollback-preview"}
    require(args.confirm == confirm, "rollback needs the current preview confirmation")
    pointer = ws.local(PENDING)
    write(pointer, {"id": key}, reuse=True)
    for entry in reversed(entries):
        path = safe(ws.root, entry["path"])
        current = _active(ws, entry)
        if current == _previous(entry):
            continue
        require(current == entry["after"], "concurrent edit; original retained")
        if entry["before"] is None:
            path.unlink()
        else:
            expected_bytes = read_bytes(path)
            require(sha(expected_bytes) == entry["after"]["hash"], "concurrent edit; original retained")
            write(path, entry["before"].encode(), previous=expected_bytes, mode=entry["mode"])
    require(all(_active(ws, e) == _previous(e) for e in entries), "rollback readback failed")
    require(_witness(ws, names) == intent["witness"], "unrelated changes during rollback")
    write(completed, {"id": key}, reuse=True)
    pointer.unlink()
    return {**result, "action": "restored"}
