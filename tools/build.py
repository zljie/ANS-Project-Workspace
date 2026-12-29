#!/usr/bin/env python3
"""Build a deterministic, directly executable zipapp from the AWP sources only."""

import hashlib
import io
import os
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def build():
    output = io.BytesIO()
    output.write(b"#!/usr/bin/env python3\n")
    with ZipFile(output, "w") as archive:
        archive.writestr(ZipInfo("__main__.py"), (ROOT / "ans-workspace").read_bytes())
        for path in sorted([*(ROOT / "awp").glob("*.py"), *(ROOT / "awp").glob("*.cjs")]):
            if path.is_symlink():
                raise ValueError("unexpected link in source")
            archive.writestr(ZipInfo("awp/" + path.name), path.read_bytes())
        skill = ROOT / "skills/awp-goal/SKILL.md"
        if skill.resolve() != skill:
            raise ValueError("unexpected skill link")
        archive.writestr(ZipInfo("awp/awp-goal/SKILL.md"), skill.read_bytes())
    return output.getvalue()


def main():
    dest = ROOT / "dist/ans-workspace"
    if dest.parent.is_symlink() or dest.is_symlink():
        raise ValueError("refusing linked build destination")
    dest.parent.mkdir(exist_ok=True)
    data = build()
    if not dest.exists() or dest.read_bytes() != data:
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as stream:
            stream.write(data)
        os.replace(stream.name, dest)
    dest.chmod(0o755)
    print(hashlib.sha256(data).hexdigest(), dest.relative_to(ROOT))


if __name__ == "__main__":
    main()
