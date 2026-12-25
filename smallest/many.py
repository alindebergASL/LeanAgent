"""Plain files with one check, when there are many files and mail comes in all day. Scripted and free.

    python -m smallest.many [--days 200]

Each morning at 8:00 the assistant reads what is new, and three letters wait. Some time before 17:00 the owner reads all three and says yes to them, one after the other.
Mail comes in evenly over the day. One mail in twenty changes a fact that one of the letters gives; the rest has nothing to do with them.
The scripted assistant reads every file that is marked, and puts right exactly the letters that a mail changes. So this counts what the check does,
and not whether a real model sees what a mail means.
"""
import argparse
import random
import re
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tests.scripted import Scripted

from .checked import UNREAD, Checked, Stopped
from .weeks import at

NOW, DAY, LETTERS, MATTERS = at("0201T08:00"), 9 * 60, 3, 1 / 20
VOLUMES, FILES = (0, 1, 5, 20, 50, 100), (10, 100, 300, 1000)
ABOUT = "Notes about the hall, the chairs, the lights and who has the key. " * 22      # about 1,450 characters, as long as a short mail


class Office:
    def __init__(self, top, files, minutes=1):
        self.top, self.minutes, self.mails, self.jobs, self.read = Path(top), minutes, [], 0, 0
        (self.top / "files/mail").mkdir(parents=True)
        for i in range(files):
            (self.top / f"files/old-{i:04}.md").write_text(f"{i}. {ABOUT}")
        self.desk, self.facts = Checked(self.top), {}

    def arrive(self, until):
        """The mail up to this minute."""
        while self.mails and self.mails[0][0] <= until:
            _, n, fact = self.mails.pop(0)
            if fact is not None:
                self.facts[fact] += 1
            (self.top / f"files/mail/{n:04}.txt").write_text(ABOUT if fact is None else f"Fact {fact} is now {self.facts[fact]}.")

    def job(self, minute=None, write=None):
        """Read what is marked, put right the letters it changes. With `minute`, mail goes on arriving while it works."""
        def read(results):
            marked = [x.partition(" · ")[0] for x in results[0].split("\n") if x.endswith(UNREAD)]
            return [("read", {"name": n}) for n in [*marked, *(f"letters/{k}.txt" for k in range(LETTERS) if (self.desk.desk / f"letters/{k}.txt").exists())]] or "Nothing new."

        def put_right(results):
            self.read += sum(map(len, results))
            if minute is not None:
                self.arrive(minute + self.minutes)
            text = "\n".join(results)
            news = {int(k): int(v) for k, v in re.findall(r"^Fact (\d+) is now (\d+)\.", text, re.M)}
            return [("write", {"name": f"letters/{k}.txt", "text": f"Fact {k}: {v}"}) for k, v in news.items() if (self.desk.desk / f"letters/{k}.txt").exists()] or verdicts(results)

        def verdicts(_):
            return [("verdict", {"name": f"{k}.txt", "word": "GO"}) for k in range(LETTERS) if (self.desk.desk / f"letters/{k}.txt").exists()] or "Done."
        self.jobs += 1
        self.desk.work("Look at the files.", Scripted([("files", {})], read, put_right, verdicts, "Done."), NOW, "", owner=False)
        if write:
            self.desk.work("Write.", Scripted([("write", {"name": f"letters/{k}.txt", "text": f"Fact {k}: {v}"}) for k, v in write.items()], verdicts, "Done."), NOW, "", owner=False)


def one(mail, reread, days=200, files=20, minutes=1, seed=1):
    """What came of the first yes to each letter."""
    rng, count = random.Random(f"{seed} {mail}"), dict.fromkeys(("right, goes out", "right, held", "wrong, goes out", "wrong, held", "jobs"), 0)
    with tempfile.TemporaryDirectory() as top:
        office = Office(top, files, minutes)
        office.job()
        for _ in range(days):
            for p in (office.top / "files/mail").iterdir():
                p.unlink()
            office.facts = dict.fromkeys(range(LETTERS), 1)
            office.job(write=office.facts)
            office.jobs = 0
            office.mails = [(t, n, rng.randrange(LETTERS) if rng.random() < MATTERS else None)
                            for n, t in enumerate(sorted(rng.uniform(0, DAY) for _ in range(mail)))]
            minute = rng.uniform(0, DAY)
            office.arrive(minute)
            read = {k: (office.desk.desk / f"letters/{k}.txt").read_text() for k in range(LETTERS)}     # he reads all three first
            for k in range(LETTERS):
                right = read[k] == f"Fact {k}: {office.facts[k]}"

                def look(words):
                    nonlocal minute
                    office.job(minute)
                    minute += minutes
                try:
                    office.desk.send(f"{k}.txt", read[k], look if reread else None)
                    right = read[k] == f"Fact {k}: {office.facts[k]}"
                    result = "goes out"
                except Stopped:
                    result = "held"
                count[f"{'right' if right else 'wrong'}, {result}"] += 1
            count["jobs"] += office.jobs
            for folder in ("letters", "sent"):
                for p in (office.desk.desk / folder).iterdir():
                    p.unlink()
    return count


def size(files):
    """What many files cost: the first reading, the list in every job, and the time the check takes."""
    with tempfile.TemporaryDirectory() as top:
        office = Office(top, files)
        office.job()
        first, listed = office.read, len(office.desk.call("files", {}, NOW))
        began = time.perf_counter()
        office.desk.unread()
        return first, listed, (time.perf_counter() - began) * 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=200)
    days = parser.parse_args().days
    share = lambda c, a, b: f"{c[a]:4} of {c[a] + c[b]:4}"
    with ProcessPoolExecutor() as pool:
        cells = [(m, r, t) for m in VOLUMES for r, t in ((False, 1), (True, 1), (True, 10))]
        found = [pool.submit(one, m, r, days, 20, t) for m, r, t in cells]
        for (m, r, t), f in zip(cells, found):
            c = f.result()
            print(f"{m:3} mails a day, {f'reread, {t:2} min' if r else 'no reread     '}: right ones held {share(c, 'right, held', 'right, goes out')}, "
                  f"wrong ones out {share(c, 'wrong, goes out', 'wrong, held')}, extra jobs a day {c['jobs'] / days:.2f}", flush=True)
    for n in FILES:
        print("{:4} files: first reading {:9,} characters, the list {:7,}, the check {:.0f} ms".format(n, *size(n)))


if __name__ == "__main__":
    main()
