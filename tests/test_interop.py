"""External reference checks. Do not import AWP implementation or ANS Python modules."""

import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from base import ANS, ANS_COMMIT, read, tree
from scenario import Scenario

OKF = os.environ.get("AWP_TEST_OKF")
OKF_COMMIT = "dfef2d1572aba0f9a1b7d305f6cf02836b62cce1"
VALIDATOR_DIGEST = "7f92df7d6a2118a5b7e5c388aa97de48f6ad31b942abc9e2fc7d344830661f49"


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(ANS and OKF, "set both AWP_TEST_ANS and AWP_TEST_OKF, use validation venv")
class InteroperabilityTest(Scenario):
    def test_official_okf_strict_and_json_schema(self):
        from jsonschema import Draft202012Validator, FormatChecker

        self.configure()
        self.install()
        self.call("cite", "code", "calc.py", "--title", "加法的定义")
        self.verify()
        before = tree(self.ws)
        self.assertEqual(self.git(OKF, "rev-parse", "HEAD"), OKF_COMMIT)
        script = Path(OKF) / "skills/okf-generate/scripts/validate.py"
        self.assertEqual(checksum(script), VALIDATOR_DIGEST)
        validator = [
            sys.executable,
            "-B",
            str(script),
            str(self.ws / "Project-Wiki/wiki"),
            "--strict",
            "--json",
        ]
        proc = subprocess.run(validator, cwd=self.tmp, env=self.env, capture_output=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        output = json.loads(proc.stdout)
        self.assertEqual((output["errors"], output["warnings"], output["files_checked"]), (0, 0, 4))
        paths = {
            "project": "project.yaml",
            "instance": "Project-ANS/instance.yaml",
            "lock": "Project-ANS/ans.lock.yaml",
            "profile": "Project-ANS/profiles/*.json",
            "binding": "Project-ANS/bindings/*.json",
            "goal": "Project-Control/goals/*.json",
            "decision": "Project-Control/templates/decision.json",
            "risk": "Project-Control/risks/*.json",
            "story": "Project-Scrum/stories/*.json",
            "sprint": "Project-Scrum/sprints/*.json",
            "task": "Project-Scrum/tasks/*.json",
            "artifact": "Project-Evidence/artifacts/*.json",
            "run": "Project-Evidence/runs/*.json",
            "verification": "Project-Evidence/verifications/*.json",
            "environment": "Project-ANS/templates/environment.json",
        }
        for name in [*paths, "release", "acceptance"]:
            schema = self.call("schema", name)
            Draft202012Validator.check_schema(schema)
            checker = Draft202012Validator(schema, format_checker=FormatChecker())
            if name in paths:
                files = list(self.ws.glob(paths[name]))
                self.assertTrue(files)
                for path in files:
                    checker.validate(read(path))
        self.assertEqual(tree(self.ws), before)
        print(
            f"OKF {OKF_COMMIT} strict exit=0 files=4 warnings=0, "
            f"Draft 2020-12 definitions={len(paths) + 2} populated={len(paths)}"
        )

    def replay(self, stack, runner):
        self.configure(stack)
        before = tree(self.code)
        self.install()
        report = self.verify(runner)
        files = {}
        for folder, key in (
            ("verifications", "id"),
            ("runs", "run"),
            ("artifacts", "artifact"),
            ("raw", "raw"),
        ):
            path = self.evidence / folder / (report[key] + ".json")
            self.assertEqual(checksum(path), report[key])
            files[key] = read(path)
        raw, run, artifact = files["raw"], files["run"], files["artifact"]
        self.assertEqual(files["id"]["run"], report["run"])
        self.assertEqual(run["artifact"], report["artifact"])
        self.assertEqual(run["raw"], report["raw"])
        self.assertEqual(raw["receipt"]["revision"]["commit"], self.git(self.code, "rev-parse", "HEAD"))
        self.assertEqual(artifact["candidate"]["commits"]["code"], raw["receipt"]["revision"]["commit"])
        self.assertEqual(raw["pack"]["schema"], "project-context-pack/v1")
        self.assertEqual(raw["pack"]["authorization"], "not_granted")
        self.assertEqual(artifact["candidate"]["framework"], ANS_COMMIT)
        for field in ("inputs", "tests"):
            for key, digest in artifact[field].items():
                self.assertEqual(checksum(self.code / key), digest)
        framework = self.ws / ".awp-local/ans" / ANS_COMMIT
        lock = read(self.ws / "Project-ANS/ans.lock.yaml")
        for key, digest in lock["assets"].items():
            self.assertEqual(checksum(framework / key), digest)
        for name in ("initdir.sh", "00_AI_WARMUP.md"):
            content = subprocess.check_output(["git", "show", f"{ANS_COMMIT}:{name}"], cwd=ANS, env=self.env)
            self.assertEqual(hashlib.sha256(content).hexdigest(), lock["bootstrap"][name])
        cmd = (
            ["python3", "-B", "-m", "unittest", "-v", "test_calc.py"]
            if stack == "python"
            else ["node", "--test", "--test-reporter=tap", "test_calc.mjs"]
        )
        self.assertEqual(raw["receipt"]["command"], cmd)
        self.assertEqual(run["command"], cmd)
        proc = subprocess.run(cmd, cwd=self.code, env=self.env, check=False, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(run["exit_code"], proc.returncode)
        self.assertIn("Ran 1 test" if stack == "python" else "# pass 1", proc.stdout + proc.stderr)
        self.assertEqual(tree(self.code), before)
        print(
            f"external replay {stack}: {cmd} exit={proc.returncode} "
            f"commit={raw['receipt']['revision']['commit']} assets={len(lock['assets'])} "
            f"verification={report['id']}"
        )

    def test_unittest_without_awp(self):
        self.replay("python", "unittest")

    def test_node_without_awp(self):
        self.replay("node", "node")
