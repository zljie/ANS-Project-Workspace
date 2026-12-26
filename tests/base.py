"""Black-box fixtures. No real project roots, user Git configuration or network."""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(os.environ.get("AWP_CLI", ROOT / "ans-workspace")).resolve()
ANS = os.environ.get("AWP_TEST_ANS")
ANS_COMMIT = "b275e31047344843c6d75ce40ab542b775cd4eaa"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def tree(folder):
    """Include dotfiles, Git index, symlink targets, modes and mtimes."""
    result = {}
    for path in sorted(folder.rglob("*")):
        st = path.lstat()
        content = (
            os.readlink(path)
            if path.is_symlink()
            else (hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
        )
        result[str(path.relative_to(folder))] = (st.st_mode, st.st_mtime_ns, content)
    return result


class Sandbox(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="awp-test-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.ws = self.tmp / "manager"
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.home),
            "TMPDIR": str(self.tmp),
            "LANG": "en_US.UTF-8",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }

    def git(self, root, *argv):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=AWP fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "core.hooksPath=/dev/null",
                *argv,
            ],
            cwd=root,
            text=True,
            env=self.env,
            stderr=subprocess.PIPE,
        ).strip()

    def commit(self, root, message="fixture"):
        self.git(root, "add", "-A")
        self.git(root, "commit", "-qm", message)
        return self.git(root, "rev-parse", "HEAD")

    def repo(self, root, files=None):
        root.mkdir(exist_ok=True, parents=True)
        self.git(root, "init", "--quiet", "--initial-branch=fixture")
        for name, body in (files or {"pyproject.toml": "# sample\n"}).items():
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(body, encoding="utf-8")
        self.commit(root)
        return root

    def call(self, *argv, code=0, ws=None, cwd=None, as_json=True):
        args = [str(CLI), "--root", str(ws or self.ws)]
        if as_json:
            args += ["--json"]
        proc = subprocess.run(
            args + list(map(str, argv)),
            cwd=cwd or self.tmp,
            text=True,
            env=self.env,
            capture_output=True,
            timeout=90,
            check=False,
        )
        if os.environ.get("AWP_TEST_TRACE"):
            self.trace(proc, code)
        self.assertEqual(proc.returncode, code, f"{argv}\n{proc.stdout}\n{proc.stderr}")
        self.assertNotIn("Traceback", proc.stderr)
        if not as_json or code == 2:
            return proc.stdout + proc.stderr
        return json.loads(proc.stdout)

    def trace(self, proc, expected):
        """Only the opt-in release check writes this transcript. Never copy local bindings or keys."""

        def normalize(arg):
            return (
                arg.replace(str(CLI), "<cli>")
                .replace(str(self.tmp), "<fixture>")
                .replace(ANS or "<unset>", "<ans>")
            )

        row = {
            "test": self.id(),
            "argv": [normalize(x) for x in proc.args],
            "exit": proc.returncode,
            "expected": expected,
        }
        if "verify" in proc.args and proc.stdout:
            report = json.loads(proc.stdout)
            row["verification"] = {k: v for k, v in report.items() if k != "error"}
            if "id" in report:
                dest = Path(os.environ["AWP_TEST_TRACE"]).parent / "receipts"
                workspace = Path(proc.args[proc.args.index("--root") + 1])
                evidence = workspace / read(workspace / "project.yaml")["modules"]["evidence"]
                for folder, key in (
                    ("verifications", "id"),
                    ("runs", "run"),
                    ("artifacts", "artifact"),
                    ("raw", "raw"),
                ):
                    src = evidence / folder / (report[key] + ".json")
                    (dest / folder).mkdir(exist_ok=True, parents=True)
                    raw = src.read_bytes()
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), report[key])
                    (dest / folder / src.name).write_bytes(raw)
        with open(os.environ["AWP_TEST_TRACE"], "a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    def init(self, ws=None, project="orbit"):
        return self.call("init", "--id", project, "--owner", "owner-ref", ws=ws)
