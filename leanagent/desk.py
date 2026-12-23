"""The owner's side: one folder with the rules, the memory, a record of each job, and the
drafts the owner approved. The assistant has no tool that reaches any of it directly."""
import hashlib
import json
import re
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

from .loop import MARK, work
from .memories import MEMORIES, Look, existing


class Refused(Exception):
    """The draft was not approved, and why."""


class ReviewFirst(Refused):
    """The draft can be approved, but the owner has to see what changed first. `look` shows it.
    `code` stands for this draft with exactly these changes: approving with it says they were seen."""

    def __init__(self, number, look, code):
        self.number, self.look, self.code = number, look, code
        super().__init__(f"Not approved yet. #{number} may be out of date: something the assistant had read"
                         " has changed. Look at the change first.")


class AnswerFirst(Refused):
    """The assistant asked whether a fact changed, and the draft stands or falls with the answer."""

    def __init__(self, number, look):
        self.number, self.look = number, look
        super().__init__(f"Not approved yet. Whether #{number} still stands depends on"
                         f" question #{look.asked[0].number}. Answer that first.")


FIGURE = re.compile(r"\d+(?:[.,:/-]\d+)*")


def figures(text):
    """The numbers, prices, times and dates in a text, spelled one way: 1,000.00 is 1000."""
    plain = lambda f: re.sub(r"(\.\d*?)0+$", r"\1", re.sub(r",(?=\d{3}\b)", "", f)).rstrip(".")
    return {plain(f) for f in FIGURE.findall(text)}


def still_said(text, change):
    """The lines of a draft with a figure that the change did away with. Finding none proves
    nothing: a total or a choice can rest on a figure without repeating it."""
    gone = figures(change.was) - figures("\n".join(change.now))
    return [line for line in text.split("\n") if figures(line) & gone]


class Lists:
    """For each draft, lists of things, one a line, in a file that is only added to."""

    def __init__(self, path):
        self.path = path

    def add(self, number, things):
        with open(self.path, "ab", buffering=0) as f:
            f.write((json.dumps([number, [*things]]) + "\n").encode())

    def of(self, number):
        """Every list there is for this draft. A line that was cut short does not count."""
        found = []
        if self.path.exists():       # a desk made before there was such a file has none
            for line in self.path.read_text(encoding="utf-8", errors="replace").split("\n"):
                try:
                    of, things = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if of == number:
                    found.append(things)
        return found


class Drafts:
    """The numbers of the drafts, one a line. A draft is in the memory before it is in here, so
    the desk first adds any that a job was stopped too early to add."""

    def __init__(self, path):
        self.path = path

    def __iter__(self):
        lines = self.path.read_text(encoding="utf-8", errors="replace").split("\n")
        return iter(dict.fromkeys(int(n) for n in lines if re.fullmatch("[0-9]{1,18}", n)))

    def __contains__(self, number):
        return number in list(self)

    def add(self, number):
        with open(self.path, "ab", buffering=0) as f:
            f.write(f"{number}\n".encode())

    def catch_up(self, numbers):
        have = set(self)
        for number in numbers:
            if number not in have:
                self.add(number)


class Desk:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.memory = (kind := existing(folder))(self.folder / kind.file)
        self._drafts = Drafts(self.folder / "drafts.txt")
        self._reviewed = Lists(self.folder / "reviewed.jsonl")

    @classmethod
    def init(cls, folder, memory="agent"):
        folder = Path(folder)
        folder.mkdir(mode=0o700, parents=True)   # refuses a folder that is already there
        for name in ("jobs", "approved"):
            (folder / name).mkdir()
        (folder / "rules.txt").touch()
        (folder / "drafts.txt").touch()
        kind = MEMORIES[memory]
        kind(folder / kind.file, create=True).close()
        return cls(folder)

    def close(self):
        self.memory.close()

    def work(self, job, model, today=None, **limits):
        """Have the model do one job. Without a rules file it does not start."""
        self._catch_up()
        rules = (self.folder / "rules.txt").read_text(encoding="utf-8")
        name = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S-%f}"
        with self._record(name) as record:
            return work(job, model, self.memory.session(name), self._drafts, rules,
                        today or date.today().isoformat(), record, **limits)

    @contextmanager
    def _record(self, name):
        with open(self.folder / "jobs" / f"{name}.jsonl", "x", encoding="utf-8") as f:
            def record(event, **what):
                at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                f.write(json.dumps({"event": event, "at": at, **what}) + "\n")
                f.flush()
            try:
                yield record
            except BaseException as error:
                record("end", ended=f"failed: {type(error).__name__}: {error}")
                raise

    def _catch_up(self):
        self._drafts.catch_up(self.memory.marked(MARK))

    def drafts(self):
        """Every draft, oldest first: (number, a Look at it)."""
        self._catch_up()
        for number in self._drafts:
            try:
                look = self.look(number)
            except LookupError:
                look = Look("missing from the memory", "")
            if self._approved(number).exists():
                seen = [change for changes in self._reviewed.of(number) for change in changes]
                look = replace(look, state=f"approved; now {look.state}", unlisted=tuple(
                    c for c in look.unlisted if [c.source, c.change] not in seen))
            yield number, look

    def look(self, number):
        """A Look at one draft, with the changes that the draft itself shows it has missed first."""
        look = self.memory.look(number)
        text = look.text.removeprefix(MARK)
        return replace(look, text=text, unlisted=tuple(sorted(
            look.unlisted, key=lambda c: not still_said(text, c))))

    def questions(self):
        """The changes to your own entries that the assistant asks you to confirm, each with
        what you had told it in that job."""
        return [(q, self._told(q.job)) for q in self.memory.questions()]

    def _told(self, job):
        try:
            with open(self.folder / "jobs" / f"{job}.jsonl", encoding="utf-8") as f:
                return json.loads(f.readline())["job"]
        except (OSError, ValueError, KeyError):
            return ""

    def answer(self, number, yes, text=None):
        """Settle a question. Yes makes the new words yours, or your own `text` instead."""
        try:
            return self.memory.answer(number, yes, text)
        except (LookupError, PermissionError) as error:
            raise Refused(str(error)) from error

    def _approved(self, number):
        return self.folder / "approved" / f"{number}.txt"

    def approve(self, number, reviewed=None):
        """Copy a draft into approved/, if everything it rests on still stands. If something
        else its writer had read has changed, raises ReviewFirst and writes nothing, until it is
        called with the code from that. A new change makes a new code.

        Entries are never edited, so its number stands for exactly the words the owner read.
        """
        self._catch_up()
        if number not in self._drafts:
            raise Refused(f"There is no draft #{number}.")
        path = self._approved(number)
        if path.exists():
            raise Refused(f"#{number} is already approved.")
        try:
            look = self.look(number)
            if look.asked:
                raise AnswerFirst(number, look)
            with self.memory.release(number, look) as text:
                if look.unlisted and reviewed != (code := _code(number, look.unlisted)):
                    raise ReviewFirst(number, look, code)
                if look.unlisted:
                    self._reviewed.add(number, [[c.source, c.change] for c in look.unlisted])
                part = path.with_suffix(".part")   # so half a draft never looks approved
                part.write_text(text.removeprefix(MARK), encoding="utf-8")
                part.rename(path)
        except (LookupError, PermissionError) as error:
            raise Refused(f"Not approved. {error}") from error
        return path


def _code(number, changes):
    """Short, the same every time, and different for any other draft or set of changes."""
    seen = sorted((c.source, c.change, c.now) for c in changes)
    return hashlib.sha256(repr((number, seen)).encode()).hexdigest()[:6]
