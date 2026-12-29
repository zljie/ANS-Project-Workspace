"""Small POSIX file boundary shared by all commands. No shell, state DB or daemon."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import time
from contextvars import ContextVar
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class Problem(Exception):
    """Expected input or integrity error, safe to display."""


def require(condition, message):
    if not condition:
        raise Problem(message)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


_end = ContextVar("awp_execution_deadline", default=None)


@contextmanager
def timebox(until):
    """Clamp cooperative subprocess starts to both a wall clock and elapsed time budget."""
    wall = datetime.fromisoformat(until.replace("Z", "+00:00"))
    duration = (wall - datetime.now(timezone.utc)).total_seconds()
    marker = _end.set((wall, time.monotonic() + duration))
    try:
        yield
    finally:
        _end.reset(marker)


def timeout(maximum):
    end = _end.get()
    if end is None:
        return maximum
    wall, elapsed = end
    seconds = min(maximum, elapsed - time.monotonic(), (wall - datetime.now(timezone.utc)).total_seconds())
    require(seconds > 0, "execution lease or time budget exhausted")
    return seconds


def encode(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def sha(raw: bytes):
    return hashlib.sha256(raw).hexdigest()


def digest(data):
    return sha(encode(data))


def decode(raw, label):
    def unique(items):
        result = {}
        for key, value in items:
            require(key not in result, f"{label}: duplicate JSON key")
            result[key] = value
        return result

    try:
        obj = json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: float("nan"))
        encode(obj)  # reject NaN, Infinity and unpaired surrogates
        return obj
    except (ValueError, RecursionError) as exc:
        raise Problem(f"{label}: invalid UTF-8 JSON (use the JSON subset of YAML 1.2)") from exc


def clean_path(name):
    require(
        isinstance(name, str)
        and 0 < len(name) <= 512
        and "\\" not in name
        and not re.search(r"[\x00-\x1f\x7f:]", name),
        "invalid relative path",
    )
    require(
        all(p.strip() == p and p.casefold() not in ("", ".", "..", ".git") for p in name.split("/")),
        "unsafe or non-canonical path",
    )
    return name


def safe(root: Path, name: str):
    """Resolve only canonical relative names. Reject links even when dangling or internal."""
    path = root
    for part in clean_path(name).split("/"):
        path = path / part
        require(not path.is_symlink(), f"symbolic link refused: {name}")
    return path


def explicit(path):
    """Reject linked ancestors before creation, except macOS's own temporary aliases."""
    path = Path(path).expanduser().absolute()
    require(".." not in path.parts and not path.is_symlink(), "unsafe root or symbolic link")
    for parent in path.parents:
        if not parent.is_symlink():
            continue
        require(
            sys.platform == "darwin"
            and str(parent) in ("/tmp", "/var")
            and parent.resolve() == Path("/private") / parent.name,
            "symbolic link in root path",
        )
    return path.resolve()


def read_bytes(path, limit=4_000_000):
    try:
        st = path.lstat()
        require(stat.S_ISREG(st.st_mode) and st.st_size <= limit, f"not a bounded file: {path.name}")
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), f"not a file: {path.name}")
            data = stream.read(limit + 1)
            require(len(data) <= limit, f"oversize: {path.name}")
            return data
    except OSError as exc:
        raise Problem(f"{path.name}: {exc.strerror}") from exc


def load(path):
    return decode(read_bytes(path), path.name)


def inventory(root, skip=()):
    """A deterministic set of regular files. Never walk through a symlink."""
    require(root.is_dir() and not root.is_symlink(), f"missing directory: {root.name}")
    files = {}
    for path in sorted(root.iterdir()):
        if path.name in skip:
            continue
        clean_path(path.name)
        require(not path.is_symlink(), f"symbolic link refused: {path.name}")
        if path.is_dir():
            for name, value in inventory(path).items():
                files[f"{path.name}/{name}"] = value
        else:
            files[path.name] = sha(read_bytes(path))
    return files


@contextmanager
def locked(root, shared=False):
    """Serialize cooperative writers without creating a lock file or leaving stale leases."""
    require(root.is_dir() and not root.is_symlink(), "workspace directory missing")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def write(path, data, *, previous=None, reuse=False, mode=0o600):
    """Publish new files exclusively. Replacement requires an exact preimage and a directory lock."""
    raw = data if isinstance(data, bytes) else encode(data)
    if reuse and path.exists():
        require(read_bytes(path) == raw, f"conflict at {path.name}, original retained")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".awp-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if previous is not None:
            require(read_bytes(path) == previous, f"concurrent change: {path.name}, retry")
            os.replace(temp, path)
        else:
            try:
                os.link(temp, path)
            except FileExistsError as exc:
                raise Problem(f"conflict at {path.name}, original retained") from exc
    finally:
        Path(temp).unlink(missing_ok=True)
    return True


def token(value, label="ID"):
    require(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value), f"invalid {label}"
    )
    return value


def unique_ids(rows, label):
    result = {row["id"]: row for row in rows}
    require(len({key.casefold() for key in result}) == len(rows), f"duplicate {label} ID")
    return result


def sensitive(name):
    return any(
        re.search(
            r"(?i)^(\.env($|\.)|\.ssh$|\.aws$|\.netrc$|\.npmrc$|secrets?($|\.)|"
            r"credentials?($|\.)|id_rsa$)|\.(key|pem|p12|pfx)$",
            part,
        )
        for part in name.split("/")
    )


def overlaps(a, b):
    a, b = a.casefold() + "/", b.casefold() + "/"
    return a.startswith(b) or b.startswith(a)
