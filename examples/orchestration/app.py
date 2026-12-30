"""Offline synthetic application. Each operation runs in a fresh process."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = (ROOT / "skill.md").exists()
TARGET = "rules.json" if CONFIG else "timeline.json"


def matches(schema, items):
    shape = schema["items"]
    if shape["type"] == "string":
        return all(isinstance(x, str) for x in items)
    if shape["type"] == "object":
        return all(isinstance(x, dict) and set(shape["required"]) <= set(x) for x in items)
    raise ValueError("unknown schema")


def date_of_payment(record):
    return record.get("paid_on") or "unknown"


def summarize(items):
    if not items or any(i not in ("confirmed", "rejected") for i in items):
        return "unknown"
    return "rejected" if "rejected" in items else "confirmed"


def save():
    data = (ROOT / TARGET).read_bytes()
    if CONFIG:
        adapter = json.loads((ROOT / "adapter.json").read_bytes())
        rows = json.loads(data)
        if len(rows) > adapter["capacity"]:
            data = json.dumps(rows[:adapter["capacity"]]).encode("utf-8")
        for path in ("skill.md", "schema.json", "release.json"):
            Path(path).write_bytes((ROOT / path).read_bytes())
    Path(TARGET).write_bytes(data)
    return {"status": "200" if CONFIG else "exported"}


def read():
    path = Path(TARGET)
    raw = path.read_bytes()
    data = json.loads(raw)
    result = {"path": path.name, "sha256": hashlib.sha256(raw).hexdigest()}
    if CONFIG:
        skill = Path("skill.md").read_text(encoding="utf-8").splitlines()
        for name in ("schema.json", "skill.md", "release.json"):
            asset = Path(name)
            result[asset.stem + "_path"] = asset.name
            result[asset.stem + "_sha"] = hashlib.sha256(asset.read_bytes()).hexdigest()
        shape = json.loads(Path("schema.json").read_bytes())
        release = json.loads(Path("release.json").read_bytes())
        result.update(count=str(len(data)), body=skill[1], platform=skill[0], release=release["tag"],
                      schema=shape["items"]["type"],
                      object_array=str(matches(shape, [{"rule": "sample"}])),
                      string_array=str(matches(shape, ["sample"])))
    else:
        offsets = [abs(item["visual_ms"] - item["audio_ms"]) for item in data["segments"]]
        result.update(revision=data["revision"], max_drift_ms=str(max(offsets)), path_on_disk=str(path.is_file()))
    return result


def handle(request):
    op = request["op"]
    if op == ("save" if CONFIG else "export"):
        return save()
    if op == "read":
        return read()
    if op == "ambiguity":
        old = {"items": {"type": "string"}}
        new = {"items": {"type": "object", "required": ["rule"]}}
        return {"empty_matches_both": str(matches(old, []) and matches(new, [])),
                "payment": date_of_payment({"reminder": "2030-01-01"}),
                "result": summarize(["confirmed", "unknown"])}
    if op == "missing":
        return {"state": "present" if Path(TARGET).exists() else "not_exported"}
    raise ValueError("unknown operation")


if __name__ == "__main__":
    print(json.dumps(handle(json.load(sys.stdin))))
