"""Can an assistant that keeps no notes find the newest word on a fact by looking twice? Free, scripted, on the three-month story.

    python -m experiments.rival.second_try PER_DAY [SEED [LATER]]      LATER: how many later mails of each sender the second look shows, 20 if not given

First try: one search for each fact, as smallest/months.py counts it. Where the newest mail is not shown, two things are counted:
- whether the newest mail has any of the telling words of the question at all (if not, no search by words on that question can find it);
- whether a second look finds it: the later mails of whoever wrote the mails that the first search showed, newest first, 20 at most.
A script stands in for the model, so this shows what can be reached, not what a model would do.
"""
import re
import sys
import tempfile
from functools import lru_cache

from smallest import checked
from smallest import months_story as story
from smallest.months import COMMON, Months
from smallest.plain import show

LATER = int(sys.argv[3]) if len(sys.argv) > 3 else 20


def main(per_day, seed=1):
    with tempfile.TemporaryDirectory() as top:
        run = Months(top, per_day)
        run.events = story.events(per_day, seed)
        for d in map(story.day, story.workdays()):
            if said := run.arrive(d):
                (run.room.desk / "said").mkdir(exist_ok=True)
                (run.room.desk / f"said/2027-{d[:2]}-{d[2:]} 17.00, 1.txt").write_text(said)
        run.room.fetch()
        checked.show = lru_cache(None)(show)
        texts = {n: " ".join(show(p).split()) for n, p in run.room.names().items()}
        sender = {n: m[1] for n, t in texts.items() if (m := re.search(r"From: (.*?) <", t))}
        count = {"first try": 0, "second look": 0, "still missed": 0}
        rows_out, no_word, other_sender, extra = [], 0, 0, 0
        for key, (question, short) in story.FACTS.items():
            history = story.history(key)
            rows = [next(n for n, t in texts.items() if " ".join(text.split()) in t) for *_, text in history]
            newest = rows[-1]
            shown = [x.split(".txt: ")[0] + ".txt" for x in run.room.search(short).split("\n")]
            if newest in shown:
                count["first try"] += 1
                continue
            telling = {w.lower() for w in re.findall(r"\w+", question + " " + short)} - COMMON
            body = texts[newest].split("Subject: ")[-1].lower()
            has = sorted(w for w in telling if w in body)
            no_word += not has
            people = list(dict.fromkeys(sender[n] for n in shown if n in sender))[:5]
            other_sender += sender.get(newest, "said") not in {sender.get(r, "said") for r in rows[:-1]}
            later = []
            for who in people:
                first = min(n for n in shown if sender.get(n) == who)
                later += sorted((n for n in sender if sender[n] == who and n > first), reverse=True)[:LATER]
            extra += sum(len(texts[n].split("Subject: ")[-1][:200]) + 40 for n in later)
            found = newest in later
            count["second look" if found else "still missed"] += 1
            rows_out.append(f"  {key:15} {'found by second look' if found else 'STILL MISSED':20} words of the question in the newest mail: {', '.join(has) or 'none'}; written by {sender.get(newest, 'the owner')}")
        missed = count["second look"] + count["still missed"]
        print(f"{len(texts)} files: " + ", ".join(f"{k} {v}" for k, v in count.items()) + f" of {len(story.FACTS)}")
        print(f"  of the {missed} not shown at first: {no_word} have no telling word of the question, {other_sender} were written by somebody who never wrote about it before; a second look shows about {extra // max(missed, 1):,} characters more")
        print("\n".join(rows_out))


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 1)
