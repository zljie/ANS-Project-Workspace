"""OKF 0.3 producer and conservative local checks. Never fetch a referenced resource."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from . import OKF
from .git import blob, snapshot
from .storage import (
    Problem,
    decode,
    digest,
    inventory,
    load,
    now,
    read_bytes,
    require,
    safe,
    sensitive,
    sha,
    write,
)


def frontmatter(content):
    """AWP emits YAML key lines with JSON values. Leave other OKF dialects for review."""
    if not content.startswith("---\n"):
        return {}, content
    header, delim, body = content[4:].partition("\n---\n")
    require(delim, "unterminated frontmatter")
    if header.startswith("{"):
        result = decode(header, "OKF metadata")
        require(isinstance(result, dict), "expected OKF object")
        return result, body
    fields = {}
    for line in header.splitlines():
        key, sep, value = line.partition(":")
        require(
            re.fullmatch("[a-zA-Z0-9_-]+", key) and sep and value.strip(),
            "unsupported frontmatter, review with pinned OKF validator",
        )
        require(key not in fields, "duplicate frontmatter key")
        value = value.strip()
        fields[key] = decode(value, key) if value.startswith(('"', "[", "{")) else value
    return fields, body


def check_link(root, current, link):
    require(isinstance(link, str), "invalid knowledge reference")
    url = urlsplit(link)
    if url.scheme or url.netloc or not url.path:
        require(
            url.scheme not in ("file", "javascript", "data") and not url.username, "unsafe external reference"
        )
        return
    name = unquote(url.path)
    base = root if name.startswith("/") else current.parent
    normalized = Path(os.path.normpath(base / name.lstrip("/")))
    require(normalized == root or root in normalized.parents, "link escapes OKF bundle")
    if normalized != root:
        rel = normalized.relative_to(root).as_posix()
        require(not sensitive(rel) and safe(root, rel).exists(), "broken or protected local link")


def inspect(ws, snapshots, selected=None):
    bundle = ws.module("wiki", "wiki")
    spec = load(ws.module("wiki", "schema/okf.json"))
    require(
        isinstance(spec, dict) and spec.get("commit") == OKF and spec.get("okf_version") == "0.3",
        "OKF schema revision mismatch",
    )
    # Task context uses a bounded read. Authoritative checks still inventory the full bundle.
    pages = (inventory(bundle) if selected is None else
             {p: sha(read_bytes(safe(bundle, p))) for p in sorted(set(selected) | {"index.md", "log.md"})})
    require({"index.md", "log.md"} <= pages.keys(), "missing OKF index or log")
    findings, concepts, sources = [], [], set()
    for name in pages:
        if not name.endswith(".md"):
            continue
        page = safe(bundle, name)
        try:
            fields, body = frontmatter(read_bytes(page).decode("utf-8"))
            if name == "index.md":
                require(fields.get("okf_version") == "0.3", "OKF version needs review")
            if "x-awp-project" in fields:
                require(fields["x-awp-project"] == ws.project["id"], "foreign project knowledge")
            if page.name not in ("index.md", "log.md"):
                require(isinstance(fields.get("type"), str) and fields["type"].strip(), "missing OKF type")
                concepts.append(name)
                require(
                    fields.get("sources") and fields.get("x-awp-source-revision"), "missing AWP provenance"
                )
            for ref in re.findall(r"\]\(\s*<?([^)\s>]+)|^\[(?!\^)[^]]+\]:\s+<?(\S+)", body, re.MULTILINE):
                check_link(bundle, page, ref[0] or ref[1])
            for key in ("resource", "superseded_by", "computation"):
                if key in fields:
                    check_link(bundle, page, fields[key])
            entries = fields.get("sources", [])
            for entry in entries if isinstance(entries, list) else [entries]:
                require(isinstance(entry, dict) and entry.get("resource"), "invalid OKF source")
                resource = entry["resource"]
                check_link(bundle, page, resource)
                if resource.startswith("awp:"):
                    _, repo, encoded = resource.split(":", 2)
                    file = unquote(encoded)
                    revision = fields.get("x-awp-source-revision")
                    require(repo in ws.repos and not sensitive(file), "unknown or protected source")
                    path = ws.location(ws.repos[repo])
                    key = (repo, file, revision)
                    require(isinstance(revision, str) and key not in sources, "duplicate source revision")
                    sources.add(key)
                    safe(path, file)
                    require(
                        sha(blob(path, revision, file)) == fields.get("x-awp-source-sha256"),
                        "source digest mismatch",
                    )
                    if snapshots.get(repo, {}).get("commit") != revision:
                        findings.append(f"{name}: historical source, review against current commit")
        except (Problem, ValueError, UnicodeError) as exc:
            findings.append(f"{name}: {exc if isinstance(exc, Problem) else 'invalid reference'}")
    return {
        "version": "0.3",
        "index": str(bundle.relative_to(ws.root) / "index.md"),
        "concepts": concepts,
        "review": findings,
        "digest": digest(pages),
    }


def cite(ws, args):
    """Append a versioned source pointer. Raw source material never enters the bundle."""
    require(args.repo in ws.repos, "unregistered source repository")
    require(not sensitive(args.file), "protected source")
    path = ws.location(ws.repos[args.repo])
    state = snapshot(path)
    require(
        not state["dirty"] and not state["unchecked_paths"], "source tree is dirty or incompletely checked"
    )
    commit = state["commit"]
    file = safe(path, args.file)
    raw = blob(path, commit, args.file)
    require(read_bytes(file) == raw, "checkout differs from the committed source")
    key = digest([args.repo, args.file])[:20]
    name = f"sources/{key}-{commit}.md"
    bundle = ws.module("wiki", "wiki")
    data = {
        "type": "Reference",
        "title": args.title,
        "status": "draft",
        "sources": [{"id": "code", "resource": f"awp:{args.repo}:{quote(args.file)}"}],
        "x-awp-project": ws.project["id"],
        "x-awp-source-revision": commit,
        "x-awp-source-sha256": sha(raw),
    }
    header = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in data.items())
    page = (
        f"---\n{header}\n---\n# 来源登记\n\n当前仅定位来源，业务语义待核验。[^code]\n\n[^code]: {commit}。\n"
    )
    created = write(safe(bundle, name), page.encode(), reuse=True)
    log = safe(bundle, "log.md")
    before = read_bytes(log)
    entry = f"* **来源** [{key}]({name})"
    if entry.encode() not in before:
        lines = before.decode("utf-8").splitlines()
        require(lines and lines[0].startswith("# "), "restore OKF log heading and repeat cite")
        day = "## " + now()[:10]
        if day in lines:
            lines.insert(lines.index(day) + 1, entry)
        else:
            lines[1:1] = ["", day, entry]
        write(log, ("\n".join(lines) + "\n").encode(), previous=before)
    return {"action": "cited" if created else "unchanged", "page": name, "revision": commit}
