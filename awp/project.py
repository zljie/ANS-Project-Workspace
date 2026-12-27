"""The manifest owns identity and repository locations. Local bindings are ignored by Git."""

from __future__ import annotations

import re
from pathlib import Path

from . import VERSION, templates
from .contracts import MODULES, validate
from .git import git, repository, snapshot
from .storage import (
    Problem,
    clean_path,
    decode,
    explicit,
    load,
    locked,
    now,
    overlaps,
    read_bytes,
    require,
    safe,
    sha,
    token,
    unique_ids,
    write,
)

MANIFEST = "project.yaml"
JOURNAL = ".awp-init.json"
RESERVED = (".awp-local", JOURNAL, MANIFEST, "AGENTS.md", "PROJECT.md", ".gitignore")


def check_manifest(data):
    validate("project", data)
    unique_ids(data["repositories"], "repository")
    unique_ids(data["environments"], "environment")
    paths = list(RESERVED)
    for name in data["modules"].values():
        paths.append(clean_path(name))
    for repo in data["repositories"]:
        location = repo["location"]
        if location.startswith("local:"):
            require(location == "local:" + repo["id"], "mismatched local binding")
        else:
            paths.append(clean_path(location))
    for i, name in enumerate(paths):
        require(not any(overlaps(name, other) for other in paths[:i]), f"overlapping authorities: {name}")
    for env in data["environments"]:
        ref = env["credential_ref"]
        require(
            not ref or re.fullmatch(r"(env|vault|keychain):[a-zA-Z0-9_./-]+", ref),
            "credentials must be references, never values",
        )
    return data


class Workspace:
    def __init__(self, root):
        self.root = root
        require(not safe(root, JOURNAL).exists(), "init incomplete, rerun init at this root")
        self.raw = read_bytes(safe(root, MANIFEST))
        self.data = check_manifest(decode(self.raw, MANIFEST))
        self.project = self.data["project"]
        self.repos = unique_ids(self.data["repositories"], "repository")
        self.envs = unique_ids(self.data["environments"], "environment")
        self.modules = {k: safe(root, p) for k, p in self.data["modules"].items()}
        self._local_checked = False

    def module(self, key, name=None):
        path = self.modules[key]
        require(path.is_dir() and not path.is_symlink(), f"missing {key} directory")
        return safe(path, name) if name else path

    def local(self, name):
        if not self._local_checked:
            repository(self.root)
            require(
                not git(self.root, "ls-files", "--", ".awp-local"), "tracked local bindings are not trusted"
            )
            for path in (".awp-local/", ".awp-local/receipt.key"):
                require(
                    git(self.root, "check-ignore", "-q", "--no-index", "--", path, optional=True) is not None,
                    "restore .gitignore protection for .awp-local/",
                )
            self._local_checked = True
        return safe(self.root, ".awp-local/" + name)

    def protect_raw(self, name="sample.json"):
        raw = self.data["modules"]["evidence"] + "/raw/"
        tracked = git(self.root, "--literal-pathspecs", "ls-files", "-z", "--", raw, binary=True)
        require(
            set(tracked.split(b"\0")) <= {b"", (raw + ".gitkeep").encode()},
            "tracked private Evidence raw file, review the index before verification",
        )
        require(
            git(self.root, "check-ignore", "-q", "--no-index", "--", raw + name, optional=True) is not None,
            "protect the Evidence raw directory in .gitignore",
        )

    def location(self, repo):
        if repo["location"].startswith("local:"):
            binding = load(self.local("repos/" + repo["id"] + ".json"))
            require(
                isinstance(binding, dict)
                and binding.get("project") == self.project["id"]
                and isinstance(binding.get("path"), str)
                and Path(binding["path"]).is_absolute(),
                "local binding missing or for another project",
            )
            target = explicit(binding["path"])
            require(str(target) == binding["path"], "local binding now resolves elsewhere")
            external_root(self.root, target)
            return target
        return safe(self.root, repo["location"])

    def save(self):
        write(safe(self.root, MANIFEST), check_manifest(self.data), previous=self.raw)


def identity_matches(args, project):
    for field in ("id", "name", "owner"):
        require(getattr(args, field) in (None, project[field]), f"existing project {field} differs")


def initialize(root, args):
    require(
        not any(part.casefold() in (".git", ".awp-local") for part in root.parts),
        "management root cannot be inside Git or runtime metadata",
    )
    require(
        not any(
            (parent / MANIFEST).is_file() and (parent / "PROJECT.md").is_file() for parent in root.parents
        ),
        "create a separate root outside the existing workspace",
    )
    root.mkdir(parents=True, exist_ok=True)
    with locked(root):
        journal = safe(root, JOURNAL)
        manifest = safe(root, MANIFEST)
        if manifest.exists() and not journal.exists():
            ws = Workspace(root)
            identity_matches(args, ws.project)
            for key in MODULES:
                ws.module(key)
            for file in ["AGENTS.md", "PROJECT.md", ".gitignore"]:
                require(safe(root, file).is_file(), f"missing {file}, restore from management history")
            return {"action": "unchanged", "project": ws.project}
        if journal.exists():
            state = load(journal)
            require(
                isinstance(state, dict)
                and set(state) == {"project", "created_at"}
                and isinstance(state["created_at"], str),
                "invalid init journal, inspect before recovery",
            )
            identity, at = state["project"], state["created_at"]
        else:
            require(not any(root.iterdir()), "nonempty root: use adopt --dry-run and a separate manager")
            project_id = args.id or root.name.lower()
            identity = {
                "id": token(project_id, "project ID (supply --id)"),
                "name": args.name or root.name,
                "owner": args.owner,
            }
            at = now()
        data = check_manifest(
            {
                "awp_version": VERSION,
                "project": identity,
                "modules": MODULES,
                "repositories": [],
                "environments": [],
            }
        )
        identity_matches(args, identity)
        files = templates.skeleton(data, at)
        files[MANIFEST] = data
        stage = "plan"
        try:
            write(journal, {"project": identity, "created_at": at}, reuse=True)
            for name, body in files.items():
                stage = name
                write(safe(root, name), body, reuse=True)
            stage = "management Git"
            require(not (root / ".git").is_symlink(), "unsafe .git")
            if not (root / ".git").exists():
                git(root, "init", "-q", "--template=")
            repository(root)
            journal.unlink()
        except (OSError, Problem) as exc:
            raise Problem(
                f"init stopped at {stage}: {exc}. Keep {JOURNAL}, resolve conflict and rerun init"
            ) from exc
        return {"action": "initialized", "project": identity, "development": "NOT_READY"}


def external_root(root, target):
    require(
        target != root and target not in root.parents and root not in target.parents,
        "external bindings must be disjoint from the workspace",
    )


def attach(root, args):
    with locked(root):
        ws = Workspace(root)
        from .transactions import writable
        writable(ws)
        if args.external:
            require(Path(args.path).is_absolute(), "use an explicit absolute path with --external")
            target = explicit(args.path)
            external_root(root, target)
        else:
            target = safe(root, args.path.removeprefix("./"))
        name = token(args.id or target.name.lower(), "repo ID (supply --id)")
        require(not safe(target, MANIFEST).exists(), "a workspace cannot be attached as source code")
        common = repository(target)
        location = "local:" + name if args.external else target.relative_to(root).as_posix()
        prior = ws.repos.get(name)
        if prior:
            require(
                prior["location"] == location
                and prior["authorization"] == args.authorization
                and prior["purpose"] == args.purpose,
                "repo ID conflict, original retained",
            )
        binding = None
        if args.external:
            binding = ws.local(f"repos/{name}.json")
            value = {"project": ws.project["id"], "path": str(target)}
            if binding.exists():
                require(load(binding) == value, "local repository binding conflict")
        pending = []
        for key, repo in ws.repos.items():
            if key == name:
                continue
            # Fresh clones have no machine bindings. Restore an existing ID separately,
            # but do not register new IDs until all earlier mappings can be checked.
            if prior and repo["location"].startswith("local:") and not ws.local(f"repos/{key}.json").exists():
                pending.append(key)
                continue
            require(repository(ws.location(repo)) != common, "repository already registered")
        state = snapshot(target)
        scan = legacy(target)
        require(not scan["conflicts"], "ambiguous legacy authorities, review adopt --dry-run first")
        if prior:
            require(
                git(target, "cat-file", "-t", prior["commit"], optional=True) == "commit",
                "attached repository no longer contains the registered commit",
            )
        else:
            ws.data["repositories"].append(
                {
                    "id": name,
                    "location": location,
                    "purpose": args.purpose,
                    "authorization": args.authorization,
                    "branch": state["branch"],
                    "commit": state["commit"],
                }
            )
            check_manifest(ws.data)
        restored = binding and write(binding, value, reuse=True)
        if not prior:
            ws.save()
        return {
            "action": "attached" if not prior else "restored" if restored else "unchanged",
            "pending_bindings": pending,
            "id": name,
            "location": location,
            **state,
            **scan,
        }


LEGACY = {
    "control.goals": ("raw/goals", "Project-Control/goals"),
    "scrum.workitems": ("wiki/workitems", "Project-Scrum/tasks", "Project-Scrum/stories"),
    "scrum.sprints": ("wiki/iterations", "Project-Scrum/sprints"),
    "scrum.reviews": ("wiki/reviews", "Project-Scrum/retrospectives"),
    "ans.framework": (".ai", "Project-ANS"),
    "ans.schema": ("schema",),
    "wiki.knowledge": ("wiki", "Project-Wiki/wiki"),
    "evidence": ("raw/evidence", "Project-Evidence"),
}


def legacy(root):
    mappings, in_flight, conflicts = {}, [], []
    for field, options in LEGACY.items():
        found = [p for p in options if safe(root, p).exists()]
        if found:
            mappings[field] = found
        if len(found) > 1 and found[0] == options[0]:
            conflicts.append(f"{field}: choose a single authority for {', '.join(found)}")
        if field in ("scrum.workitems", "scrum.sprints"):
            for name in found:
                directory = safe(root, name)
                if directory.is_dir():
                    for path in sorted(directory.rglob("*")):
                        require(not path.is_symlink(), "unsafe link in work records")
                        if path.is_file() and not path.name.startswith("."):
                            in_flight.append(path.relative_to(root).as_posix())
    review = {}
    if ".ai" in mappings.get("ans.framework", ()):
        marker = safe(root, ".ai/framework-version")
        review["ans"] = {"version_file": marker.is_file(), "integrity": "UNVERIFIED"}
        if marker.is_file():
            review["ans"]["manifest_sha256"] = sha(read_bytes(marker))
    if "raw/evidence" in mappings.get("evidence", ()):
        review["evidence"] = "UNVERIFIED"
    return {
        "mappings": mappings,
        "in_flight": in_flight,
        "conflicts": conflicts,
        "review": review,
        "wiki_exclusions": ["wiki/workitems", "wiki/iterations", "wiki/reviews"],
    }


def adopt(root):
    require(root.is_dir(), "scan root must be an existing directory")
    plan = legacy(root)
    repositories = []
    for target in [root, *sorted(root.iterdir())]:
        if target.is_symlink():
            plan["conflicts"].append(f"skipped symbolic link: {target.name}")
            continue
        if target != root and target.name.startswith("."):
            continue
        if target.is_dir() and (target / ".git").exists():
            row = {"path": target.relative_to(root).as_posix()}
            try:
                row.update(snapshot(target))
                if target != root:
                    row.update(legacy(target))
                    plan["conflicts"].extend(row["conflicts"])
            except Problem as exc:
                plan["conflicts"].append(f"{row['path']}: {exc}")
            repositories.append(row)
    if safe(root, MANIFEST).exists():
        try:
            plan["registered_modules"] = Workspace(root).data["modules"]
        except Problem as exc:
            plan["conflicts"].append(str(exc))
    plan.update(
        dry_run=True,
        repositories=repositories,
        missing=[key for key in MODULES if not any(k.split(".")[0] == key for k in plan["mappings"])],
        capabilities="UNVERIFIED",
        next_step="Review authorities, backup and in-flight work. Use a separate init and attach --external. "
        "Legacy work records are excluded from OKF and never imported automatically.",
    )
    return plan
