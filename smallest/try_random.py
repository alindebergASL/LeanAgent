"""Random weeks in which the model is as careless as its programs allow. python -m smallest.try_random SEED ROUNDS

It writes drafts and notes from lines of a file, does old drafts again in the old words without the change on the
list, and mixes both in one program. Lines change, move, go and come back in between, also in the middle of a job.
No draft may be approved that repeats a line which is no longer in the file.
"""
import random
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.scripted import Scripted

from .assistant import DRAFT, Desk, Refused


def main(seed, rounds):
    rng, count = random.Random(seed), Counter()
    for _ in range(rounds):
        with TemporaryDirectory() as top:
            path = Path(top, "files/a.md")
            path.parent.mkdir()
            lines = [f"- Person{i}: thing {i} by day 1" for i in range(5)]
            write = lambda: path.write_text("\n".join(lines))
            write()
            desk = Desk(Path(top, "desk"), path.parent)

            def edit():
                i, what = rng.randrange(5), rng.random()
                lines[i] = "" if what < .2 else f"- Person{i}: thing {i} by day {rng.randint(1, 3)}"
                if what > .8:
                    lines[i], lines[i - 1] = lines[i - 1], lines[i]
                write()

            def program(_):
                if rng.random() < .3:
                    edit()
                said = []
                for _ in range(rng.randint(1, 3)):
                    have, old = [x for x in lines if x], desk.drafts()
                    if old and rng.random() < .5:
                        e = rng.choice(old)
                        listed = [n for n in desk.owner.open(e.number)[0].rests_on if desk.owner.open(n)[0].author != "assistant"
                                  or not desk.owner.open(n)[0].text.startswith(DRAFT)]
                        said.append(f"draft({e.text[len(DRAFT):]!r}, {listed}, replaces={e.number})")
                    elif have:
                        x = rng.choice(have)
                        said.append(f"n = line('a.md', {x!r})" + (f"\nn = save('Noted: ' + {x!r}, [n])" if rng.random() < .5 else "")
                                    + f"\ndraft({x!r}, [n])")
                    if rng.random() < .2:
                        said.append("print(find('Person', 50))")
                return [("run", {"program": "\n".join(said)})]
            for _ in range(5):
                desk.work("A job.", Scripted(*[program] * rng.randint(1, 3), "Done."))
                if rng.random() < .7:
                    edit()
                for e in desk.drafts():
                    good = e.text[len(DRAFT):] in lines
                    try:
                        desk.approve(e.number)
                        count["approved, right" if good else "APPROVED, OUT OF DATE"] += 1
                    except Refused:
                        count["refused, right words" if good else "refused, out of date"] += 1
    print(seed, dict(count))
    return count["APPROVED, OUT OF DATE"]


if __name__ == "__main__":
    sys.exit(bool(main(int(sys.argv[1]), int(sys.argv[2]))))
