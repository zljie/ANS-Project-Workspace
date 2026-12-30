"""Thin black-box driver for the approved synthetic report example."""
from __future__ import annotations

from base import ANS, read, write
from relay_fixture import RelayFixture
from tools.report_fixture import EXAMPLE, PAGE, configure, profile, wiki_page


class ReportFixture(RelayFixture):
    def project(self, **options):
        files = {p.name: p.read_text() for p in (EXAMPLE / "code").iterdir() if p.is_file()}
        if "approval_version" in options:
            files["approval.json"] = files["approval.json"].replace("v1", options["approval_version"])
        self.code = self.repo(self.tmp / "weekly", files)
        self.head = self.git(self.code, "rev-parse", "HEAD")
        self.evidence = self.ws / "Project-Evidence"
        self.intent = configure(self.call, self.ws, self.code, self.head, ANS, self.tmp, **options)
        self.page = self.ws / "Project-Wiki/wiki" / PAGE
        self.file = self.tmp / "intent.json"
        self.counter = 0
        write(self.file, self.intent)

    def index(self, *args, code=0):
        return self.call("semantic", "index", "--task", "TASK-1", *args, code=code)

    def candidate(self, *args, code=0):
        return self.call("semantic", "propose", "--file", self.file, "--task", "TASK-1", "--page", PAGE,
                         "--index", self.idx["index"], *args, code=code)

    def setup_report(self, policy="download", **options):
        self.project(**options)
        self.idx = self.index("--save")
        self.proposal = self.candidate()
        self.assertEqual(self.proposal["ambiguities"], [])
        self.assertEqual(len(self.proposal["suggestions"]), 1)
        self.spec = profile("weekly", self.idx["index"], self.proposal["suggestions"][0], policy)
        self.intent["semantics"] = self.spec

    def freeze(self):
        p = self.draft()
        self.confirm = p["semantic"]["confirmation"]
        return self.approve()

    def approve(self, code=0, actor="owner-ref"):
        return self.call("align", "freeze", "--confirm", self.version, "--actor", actor,
                         "--authority", "fixture:review", "--confirm-semantics", self.confirm, code=code)

    def request(self, action, **kwargs):
        return super().request(action, project="weekly", **kwargs)

    def start(self):
        self.freeze()
        self.event("start", mode="delegated")
        receipt = self.event("claim", task="TASK-1")
        self.lease = receipt["lease"]
        return receipt

    def run_case(self):
        self.start()
        self.submit(self.lease)
        return self.event("check")
