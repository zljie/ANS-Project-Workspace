"""Shared black-box harness for the public Agent Collaboration Bus entry."""
from __future__ import annotations

from base import ANS, ANS_COMMIT, ROOT, read, write
from relay_fixture import RelayFixture
from tools.bus_fixture import Client


class BusFixture(RelayFixture):
    def demo(self, name="timeline", *, fixed=False):
        self.name = name
        self.init(project=name)
        self.folder = ROOT / "examples/orchestration" / name
        files = {p.name: p.read_text() for p in (self.folder / "initial").iterdir()}
        if fixed:
            files.update({p.name: p.read_text() for p in (self.folder / "fix").iterdir()})
        for filename in ("app.py", "test_app.py"):
            files[filename] = (self.folder.parent / filename).read_text()
        self.code = self.repo(self.tmp / "code", files)
        self.call("attach", self.code, "--external", "--id", "code")
        self.call("instantiate", "--ans-source", ANS, "--ans-commit", ANS_COMMIT,
                  "--role", "developer_agent", "--role", "test_agent")
        self.plan = read(self.folder / "plan.json")
        self.intent = read(self.folder / "intent.json")
        self.counter = 0
        self.evidence = self.ws / "Project-Evidence"
        self.plan_batch()

    def draft(self):
        p = self.preview()
        self.version = p["version"]
        who = "designer" if self.intent["track"] == "full" else "lead"
        self.revision = 0
        return self.call("align", "draft", "--file", self.file, "--actor", who, "--confirm", self.version)

    def request(self, action, **kwargs):
        return super().request(action, project=self.name, **kwargs)

    def start(self):
        self.freeze()
        self.event("start", mode="delegated")
        self.c = Client(self.call, self.version)
        return self.c

    def work(self, session="maker-one"):
        plan = self.c.take("plan", "plan-one")
        job = self.c.take("implementation", session)
        self.assertEqual(len(self.c.inbox()["active"]), 2)
        self.c.complete(plan)
        return job

    def fix(self, job):
        worker = self.ws / self.c.packet(job)["checkout"]
        for root in (worker, self.code):
            for f in (self.folder / "fix").iterdir():
                (root / f.name).write_bytes(f.read_bytes())
            self.commit(root, "fix outputs and inputs")

    def integrate(self, job):
        self.call("assure")
        return self.c.submit(job, self.git(self.code, "rev-parse", "HEAD"))["candidate"]

    def lead(self, op, job, code=0):
        return self.c.send(op, dict(lease=job["lease"], actor="lead", session="coordinator"),
                           reason="old worker isolated", code=code)

    def prove(self, *, high=False):
        self.demo("configuration" if high else "timeline", fixed=True)
        c = self.start()
        key = self.integrate(self.work())
        qa = c.take("qa", "qa-one")
        if high:
            review = c.take("review", "review-one")
            c.complete(review)
        receipt = c.send("check", qa)
        self.assertEqual(receipt["phase"], "CANDIDATE")
        self.assertTrue(self.call("delivery", "--check")["qualified"])
        return key, receipt
