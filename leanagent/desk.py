"""The owner's side: one folder with the rules, the memory, a record of each job, and the
drafts the owner approved. The assistant has no tool that reaches any of it directly."""
import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

from . import page
from .files import WHO as FILES, Files, Folder
from .loop import MARK, work
from .meeting import Meeting
from .memories import MEMORIES, Look, existing


class Refused(Exception):
    """The draft was not approved, and why."""


class ReviewFirst(Refused):
    """The draft can be approved, but the owner has to see what changed first. `look` shows it.
    `code` stands for this draft with exactly these changes: approving with it says they were seen."""

    def __init__(self, number, look, code):
        self.number, self.look, self.code = number, look, code
        super().__init__(f"Not approved yet. #{number} may be out of date: something the assistant had read"
                         " has changed or may have. Look at that first.")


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
        setting = self.folder / "files.txt"
        self.files = Files(Folder(setting.read_text(encoding="utf-8")),
                           self.memory.memory) if setting.exists() else None
        self.meeting = Meeting(self)

    @classmethod
    def init(cls, folder, memory="agent", files=None):
        """`files` is a folder the assistant may read. It never writes there."""
        folder = Path(folder)
        if files is not None:
            files = Path(files).resolve(strict=True)
            if not files.is_dir():
                raise ValueError(f"{files} is not a folder.")
            if memory != "agent":
                raise ValueError("Files need Agent Memory, which notices when one changes.")
            if files.is_relative_to(folder.resolve()) or folder.resolve().is_relative_to(files):
                raise ValueError("The files and the desk have to be apart, or the assistant could"
                                 " read your rules and records as files.")
        folder.mkdir(mode=0o700, parents=True)   # refuses a folder that is already there
        for name in ("jobs", "approved"):
            (folder / name).mkdir()
        (folder / "rules.txt").touch()
        (folder / "drafts.txt").touch()
        kind = MEMORIES[memory]
        made = kind(folder / kind.file, create=True)
        if files is not None:
            made.memory.owner().allow(FILES)
            (folder / "files.txt").write_text(str(files), encoding="utf-8")
        made.close()
        return cls(folder)

    def close(self):
        self.memory.close()

    @staticmethod
    def new_name():
        return f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S-%f}"

    def work(self, job, model, today=None, name=None, **limits):
        """Have the model do one job. Without a rules file it does not start."""
        self._catch_up()
        rules = (self.folder / "rules.txt").read_text(encoding="utf-8")
        name = name or self.new_name()
        with self._record(name) as record:
            session = self.memory.session(name)
            return work(job, model, session, self._drafts, rules, today or date.today().isoformat(), record,
                        files=self.files, keeper=self.meeting.keeper(name, session), **limits)

    def ended(self, name):
        """How a job ended. None if it has not, or if it never began."""
        path = self.folder / "jobs" / f"{name}.jsonl"
        if not path.exists():
            return None
        with open(path, "rb") as f:
            events, _ = _events(f)
        return events[-1].get("ended") if events else None

    def unfinished(self):
        """The jobs that stopped partway: (name, the job, why it stopped)."""
        for path in sorted((self.folder / "jobs").glob("*.jsonl")):
            with open(path, "rb") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue         # still at work
                events, _ = _events(f)
            why = events[-1].get("ended", "broke off") if events else "done"
            if why != "done" and not why.startswith("stopped: "):
                yield path.stem, events[0]["job"], why

    def resume(self, name, model, today=None, **limits):
        """Go on with a job that stopped partway, from its record, by today's rules."""
        if name not in [n for n, *_ in self.unfinished()]:
            raise Refused(f"{name} is not a job that stopped partway. It is finished, still at work,"
                          " or not there.")
        self._catch_up()
        rules = (self.folder / "rules.txt").read_text(encoding="utf-8")
        with self._record(name, again=True) as record:
            start, past, programs = record.events[0], [], ()
            if start["model"] != model.name:
                raise Refused(f"This job was begun with {start['model']}. Go on with that.")
            if not limits.get("code") and "code" in [t["name"] for t in start["tools"]]:
                raise Refused("This job was begun with --code. Go on with that.")
            for event in record.events:
                if event["event"] == "reply":
                    past.append((event["raw"], event["tokens"], None))
                if event["event"] == "results":
                    past[-1] = (*past[-1][:2], event["results"])
                    programs = event.get("programs", programs)
            session = self.memory.session(name)
            return work(start["job"], model, session, self._drafts, rules, today or date.today().isoformat(),
                        record, files=self.files, past=past, page=start.get("page", ""), programs=programs,
                        keeper=self.meeting.keeper(name, session), **limits)

    @contextmanager
    def _record(self, name, again=False):
        with open(self.folder / "jobs" / f"{name}.jsonl", "rb+" if again else "xb") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)      # let go if the program dies
            except BlockingIOError:
                raise Refused("That job is still at work.") from None

            def record(event, **what):
                at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                f.write((json.dumps({"event": event, "at": at, **what}) + "\n").encode())
                f.flush()
                os.fsync(f.fileno())     # the record has to be ahead of the memory
            if again:
                record.events, whole = _events(f)
                f.seek(whole)
                f.truncate()             # a line that was cut short never happened
            try:
                yield record
            except BaseException as error:
                record("end", ended=f"failed: {type(error).__name__}: {error}")
                raise

    def _catch_up(self):
        self._drafts.catch_up(self.memory.marked(MARK))
        if self.files:
            self.files.refresh()

    def drafts(self):
        """Every draft, oldest first: (number, a Look at it)."""
        self.meeting.fold()
        self._catch_up()
        for number in self._drafts:
            try:
                look = self.look(number)
            except LookupError:
                look = Look("missing from the memory", "")
            if self._approved(number).exists():
                seen = [change for changes in self._reviewed.of(number) for change in changes]
                look = replace(look, state=f"approved; now {look.state}", unlisted=tuple(
                    c for c in look.unlisted if c.shown not in seen))
            yield number, look

    def replace(self, number, text):
        """Save the owner's version of a draft. It rests on what the draft rested on, no less. If that
        still stands, so does this: its writer had read what changed under it, and so it is listed
        as it is now. If not, this waits for the same changes."""
        session = self.memory.session(self.new_name())
        with self.memory.memory.owner().reply():       # nothing can change between the look and the save
            look = self.memory.look(number)
            uses = [n for n in look.rests_on if n not in self._drafts
                    and not self.memory.look(n).state.startswith("withdraw")]
            if look.state == "current":
                uses = [*dict.fromkeys(s for n in uses for s in self.memory.stands(n))]
                for n in uses:
                    session.run("open", {"number": n})
            new, answer = session.draft(MARK + text, number, uses)
        if new is None:
            raise Refused(f"Your version was not saved. {answer}")
        self._drafts.add(new)
        return new

    def settle(self, number, what):
        """For the owner: take an item off the page of open items, and say what became of it."""
        if number not in [item.number for item in self.memory.items()]:
            raise Refused(f"#{number} is not on the page of open items.")
        return self.memory.memory.owner().add(what, [number]).number

    def look(self, number):
        """A Look at one draft, with the changes that the draft itself shows it has missed first."""
        look = self.memory.look(number)
        text = look.text.removeprefix(MARK)
        return replace(look, text=text, unlisted=tuple(sorted(
            look.unlisted, key=lambda c: not still_said(text, c))))

    def questions(self):
        """The changes to your own entries that the assistant asks you to confirm, each with
        what you had told it in that job, or "" if you had not: a check of the meeting begins by itself."""
        return [(q, self._told(q.job)) for q in self.memory.questions()]

    def _told(self, job):
        try:
            with open(self.folder / "jobs" / f"{job}.jsonl", encoding="utf-8") as f:
                start = json.loads(f.readline())
            return "" if "agenda" in [t["name"] for t in start["tools"]] else start["job"]
        except (OSError, ValueError, KeyError):
            return ""

    def answer(self, number, yes, text=None):
        """Settle a question. Yes makes the new words yours, or your own `text` instead. It also
        closes any other question about that entry, so the newest has to come first."""
        try:
            questions = self.memory.questions()
            [q] = [q for q in questions if q.number == number] or [None]
            if yes and q and (newer := [p.number for p in questions[questions.index(q) + 1:]
                                        if {w.number for w in p.was} & {w.number for w in q.was}]):
                raise Refused(f"#{newer[-1]} is a newer question about the same entry. Answer that first.")
            # Your own words for something on the page stay on the page.
            if text is not None and q and page.read(number, q.text) and not page.read(number, text):
                text = q.text.split("\n")[0] + "\n" + text
            return self.memory.answer(number, yes, text)
        except (LookupError, PermissionError) as error:
            raise Refused(str(error)) from error

    def _approved(self, number):
        return self.folder / "approved" / f"{number}.txt"

    def approve(self, number, reviewed=None):
        """Copy a draft into approved/, if everything it rests on still stands. If something
        else its writer had read has changed, or an open question decides whether it stands, raises
        ReviewFirst and writes nothing, until it is called with the code from that. A new change or
        question makes a new code.

        Entries are never edited, so its number stands for exactly the words the owner read.
        """
        self.meeting.fold()
        self._catch_up()
        if number not in self._drafts:
            raise Refused(f"There is no draft #{number}.")
        path = self._approved(number)
        if path.exists():
            raise Refused(f"#{number} is already approved.")
        try:
            look = self.look(number)
            with self.memory.release(number, look) as text:
                if (look.unlisted or look.asked) and reviewed != (code := _code(number, look)):
                    raise ReviewFirst(number, look, code)
                if self.files and not self.files.unchanged():
                    raise PermissionError("One of your files changed just now. Look at the draft again.")
                if look.unlisted:
                    self._reviewed.add(number, [c.shown for c in look.unlisted])
                part = path.with_suffix(".part")   # so half a draft never looks approved
                part.write_text(text.removeprefix(MARK), encoding="utf-8")
                part.rename(path)
        except (LookupError, PermissionError) as error:
            raise Refused(f"Not approved. {error}") from error
        return path


def _events(f):
    """The events in a job's record, and how many bytes of it are whole lines."""
    whole = f.read()
    whole = whole[:whole.rfind(b"\n") + 1]
    return [json.loads(line) for line in whole.splitlines()], len(whole)


def _code(number, look):
    """Short, the same every time, and different for any other draft, set of changes or questions."""
    seen = number, sorted(c.shown for c in look.unlisted), sorted(q.number for q in look.asked)
    return hashlib.sha256(repr(seen).encode()).hexdigest()[:6]
