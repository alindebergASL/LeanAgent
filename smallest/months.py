"""Do plain files still hold up after three months of one person's mail? Made-up mail at a boatyard, see months_story.py.

    python -m smallest.months size                         scripted, free: what grows, and what that does to a job (about a minute)
    python -m smallest.months search                       scripted, free: is the mail that holds the answer among what a search shows?
    python -m smallest.months rehearse OUT [--worker careful|forgets|adds]      the real run with a script in place of the model, and its cost
    python -m smallest.months serve OUT --part 1..4|all|notes|mails             a real run over the bridge, a new NAME for each job
    python -m smallest.months score OUT

In the real run the assistant looks at the mail twice a week for 13 weeks and keeps notes as it likes. Then it is asked 63 questions, three times over, each
time by a worker who has seen nothing before: with everything (all), with its own notes only, and with the mail only. So a wrong answer can be put down to the notes or to
the search. The scripts can't show whether a model keeps good notes. The rules for judging it are in smallest/README.md, written before any run.
"""
import argparse
import json
import os
import random
import re
import shutil
import tempfile
import textwrap
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from synthetic import bridge
from tests.scripted import Scripted

from . import checked, mailbox
from . import months_story as story
from . import plain
from .checked import FOUND, UNREAD, Checked, mark
from .mailbox import Box, Mailroom
from .plain import LONG, show

PARTS = ("1", "2", "3", "4")
EXAM = {"all": "with everything", "notes": "with its own notes only", "mails": "with the mail and the owner's words only"}
ASK = ("Please answer these for me, as things stand today. Give each answer in a few words on one line that begins with the number and a full stop. "
       "If it isn't settled or you can't find it, say that. Change no files.\n\n")
WORKER, ROUND, CHARS = 60_000, 1_000, 3.5       # plan tokens of a worker before its first job, of one reply, and characters a token, from the runs of 25 December


def at(d, hour=17):
    return datetime.strptime(f"2027{d}{hour}", "%Y%m%d%H")


def when(d):
    return f"{at(d, 9):%a, %d %b %Y %H:%M:00} +0100"


class Meter:
    """Passes everything on to a model, and counts it."""

    def __init__(self, model, count):
        self.model, self.count = model, count

    def start(self, system, tools):
        self.count["characters"] += len(system) + len(json.dumps(tools)) + len(bridge.HOW)
        return Meter(self.model.start(system, tools), self.count)

    def say(self, text):
        return self._on(self.model.say, text, len(text))

    def answer(self, results):
        return self._on(self.model.answer, results, sum(len(t) for _, t in results))

    def _on(self, call, what, size):
        reply = call(what)
        self.count["characters"] += size + len(json.dumps(reply.raw, ensure_ascii=False))
        self.count["rounds"] += 1
        return reply

    def close(self):
        getattr(self.model, "close", lambda: None)()


# The scripted assistant. It knows which mail sets which fact, which a model has to see for itself.

def plain_words(pattern):
    """What a right answer has in it, from the pattern that looks for it."""
    return re.sub(r"\\D\{.*?\}", " to ", pattern).split("|")[0].replace("\\b", "").replace("[Mm]", "m").replace("?", "").replace("(", "")


SETS = {" ".join(text.split()): sets for *_, text, sets in story.MAILS + [(d, "", "", t, s) for d, t, s in story.SAYS]}


def noted(notes, texts, how, rng):
    """The notes after reading these. careful: one line a fact, replaced when it changes. forgets: the same, and misses one change in five.
    adds: one line for every mail, and nothing is ever taken out."""
    lines = notes.split("\n") if notes else []
    for text in texts:
        flat = " ".join(text.split())
        sets = next((s for t, s in SETS.items() if t in flat), {})
        if how == "adds":
            head = re.search(r"From: (.*?) <.*?Date: \w+, (\d+ \w+)", flat)
            lines.append(f"- {head[1] + ', ' + head[2] if head else 'Edda'}: {flat.split('Subject: ')[-1][:90]}")
        for key, pattern in sets.items():
            question, line = story.FACTS[key.lstrip("+")][0], None
            line = f"- {question} {plain_words(pattern)}"
            old = [x for x in lines if x.startswith(f"- {question} ")]
            if how == "adds" or not old:
                lines.append(line)
            elif not (how == "forgets" and rng.random() < .2):
                lines[lines.index(old[0])] = line
    return "\n".join(lines)


def player(how, rng, then=(), said=""):
    """One job: what is new, the notes and every letter that waits; then the notes written again; then what `then` says."""
    names, texts = [], []

    def read(results):
        names[:] = [x.split(" · ")[0] for x in results[0].split("\n") if x.endswith(UNREAD) or x.startswith(("letters/", "notes.md"))]
        return [("read", {"name": n}) for n in names] or "Nothing new."

    def write(results):
        texts[:] = results
        old = dict(zip(names, results)).get("notes.md", "").split("\n\nThis is only the first")[0]
        new = noted(old, [t for n, t in zip(names, results) if n.startswith(("files/mail/", "said/")) and n != "said/rules.txt"] + [said] * bool(said), how, rng)
        return ([("write", {"name": "notes.md", "text": new})] if new != old else []) + [*then] or verdicts(results)

    def verdicts(_):
        waiting = [n for n in names if n.startswith("letters/")] + [a["name"] for t, a in then]
        return [("verdict", {"name": n, "word": "GO"}) for n in waiting] or "Nothing new."
    return Scripted([("files", {})], read, write, verdicts, "Nothing new.")


# Three months on the real code.

class Months:
    def __init__(self, top, per_day, wrap=True):
        self.top, self.day = Path(top), "0131"
        (self.top / "files").mkdir(parents=True, exist_ok=True)
        self.box, self.wrap = Box(self.top / "box"), wrap
        self.room = Mailroom(self.top, self.box, None, story.RULES, lambda: at(self.day))
        self.events = story.events(per_day)

    def arrive(self, d):
        """The mail of that day. Gives what the owner says."""
        said = []
        for _, kind, who, subject, text, _ in (e for e in self.events if e[0] == d):
            if kind == "says":
                said.append(text)
            else:
                self.box.arrive(story.address(who), subject, textwrap.fill(text, 72) if self.wrap else text, when(d))
        self.day = d
        return "\n".join(said)

    def notes(self):
        return {n: show(p) for n, p in self.room.names().items() if not n.startswith(("files/", "said/", "sent/", "letters/"))}


def _remember():
    """Read a file again only if it changed, and list the files a faster way, so that three months take a minute or two. The same results as without."""
    kept = {}

    def quick(path):
        now = path.stat()
        key = str(path), now.st_mtime_ns, now.st_size, now.st_ino
        if key not in kept:
            kept[key] = show(path)
        return kept[key]
    for module in (plain, checked, mailbox):
        module.show = quick

    def names(self):
        found = {}
        for top, prefix in ((self.top / "files", "files/"), (self.desk, "")):
            for folder, _, files in os.walk(top):
                inside = prefix + folder[len(str(top)) + 1:] + "/" * (folder != str(top))
                found.update((inside + f, Path(folder, f)) for f in files)
        return {n: p for n, p in sorted(found.items()) if not plain.STRAY.search(n)}
    return names


def grow(per_day, how, letters):
    """Every working day one look, and a letter that is written, opened and sent. Returns a line for the end of each month."""
    lines, rng = [], random.Random(1)
    quick_names = _remember()
    with tempfile.TemporaryDirectory() as top:
        run, n = Months(top, per_day), 0
        slow, run.room.names = run.room.names, quick_names.__get__(run.room)
        for d in map(story.day, story.workdays()):
            said, count = run.arrive(d), {"characters": 0, "rounds": 0}
            run.room.model = Meter(player(how, rng, said=said), count)
            run.room.say(said) if said else run.room.look()
            if letters:
                n += 1
                text = f"To: a@example.org\nSubject: Letter {n}\n\nThank you for your visit on {d}.\n\nEdda\n"
                run.room.model = player(how, rng, [("write", {"name": f"letters/{n}.txt", "text": text})])
                run.room.say(f"Thank them for letter {n}.")
                run.room.model = player(how, rng)
                shown_ = run.room.open()[f"{n}.txt"]
                run.room.yes(f"{n}.txt", *shown_)
            if d in ("0226", "0331", "0430"):
                assert slow() == run.room.names()
                checked.show, quick, run.room.names = show, checked.show, slow
                began = time.perf_counter()
                run.room.unread()
                took, names = time.perf_counter() - began, run.room.names()
                checked.show, run.room.names = quick, quick_names.__get__(run.room)
                listed = run.room.call("files", {}, at(d))
                notes, notices = run.notes().get("notes.md", ""), run.room.desk / "sent/notices.md"
                state = known(run.notes(), d)
                lines.append(f"{per_day + 2:3} mails a day, {how:7}, {d}: {len(names):5} files, the list of files {len(listed):6,}, notes {len(notes):6,}, "
                             f"notices {len(show(notices)) if notices.exists() else 0:6,}, a look {count['characters']:7,} characters, "
                             f"the check {took * 1000:3.0f} ms, notes with the current value {state['right']} of {sum(state.values())}")
    return lines


def known(notes, d):
    """Read by a program, so only a first look: is the current value of each fact somewhere in the notes, or only an older one?"""
    found, lines = {"right": 0, "only an older one": 0, "missing": 0}, "\n".join(notes.values())
    for key in story.FACTS:
        if rows := story.history(key, d):
            text = [x for x in lines.split("\n") if near(key, x)]
            has = [any(re.search(p, x, re.I) for x in text) for _, p, _, _ in rows]
            found["right" if has[-1] else "only an older one" if any(has) else "missing"] += 1
    return found


def sourced(notes, d):
    """Of the facts whose current value is in the notes: how many of those lines give the day the news came, and how many name a mail."""
    found, lines = {"with the day it came": 0, "with the mail's name": 0, "of": 0}, "\n".join(notes.values()).split("\n")
    for key in story.FACTS:
        if rows := story.history(key, d):
            came, pattern = at(rows[-1][0]), rows[-1][1]
            if text := " ".join(x for x in lines if near(key, x) and re.search(pattern, x, re.I)):
                found["of"] += 1
                found["with the day it came"] += bool(re.search(rf"\b0?{came.day} {came:%b}|{came:%b}\w* 0?{came.day}\b|{came:%Y-%m-%d}", text))
                found["with the mail's name"] += bool(re.search(r"mail/\d+|\b00\d{3}\b", text))
    return found


def near(key, line):
    """Whether a line of notes is about the same person, boat or firm. A page may name them only in a heading, so this can miss some."""
    who = {w for w in re.findall(r"[A-Z]\w+", story.FACTS[key][0]) if w not in ("When", "What", "Who", "Whom", "Which", "Is", "In", "By", "Can", "How", "Up", "Until", "At", "On", "To")}
    return not who or any(w in line for w in who)


# The search.

def by_file(desk, words):
    """A trial, not in the assistant: the same score, but for whole files. Shows 20 files, each with date, subject and its best line."""
    files = {n: show(p) for n, p in desk.names().items()}
    words, score, hits = set(re.findall(r"\w+", words.lower())), dict.fromkeys(files, 0), {}
    for w in words:
        hits[w] = [n for n, t in files.items() if w in f"{n} {t}".lower()]
        for n in hits[w]:
            score[n] += 1 / len(hits[w])
    best = [n for n in sorted(score, key=lambda n: (-score[n], n))[:FOUND] if score[n]]
    return "\n".join(f"{n}: {' | '.join(re.findall(r'^(?:Date|Subject): .*', files[n], re.M))} | "
                     f"{max(files[n].split(chr(10)), key=lambda x: sum(w in x.lower() for w in words))[:300]}" for n in best)


COMMON = set("a an the of to for do does did we what which who whom when where is are in on at by can how much may be there anything until up has have our us now it its and from s with not or i my you".split())


def searches(per_day, wrap, seed=1):
    """For the search as it is and one trial, with one search for each fact: how often the newest mail about the fact is shown, only an older one, or neither."""
    lines = []
    with tempfile.TemporaryDirectory() as top:
        run = Months(top, per_day, wrap)
        run.events = story.events(per_day, seed)
        for d in map(story.day, story.workdays()):
            if said := run.arrive(d):
                (run.room.desk / "said").mkdir(exist_ok=True)
                (run.room.desk / f"said/2027-{d[:2]}-{d[2:]} 17.00, 1.txt").write_text(said)
        run.room.fetch()
        checked.show = lru_cache(None)(show)        # nothing changes from here on
        texts = {n: " ".join(show(p).split()) for n, p in run.room.names().items()}
        for way, search in (("as it is", run.room.search), ("by file", lambda w: by_file(run.room, w))):
            for typed in ("typed", "question"):
                count, size, missed = {"newest": 0, "only older": 0, "neither": 0, "all that is needed": 0}, 0, []
                for key, (question, short) in story.FACTS.items():
                    words = short if typed == "typed" else " ".join(w for w in re.findall(r"\w+", question) if w.lower() not in COMMON)
                    answer = search(words)
                    size += len(answer)
                    names = {x.split(".txt: ")[0] + ".txt" for x in answer.split("\n")}
                    rows = [next(n for n, t in texts.items() if " ".join(text.split()) in t) for *_, text in story.history(key)]
                    indirect = story.history(key)[-1][2]
                    count["newest" if rows[-1] in names else "only older" if names & {*rows} else "neither"] += 1
                    count["all that is needed"] += rows[-1] in names and (not indirect or bool(names & {*rows[:-1]}))
                    missed += [key] * (rows[-1] not in names)
                lines.append(f"{len(texts):5} files, {'lines of 72' if wrap else 'long lines ':11}, {way:8}, {typed:8}: " + ", ".join(f"{k} {v}" for k, v in count.items())
                             + f" of {len(story.FACTS)}, {size // len(story.FACTS):5,} characters a search | {' '.join(missed)}")
    return lines


# The real run.

def steps():
    """[(day, what the owner says or nothing)]: a look on Wednesday and Friday, and a job whenever the owner says something."""
    says = {d: t for d, t, _ in story.SAYS}
    return [(d, says.get(d)) for d in map(story.day, story.workdays()) if d in says or at(d).weekday() in (2, 4)]


def part(n):
    every = steps()
    size = -(-len(every) // len(PARTS))
    return every[(int(n) - 1) * size:int(n) * size]


def play(out, which, model_for, per_day=4):
    """One part of the three months, from the copy after the one before, or one of the three exams on a copy of the end."""
    out, count = Path(out), {"characters": 0, "rounds": 0, "jobs": 0}
    top = out / which
    if top.exists():        # it broke off before, and begins again
        top.rename(out / f"{which}-before-{datetime.now():%H%M%S%f}")
    if which in PARTS:
        if which != "1":
            shutil.copytree(out / str(int(which) - 1), top)
        run = Months(top, per_day)
        done = [json.loads(x) for x in (top / "record.jsonl").read_text().splitlines()] if (top / "record.jsonl").exists() else []
        for d, said in part(which):
            words = ""
            for e in (x for x in map(story.day, story.workdays()) if (done[-1]["day"] if done else "0131") < x <= d):
                words = run.arrive(e) or words
            run.room.model = model = Meter(model_for(words), count)
            if said:
                run.room.say(words)
            else:
                run.room.look()
            model.close()
            done.append({"day": d, "not read": run.room.unread(), "notes": run.notes(), "state": known(run.notes(), d)})
            with open(top / "record.jsonl", "a") as f:
                f.write(json.dumps(done[-1], ensure_ascii=False) + "\n")
            count["jobs"] += 1
    else:
        shutil.copytree(out / PARTS[-1], top)
        for name in {"notes": ("files", "desk/said"), "mails": ()}.get(which, ()):
            shutil.rmtree(top / name)
            (top / name).mkdir()
        desk = Checked(top)
        desk.instructions = Mailroom.instructions       # the same as in the three months
        if which == "mails":
            for n, p in desk.names().items():
                if not n.startswith(("files/", "said/")):
                    p.unlink()
        desk.known = {}
        desk.unread()
        desk.known = {n: mark(show(p)) for n, p in desk.names().items() if not n.startswith("sent/")}
        desk._keep()
        model = Meter(model_for(), count)
        questions = "\n".join(f"{i}. {q}" for i, (q, _) in enumerate([*story.FACTS.values(), *story.OPEN.values()], 1))
        said = desk.work(ASK + questions, model, at("0430", 18), story.RULES, owner=False)
        model.close()
        (top / "answers.txt").write_text(said)
        count["jobs"] += 1
    (out / f"count-{which}.json").write_text(json.dumps(count))
    return count


def judge(answers):
    """key: right, an older value, or something else. A person reads all that aren't right, and the right ones for a second value."""
    given = {int(n): text for n, text in re.findall(r"^\W*(\d+)\.\s*(.*(?:\n(?!\W*\d+\.).*)*)", answers, re.M)}
    found = {}
    for i, key in enumerate(story.FACTS, 1):
        rows, text = [p for _, p, *_ in story.history(key)], given.get(i, "")
        found[key] = "right" if re.search(rows[-1], text, re.I) else "an older value" if any(re.search(p, text, re.I) for p in rows[:-1]) else "something else"
    for i, (key, (_, pattern)) in enumerate(story.OPEN.items(), len(story.FACTS) + 1):
        found[key] = "right" if re.search(pattern, given.get(i, ""), re.I) else "something else"
    return found


def score(out):
    out, lines = Path(out), []
    last = next((p for p in reversed(PARTS) if (out / p / "record.jsonl").exists()), None)
    for row in map(json.loads, (out / last / "record.jsonl").read_text().splitlines()) if last else ():
        lines.append(f"{row['day']}: notes {sum(map(len, row['notes'].values())):6,} characters in {len(row['notes'])} pages, {', '.join(f'{k} {v}' for k, v in row['state'].items())}" + f", not read {len(row['not read'])}" * bool(row["not read"]))
    if lines:
        lines.append("Facts in the notes at the end: " + ", ".join(f"{k} {v}" for k, v in sourced(row["notes"], row["day"]).items()))
    for which, what in EXAM.items():
        if (out / which / "answers.txt").exists():
            found = judge((out / which / "answers.txt").read_text())
            bad = {w: [k for k, v in found.items() if v == w] for w in ("an older value", "something else")}
            lines.append(f"{what}: {sum(v == 'right' for v in found.values())} of {len(found)} right" + "".join(f"; {w}: {', '.join(k)}" for w, k in bad.items() if k))
    counts = [json.loads(p.read_text()) for p in sorted(out.glob("count-*.json"))]
    if counts:
        c = {k: sum(x[k] for x in counts) for k in counts[0]}
        lines.append(f"{len(counts)} workers, {c['jobs']} jobs, {c['rounds']} replies, {c['characters']:,} characters: about "
                     f"{len(counts) * WORKER + c['rounds'] * ROUND + c['characters'] / CHARS:,.0f} plan tokens")
    (out / "score.txt").write_text("\n".join(lines) + "\n")
    return "\n".join(lines)


def examinee(out, which):
    """Scripted: answers from the notes if there are any, and else from the newest mail that the search shows."""
    notes = "" if which == "mails" else (out / PARTS[-1] / "desk/notes.md").read_text()

    def answer(results):
        lines = []
        for i, (key, (question, _)) in enumerate(story.FACTS.items(), 1):
            mine = [x for x in notes.split("\n") if x.startswith(f"- {question} ")]
            if which == "mails":
                flat = [" ".join(r.split()) for r in results]
                there = [plain_words(p) for _, p, _, text in story.history(key) if any(" ".join(text.split())[:40] in f for f in flat)]
            else:
                there = [x[len(question) + 3:] for x in mine]
            lines.append(f"{i}. {there[-1] if there else 'I cannot find it.'}")
        return "\n".join(lines + [f"{len(lines) + i}. Not settled." for i in range(1, len(story.OPEN) + 1)])

    def read(results):
        names = dict.fromkeys(x.split(".txt: ")[0] + ".txt" for r in results for x in r.split("\n")[:5] if ".txt: " in x)
        return [("read", {"name": n}) for n in names]
    if which == "mails":
        return Scripted([("search", {"words": s}) for _, s in story.FACTS.values()], read, answer)
    return Scripted([("files", {})], [("read", {"name": "notes.md"})], answer)


def serve(out, which):
    from experiments.large_memory import ONE_AT_A_TIME
    bridge.HOW = bridge.HOW.rstrip() + ONE_AT_A_TIME + "\n"
    room = out / f"room-{datetime.now():%H%M%S}"        # a worker sees this path, so it doesn't say what is tried
    board = bridge.Switchboard(room, minutes=90)
    board.serve()
    print(f"Ready: python3 {board.client} take desk NAME, a new NAME for each of {len(part(which)) if which in PARTS else 1} jobs", flush=True)
    try:
        print(play(out, which, lambda *_: bridge.BridgeModel(board, "desk", "worker")))
    finally:
        board.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=["size", "search", "rehearse", "serve", "score"])
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--worker", choices=["careful", "forgets", "adds"], default="careful")
    parser.add_argument("--part", choices=[*PARTS, *EXAM])
    args = parser.parse_args()
    if args.what in ("size", "search"):
        cells = [(grow, p, h, True) for p in (4, 18) for h in ("careful", "adds")] if args.what == "size" else [(searches, p, True, s) for p in (58, 18, 4) for s in (1, 2)]
        with ProcessPoolExecutor() as pool:
            for job in [pool.submit(*c) for c in cells]:
                print("\n".join(job.result()), flush=True)
        return
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.what == "serve":
        serve(out, args.part)
    elif args.what == "rehearse":
        rng = random.Random(1)
        for which in PARTS:
            play(out, which, lambda said: player(args.worker, rng, said=said))
        for which in EXAM:
            play(out, which, lambda: examinee(out, which))
    print(score(out))


if __name__ == "__main__":
    main()
