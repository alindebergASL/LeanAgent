"""Where should a letter wait for the owner? The made-up mailbox over many days. Scripted and free.

    python -m smallest.mailbox_days [--days 400]

At 8:00 three right letters wait. Mail comes in evenly until 17:00, and one mail in twenty makes one of the letters wrong. At a random time the owner
looks, reads each letter for a minute and sends it. The assistant looks for mail every so many minutes, and a job takes it one minute.

    stays      The letters are in the owner's Drafts all the time. The assistant changes them when it has read something that matters.
    put away   The same, but nothing is in Drafts while something is unread (`Mailroom`).
    yes first  The owner says yes in a screen of ours, and the assistant reads the news before the letter goes (`Checked.send` with `look`).
    opening    The same, and the assistant also reads the news when the owner opens the letters, before they read them.

A draft that the owner has opened is sent, also if it is put away or changed while they read. The scripted assistant always sees what a mail means.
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
from .mailbox import QUIET, Box, Mailroom, shown
from .weeks import at

NOW, WHEN, DAY, LETTERS, MATTERS, JOB, READS = at("0201T08:00"), "Mon, 01 Feb 2027 08:00:00 +0100", 9 * 60, 3, 1 / 20, 1, 1
WAYS = ("stays", "put away", "yes first", "opening")
FULL = 8       # one day in so many is played to the end, to count the jobs. The others stop when the owner is done.
mailbox.shown = shown = lru_cache(1000)(shown)       # the same mail is read many times


class Stays(Mailroom):
    def lay_out(self):
        real, looked = self.unread, self.looked
        self.unread, self.looked = lambda: [], [n for n in self.names() if n.startswith("letters/")]
        try:
            return super().lay_out()
        finally:
            self.unread, self.looked = real, looked


def letter(k, v):
    return f"To: p{k}@example.org\nSubject: Fact {k}\n\nFact {k} is {v}."


class Day:
    def __init__(self, top, way, every, mails, rng, fails=0, full=True):
        self.full, self.rng, self.fails, self.count = full, rng, fails, Counter()
        (Path(top) / "files").mkdir()
        self.box = Box(Path(top) / "mail")
        self.room = (Stays if way == "stays" else Mailroom)(top, self.box)
        self.facts, self.minute, self.busy, self.news, self.done = [1] * LETTERS, 0, False, False, False
        self.room.work("Write.", Scripted([("write", {"name": f"letters/{k}.txt", "text": letter(k, 1)}) for k in range(LETTERS)], "Done."), NOW, "")
        self.room.lay_out()
        self.events = [(rng.uniform(0, DAY), self.arrive) for _ in range(mails)]
        looks = rng.uniform(0, DAY)
        self.events += [(looks, {"yes first": self.yes, "opening": self.opening}.get(way, self.opens))]
        if every:
            start = rng.uniform(0, every)
            self.events += [(start + i * every, self.look) for i in range(int((DAY - start) / every) + 1)]
        self.events.sort(key=lambda e: e[0])

    def until(self, minute):
        while self.events and self.events[0][0] <= minute and not (self.done and not self.full):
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
            return [("write", {"name": f"letters/{k}.txt", "text": letter(k, v)}) for k, v in news.items() if (self.room.desk / f"letters/{k}.txt").exists()] or QUIET
        self.count["jobs"] += 1
        return Scripted([("files", {})], read, put_right, QUIET)

    def look(self):
        """One look for mail. A look that falls in a job is passed over."""
        if self.news and not self.busy:
            self.busy = True
            if not self.room.turn(self.model(), NOW, ""):
                self.count["jobs"] -= 1
                self.news = False
            self.busy = False

    def right(self, text):
        k, v = re.search(r"^Fact (\d) is (\d+)\.", text, re.M).groups()
        return self.facts[int(k)] == int(v)

    def opens(self, k=0):
        found = [(n, t) for n, raw in self.box.all("drafts").items() if f"\nFact {k} is" in (t := shown(raw))]
        if not found:
            self.held(k)
            return self.next(self.opens, k)

        def send():
            number, text = found[0]
            self.count["right" if self.right(text) else "wrong"] += 1
            self.box.drop(number)
            self.news = True
            self.next(self.opens, k)
        self.at(self.minute + READS, send)

    def held(self, k):
        path = self.room.desk / f"letters/{k}.txt"
        self.count["right held" if path.exists() and self.right(path.read_text()) else "wrong held"] += 1

    def next(self, does, k):
        if k + 1 < LETTERS:
            does(k + 1)
        else:
            self.done = True

    def opening(self):
        if self.busy:
            return self.at(self.minute + JOB / 4, self.opening)
        began, self.news = self.minute, True
        self.look()
        self.count["waits"] += self.minute - began
        self.yes()

    def yes(self, k=0):
        if self.busy:       # it waits until the job is done
            return self.at(self.minute + JOB / 4, lambda: self.yes(k))
        path = self.room.desk / f"letters/{k}.txt"
        text = path.read_text()

        def go():
            if self.busy:
                return self.at(self.minute + JOB / 4, go)
            self.room.fetch()
            self.busy, began, right = True, self.minute, self.right(text)

            def look(words):
                self.room.work(words, self.model(), NOW, "")
                self.room.fetch()
            try:
                self.room.send(f"{k}.txt", text, look)
                self.count["right" if self.right(text) else "wrong"] += 1
            except (Stopped, ConnectionError):
                self.count["right held" if right and self.right(text) else "wrong held"] += 1
            self.count["waits"] += self.minute - began
            self.busy = False
            self.next(self.yes, k)
        self.at(self.minute + READS, go)


def one(way, every, mails, days, fails=0):
    count = Counter()
    for i in range(days):
        with tempfile.TemporaryDirectory() as top:
            day = Day(top, way, every, mails, random.Random(f"{i} {mails} {every}"), fails, i % FULL == 0)
            day.until(DAY + 60)
            count += day.count if i % FULL == 0 else Counter({k: v for k, v in day.count.items() if k != "jobs"})
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=400)
    days = parser.parse_args().days
    cells = [(w, e, 20, 0) for e in (1, 5, 15, 60) for w in WAYS] + [(w, 0, 20, 0) for w in WAYS[2:]]
    cells += [(w, 15, m, 0) for m in (5, 100) for w in WAYS] + [(w, 15, 20, .3) for w in WAYS]
    with ProcessPoolExecutor() as pool:
        found = [pool.submit(one, w, e, m, days, f) for w, e, m, f in cells]
        for (w, e, m, f), c in zip(cells, (x.result() for x in found)):
            print(f"{m:3} mails, {f'a look every {e:2} min' if e else 'no looks between   '}, {'3 in 10 jobs fail, ' if f else ''}{w:9}: "
                  f"sent right {c['right']:4}, sent wrong {c['wrong']:3}, right but not sent {c['right held']:3}, wrong and stopped {c['wrong held']:3}, "
                  f"jobs a day {c['jobs'] / len(range(0, days, FULL)):4.1f}, the owner waits {c['waits'] / days:.1f} min", flush=True)


if __name__ == "__main__":
    main()
