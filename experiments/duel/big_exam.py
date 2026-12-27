"""The 63 questions of the three-month story from the mail alone, with about ten times the mail under them.

    python -m experiments.duel.big_exam build OUT SAID [PER_DAY [SEED]]     free: the mail of three months at PER_DAY (58 gives about 3,900 files), and the owner's words from SAID
    python -m experiments.duel.big_exam serve OUT                           a real run over the bridge: one worker, one job
    python -m experiments.duel.big_exam score OUT

SAID is desk/said of a finished run of smallest.months, so the owner's words are the files a real assistant was given. The exam itself is
`smallest.months.play(OUT, "mails")` unchanged: everything but the mail and the owner's words is removed, and the questions and the judging are the same.
"""
import shutil
import sys
from pathlib import Path

from smallest import months
from smallest import months_story as story


def build(out, said, per_day=58, seed=1):
    top = Path(out) / months.PARTS[-1]
    run = months.Months(top, per_day)
    run.events = story.events(per_day, seed)
    for d in map(story.day, story.workdays()):
        run.arrive(d)
    run.room.fetch()
    shutil.copytree(said, top / "desk" / "said", dirs_exist_ok=True)
    return len(run.room.names())


if __name__ == "__main__":
    what, out, *more = sys.argv[1:]
    if what == "build":
        print(build(out, more[0], *map(int, more[1:])), "files")
    elif what == "serve":
        months.serve(Path(out).resolve(), "mails")
    else:
        found = months.judge((Path(out) / "mails" / "answers.txt").read_text())
        print(sum(v == "right" for v in found.values()), "of", len(found), {k: v for k, v in found.items() if v != "right"})
