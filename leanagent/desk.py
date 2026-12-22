"""The owner's side: one folder with the rules, the memory, a record of each job, and the
drafts the owner approved. The assistant has no tool that reaches any of it directly."""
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
                look = self.memory.look(number)
            except LookupError:
                look = Look("missing from the memory", "")
            state = f"approved; now {look.state}" if self._approved(number).exists() else look.state
            yield number, replace(look, state=state, text=look.text.removeprefix(MARK))

    def _approved(self, number):
        return self.folder / "approved" / f"{number}.txt"

    def approve(self, number, warn=lambda was, now: None):
        """Copy a draft into approved/, if everything it rests on still stands. Calls
        warn(was, now) for a change to something the model had read and did not list as used.

        Entries are never edited, so its number stands for exactly the words the owner read.
        """
        self._catch_up()
        if number not in self._drafts:
            raise Refused(f"There is no draft #{number}.")
        path = self._approved(number)
        if path.exists():
            raise Refused(f"#{number} is already approved.")
        try:
            with self.memory.release(number, warn) as text:
                part = path.with_suffix(".part")   # so half a draft never looks approved
                part.write_text(text.removeprefix(MARK), encoding="utf-8")
                part.rename(path)
        except (LookupError, PermissionError) as error:
            raise Refused(f"Not approved. {error}") from error
        return path
