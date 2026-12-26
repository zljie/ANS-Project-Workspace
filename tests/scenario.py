"""Two isolated application stacks. No ambient task or approval from a chat."""

from base import ANS, ANS_COMMIT, Sandbox, read, write

PYTHON = {
    "pyproject.toml": "[project]\nname = 'adder'\nversion = '0.0.1'\n",
    "calc.py": "def add(a, b):\n    return a + b\n",
    "test_calc.py": """import unittest
from calc import add

class Addition(unittest.TestCase):
    def test_negative(self):
        self.assertEqual(add(4, -2), 2)
""",
}
NODE = {
    "package.json": '{"name":"synthetic","private":true,"type":"module"}\n',
    "calc.mjs": "export const add = (a, b) => a + b;\n",
    "test_calc.mjs": """import {test} from 'node:test';
import assert from 'node:assert/strict';
import {add} from './calc.mjs';
test('negative operand', () => assert.equal(add(4, -2), 2));
""",
    "wiki/README.md": "existing documentation\n",
    "schema/notes.md": "keep\n",
    ".ai/local.md": "project-local asset\n",
}


class Scenario(Sandbox):
    def configure(self, stack="python", second_repo=False):
        self.init(project="orbit" if stack == "python" else "luna")
        if stack == "python":
            self.code = self.repo(self.ws / "code", PYTHON)
            self.call("attach", "./code")
            suffix = "py"
        else:
            self.code = self.repo(self.tmp / "existing", NODE)
            self.call("adopt", self.code, "--dry-run")
            self.call("attach", self.code, "--external", "--id", "code")
            suffix = "mjs"
        if second_repo:
            self.extra = self.repo(self.ws / "api", {"schema.txt": "v1"})
            self.call("attach", "api")
        m = read(self.ws / "project.yaml")
        env = read(self.ws / "Project-ANS/templates/environment.json")
        env["authorization"] = "fixture:local-only"
        m["environments"].append(env)
        write(self.ws / "project.yaml", m)
        changes = {
            "goal": {
                "title": "Support signed operands",
                "status": "confirmed",
                "authorization": "fixture:synthetic-scope",
                "criteria": [{"id": "GSC-1", "expected": "4 + (-2) = 2"}],
            },
            "story": {"title": "Add a negative number"},
            "task": {
                "role": "test_agent",
                "inputs": ["calc." + suffix],
                "tests": ["test_calc." + suffix],
                "next_step": "Run signed-operand regression",
            },
            "sprint": {"title": "Test addition"},
            "risk": {"title": "Sign handling"},
        }
        for kind, fields in changes.items():
            module = "Control" if kind in ("goal", "risk") else "Scrum"
            owner = self.ws / f"Project-{module}"
            record = read(owner / "templates" / f"{kind}.json")
            record.update(fields, author="fixture-author")
            write(owner / ("stories" if kind == "story" else kind + "s") / (record["id"] + ".json"), record)
        self.task = self.ws / "Project-Scrum/tasks/TASK-1.json"
        self.evidence = self.ws / "Project-Evidence"

    def install(self):
        return self.call(
            "instantiate",
            "--ans-source",
            ANS,
            "--ans-commit",
            ANS_COMMIT,
            "--role",
            "test_agent",
            "--standard",
            "knowledge/provenance.md",
        )

    def verify(self, runner="unittest", code=0):
        return self.call("verify", "TASK-1", "--runner", runner, code=code)
