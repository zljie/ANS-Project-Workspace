"""Synthetic weekly report. Only the temporary journey data directory survives."""
import json
import sys
from pathlib import Path


def weekly_report(state, version):
    if state not in ("draft", "published") or version not in ("v1", "v2"):
        raise ValueError("unsupported report")
    return {"id": "week-7", "version": version, "state": state, "download": "available"}


def download(state, version):
    return weekly_report(state, version)


def handle(request):
    report = Path("report.json")
    if request["op"] == "save":
        row = download(request["state"], request["version"])
        report.write_text(json.dumps(row), encoding="utf-8")
        return row
    if request["op"] == "read":
        return json.loads(report.read_text(encoding="utf-8"))
    if request["op"] == "approval":
        return json.loads(Path(__file__).with_name("approval.json").read_text(encoding="utf-8"))
    raise ValueError("unsupported action")


if __name__ == "__main__":
    print(json.dumps(handle(json.load(sys.stdin))))
