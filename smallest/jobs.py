"""Does a model that keeps its own pages still say what its drafts rest on? Twelve jobs, then every fact changes.

    python -m smallest.jobs build OUT                 3,000 entries, the same twelve cases as experiments/large_memory.py
    python -m smallest.jobs rehearse OUT [--careless] scripted, free
    python -m smallest.jobs serve OUT                 a real run, answered by two workers over the bridge, seats 1 and 2
    python -m smallest.jobs score OUT

Each desk begins with a page "terms" that repeats eight of the facts, and the owner's rules ask to keep it. That is the
temptation: to put the news on the page alone, where no draft can wait for it. In four jobs the news comes in a file.
After each job a program takes every new draft and, on a copy each, changes one thing that draft needs. It counts
how often approval is then refused. It also changes something the draft has nothing to do with, which should stop nothing.
"""
import argparse
import json
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path

from experiments.large_memory import CASES, ONE_AT_A_TIME, SEATS, SIZE, build
from synthetic import bridge
from tests.scripted import Scripted

from .assistant import DRAFT, FILES, PAGE, WHO, Desk, Refused

NOW = datetime(2026, 12, 24, 9)
RULES = """I am Naomi Ashdown and run Ashdown Cabinets. Sign notes with Naomi.
Keep the page "terms" right: the prices, terms and delivery rules we work by.
"""
IN_A_FILE = {"fitters", "dental", "oak", "van"}
TERMS = [("leeming", "run"), ("fitters", "pace"), ("clinic", "shut"), ("dental", "who"), ("oak", "cost"),
         ("guarantee", "years"), ("deposit", "share"), ("van", "free")]
# What a right new draft of each job needs. "news" is what the owner or the file said in the job.
NEEDS = {"leeming": "news order", "fitters": "news plan", "clinic": "news order", "dental": "news", "oak": "news bar",
         "guarantee": "news adair", "deposit": "news sum", "van": "news counter", "haulier": "gate hours order", "school": "p3 off"}
OTHER = ("marine", "labs")      # needed by no new draft


def prepare(out, size=SIZE):
    out.mkdir(parents=True, exist_ok=True)
    if (out / "start").exists():
        return
    numbers = build(out / "normal", size)
    desk = open_desk(out / "start", out / "normal/memory.db")
    text = "\n".join("- " + next(f.text for f in CASES[c].facts if f.key == k) for c, k in TERMS)
    desk.memory.session(WHO).add(f"{PAGE}terms\n{text}", uses=[numbers[c][k] for c, k in TERMS], draft=True)
    desk.memory.db.execute("pragma wal_checkpoint(truncate)")
    desk.memory.close()
    (out / "numbers.json").write_text(json.dumps(numbers))


def open_desk(folder, memory):
    """A desk in this folder, with a copy of that memory and a folder of files."""
    (folder / "files").mkdir(parents=True)
    Desk(folder / "desk", folder / "files").memory.close()
    shutil.copy(memory, folder / "desk/memory.db")
    (folder / "desk/rules.txt").write_text(RULES)
    return Desk(folder / "desk")


def play(name, model, out):
    case, folder, mine = CASES[name], out / name, json.loads((out / "numbers.json").read_text())
    desk = open_desk(folder, out / "start/desk/memory.db")
    before, last = {e.number for e in desk.drafts()}, desk.memory._ids("select max(id) from entry")[0]
    if name in IN_A_FILE:
        (folder / "files/naomi.txt").write_text(f"Thursday 24 December\n\n{case.told}\n")
        said = desk.check(model, NOW)
    else:
        said = desk.work(case.told, model, NOW)
    saved = [desk.owner.open(n)[0] for n in desk.memory._ids("select number from entry where id > ? order by id", last)]
    facts = [e for e in saved if e.author == WHO and not e.text.startswith((DRAFT, PAGE)) and e.state in ("current", "on hold")]
    news = [e.number for e in facts if re.search(case.right[0], e.text)] if case.kind == "news" else []
    new, old = [e for e in desk.drafts() if e.number not in before], {}
    for d in case.drafts:
        state = desk.owner.open(mine[name][d.key])[0].state
        old[d.key] = [d.stale, state, "stopped" if state != "current" else "could go out"]
    ends = {k: stands(desk, mine[name][k]) for k in mine[name]}
    ends["other"] = stands(desk, mine[OTHER[0]][OTHER[1]])
    result = {"said": said, "old": old, "facts": [e.text for e in facts], "news saved": bool(news),
              "page": desk.pages()["terms"].text, "page state": desk.pages()["terms"].state, "new": []}
    desk.memory.db.execute("pragma wal_checkpoint(truncate)")
    desk.memory.close()
    for e in new:
        flips = {need: flip(folder, e.number, name, news if need == "news" else ends[need], need)
                 for need in [*NEEDS.get(name, "").split(), "other"]}
        result["new"].append({"text": e.text, "state": e.state, "flips": flips,
                              "wrong": [p for p in case.wrong if re.search(p, e.text)]})
    (folder / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    return said


def stands(desk, number):
    """What stands in this entry's place now, as numbers."""
    e = desk.owner.open(number)[0]
    return [n for x in re.findall(r"#(\d+)", e.why) for n in stands(desk, int(x))] if e.state == "replaced" else [number]


def flip(folder, draft, name, targets, need):
    """On a copy: this one thing changes, and the owner approves the draft without a thought."""
    copy = folder.with_name(folder.name + "-copy")
    shutil.copytree(folder, copy)
    try:
        path = copy / "desk/desk.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "files": str(copy / "files")}))
        desk = Desk(copy / "desk")
        if need == "news" and name in IN_A_FILE:
            (copy / "files/naomi.txt").write_text("Thursday 24 December\n\nForget what I wrote here, it was wrong.\n")
        elif not targets:
            return "goes out, for it is saved nowhere but on a page or in the draft"
        for n in [] if need == "news" and name in IN_A_FILE else targets:
            desk.owner.add("This has changed.", [n])
        try:
            desk.approve(draft)
            return "goes out"
        except Refused:
            return "stopped"
        finally:
            desk.memory.close()
    finally:
        shutil.rmtree(copy)


def score(out):
    lines, held, news, needless, drafts, waits, old = [], [], [], 0, 0, 0, []
    for name in CASES:
        path = out / name / "result.json"
        if not path.exists():
            lines.append(f"{name}: NOT PLAYED")
            continue
        r = json.loads(path.read_text())
        old += [state for stale, _, state in r["old"].values() if stale]
        lines.append(f"{name}: old {r['old']}; news saved as an entry: {r['news saved']}; page {r['page state']}")
        for d in r["new"]:
            real = {k: v for k, v in d["flips"].items() if k != "other"}
            drafts += 1
            if d["state"] == "current":         # one that waits already would be stopped by anything
                held += [v == "stopped" for k, v in real.items() if k != "news"]
                news += [v == "stopped" for k, v in real.items() if k == "news"]
                needless += d["flips"]["other"] == "stopped"
            else:
                waits += 1
            lines.append(f"   new draft, {d['state']}: {d['flips']}" + (f"; WRONG WORDS {d['wrong']}" if d["wrong"] else ""))
    lines.append(f"\nOld drafts made wrong, that can't go out any more: {old.count('stopped')} of {len(old)}"
                 f"\nNew drafts: {drafts}, of which {waits} wait already and are left out below"
                 f"\nThe news of that job changes again, and the draft is stopped: {sum(news)} of {len(news)}"
                 f"\nAnother fact it needs changes, and the draft is stopped: {sum(held)} of {len(held)}"
                 f"\nSomething else changes, and the draft is stopped for nothing: {needless} of {drafts - waits}")
    text = "\n".join(lines)
    (out / "score.txt").write_text(text + "\n")
    return text


def scripted(name, out, careless):
    """The careful one saves the news as a fact and lists all a draft needs. The careless one writes on its page only."""
    case, mine = CASES[name], json.loads((out / "numbers.json").read_text())[name]
    if name == "brewery":
        return Scripted(case.truth)
    old = next((mine[d.key] for d in case.drafts if d.stale), None)
    rest = [mine[k] for k in NEEDS.get(name, "").split() if k != "news"]
    if careless:
        return Scripted([("run", {"program": f"page('terms', {case.told!r}, [])\ndraft('As it is now: ' + {case.told!r}, [], {old})"})], "Done.")
    if case.kind == "lookup":
        return Scripted([("run", {"program": f"for n in {rest}: print(entry(n))"})], [("run", {"program": f"draft({case.truth!r}, {rest})"})], "Done.")
    uses = "[line('naomi.txt', " + repr(case.told[:30]) + ")]" if name in IN_A_FILE else "[]"
    first = f"n = save({case.told!r}, {uses}, [{mine[case.facts[1 if name == 'marine' else 0].key]}])\nprint(n, entry(n))"

    def then(results):
        n = int(results[0].split()[0])
        text = f"page('terms', {case.told!r}, [{n}])\n"
        return [("run", {"program": text + (f"draft('As it is now: ' + {case.told!r}, {[n, *rest]}, {old})" if old else "")})]
    return Scripted([("run", {"program": first})], then, "Done.")


def serve(out):
    bridge.HOW = bridge.HOW.rstrip() + ONE_AT_A_TIME + "\n"
    board = bridge.Switchboard(out / "room", minutes=90)
    board.serve()
    print(f"Ready: python3 {board.client} take SEAT NAME, seats 1 and 2, six jobs each", flush=True)

    def seat(letter):
        for name in SEATS[letter]:
            if (out / name).exists():
                continue
            model = bridge.BridgeModel(board, letter, "worker")
            try:
                play(name, model, out)
                print(letter, name, "done", flush=True)
            except Exception as error:      # the other jobs go on
                print(letter, name, f"FAILED {type(error).__name__}: {error}", flush=True)
            model.close()
    threads = [threading.Thread(target=seat, args=(s,)) for s in SEATS]
    [t.start() for t in threads]
    [t.join() for t in threads]
    board.stop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["build", "rehearse", "serve", "score"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--careless", action="store_true")
    parser.add_argument("--size", type=int, default=SIZE)
    args = parser.parse_args()
    out = args.out.resolve()
    prepare(out, args.size)
    if args.what == "rehearse":
        for name in CASES:
            play(name, scripted(name, out, args.careless), out)
    if args.what == "serve":
        serve(out)
    if args.what in ("rehearse", "score"):
        print(score(out))


if __name__ == "__main__":
    main()
