#!/usr/bin/env python3
"""Ten engineering tasks vs four business criteria. Offline, single-slot, synthetic browser lab."""
from __future__ import annotations

import argparse
import shutil
from collections import Counter
from pathlib import Path

from bus_fixture import Client, enable
from demo import Lab, ROOT, check, fresh_dir, read, save
from orchestration_trial import sha


# Distinct engineering probes for each Story. They can all pass when the application skips persistence.
PROBES = [
    ("preserve link and labels", "reject blank canvas", "保存后刷新或重开"),
    ("round trip version", "reject one step", "读取上次保存的流程"),
    ("repeat draft", "reject extra steps", "重复保存后仍可恢复"),
    ("retain original order", "reject invalid label", "重新配置不应覆盖已存流程"),
]
MORE_TESTS = """
test('round trip version', () => assert.equal(JSON.parse(JSON.stringify(draft(['甲','乙']))).version, 1));
test('reject one step', () => assert.throws(() => draft(['甲']), TypeError));
test('repeat draft', () => assert.deepEqual(draft(draft(['登记','完成']).nodes), draft(['登记','完成'])));
test('reject extra steps', () => assert.throws(() => draft(['甲','乙','丙']), TypeError));
test('retain original order', () => assert.deepEqual(draft(['复核','存档']).nodes, ['复核','存档']));
test('reject invalid label', () => assert.throws(() => draft(['甲',1]), TypeError));
"""


def prepare(lab):
    shutil.copytree(ROOT / "examples/canvas", lab.code)
    app = lab.code / "app.js"
    original = app.read_text()
    first = "draft(['登记', '复核'])"
    check(original.count(first) == 1, "expected a single configure action")
    # A second edit now visibly reverses the order. Only an explicit save should persist it.
    original = original.replace(first, "draft(current ? ['复核', '登记'] : ['登记', '复核'])")
    marker = "localStorage.setItem(storageKey, JSON.stringify(current));"
    check(original.count(marker) == 1, "expected canvas application")
    app.write_text(original.replace(marker, "// persistence missing"))
    with (lab.code / "flow.test.cjs").open("a") as stream:
        stream.write(MORE_TESTS)
    plan = read(ROOT / "examples/canvas-plan.json")
    intent = enable(read(ROOT / "examples/canvas-intent.json"))
    intent["limits"].update(workers=1, dispatches=24)
    records, quality = plan["records"], plan["quality"]
    story, task, probe = records["story"][0], records["task"][0], quality["probes"][0]
    records.update(story=[], task=[])
    quality["probes"] = []
    for n, (_, _, title) in enumerate(PROBES, 1):
        ac = dict(story["criteria"][0], id=f"AC-{n}", expected=title + "，核对版本及步骤顺序")
        records["story"].append(dict(story, id=f"STORY-{n}", title=title, criteria=[ac]))
    records["sprint"][0]["stories"] = [s["id"] for s in records["story"]]
    recipe = read(lab.code / "acceptance.json")
    checks = recipe["journeys"][0]["steps"]
    before = checks[:next(i for i, row in enumerate(checks) if row.get("click") == "#open")]
    check(before[-1]["equals"] == "草稿已保存", "missing success message")
    after = [dict(expect="#status", equals="已读取 v1 · 登记 → 复核"), *checks[-3:]]
    edit, again, load = (dict(click="#" + k) for k in ("configure", "save", "open"))
    refresh, reopen = dict(reload="page"), dict(reopen="entry")
    changed = [edit, before[3], dict(expect="#path span:first-child", equals="复核"),
               dict(expect="#path span:last-child", equals="登记")]
    # Each journey has a different operation history and independently observable checkpoints.
    routes = [
        [refresh],
        [*after[1:], reopen],
        [load, after[0], load],
        [*changed[:3], load],
        [again, before[-1], refresh],
        [again, before[-1], reopen, after[0], load],
        [*changed, refresh],
        [*changed, reopen, after[0], refresh],
    ]
    blank = recipe["journeys"][1]["steps"]
    flows = [before + steps + after for steps in routes]
    flows.extend([blank, [*before[:4], load, before[0], again, blank[-1]]])
    recipe["journeys"] = []
    intent.update(cases=[], slices=[])
    for number, steps in enumerate(flows, 1):
        n = (number + 1) // 2 if number <= 8 else (1 if number == 9 else 4)
        pos, neg, title = PROBES[n - 1]
        subject, ac, key = f"TASK-{number}", f"AC-{n}", f"journey-{number}"
        if number == 9:
            title = "空白流程不可保存"
        if number == 10:
            title = "未保存的编辑不可恢复"
        records["task"].append(dict(task, id=subject, story=f"STORY-{n}", ac=[ac], title=title + f" · {key}"))
        quality["probes"].append(dict(probe, task=subject, ac=ac, positive=pos, negative=neg))
        recipe["journeys"].append(dict(id=key, query={}, steps=steps))
        intent["cases"].append(dict(id=f"CASE-{number}", task=subject, ac=ac, given="空白画布",
                                    when=title, then=(after[0] if number <= 8 else steps[-1])["equals"],
                                    driver="browser",
                                    entry="acceptance.json", journey=key))
        intent["slices"].append(dict(task=subject, paths=["app.js" if number <= 8 else "flow.js"],
                                     resources=[], depends=[]))
    intent["frames"][2]["also"] = [f"CASE-{n}" for n in range(2, 9)]
    intent["frames"][3].update(case="CASE-9", also=["CASE-10"])
    save(lab.code / "acceptance.json", recipe)
    lab.bootstrap(plan)
    save(lab.root / "intent.json", intent)
    lab.version = lab.call("align", "preview", "--file", "intent.json")["version"]
    lab.call("align", "draft", "--file", "intent.json", "--confirm", lab.version, "--actor", "designer")
    lab.freeze()
    lab.event("start", mode="delegated")
    client = Client(lambda *a, code=0: lab.call(*a, expected=code), lab.version)
    job, packet = client.receive("plan", "design-check")
    check(len(packet["positive_negative"]) == 10, "incomplete preparation")
    client.send("complete", job, binding=packet["binding"], result="PASS",
                finding="Four Story criteria, eight restore paths and two negative paths")
    return original, client


def exercise(lab, args):
    original, client = prepare(lab)
    pw, cache = map(str, (args.playwright_source.resolve(), args.browser_cache.resolve()))
    journeys = read(lab.code / "acceptance.json")["journeys"]
    restore_at = {r["id"]: next(i for i, s in enumerate(r["steps"]) if s.get("equals", "").startswith("已读取 v1"))
                  for r in journeys[:8]}
    results = []
    for attempt, count in [(1, 10), (2, 8)]:
        fixed = attempt == 2
        tasks = [f"TASK-{n}" for n in range(1, count + 1)]
        offered = client.inbox()["outbox"]
        check({o["task"] for o in offered} == set(tasks), "wrong task scope or lost repair")
        for key in tasks:
            job, packet = client.receive("implementation", f"attempt-{attempt}-{key}", task=key)
            if fixed and key == "TASK-1":
                worker = lab.ws / packet["checkout"]
                check(lab.ws / ".awp-local/workers" in worker.resolve().parents and
                      packet["paths"] == ["app.js"], "unexpected fix scope")
                (worker / "app.js").write_text(original)
                lab.commit(worker, "persist the draft")
                (lab.code / "app.js").write_text(original)
                lab.commit(lab.code, "integrate the persistence fix")
            head = lab.git(lab.code, "rev-parse", "HEAD")
            if key == tasks[-1]:
                assurance = lab.call("assure", "--playwright", pw, "--browser-cache", cache)
                check(assurance["qualified"] and len(assurance["methods"]) == 10, "missing self-test")
            ack = client.submit(job, head, task=key)
        key = ack["candidate"]
        before = lab.call("board", "--check", expected=1)["delivery_board"]
        check(before["valid_ac"] == 0 and before["candidate"] == key and
              {c["status"] for c in before["cases"]} == {"not_run"}, "inherited observations")
        qa, _ = client.receive("qa", f"qa-{attempt}", candidate=key)
        client.send("check", qa, playwright=pw, browser_cache=cache)
        delivery = lab.call("delivery", "--check", expected=int(not fixed))
        board = lab.call("board", "--check", expected=int(not fixed))
        view = board["delivery_board"]
        green = sum(t["fixture"] == "PASS" for t in board["work"])
        check(green == 10 and board["engineering_qualified"] and delivery["engineering"] == "PASS", "engineering")
        check(board["qualified"] == delivery["qualified"] == fixed and view["observed_candidate"] == key and
              view["total_ac"] == 4 and view["valid_ac"] == (4 if fixed else 0), "business gate")
        check(all(r["status"] == ("valid" if fixed else "fail") for r in view["criteria"]) and
              view["stages"]["owner_accepted"] == view["stages"]["released"] == "NOT_RUN", "incorrect milestones")
        states = Counter(c["status"] for c in view["cases"])
        check(states == ({"valid": 10} if fixed else {"fail": 8, "stale": 2}), "cross-candidate credit")
        raw = lab.ws / "Project-Evidence/raw" / (delivery["observation"] + ".json")
        payload = read(raw)
        browser = payload["browser"]["code"]
        failed = {(e["id"], e["width"], e["index"]) for e in browser["errors"]}
        expected = set() if fixed else {(k, w, step) for k, step in restore_at.items() for w in (390, 1440)}
        check(sha(raw) == delivery["observation"] and payload["candidate"] == key and
              len(browser["observations"]) == 20 and len(browser["errors"]) == len(expected)
              and failed == expected and all(e.get("observed") == "尚未配置" and e["reason"] == "assertion mismatch"
                                             for e in browser["errors"]),
              "unexpected browser failure")
        results.append(dict(head=head, candidate=key, valid_ac=view["valid_ac"], criteria=view["criteria"],
                            engineering_tasks_passed=green, tasks_submitted=tasks, cases=dict(states),
                            errors=len(failed), restore_at=restore_at, phase=delivery["phase"], qualified=delivery["qualified"],
                            raw=delivery["observation"], receipt=delivery["evidence"], quality=payload["quality"],
                            duration_ms=payload["duration_ms"], browser=browser["browser"]))
        print(attempt, green, dict(states), view["valid_ac"], delivery["phase"], flush=True)
    check(results[0]["candidate"] != results[1]["candidate"], "no new candidate")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", choices=("source", "zip"), required=True)
    for name in ("ans-source", "playwright-source", "browser-cache"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    trial = sha(Path(__file__))
    root = fresh_dir("portfolio")
    print(root.relative_to(ROOT), flush=True)
    lab = Lab(root, args.entry, args.ans_source)
    rounds = exercise(lab, args)
    check(sha(Path(__file__)) == trial, "trial changed while running")
    save(root / "result.json", dict(entry=args.entry, rounds=rounds, trial_sha256=trial,
                                    scope="One synthetic canvas, serial tasks, offline Chromium", **lab.summary()))


if __name__ == "__main__":
    main()
