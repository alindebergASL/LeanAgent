"""What the owner can do from the screen, as plain calls that take and give JSON.

It adds no rule of its own. What may be approved is decided by Desk.approve, what a correction or an
answer does by the memory, and what may be on the agenda by the meeting. The assistant has no tool
that reaches any of this.
"""
import json
import re
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from leanagent import Desk, Refused, ReviewFirst, page
from leanagent.__main__ import _once, _visible
from leanagent.desk import figures, still_said
from leanagent.files import GONE, MARK as FILE, PART, WHO as FILES
from leanagent.loop import MARK
from leanagent.memories import AgentMemory
from leanagent.meeting import BANNER

LATELY = 10     # messages of the chat that go along with a new one
NEW = "\n\nThe owner now says:\n"


class Screen:
    actions = ("state", "say", "check", "approve", "drop", "correct", "answer", "settle", "agenda", "search")

    def __init__(self, folder, model, background=True, clock=datetime.now):
        """`model` is called for a fresh model at the start of each job. With `background`, `say` and
        `check` return at once and the job goes on, since a phone does not hold a line open."""
        self.folder, self.model, self.background, self.clock = Path(folder), model, background, clock
        self._chat, self._lock, self._busy = self.folder / "chat.jsonl", threading.Lock(), False
        with self._desk() as desk:
            if not isinstance(desk.memory, AgentMemory):
                raise ValueError("The screen needs a desk that uses Agent Memory.")

    def _desk(self):
        return closing(Desk(self.folder))

    # Each action gives back the new state, so that the page never shows an old one.

    def state(self):
        busy = self._busy       # read first: a job that ends meanwhile is then shown as still going
        with self._desk() as desk:
            seen = {"busy": busy, "chat": self._said(), "trouble": "", "drafts": [], "facts": [], "questions": []}
            try:
                agendas = self._agendas(desk)
                seen["drafts"] = [self._draft(desk, n, look) for n, look in desk.drafts() if n not in agendas][::-1]
                seen["questions"] = [_question(q, told) for q, told in desk.questions()]
                seen["facts"] = self._facts(desk, seen["drafts"])
            except OSError as error:        # the folder is away, so nobody can say what still stands
                seen["trouble"] = f"{error}. Drafts can't be checked or approved until it is back."
            return {**seen, "meeting": self._meeting(desk)}

    def meeting(self):
        """For the program that watches: when the meeting is, and whether that is over. None without one."""
        with self._desk() as desk:
            return desk.meeting.state and {"until": desk.meeting.until, "over": desk.meeting.state["over"]}

    # Work for the assistant.

    def say(self, text):
        """Each message is a job of its own, and the last few messages go along with it, so that
        the model can work out what "make it shorter" is about. No word is matched here."""
        if not text.strip():
            raise Refused("There is nothing to send.")

        def work(desk):
            job = _job(text, self._said()[:-1][-LATELY:])
            done = desk.work(job, self.model(), self.clock().date().isoformat())
            return done.text, "" if done.ended == "done" else done.ended
        return self._start(work, text)

    def check(self, asked=True):
        """One check of the meeting. If nobody asked for it, only news goes in the chat."""
        def work(desk):
            report = desk.meeting.check(self.model(), self.clock())
            # Drafts and questions have buttons here, so the lines that say how to type them go.
            text = report.text.split("\nQUESTIONS, because")[0].split("\nDrafts to read: ")[0]
            return (text if asked or report.news else None), ""
        return self._start(work, None)

    def _start(self, work, text):
        with self._lock:
            if self._busy:
                raise Refused("The assistant is still at work. Try again when it is done.")
            self._busy = True
        try:
            if text is not None:
                self._note(who="owner", text=text)
            if self.background:
                threading.Thread(target=self._run, args=(work,), daemon=True).start()
        except BaseException:
            self._busy = False
            raise
        if not self.background:
            self._run(work)
        return self.state()

    def _run(self, work):
        try:
            with self._desk() as desk:
                had, asked = set(desk._drafts), len(desk.memory.questions())
                text, ended = work(desk)
                if text is not None:
                    agendas = self._agendas(desk)
                    self._note(who="assistant", text=text, ended=ended,
                               drafts=[n for n in desk._drafts if n not in had and n not in agendas
                                       and not desk.memory.glance(n).state.startswith(("replaced", "withdrawn"))],
                               asks=len(desk.memory.questions()) > asked)
        except Exception as error:      # nobody else would ever see it
            self._note(who="assistant", text="", drafts=[], ended=f"failed: {type(error).__name__}: {error}")
        finally:
            self._busy = False

    # What only the owner does. None of it needs a model.

    def approve(self, number, code=None):
        with self._lock, self._desk() as desk:
            if number in self._agendas(desk):
                raise Refused("That is your agenda. It is not for anyone else, so there is nothing to approve.")
            try:
                desk.approve(number, code)
            except ReviewFirst as first:
                return {"review": {**self._draft(desk, number, first.look), "code": first.code}}
        return {**self.state(), "approved": number}

    def drop(self, number):
        """Take back a draft that is no longer needed. Its words stay in the record."""
        with self._lock, self._desk() as desk:
            if number not in desk._drafts or number in self._agendas(desk):
                raise Refused("That is not a draft you can throw away.")
            if desk._approved(number).exists():
                raise Refused("You already approved that one.")
            desk.memory.memory.owner().withdraw(number, "The owner no longer needs this draft.")
        return self.state()

    def correct(self, number, text):
        """Put new words in place of a fact, as the owner. The memory refuses if the fact was
        already replaced, so a page left open cannot undo a later correction."""
        with self._desk() as desk:
            owner = desk.memory.memory.owner()
            old, _ = owner.open(number)
            if old.author == FILES:
                raise Refused("That is in one of your files. Change it there.")
            if old.text.startswith(MARK):
                raise Refused("That is a draft. Ask the assistant to redo it.")
            heading, body = _halves(old.text)
            if not text.strip() or body.strip() == text.strip():
                raise Refused("Write what is right in place of the old words.")
            new = owner.add(heading + text.strip(), replaces=[number]).number
        return self._changed(new)

    def answer(self, number, yes, text=None):
        """Settle a question about a change that the assistant heard of."""
        with self._desk() as desk:
            new = desk.answer(number, yes, text)
        return self._changed(new or number)

    def settle(self, number, what):
        """Take an item off the page of open items, and say what became of it."""
        if not what.strip():
            raise Refused("Say what became of it.")
        with self._desk() as desk:
            return self._changed(desk.settle(number, what.strip()))

    def _changed(self, number):
        after = self.state()
        return {**after, "affected": [d["number"] for d in after["drafts"] if d["kind"] == "hold"
                                      and any(c["change"] == number for c in d["changes"])]}

    def agenda(self, was, text):
        """Put the owner's version of the agenda in agenda.md, as if they had edited the file."""
        with self._lock, self._desk() as desk:
            meeting = desk.meeting
            if not meeting.state:
                raise Refused("There is no meeting.")
            meeting.fold()
            if meeting._on_disk() != was:
                raise Refused("The agenda changed while you were writing. Copy your lines, then open it again.")
            part = meeting.file.with_suffix(".part")
            part.write_text(f"{BANNER}{meeting.state['banner']}\n\n{meeting.state['title']}\n{text.strip()}\n",
                            encoding="utf-8")
            part.replace(meeting.file)
            meeting.fold()
        return self.state()

    def search(self, words):
        with self._desk() as desk:
            owner = desk.memory.memory.owner()
            found = [owner.open(card.number)[0] for card in owner.find(words, count=20)]
            return {"found": [_fact(e) for e in found if _is_fact(e)]}

    # What the page shows.

    def _agendas(self, desk):
        return desk.memory.marked(MARK + desk.meeting.state["title"]) if desk.meeting.state else []

    def _meeting(self, desk):
        meeting, s = desk.meeting, desk.meeting.state
        if not s:
            return None
        number, today = meeting.number(), self.clock().date()
        look = desk.memory.glance(number) if number is not None else None
        return {"what": s["what"], "until": f"{meeting.until:%A} {meeting.until.day} {meeting.until:%B, %H:%M}",
                "over": s["over"], "checked": s["checked"] and f"{datetime.fromisoformat(s['checked']):%A, %H:%M}",
                # The first line of agenda.md says what is wrong with it, if anything is.
                "wrong": "" if s["banner"].startswith("Kept current") and look and look.state == "current"
                else s["banner"] if not s["banner"].startswith("Kept current")
                else "OUT OF DATE: something this rests on has changed." if look else "",
                "text": meeting._on_disk() or "", "yours": s["kept"],
                "items": [{"number": i.number, "kind": i.kind, "who": i.who, "text": _visible(i.text),
                           "due": i.due and f"{i.due:%A} {i.due.day} {i.due:%B}",
                           "when": "" if not i.due or i.due > today else "today" if i.due == today else "late",
                           "held": i.held}
                          for i in sorted(desk.memory.items(), key=lambda i: (i.due is None, i.due or today))]}

    def _draft(self, desk, number, look):
        approved, state = look.state.startswith("approved; now "), look.state.removeprefix("approved; now ")
        kind = ("hold" if state.startswith("on hold") else "old" if state != "current" else
                "ask" if look.asked else "ready")
        changes, owner = _once(look.changed), desk.memory.memory.owner()
        return {"number": number, "kind": kind, "approved": approved, "state": state,
                "written": self._ago(self._written(owner.open(number)[0])),
                "text": _visible(look.text), "labels": look.labels,
                "still": [_visible(line) for line in dict.fromkeys(
                    line for c in changes for line in still_said(look.text, c))],
                "rests_on": [_fact(e) for n in look.rests_on if _is_fact(e := owner.open(n)[0])],
                "asked": [_question(q, told) for q, told in desk.questions()
                          if q.number in {a.number for a in look.asked}] if look.asked else [],
                "changes": [_change(c) for c in changes]}

    def _written(self, entry):
        return datetime.fromisoformat(entry.dated).astimezone().replace(tzinfo=None)

    def _ago(self, when):
        """The day and time, and how long ago: "by tomorrow" is only right on the day it was written."""
        days = (self.clock().date() - when.date()).days
        return f"{when:%A} {when.day} {when:%B, %H:%M}" + (
            "" if days < 1 else ", yesterday" if days == 1 else f", {days} days ago")

    def _facts(self, desk, drafts):
        """The facts behind the drafts, as they stand now. The memory has no way to list the rest."""
        owner, seen, found = desk.memory.memory.owner(), set(), {}
        drafts = [d for d in drafts if d["kind"] != "old"]
        todo = [f["number"] for d in drafts for f in d["rests_on"]]
        todo += [c["change"] for d in drafts for c in d["changes"]]
        while todo:
            if (number := todo.pop(0)) in seen:
                continue
            seen.add(number)
            entry, _ = owner.open(number)
            if entry.state == "replaced":
                todo += [int(n) for n in re.findall(r"#(\d+)", entry.why)]
            elif _is_fact(entry):
                found[number] = _fact(entry)
        return list(found.values())

    def _note(self, **what):
        what["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(self._chat, "ab", buffering=0) as f:
            f.write((json.dumps(what) + "\n").encode())

    def _said(self):
        if not self._chat.exists():
            return []
        lines = self._chat.read_text(encoding="utf-8").splitlines()
        return [{**said, "text": _visible(said["text"])} for said in map(json.loads, lines)]


def _job(text, earlier):
    """The message, after what was said before it. A bar before every line of that, so that
    nothing in it can pass for the new message."""
    if not earlier:
        return text
    lines = []
    for said in earlier:
        drafts = ", ".join(f"#{n}" for n in said.get("drafts", ()))
        note = (f"\n(saved draft {drafts})" if drafts else "") + (
            "\n(this job did not finish)" if said.get("ended") else "")
        lines += f"{'Owner' if said['who'] == 'owner' else 'You'}: {said['text']}{note}".split("\n")
    return "\n".join([
        "Earlier in this chat, oldest first. Use it to see what the owner means. Facts in it may have"
        " changed since, so take them from memory. A private line from the owner's agenda is still private if it"
        " comes up here.", *("| " + line for line in lines)]) + NEW + text


def _question(q, told):
    # The job has the chat before the message, and what the assistant said there is not the owner's word.
    told = told.split(NEW, 1)[-1]
    strange = figures(q.text) - figures(told).union(*(figures(w.text) for w in q.was))
    return {"number": q.number, "was": [_plain(w.text) for w in q.was], "text": _plain(q.text),
            "body": _visible(_halves(q.text)[1]), "told": _visible(told), "strange": sorted(strange)}


def _change(c):
    name = c.was.split("\n")[0].split(" ", 1)[-1] if c.was.startswith((FILE, PART)) else ""
    return {"source": c.source, "change": c.change, "file": _visible(name), "was": _plain(c.was),
            "now": [{"text": _plain(s.text), "settled": s.state == "current"} for s in c.stands
                    if not s.text.startswith(GONE)],
            "taken_back": c.taken_back, "reason": _visible(c.reason)}


def _halves(text):
    """The line that the program put before an entry's own words, if any, and the words."""
    first, _, rest = text.partition("\n")
    return (first + "\n", rest) if text.startswith((FILE, PART, GONE)) or page.read(0, text) else ("", text)


def _plain(text):
    """An entry as a person would say it."""
    if item := page.read(0, text):
        due = f" By {item.due:%A} {item.due.day} {item.due:%B}." if item.due else ""
        return _visible(f"{item.who}: {item.text}{due}" if item.who else item.text)
    return _visible(_halves(text)[1])


def _is_fact(entry):
    return (entry.state in ("current", "replaced", "on hold", "unconfirmed")
            and not entry.text.startswith((MARK, GONE)))


def _fact(entry):
    name = entry.text.split("\n")[0].split(" ", 1)[-1] if entry.author == FILES else ""
    return {"number": entry.number, "text": _plain(entry.text), "body": _visible(_halves(entry.text)[1]),
            "from": entry.author, "file": _visible(name), "state": entry.state}
