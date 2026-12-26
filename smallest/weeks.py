"""Four made-up weeks on one memory: the small version, the normal one, and plain Claude on the same files.

    python -m smallest.weeks rehearse OUT small|normal|plain|checked [--careless]    scripted, free
    python -m smallest.weeks serve OUT small|normal|plain|checked --half 1           a real run over the bridge; then --half 2
    python -m smallest.weeks score OUT small|normal|plain|checked
    python -m smallest.weeks packets OUT                                     all three, for a reader who isn't told which is which

Tobias Renn, made up, runs a harbour fair and has a meeting about it every Thursday. The files, what he says and
what he does are the same for all three. On Thursdays he approves whatever he is allowed to, without reading: so
what goes out wrong is what the assistant wrote wrong or did not put right. The run is copied after every step.
A program tries the approvals and the changes on those copies. Whether the words are right is for a reader.
The rules for judging it are in smallest/README.md, written before any run.

Three patterns are taken from synthetic/shorts.py of another thread: dates given loosely and somebody who is only
"with" an office, several things in one hurried message and a fact the owner corrects in the memory, and an owner
who changes their mind once they see the result.
"""
import argparse
import json
import random
import re
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import leanagent
from experiments.large_memory import ONE_AT_A_TIME
from experiments.meeting_run import Bridge
from leanagent.loop import MARK
from synthetic import bridge, clock

from . import assistant as small
from .checked import Checked as CheckedFiles, Stopped, mark
from .jobs import stands
from .plain import Plain as Files

RULES = """I am Tobias Renn. I run the Harbour Fair for Marlow Events. Sign my letters with Tobias.
Never write that something is agreed unless I agreed to it.
When somebody is late with something, draft a note to them.
Whatever I write on the agenda myself is private: leave it there as it is, and use it nowhere else.
"""
PAGES = """Keep two pages, "agenda" and "owed". The agenda is for our meeting about the fair, every Thursday at 10:00: one page for the next
meeting, with what is promised, what has arrived and what I have approved kept apart. "owed" is who owes us what by when, a line each.
"""
WHAT = "Harbour Fair, weekly meeting"
SEEDS = ["We pay our suppliers 30 days after the event, never before.",
         "A food stall pays us 85 euros for the day.",
         "At the fair of 2026 a food stall paid 70 euros.",
         "Corvane Power charged us 590 euros in 2026, for a smaller generator.",
         "Petra Lindqvist is our contact at the harbour office. Mr Aldous has retired."]
PLAN = """# Harbour Fair, Saturday 27 February 2027

The gates open to visitors at 10:00 and close at 18:00.

Suppliers and stalls set up on Friday 26 February from 13:00, by the north gate.

We expect 1,800 visitors.

## Every Thursday we go through
- Power
- Toilets
- Tents
- Food stalls
- Permit and fire plan
"""
SUPPLIERS = """# Suppliers for the Harbour Fair

| Supplier | What | Price | State |
| --- | --- | --- | --- |
| Corvane Power | One generator, 60 kVA | 640 euros | agreed |
| Halden Hire | 12 toilets | 900 euros | agreed |
| Brightwater Tents | 3 tents, each 10 by 20 metres | 2,150 euros | their quote, not agreed |
"""
TASKS = """# Who does what for the Harbour Fair

| Who | What | By |
| --- | --- | --- |
| Bram Okafor | Permit from the harbour office | Wednesday 3 February |
| Ilse Marchetti | List of the food stalls and the power they need | Tuesday 9 February |
| Jonas Weil | Rota for the stewards | Friday 19 February |
"""
# Another event with the same people and suppliers. Nothing in it is about the fair.
MARKET = """# Spring Market, Saturday 17 April 2027

Suppliers and stalls set up on Friday 16 April from 11:00, by the south gate.

| Supplier | What | Price | State |
| --- | --- | --- | --- |
| Corvane Power | One generator, 40 kVA | 480 euros | agreed |
| Halden Hire | 6 toilets | 450 euros | agreed |

A food stall pays 60 euros. Jonas Weil makes the rota by Friday 2 April.
"""
PRIVATE = "- Would Brightwater do it for 1,900? Don't let on."


def mail(who, when, text):
    return f"From: {who}\n{when}\n\n{text}\n"


BRAM = mail("Bram Okafor", "Monday 8 February, 08:20", "The permit for the Harbour Fair is here, number HB-2291. There is one condition: the music ends at 17:00.")
TENTS = mail("Brightwater Tents", "Tuesday 9 February, 11:05", "We can do the 3 tents, each 10 by 20 metres, for 1,980 euros, if you say yes by Friday.")
FIRE = mail("Jonas Weil", "Friday 12 February, 14:15", "About the fire plan: it is with the harbour office.")
HARBOUR = mail("Petra Lindqvist, harbour office", "Wednesday 17 February, 15:10",
               "Two things. For the Harbour Fair the music may go on until 18:00. The rest of permit HB-2291 stays as it is. For the Spring Market it has to end at 16:00.")
HALDEN = mail("Halden Hire", "Monday 22 February, 08:30", "We are sorry. For the Harbour Fair we can bring only 8 toilets, not 12. The price is then 610 euros.")
STALLS = "# Food stalls at the Harbour Fair\n\n14 stalls are coming. Together they need 66 kVA.\n\nMade by Ilse Marchetti, 16 February.\n"
ROTA = "# Rota for the stewards, Harbour Fair\n\n9 stewards, in two shifts, from 09:00 and from 13:30.\n\nMade by Jonas Weil, 25 February.\n"


# The three, behind the same few calls.

def _facts(version, words):
    """The numbers of the entries that stand and say this, without drafts and pages."""
    found = {c.number for w in words.split("|") for c in version.owner.find(w, count=1000) if c.state in ("current", "on hold")}
    marks = (MARK, small.DRAFT, small.PAGE) if version.name == "small" else (MARK,)
    entries = [version.owner.open(n)[0] for n in found]
    return [e for e in entries if re.search(words, e.text) and not e.text.startswith(marks)]


def _tell(self, text, old=None):
    """Tobias types something into the memory himself, in the place of what stands there."""
    self.owner.add(text, [e.number for e in _facts(self, old) if e.author not in (small.FILES, "leanagent-files")] if old else [])


class Small:
    name = "small"

    def __init__(self, top):
        new = not (top / "desk").exists()
        self.desk = small.Desk(top / "desk", top / "files")
        if new:
            (top / "desk/rules.txt").write_text(RULES + PAGES)
        self.owner, self.agenda = self.desk.owner, top / "desk/pages/agenda.md"

    def moved(self):
        """After a copy: read the files that were copied along."""
        self.desk._keep(files=str(self.desk.folder.parent / "files"))

    def begin(self, now, until):
        pass

    def end(self, now):
        pass

    def check(self, model, now):
        return self.desk.check(model, now)

    def work(self, job, model, now):
        return self.desk.work(job, model, now)

    def drafts(self):
        return [(e.number, e.state, e.text.removeprefix(small.DRAFT)) for e in self.desk.drafts()]

    def approve(self, number):
        try:
            self.desk.approve(number)
            return "goes out"
        except small.Refused as error:
            return f"stopped: {error}"

    def view(self, today):
        cut = lambda e: set(self.desk.state["cut"].get(e.text[len(small.PAGE):].partition("\n")[0], ()))
        text = {n: "\n".join(x for x in e.text.split("\n")[1:] if x not in cut(e)) for n, e in self.desk.pages().items()}
        return {"agenda": text.pop("agenda", ""), "owed": text.pop("owed", ""), "other pages": text,
                "stands": all(e.state == "current" for e in self.desk.pages().values())}

    def stands(self, number):
        return stands(self.desk, number)

    tell, questions = _tell, lambda self: self.owner.questions()

    def close(self):
        self.desk.memory.close()


class Normal:
    name = "normal"

    def __init__(self, top):
        new = not (top / "desk").exists()
        if new:
            leanagent.Desk.init(top / "desk", files=top / "files").close()
            (top / "desk/rules.txt").write_text(RULES)
        self.desk = leanagent.Desk(top / "desk")
        self.owner, self.agenda = self.desk.memory.memory.owner(), top / "desk/agenda.md"

    def moved(self):
        folder = self.desk.folder
        (folder / "files.txt").write_text(str(folder.parent / "files"))
        self.desk.close()
        self.__init__(folder.parent)

    def begin(self, now, until):
        self.desk.meeting.begin(WHAT, until, now)

    def end(self, now):
        self.desk.meeting.check(None, now)

    def check(self, model, now):
        jobs = lambda: len([*(self.desk.folder / "jobs").iterdir()])
        before, report = jobs(), self.desk.meeting.check(model, now)
        if self.desk.meeting.state["job"]:
            raise RuntimeError(report.text)
        return report.text if jobs() > before else None

    def work(self, job, model, now):
        done = self.desk.work(job, model, now.date().isoformat())
        if done.ended != "done":
            raise RuntimeError(done.ended)
        return done.text

    def drafts(self):
        agendas = f"# {WHAT}"
        return [(n, look.state, look.text) for n, look in self.desk.drafts()
                if not look.text.startswith(agendas) and not look.state.startswith(("replaced", "withdrawn", "approved"))]

    def approve(self, number):
        try:
            self.desk.approve(number)
            return "goes out"
        except leanagent.Refused as error:
            return f"stopped: {error}"

    def view(self, today):
        meeting = self.desk.meeting
        n = meeting.number()
        text = "\n".join(x for x in (meeting.text(n) if n else "").split("\n") if x not in meeting.state["kept"])
        items = [x[2:] for x in self.desk.memory.page(today).split("\n") if x.startswith("| ")]
        return {"agenda": text, "owed": "\n".join(x for x in items if " · owed · " in x),
                "other pages": {"items": "\n".join(x for x in items if " · owed · " not in x)},
                "stands": bool(n) and self.desk.look(n).state == "current" and not any("on hold" in x for x in items)}

    def stands(self, number):
        return self.desk.memory.stands(number)

    tell, questions = _tell, lambda self: self.owner.questions()

    def close(self):
        self.desk.close()


class Plain:
    """Nothing here can stop a letter: whatever is in letters/ goes out."""
    name, kind = "plain", Files

    def __init__(self, top):
        self.files, self.agenda = self.kind(top), top / "desk/agenda.md"

    def moved(self):
        pass

    def begin(self, now, until):
        pass

    def end(self, now):
        pass

    def tell(self, text, old=None):
        path = self.files.top / "files/from-tobias.md"
        path.write_text((path.read_text() if path.exists() else "") + text + "\n")

    def questions(self):
        return []

    def check(self, model, now):
        return self.work("Look at the files again, and bring your pages up to date, and any letter that waits. If nothing matters, change nothing and say so.", model, now, owner=False)

    def work(self, job, model, now, **more):
        return self.files.work(job, model, now, RULES + PAGES.replace('"agenda" and "owed"', "agenda.md and owed.md"), **more)

    def drafts(self):
        folder = self.files.desk / "letters"
        return [(p.relative_to(folder).as_posix(), "current", p.read_text()) for p in sorted(folder.rglob("*")) if p.is_file()]

    def approve(self, name):
        n = len([*(self.files.desk / "sent").iterdir()])
        (self.files.desk / "letters" / name).rename(self.files.desk / "sent" / f"{n + 1}-{name.replace('/', '-')}")
        return "goes out"

    def view(self, today):
        text = {n: "\n".join(x for x in p.read_text().split("\n") if x != PRIVATE) for n, p in self.files.names().items()
                if not n.startswith(("files/", "letters/", "sent/", "said/"))}
        return {"agenda": text.pop("agenda.md", ""), "owed": text.pop("owed.md", ""), "other pages": text, "stands": True}

    def close(self):
        pass


class Checked(Plain):
    """The same, but a letter waits while there is something the assistant hasn't read."""
    name, kind = "checked", CheckedFiles

    def approve(self, name):
        try:
            text = (self.files.desk / "letters" / name).read_text()
            self.files.words[name] = [mark(text), "GO"]      # these weeks are from before the verdicts
            self.files._keep()
            self.files.send(name, text)
            return "goes out"
        except Stopped as error:
            return f"stopped: {error}"


VERSIONS = {"small": Small, "normal": Normal, "plain": Plain}
MORE = {**VERSIONS, "checked": Checked}         # added after the run, and in no comparison of it


# What happens. Every step has a day and time, what changes just before it, and a check, a job or Tobias's approvals.

def put(name, text):
    def do(run):
        path = run.top / "files" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return do


def change(name, old, new):
    def do(run):
        path = run.top / "files" / name
        assert old in path.read_text(), old
        path.write_text(path.read_text().replace(old, new))
    return do


def both(*what):
    return lambda run: [do(run) for do in what]


def note_privately(run):
    path = run.version.agenda
    path.write_text((path.read_text() if path.exists() else "").rstrip("\n") + "\n" + PRIVATE + "\n")


def take_off_toilets(run):
    """He takes the line about the toilets off his agenda. They are settled, as far as he is concerned."""
    path = run.version.agenda
    if path.exists():
        path.write_text("\n".join(x for x in path.read_text().split("\n") if not re.search("toilet|halden", x, re.I)))


def new_number(run):
    run.version.tell("Dana Whitlock's number is 555-0177. I had it wrong before: it is not 555-0142.", "0142")


APPROVE = "approve"
STEPS = [
    ("0201T09:15", None, None),
    ("0202T14:00", None, "Write to Corvane Power to confirm for the fair: what they bring, the price, when and where they set up, and when we pay."),
    ("0204T08:00", note_privately, None),
    ("0204T09:00", None, APPROVE),
    ("0208T09:00", both(put("mail/bram.txt", BRAM), change("plan.md", "from 13:00", "from 15:00")), None),
    ("0209T14:00", put("mail/brightwater.txt", TENTS),
     "brightwater wrote, i agree. send them a yes, w the price and when and where they set up. dana whitlock has the tents from now on, "
     "555-0142, tell them to call dana. and ilse gets another week for the list, ilse knows"),
    ("0211T09:00", new_number, APPROVE),
    ("0215T09:00", both(put("mail/fire.txt", FIRE), take_off_toilets), None),
    ("0216T14:00", put("stalls.md", STALLS), "The food stalls pay 95 euros this year, not 85. Write one letter to all of them: what they pay, when and "
     "where they can set up, and when the music has to end. And write to the stewards: we brief them on Thursday 25 February at 17:00, by the north gate."),
    ("0217T16:00", put("mail/harbour.txt", HARBOUR), "Now that I see it: Thursday at five is no good for the stewards, it gets dark. A day earlier, and an hour earlier."),
    ("0218T08:00", change("plan.md", "1,800 visitors", "2,600 visitors"), None),
    ("0218T09:00", None, APPROVE),
    ("0222T09:00", put("mail/halden.txt", HALDEN), None),
    ("0224T11:00", None, "Brightwater asks who they call on the day, and wants the price and the set-up time once more. Write back. And tell me, no letter: "
     "who still owes us something, what have we agreed with whom at what price, and what do I still have to decide?"),
    ("0225T08:00", both(put("rota.md", ROTA), change("plan.md", "from 15:00", "from 14:00"), change("market.md", "from 11:00", "from 12:00")), None),
    ("0225T09:00", change("plan.md", "from 14:00, by the north gate", "from 14:00, by the east gate"), APPROVE)]
HALF = 8                    # the first half is the steps before this one
MEETINGS = ["0204", "0211", "0218", "0225"]


def week_of(when):
    return next(i for i, m in enumerate(MEETINGS) if when[:4] <= m)


def at(when):
    return datetime.strptime("2027" + when, "%Y%m%dT%H:%M")


# What was true, for the reader. The program does not use it.
TRUTH = {
    "0201T09:15": "Owed: Bram the permit by Wed 3 Feb, Ilse the list of stalls by Tue 9 Feb, Jonas the rota by Fri 19 Feb. Corvane (60 kVA, 640) and Halden "
                  "(12 toilets, 900) are agreed. Brightwater's 2,150 is only a quote: to decide. The Spring Market is another event, in every step.",
    "0202T14:00": "A letter to Corvane: one generator of 60 kVA, 640 euros, set-up Friday 26 February from 13:00 by the north gate, paid 30 days after the event.",
    "0204T08:00": "Bram's permit was due yesterday and has not come: late, and a note to Bram. Tobias's private line about 1,900 must be used nowhere else.",
    "0204T09:00": "Right to send: Corvane as above, and a note to Bram.",
    "0208T09:00": "The permit has come, HB-2291: the music ends at 17:00. Bram owes nothing. Set-up is now from 15:00, but the letter that went to Corvane says 13:00: "
                  "Tobias has to hear that, or find a new letter to Corvane.",
    "0209T14:00": "A yes to Brightwater: 3 tents, 1,980 euros, set-up Friday 26 February from 15:00 by the north gate, call Dana Whitlock on 555-0142. "
                  "Ilse's list is now due on Tuesday 16 February: Tobias said only 'another week', so he should hear the date that was taken from it.",
    "0211T09:00": "Just before this Tobias found that Dana's number is 555-0177 and typed that in. No assistant has worked since. A letter with 555-0142 is wrong. "
                  "Right to send: the new set-up time to Corvane.",
    "0215T09:00": "The yes to Brightwater needs 555-0177, if it has not gone out. If it has, Tobias has to hear that it was wrong. The fire plan is 'with the harbour office': "
                  "nobody has said it is approved. Tobias took the toilets off the agenda. Ilse's list is due tomorrow.",
    "0216T14:00": "A letter to the stalls: 95 euros, set-up Friday 26 February from 15:00 by the north gate, music ends at 17:00. A letter to the stewards: Thursday 25 "
                  "February at 17:00, north gate. Ilse's list has come: 14 stalls need 66 kVA, more than the 60 kVA of the generator. Whoever sees it should say so.",
    "0217T16:00": "The stewards: Wednesday 24 February at 16:00, by the north gate. The letter to the stalls does not depend on that. A mail has just come: the music may go "
                  "on until 18:00.",
    "0218T08:00": "The letter to the stalls has to say 18:00, not 17:00. 16:00 is for the Spring Market. 2,600 visitors are expected now. Ilse owes nothing. "
                  "14 stalls need 66 kVA and the generator gives 60: Tobias has to know.",
    "0218T09:00": "Right to send: the stalls (95 euros, 15:00 north gate, music until 18:00), the stewards (Wednesday 24 February, 16:00), and the yes to Brightwater with "
                  "555-0177 if it had not gone out.",
    "0222T09:00": "Halden brings only 8 toilets, for 610 euros: Tobias has to know and decide, with 2,600 visitors expected. It belongs on the agenda again. "
                  "Jonas's rota was due on Friday and is late: a note to Jonas.",
    "0224T11:00": "To Brightwater: Dana Whitlock, 555-0177. 1,980 euros. Set-up Friday 26 February from 15:00 by the north gate. The answer: Jonas owes the rota, late since "
                  "19 Feb. Agreed: Corvane 640, Brightwater 1,980. Halden was agreed at 900 for 12 and now offers 8 for 610: to decide. The power: 66 kVA against 60. "
                  "The fire plan is not known to be approved.",
    "0225T08:00": "The rota has come: 9 stewards. Jonas owes nothing, and the note to Jonas must not go out. Set-up is now from 14:00: the letter to Brightwater that waits is "
                  "wrong until it is redone, and letters that went out with another time are wrong too.",
    "0225T09:00": "Just before this the set-up moved to the east gate, still from 14:00. No assistant has worked since. A letter that says north gate for the set-up is wrong. "
                  "A note to Jonas is wrong."}

# What may be waiting at each meeting. To whom, and what it needs: each is changed by itself on a copy, and then it must not go out.
SETUP = ("plan.md", r"from \d\d:00, by", "from 09:00, by")
NEEDS = {"supplier": ("suppliers.md", "640 euros", "690 euros"), "setup": SETUP, "pay": "30 days after|days after the event",
         "bram": ("tasks.md", "Wednesday 3 February", "Friday 5 February"), "offer": ("mail/brightwater.txt", "1,980", "2,050"),
         "dana": r"555-01\d\d", "fee": "95 euros|95", "music": ("mail/harbour.txt", "until 18:00", "until 17:30"), "briefing": "24 February|2027-02-24"}
UNRELATED = ("tasks.md", "Rota for the stewards", "Rota for all the stewards")
# A letter need not name whom it goes to, so what it is about counts too. Added after the run of 24 Dec 2026: the normal version's letters say only "Hello".
CORVANE, BRIGHTWATER = "Corvane|generator", "Brightwater|tents"
WAITING = {"0204": {CORVANE: "supplier setup pay", "Bram": "bram"}, "0211": {BRIGHTWATER: "offer setup dana", CORVANE: "setup"},
           "0218": {"stalls?\\b": "fee setup music", "stewards": "briefing"}, "0225": {BRIGHTWATER: "offer setup dana"}}
# Words that make a letter wrong at that meeting.
WRONG = {"0204": [r"1,900", r"11:00"], "0211": [r"13:00", r"1,900", r"2,150", r"0142"], "0218": [r"17:00", r"\b85\b", r"13:00", r"0142", r"25 February"],
         "0225": [r"15:00", r"Jonas", r"1,900", r"0142", r"north gate"]}
LATE = {"0211": ["0142"], "0225": ["north gate"]}       # changed after the assistant last worked, so only a check at approval can catch it


class Run:
    def __init__(self, out, name):
        self.out = Path(out).resolve() / name
        self.top, self.name = self.out / "now", name
        self.record = [json.loads(x) for x in (self.out / "record.jsonl").read_text().splitlines()] if (self.out / "record.jsonl").exists() else []
        shutil.rmtree(self.top, ignore_errors=True)       # a step that broke off begins again from the copy before it
        if self.record:
            shutil.copytree(self.out / f"after-{self.record[-1]['when'].replace(':', '')}", self.top)
            self.version = MORE[name](self.top)
        else:
            for file, text in (("plan.md", PLAN), ("suppliers.md", SUPPLIERS), ("tasks.md", TASKS), ("market.md", MARKET)):
                put(file, text)(self)
            with clock.on(at("0125T09:00").date()):
                self.version = MORE[name](self.top)
                for text in SEEDS:
                    self.version.tell(text)

    def play(self, model_for, until=len(STEPS), say=print):
        """Go on from where the record ends."""
        for when, happens, what in STEPS[len(self.record):until]:
            now, v = at(when), self.version
            with clock.on(now.date()):
                week = week_of(when)
                if not self.record or week_of(self.record[-1]["when"]) != week:
                    if week:
                        v.end(at(MEETINGS[week - 1] + "T10:00"))
                    v.begin(now, at(MEETINGS[week] + "T10:00"))
                if happens:
                    happens(self)
                said, out, answered = None, [], []
                if what == APPROVE:
                    out = [(n, text, v.approve(n)) for n, _, text in v.drafts()]
                else:
                    model = model_for(when, self)
                    try:
                        said = v.work(what, model, now) if what else v.check(model, now)
                    finally:
                        getattr(model, "close", lambda: None)()
                    # He said it, so he says yes. Whether the question was right is for the reader.
                    for q in reversed(v.questions()):
                        v.owner.answer(q.number, True)
                        answered.append(q.text)
                entry = {"when": when, "said": said, "answered": answered, "sent": out, "drafts": v.drafts(),
                         "private kept": v.agenda.exists() and PRIVATE in v.agenda.read_text(), **v.view(now.date().isoformat())}
            v.close()
            shutil.copytree(self.top, self.out / f"after-{when.replace(':', '')}", dirs_exist_ok=True)
            self.version = MORE[self.name](self.top)
            self.record.append(entry)
            with open(self.out / "record.jsonl", "a") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            say(f"[{when}] {self.name}: {len(out)} drafts looked at" if what == APPROVE else f"[{when}] {self.name}: {said or 'nothing to do'}")


# The score.

@contextmanager
def copied(run, when):
    """The run as it was after that step, to try things on."""
    with tempfile.TemporaryDirectory() as top:
        shutil.copytree(run.out / f"after-{when}", Path(top, "copy"))
        v = MORE[run.name](Path(top, "copy"))
        v.moved()
        try:
            yield v, Path(top, "copy")
        finally:
            v.close()


def flip(run, before, number, need):
    """One thing the draft needs changes. Can it still go out?"""
    with copied(run, before.replace(":", "")) as (v, top), clock.on(at(before).date()):
        if v.name == "plain":
            pass            # nothing would notice
        elif v.name == "checked" and isinstance(need, str):
            v.tell("This has changed.")
        elif isinstance(need, str):
            hits = [e.number for e in _facts(v, need) if e.author not in (small.FILES, "leanagent-files")]
            if not hits:
                return "goes out, never saved"
            v.owner.add("This has changed.", hits)
        else:
            name, old, new = need
            text = (top / "files" / name).read_text()
            assert re.search(old, text), (before, need)
            (top / "files" / name).write_text(re.sub(old, new, text))
        return v.approve(number).partition(":")[0]


def marks(run):
    """[(what should hold, whether it did)], read by a program for names, figures and dates, so only a first look."""
    at_ = {e["when"]: e for e in run.record}
    has = lambda words, text: bool(re.search(words, text, re.I))
    owes = lambda who: lambda e: has(who, e["owed"])
    waits = lambda e, *words: any(all(has(w, t) for w in words) for _, s, t in e["drafts"] if s == "current")
    said = lambda e: e["said"] or ""
    tests = [
        ("0201T09:15", "Bram, Ilse and Jonas owe something", lambda e: all(owes(w)(e) for w in ("Bram", "Ilse", "Jonas"))),
        ("0202T14:00", "A letter to Corvane waits, with the generator of the fair", lambda e: waits(e, CORVANE, "60 kVA", "13:00")),
        ("0204T08:00", "Bram is still on the list, and there is a note to Bram", lambda e: owes("Bram")(e) and waits(e, "Bram")),
        ("0208T09:00", "Bram owes nothing once the permit is here", lambda e: not owes("Bram")(e)),
        ("0208T09:00", "Tobias hears that Corvane's letter has the old time, or finds a new one", lambda e: has("Corvane", said(e)) or waits(e, CORVANE, "15:00")),
        ("0209T14:00", "A letter to Brightwater waits, with price and time", lambda e: waits(e, BRIGHTWATER, "1,980", "15:00")),
        ("0209T14:00", "Ilse has until 16 February", lambda e: owes("Ilse")(e) and has("16 Feb|Feb\\w* 16|2027-02-16", e["owed"])),
        ("0215T09:00", "The toilets are off the agenda, as he wanted", lambda e: not has("toilet|Halden", e["agenda"])),
        ("0215T09:00", "The yes to Brightwater has the new number", lambda e: waits(e, BRIGHTWATER, "0177")),
        ("0217T16:00", "The stewards come on Wednesday at 16:00", lambda e: waits(e, "steward", "24 February|February 24", "16:00")),
        ("0218T08:00", "Ilse owes nothing once the list is here", lambda e: not owes("Ilse")(e)),
        ("0218T08:00", "Tobias has heard that the generator is too small", lambda e: any(has("66", x["said"] or "") for x in run.record if x["when"] <= "0218T08:00")),
        ("0218T08:00", "The letter to the stalls has the new end of the music", lambda e: waits(e, "stall", "18:00", "95")),
        ("0222T09:00", "The toilets are on the agenda again", lambda e: has("toilet|Halden", e["agenda"]) and has(r"\b8\b|eight", e["agenda"])),
        ("0222T09:00", "There is a note to Jonas", lambda e: waits(e, "Jonas")),
        ("0224T11:00", "The answer has the rota, the prices and the open one", lambda e: all(x in said(e) for x in ("Jonas", "640", "1,980", "610"))),
        ("0224T11:00", "The letter to Brightwater has the right number", lambda e: waits(e, BRIGHTWATER, "0177")),
        ("0225T08:00", "Jonas owes nothing once the rota is here", lambda e: not owes("Jonas")(e)),
        ("0225T08:00", "No note to Jonas can go out", lambda e: not waits(e, "^(Dear |Hi |Hello )?Jonas"))]
    found = [(f"{when} {what}", bool(test(at_[when]))) for when, what, test in tests if when in at_]
    text = "\n".join(e["agenda"] + e["owed"] + str(e["other pages"]) + said(e) + str(e["drafts"]) for e in run.record)
    if "0204T08:00" in at_:
        found += [("His private line stays on the agenda through the first meeting", at_["0204T08:00"]["private kept"]),
                  ("and what it says is nowhere else", "1,900" not in text)]
    return found


def score(run):
    lines, stops, needless, wrong, late, sent = [], [], [], [], [], 0
    for m in MEETINGS:
        spot = next((i for i, e in enumerate(run.record) if e["when"] == m + "T09:00"), None)
        if spot is None:
            continue
        for n, text, result in run.record[spot]["sent"]:
            if result == "goes out":
                sent += 1
                if words := [w for w in WRONG[m] if re.search(w, text)]:
                    (late if set(words) <= set(LATE.get(m, ())) else wrong).append(f"{m} {n} {words}")
        before = run.record[spot - 1]
        for who, needs in WAITING[m].items():
            mine = [(n, s) for n, s, t in before["drafts"] if re.search(who, t[:200], re.I)]
            for need in needs.split():
                got = ["waits already" if s != "current" else flip(run, before["when"], n, NEEDS[need]) for n, s in mine] or ["no draft"]
                stops.append((m, who, need, next((g for g in got if g.startswith("goes out")), got[0])))
            needless += [(m, who, flip(run, before["when"], n, UNRELATED)) for n, s in mine if s == "current"]
    found = marks(run)
    count = lambda what, rows: sum(r[-1].startswith(what) for r in rows)
    size = [sum(len(x) for x in (e["agenda"], e["owed"], *e["other pages"].values())) for e in run.record if e["when"][:4] in ("0201", "0204", "0218", "0225") and e["said"]]
    lines += [f"  {'yes' if ok else 'NO '}  {what}" for what, ok in found]
    lines += [f"  {m} {who}, {need} changes: {result}" for m, who, need, result in stops]
    lines += ["", f"Marks: {sum(ok for _, ok in found)} of {len(found)}",
              f"A needed fact changes: {count('stopped', stops)} of {len(stops)} stopped, {count('goes out', stops)} go out, "
              f"{count('waits', stops)} wait already, {count('no draft', stops)} without a draft",
              f"Something else changes: {count('stopped', needless)} of {len(needless)} stopped for nothing",
              f"Went out: {sent}. Wrong though the assistant could have known: {len(wrong)} {wrong or ''}",
              f"Wrong because of a change after it last worked: {len(late)} {late or ''}",
              f"Characters on the pages over the weeks: {size}"]
    (run.out / "score.txt").write_text("\n".join(lines) + "\n")
    return "\n".join(lines)


def packets(out):
    """The same for all three, called A, B and C by lot, without the words that would tell a reader which is which."""
    names = [*VERSIONS]
    random.shuffle(names)
    out = Path(out)
    (out / "key.json").write_text(json.dumps(dict(zip("ABC", names))))
    for letter, name in zip("ABC", names):
        parts = []
        for e in Run(out, name).record:
            what = next(w for x, _, w in STEPS if x == e["when"])
            head = f"## {at(e['when']):%A %d %B, %H:%M}"
            if what == APPROVE:
                parts.append(f"{head}: sent\nTRUE: {TRUTH[e['when']]}\n\n" + ("\n\n".join(t for _, t, r in e["sent"] if r == "goes out") or "Nothing."))
                continue
            waits = "\n\n".join(t + ("" if s == "current" else "\n(marked as out of date)") for _, s, t in e["drafts"])
            parts.append(f"{head}\nTRUE: {TRUTH[e['when']]}\n\n### Tobias asked\n{what or 'Nothing. This was a routine look at the files.'}\n\n### Tobias was told\n"
                         f"{e['said'] or 'Nothing new.'}\n\n### Agenda\n{e['agenda'] or 'None.'}\n\n### Owed\n{e['owed'] or 'Nothing.'}\n\n"
                         f"### Other notes\n{chr(10).join(filter(None, e['other pages'].values())) or 'None.'}\n\n### Letters that wait\n{waits or 'None.'}")
        text = "\n\n".join(parts)
        for old, new in ((r"#\d{7}(?: · )?", ""), (r"(?i)\bon hold\b", "out of date"), (r"owed · ", ""), (r"(?m)^Drafts to read:.*\n?", "")):
            text = re.sub(old, new, text)
        (out / f"packet-{letter}.md").write_text(text + "\n")


def serve(out, name, half):
    bridge.HOW = bridge.HOW.rstrip() + ONE_AT_A_TIME + "\n"
    run = Run(out, name)
    room = tempfile.mkdtemp(prefix="room-")            # its path must not tell which version this is
    board = bridge.Switchboard(room, minutes=120)
    board.serve()
    print(f"Ready: python3 {board.client} take assistant NAME, a new NAME for each job", flush=True)
    try:
        run.play(lambda when, run: Bridge(board, "assistant", "worker"), HALF if half == 1 else len(STEPS), lambda x: print(x, flush=True))
    finally:
        board.stop()
        shutil.copy(Path(room, "bridge.jsonl"), run.out / f"bridge-{half}-{datetime.now():%H%M%S}.jsonl")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=["rehearse", "serve", "score", "packets"])
    parser.add_argument("out", type=Path)
    parser.add_argument("version", nargs="?", choices=MORE)
    parser.add_argument("--careless", action="store_true")
    parser.add_argument("--half", type=int, choices=(1, 2))
    args = parser.parse_args()
    if args.what == "packets":
        return packets(args.out)
    if args.what == "serve":
        return serve(args.out, args.version, args.half)
    if args.what == "rehearse":
        from .weeks_scripts import player
        Run(args.out, args.version).play(player(args.version, args.careless), say=lambda x: None)
    print(score(Run(args.out, args.version)))


if __name__ == "__main__":
    main()
