"""The owner's side: one folder with the rules, the memory, a record of each job, and the
drafts the owner approved. The assistant has no tool that reaches any of it directly."""
import json
import os
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from .loop import work
from .memories import MEMORIES, existing


class Refused(Exception):
    """The draft was not approved, and why."""


class Desk:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.memory = (kind := existing(folder))(self.folder / kind.file)

    @classmethod
    def init(cls, folder, memory="agent"):
        folder = Path(folder)
        folder.mkdir(mode=0o700, parents=True)   # refuses a folder that is already there
        for name in ("jobs", "approved"):
            (folder / name).mkdir()
        (folder / "rules.txt").touch()
        kind = MEMORIES[memory]
        kind(folder / kind.file, create=True).close()
        return cls(folder)

    def close(self):
        self.memory.close()

    def work(self, job, model, today=None, **limits):
        """Have the model do one job. Without a rules file it does not start."""
        rules = (self.folder / "rules.txt").read_text(encoding="utf-8")
        name = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S-%f}"
        with self._record(name) as record:
            return work(job, model, self.memory.session(name), rules,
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

    def drafts(self):
        """Every draft, oldest first: (number, state, text)."""
        found = {}
        for path in sorted((self.folder / "jobs").glob("*.jsonl")):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    event = json.loads(line)
                    if event["event"] == "draft":
                        found[event["number"]] = None
        for number in found:
            state, text = self.memory.look(number)
            if self._approved(number).exists():
                state = f"approved; now {state}"
            yield number, state, text

    def _approved(self, number):
        return self.folder / "approved" / f"{number}.txt"

    def approve(self, number):
        """Copy a draft into approved/, if everything it rests on still stands.

        Entries are never edited, so its number stands for exactly the words the owner read.
        """
        if number not in [n for n, _, _ in self.drafts()]:
            raise Refused(f"There is no draft #{number}.")
        path = self._approved(number)
        if path.exists():
            raise Refused(f"#{number} is already approved.")
        try:
            with self.memory.release(number) as text:
                part = path.with_suffix(".part")   # so half a draft never looks approved
                part.write_text(text, encoding="utf-8")
                part.rename(path)
        except (LookupError, PermissionError) as error:
            raise Refused(f"Not approved. {error}") from error
        return path
