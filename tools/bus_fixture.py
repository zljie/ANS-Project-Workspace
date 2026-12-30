"""Drive only public AWP commands, with fixed synthetic identities for examples and black-box tests."""
from __future__ import annotations


def profile(*, risk=False, assets=None, heavy=None):
    return dict(schema="awp-bus/1", product="designer", design_session="design-1",
                risk="high" if risk else "standard", assets=assets or [], heavy=heavy or [],
                experts=[dict(actor="auditor", role="reviewer")] if risk else [])


def enable(intent, **kwargs):
    intent.update(bus=profile(**kwargs), limits=dict(seconds=3600, workers=2, lease_seconds=600,
                                                    attempts=4, dispatches=18))
    return intent


class Client:
    def __init__(self, call, version, revision=1):
        self.call = call
        self.version = version
        self.revision = revision
        self.count = 0

    def inbox(self, actor=None):
        return self.call("bus", "inbox", *(["--actor", actor] if actor else []))

    def send(self, op, job, *, code=0, **options):
        self.count += 1
        fields = {k: job[k] for k in ("actor", "session", "candidate", "lease") if job.get(k)}
        fields.update(contract=self.version, revision=self.revision)
        fields.update(options)
        argv = ["bus", op]
        for name, value in fields.items():
            if value is None:
                continue
            for item in value if isinstance(value, list) else [value]:
                argv.extend(["--" + name.replace("_", "-"), str(item)])
        result = self.call(*argv, code=code)
        if result.get("revision") and not result.get("duplicate"):
            self.revision = result["revision"]
        return result

    def take(self, kind, session, *, actor=None, task=None, inbox=None, ack=True):
        inbox = inbox or self.inbox(actor)
        offer = next(x for x in inbox["outbox"] if x["kind"] == kind and (not task or x["task"] == task)
                     and (not actor or x["actor"] == actor))
        job = dict(actor=offer["actor"], session=session, candidate=offer["candidate"], message=offer["message"])
        receipt = self.send("take", job, message=offer["message"])
        job.update(lease=receipt["lease"])
        if ack:
            self.send("ack", job)
        return job

    def packet(self, job):
        return self.call("bus", "packet", job["lease"])["packet"]

    def complete(self, job, *, result="PASS", category=None, finding="Scoped inspection matches frozen criteria"):
        binding = job.get("candidate") or self.packet(job)["binding"]
        return self.send("complete", job, result=result, binding=binding, category=category, finding=finding)

    def submit(self, job, head, *, task="TASK-1", **options):
        return self.send("submit", job, task=task, commit=head, message=job["message"], **options)

    def receive(self, kind, session, *, actor=None, candidate=None, task=None):
        """An already attached local role can accept and read one unique offer in a single operation."""
        defaults = {"plan": "checker", "implementation": "maker", "qa": "checker", "review": "auditor"}
        job = dict(actor=actor or defaults[kind], session=session, candidate=candidate)
        result = self.send("receive", job, kind=kind, task=task)
        self.revision = result["ack"]["revision"]
        job.update(lease=result["ack"]["lease"], message=result["ack"]["message"])
        return job, result["packet"]["packet"]
