"""Bounded, opt-in, local web adapter. Tests and browser libraries must be trusted."""

from __future__ import annotations

import pkgutil
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from .evidence import SECRET
from .git import blob, environment, git, snapshot
from .storage import (
    clean_path, decode, encode, explicit, load, read_bytes, require, safe, sensitive,
    sha, timeout, token, write,
)
from .verify import checkout

WEB = {".htm", ".html", ".css", ".vue", ".svelte", ".jsx", ".tsx", ".scss", ".astro"}
SOURCE = WEB | {".js", ".mjs", ".cjs", ".ts", ".py", ".json", ".toml", ".yaml", ".yml", ".sh"}
INSECURE = re.compile(
    r"<script\b[^>]*\bsrc\s*=\s*['\"]?\s*(?:https?:)?//|\bon(?:click|load|error)\s*=", re.I
)
SIZES = ((1440, 900), (390, 844))


def inspect_sources(ws, state):
    """A limited committed-source check. Never emit matched values."""
    web, risks, checked = set(), [], 0
    for repo, commit in state["candidate"]["commits"].items():
        source = ws.location(ws.repos[repo])
        names = git(source, "ls-tree", "-r", "-z", "--name-only", commit, binary=True).split(b"\0")
        require(len(names) <= 1001, "fixture exceeds 1000 files, narrow the test target")
        for raw in names:
            if not raw:
                continue
            name = clean_path(raw.decode("utf-8"))
            require(not sensitive(name), "protected input in committed fixture")
            extension = Path(name).suffix.casefold()
            if extension in WEB:
                web.add(repo)
            if extension not in SOURCE:
                continue
            data = blob(source, commit, name).decode("utf-8")
            checked += 1
            if SECRET.search(data):
                risks.append({"repo": repo, "file": name, "rule": "potential credential"})
            if extension in (".htm", ".html") and INSECURE.search(data):
                risks.append({"repo": repo, "file": name, "rule": "external script or inline handler"})
    return {"web": sorted(web), "risks": risks, "checked": checked}


def parse(raw):
    data = decode(raw, "web recipe")
    require(isinstance(data, dict) and set(data) == {"schema", "entry", "journeys"}
            and data["schema"] == "awp-browser/1", "invalid web recipe")
    entry = clean_path(data["entry"])
    require(entry.lower().endswith((".html", ".htm")) and not sensitive(entry), "local HTML entry required")
    flows = data["journeys"]
    require(isinstance(flows, list) and 1 <= len(flows) <= 12, "expected 1 to 12 web journeys")
    ids = set()
    for flow in flows:
        require(isinstance(flow, dict) and set(flow) == {"id", "query", "steps"}, "invalid web journey")
        key = token(flow["id"])
        require(key not in ids, "duplicate web journey")
        ids.add(key)
        query = flow["query"]
        require(isinstance(query, dict) and len(query) <= 10, "invalid query")
        for name, value in query.items():
            token(name)
            token(value)
            require(not SECRET.search(name + "=" + value), "sensitive query")
        steps = flow["steps"]
        require(isinstance(steps, list) and 3 <= len(steps) <= 600, "expected 3 to 600 steps")
        actions, visible = 0, False
        for index, step in enumerate(steps):
            require(isinstance(step, dict) and all(isinstance(x, str) and 0 < len(x) <= 300
                    and "\x00" not in x for x in step.values()), "invalid browser step")
            if set(step) in ({"key"}, {"click"}, {"reload"}, {"reopen"}):
                if "reopen" in step:
                    require(step["reopen"] == "entry", "only reopen the approved application entry")
                if "reload" in step:
                    require(step["reload"] == "page", "only reload the current page")
                require(index > 0, "observe the initial state first")
                if "key" in step:
                    require(re.fullmatch(
                        r"(?:Shift\+)?(?:[A-Za-z0-9]|ArrowUp|ArrowDown|ArrowLeft|ArrowRight|Escape|Enter|Space|Tab|Backspace)",
                        step["key"]), "unsupported browser key")
                visible = False
                actions += 1
            else:
                require(set(step) - {"attribute"} in ({"expect", "equals"}, {"expect", "contains"}),
                        "invalid browser assertion")
                if "attribute" in step:
                    require(re.fullmatch(r"data-[a-z0-9-]+", step["attribute"]), "only data attributes allowed")
                else:
                    visible = True
            require(">>" not in step.get("expect", step.get("click", "")), "CSS selectors only")
        require(actions and visible, "journey needs input and a final visible text assertion")
    return data


def runner():
    data = pkgutil.get_data("awp", "browser.cjs")
    require(data, "browser adapter missing from CLI")
    return data


def picture(raw, shot):
    require(len(raw) > 256 and raw[:8] == b"\x89PNG\r\n\x1a\n"
            and raw[12:16] == b"IHDR" and b"IEND" in raw[-12:] and sha(raw) == shot["hash"]
            and struct.unpack(">II", raw[16:24]) == (shot["width"], shot["height"]),
            "invalid or altered screenshot")


def run(ws, state, repo, recipe, args):
    require(args.playwright, "supply a trusted --playwright directory for web checks")
    package = explicit(args.playwright)
    meta = load(safe(package, "package.json"))
    require(isinstance(meta, dict) and meta.get("name") == "playwright-core"
            and isinstance(meta.get("version"), str), "expected playwright-core package")
    source, commit = ws.location(ws.repos[repo]), state["candidate"]["commits"][repo]
    raw = blob(source, commit, recipe)
    plan = parse(raw)
    plan["observe"] = bool(getattr(args, "observations", False))
    program = runner()
    cache = explicit(args.browser_cache or Path.home() / "Library/Caches/ms-playwright")
    require(cache.is_dir(), "supply the browser installation directory with --browser-cache")
    with tempfile.TemporaryDirectory(prefix="awp-browser-") as directory:
        temp = Path(directory).resolve()
        checkout(source, commit, temp / "code")
        require(safe(temp / "code", plan["entry"]).is_file(), "browser entry missing")
        write(temp / "browser.cjs", program)
        env = dict(environment(), HOME=str(temp), TMPDIR=str(temp), LANG="en_US.UTF-8",
                   PLAYWRIGHT_BROWSERS_PATH=str(cache))
        proc = subprocess.run(["node", "browser.cjs", str(package)], input=encode(plan), cwd=temp,
                              env=env, capture_output=True, timeout=timeout(90), check=False)
        require(proc.returncode == 0 and len(proc.stdout) <= 3_000_000,
                "browser adapter unavailable or incomplete, check package and browser cache")
        result = decode(proc.stdout, "browser result")
        for error in result["errors"]:
            # Only the opt-in delivery replay needs display text for actionable failures.
            if "observed" in error and (not getattr(args, "observations", False)
                                         or SECRET.search(error["observed"])):
                error.pop("observed")
        images = {}
        for item in result["observations"]:
            for assertion in item["assertions"]:
                if "text" in assertion and SECRET.search(assertion["text"]):
                    assertion.pop("text")
            for phase in ("before", "after"):
                if phase in item:
                    shot = item[phase]
                    data = read_bytes(safe(temp, shot.pop("file")))
                    picture(data, shot)
                    images[shot["hash"]] = data
        post = snapshot(temp / "code")
        require(not post["dirty"] and not post["unchecked_paths"] and post["commit"] == commit,
                "web fixture changed during run")
        return {**result, "adapter": sha(program), "recipe": sha(raw),
                "playwright": meta["version"]}, images



def audit(ws, state, repo, recipe, report, *, only=None):
    """Recheck the current recipe, assertions and PNG bytes. No browser is started on read."""
    if not report or (report.get("errors") and only is None):
        return set()
    source, commit = ws.location(ws.repos[repo]), state["candidate"]["commits"][repo]
    raw = blob(source, commit, recipe)
    adapters = {sha(runner())}
    if ws.data["awp_version"] == "1.5":
        adapters.add("e859fc6de9369174c3b8c31bfaa97f77ca5ed2e9786f8f08bf29ce9f70001917")
    if report["recipe"] != sha(raw) or report["adapter"] not in adapters:
        return set()
    flows = {f["id"]: f["steps"] for f in parse(raw)["journeys"]}
    if only is not None:
        if only not in flows or any(x.get("id") in (None, only) for x in report.get("errors", [])):
            return set()
        flows = {only: flows[only]}
    expected = {(key, w, h) for key in flows for w, h in SIZES}
    seen = set()
    for item in report["observations"]:
        if only is not None and item["id"] != only:
            continue
        ref = (item["id"], item["width"], item["height"])
        if not item["complete"] or ref not in expected or ref in seen:
            return set()
        seen.add(ref)
        steps = flows[item["id"]]
        indices = [i for i, step in enumerate(steps) if "expect" in step]
        if [x["index"] for x in item["assertions"]] != indices or item["actions"] != len(steps) - len(indices):
            return set()
        for check in item["assertions"]:
            step = steps[check["index"]]
            if "attribute" not in step and not check["visible"]:
                return set()
            if "text" in check and sha(check["text"].encode()) != check["hash"]:
                return set()
            if "equals" in step and sha(step["equals"].encode()) != check["hash"]:
                return set()
        if item["before"]["hash"] == item["after"]["hash"]:
            return set()
        for shot in (item["before"], item["after"]):
            require(re.fullmatch(r"[a-f0-9]{64}", shot["hash"]), "invalid screenshot ID")
            path = ws.module("evidence", "raw/" + shot["hash"] + ".png")
            if (not path.is_file() or not shot["rendered"] or shot["scroll"] > shot["width"] + 1
                    or (shot["width"], shot["height"]) != ref[1:]):
                return set()
            picture(read_bytes(path), shot)
    return set(flows) if seen == expected and report["browser"] else set()
