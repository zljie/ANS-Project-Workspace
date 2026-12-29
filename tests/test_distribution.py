"""The public package must be reproducible and exclude local state."""
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from base import ROOT, write


class Distribution(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "tools"))
        self.addCleanup(sys.path.pop, 0)

    def test_zipapp_embeds_exact_entry_browser_and_skill(self):
        from build import build
        payload = build()
        self.assertEqual(payload, build())
        with ZipFile(io.BytesIO(payload)) as archive:
            for key, name in (("__main__.py", "ans-workspace"), ("awp/browser.cjs", "awp/browser.cjs"),
                              ("awp/awp-goal/SKILL.md", "skills/awp-goal/SKILL.md")):
                self.assertEqual(archive.read(key), (ROOT / name).read_bytes())
            self.assertTrue(all(n.startswith("awp/") or n == "__main__.py" for n in archive.namelist()))

    def test_portable_manifest_and_reject_local_payloads(self):
        from package import pack
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            cli = root / "dist/ans-workspace"
            cli.parent.mkdir()
            cli.write_bytes(b"fixture")
            cli.chmod(0o755)
            data = pack(root, "a" * 40)
            self.assertEqual(data, pack(root, "a" * 40))
            with ZipFile(io.BytesIO(data)) as archive:
                for line in archive.read("awp-2.0/MANIFEST.sha256").decode().splitlines():
                    expected, filename = line.split("  ", 1)
                    self.assertEqual(hashlib.sha256(archive.read("awp-2.0/" + filename)).hexdigest(), expected)
                self.assertEqual(archive.getinfo("awp-2.0/dist/ans-workspace").external_attr >> 16 & 0o777, 0o755)
            (root / ".awp-local").mkdir()
            (root / ".awp-local/private").write_bytes(b"fixture only")
            with self.assertRaisesRegex(ValueError, "local material"):
                pack(root, "a" * 40)

    def test_self_reported_summary_is_insufficient_for_packaging(self):
        from package import verify_result
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "result.json"
            write(path, dict(result="PASS", candidate="a" * 40, entry="source", zip_sha256="c" * 64,
                             relay=dict(complete=True), skipped=0, unexpected_exits=0, files={}))
            with self.assertRaisesRegex(ValueError, "inventory"):
                verify_result(path, "a" * 40, "source", "c" * 64)
