"""Where should a letter wait for the owner? The made-up mailbox over many days. Scripted and free.

    python -m smallest.mailbox_days [--days 400]

At 8:00 three right letters wait. Mail comes in evenly until 17:00, and one mail in twenty makes one of the letters wrong. At a random time the owner
looks, reads each letter for a minute and says yes, which sends it. Each letter is looked at again 15 minutes, 1 hour and 3 hours later, to count the ones that later mail made wrong. The assistant looks for mail every so many minutes, and a job takes it one minute.

    yes first  The owner says yes in a screen of ours, and the assistant reads the news before the letter goes (`Checked.send` with `look`).
    opening    The same, and the assistant also weighs every letter again when the owner opens them, before they read them.

Letters that wait in the owner's own Drafts did worse, and were tried at d6afe02. The scripted assistant always sees what a mail means.
So this counts what each way does, and not whether a real model gets it right.
"""
import argparse
import random
import re
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

from tests.scripted import Scripted

from . import mailbox
from .checked import UNREAD, Stopped
from .mailbox import QUIET, Box, Mailroom
from .weeks import at

NOW, WHEN, DAY, LETTERS, MATTERS, JOB, READS = at("0201T08:00"), "Mon, 01 Feb 2027 08:00:00 +0100", 9 * 60, 3, 1 / 20, 1, 1
LATER = (15, 60, 180)      # minutes after the yes, at which a letter that went out is looked at again
WAYS = ("yes first", "opening")
FULL = 8       # one day in so many is played to the end, to count the jobs. The others stop when the owner is done.
mailbox.shown = lru_cache(1000)(mailbox.shown)       # the same mail is read many times


def GO(k):
    return "verdict", {"name": f"letters/{k}.txt", "word": "GO"}


def letter(k, v):
    return f"To: p{k}@example.org\nSubject: Fact {k}\n\nFact {k} is {v}."


class Day:
    def __init__(self, top, way, every, mails, rng, fails=0, full=True):
        self.full, self.rng, self.fails, self.count = full, rng, fails, Counter()
        (Path(top) / "files").mkdir()
        self.box = Box(Path(top) / "mail")
        self.room = Mailroom(top, self.box, None, "", lambda: NOW)
        self.facts, self.minute, self.busy, self.news, self.done = [1] * LETTERS, 0, False, False, False
        self.room.work("Write.", Scripted([("write", {"name": f"letters/{k}.txt", "text": letter(k, 1)}) for k in range(LETTERS)] + [GO(k) for k in range(LETTERS)], "Done."), NOW, "", owner=False)
        self.events = [(rng.uniform(0, DAY), self.arrive) for _ in range(mails)]
        looks = rng.uniform(0, DAY)
        self.events += [(looks, self.yes if way == "yes first" else self.opening)]
        if every:
            start = rng.uniform(0, every)
            self.events += [(start + i * every, self.look) for i in range(int((DAY - start) / every) + 1)]
        self.events.sort(key=lambda e: e[0])

    def until(self, minute):
        while self.events and self.events[0][0] <= minute:
            self.minute, does = self.events.pop(0)
            does()
        self.minute = minute

    def at(self, minute, does):
        self.events = sorted([*self.events, (minute, does)], key=lambda e: e[0])

    def arrive(self):
        self.news = True
        if self.rng.random() < MATTERS:
            k = self.rng.randrange(LETTERS)
            self.facts[k] += 1
            self.box.arrive("a@example.org", "News", f"Fact {k} is now {self.facts[k]}.", WHEN)
        else:
            self.box.arrive("a@example.org", "Lunch", "Soup.", WHEN)

    def model(self):
        def read(results):
            names = [x.split(" · ")[0] for x in results[0].split("\n") if x.endswith(UNREAD) or x.startswith("letters/")]
            return [("read", {"name": n}) for n in names] or QUIET

        def put_right(results):
            self.until(self.minute + JOB)
            if self.rng.random() < self.fails:
                raise ConnectionError
            news = {int(k): v for k, v in re.findall(r"^Fact (\d) is now (\d+)\.", "\n".join(results), re.M)}
            there = [k for k in range(LETTERS) if (self.room.desk / f"letters/{k}.txt").exists()]
            return [("write", {"name": f"letters/{k}.txt", "text": letter(k, v)}) for k, v in news.items() if k in there] + [GO(k) for k in there] or QUIET
        self.count["jobs"] += 1
        return Scripted([("files", {})], read, put_right, QUIET)

    def look(self):
        """One look for mail. A look that falls in a job is passed over."""
        if self.news and not self.busy and (self.full or not self.done):
            self.busy = True
            self.room.model = self.model()
            if not self.room.look():
                self.count["jobs"] -= 1
                self.news = False
            self.busy = False

    def right(self, text):
        k, v = re.search(r"^Fact (\d) is (\d+)\.", text, re.M).groups()
        return self.facts[int(k)] == int(v)

    def next(self, does, k):
        if k + 1 < LETTERS:
            does(k + 1)
        else:
            self.done = True

    def opening(self):
        if self.busy:
            return self.at(self.minute + JOB / 4, self.opening)
        self.busy, began, before, self.room.model = True, self.minute, self.count["jobs"], self.model()
        self.room.open()
        self.busy = False
        if self.minute == began:
            self.count["jobs"] = before
        self.count["waits"] += self.minute - began
        self.yes()

    def yes(self, k=0):
        if self.busy:       # it waits until the job is done
            return self.at(self.minute + JOB / 4, lambda: self.yes(k))
        path = self.room.desk / f"letters/{k}.txt"
        text, word = path.read_text(), self.room.word(f"{k}.txt") or "GO"

        def go():
            if self.busy:
                return self.at(self.minute + JOB / 4, go)
            self.busy, began, right = True, self.minute, self.right(text)
            before, self.room.model = self.count["jobs"], self.model()
            try:
                self.room.yes(f"{k}.txt", text, word, self.room.new(text))
                self.count["right" if self.right(text) else "wrong"] += 1
                for later in LATER:
                    self.at(self.minute + later, lambda later=later: self.count.update([later] if not self.right(text) else []))
            except Stopped:
                self.count["right held" if right and self.right(text) else "wrong held"] += 1
            if self.minute == began:        # no job was needed
                self.count["jobs"] = before
            self.count["waits"] += self.minute - began
            self.busy = False
            self.next(self.yes, k)
        self.at(self.minute + READS, go)


def one(way, every, mails, days, fails=0):
    count = Counter()
    for i in range(days):
        with tempfile.TemporaryDirectory() as top:
            day = Day(top, way, every, mails, random.Random(f"{i} {mails} {every}"), fails, i % FULL == 0)
            day.until(DAY + 60 + LATER[-1])
            count += day.count if i % FULL == 0 else Counter({k: v for k, v in day.count.items() if k != "jobs"})
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=400)
    days = parser.parse_args().days
    cells = [(w, e, 20, 0) for e in (0, 180, 15) for w in WAYS] + [("opening", 180, m, 0) for m in (5, 100)] + [("opening", 180, 20, .3)]
    with ProcessPoolExecutor() as pool:
        found = [pool.submit(one, w, e, m, days, f) for w, e, m, f in cells]
        for (w, e, m, f), c in zip(cells, (x.result() for x in found)):
            print(f"{m:3} mails, {f'a look every {e:3} min' if e else 'no looks between    '}, {'3 in 10 jobs fail, ' if f else ''}{w:9}: "
                  f"sent right {c['right']:4}, sent wrong {c['wrong']:3}, right but not sent {c['right held']:3}, wrong and stopped {c['wrong held']:3}, "
                  f"jobs a day {c['jobs'] / len(range(0, days, FULL)):4.1f}, the owner waits {c['waits'] / days:.1f} min, "
                  f"made wrong by later mail {' '.join(str(c[x]) for x in LATER)}", flush=True)


if __name__ == "__main__":
    main()
