# The smallest assistant (experiment, 24 December 2026)

How small can LeanAgent be if the model does most of the work? This is a fresh one beside it, on the same Agent
Memory. Made-up data and scripted replies only: **no real model has used it.**

| | Combined LeanAgent (a02403a) | This |
| --- | --- | --- |
| Lines, without the command line and the code for providers | 2,007 | 359 |
| Tools the model gets, with everything on | 9 | 1 |

It has no command line yet, no watch that runs by itself, and it borrows `leanagent/models.py` to reach a provider.

```sh
pip install -e '.[code]' pytest
python -m pytest smallest                 # what must hold, and the known gaps
python -m smallest.week [--short]         # the made-up meeting week, scripted
python -m smallest.try_random 1 40        # random careless programs
```

## How it works

- **One tool, `run`.** The model writes a Python program that searches, reads, saves, drafts and keeps pages. It runs in
  Monty: no network, no files of its own, 5 seconds. A program saves all or nothing.
- **Pages** take the place of the agenda, the page of open items and the overviews. The model decides which to keep. Each
  job begins with all of them, the drafts that wait, and what changed under any that are on hold.
- **`line(file, words)`** saves one line of a file as an entry. If the line changes, the program puts the new one in its place,
  and the memory's own rules hold what rests on it. This takes the place of cutting files into parts.
- **`check`** gives the model the difference in the files. There is no code for meetings: the owner asks for the agenda in `rules.txt`.

## What stays in code, because the model can't be left with it

1. **What counts as read.** Without this, one line of a program does every stopped draft again in its old words. An entry
   counts as read only once all its text was printed, and only for programs written after that.
2. **Noticing that a file changed**, and putting the new line in the place of the old.
3. **The owner's own lines.** They are cut out before the model sees a page, so there is nothing to leak or to match words for.
   The price: the assistant can't act on them or say that one is out of date, and they move to the foot of the page.
4. **Approval**, and showing an open question first.
5. **A time limit on saving.** Eighty saves in one program took 4 to 35 seconds, and nobody else can use the memory meanwhile.

## What breaks

Each of the first three has a test that shows it.

- A draft that leaves a fact off its list goes out when that fact changes, with no warning. The combined version has the
  same gap once warnings are dropped.
- A new line that overrules an old one ("Luis has until Thursday after all") holds nothing, since the old line is still there.
  The model is shown the new line at the next check.
- **A fact kept only on a page isn't watched.** Rewording a page holds nothing, so a draft that lists the page goes out with the
  old fact. The model has to save facts as entries, and only the instructions say so. This gap is new here.
- Nothing knows what is due. The model is asked at the first check of each day, not at noon when something falls due.
- Left out: telling the owner once that the folder is away (a check just stops with an error), ending at a set time, more
  than plain text files.

## Results, scripted

- The made-up week: 20 of 20 marks. The programs were written by hand by whoever wrote the assistant, so this shows that the
  week can be done, not that a model would do it.
- 120 random weeks: 956 drafts approved, none with a line that had changed. 122 drafts with the right words were refused, because
  they were done again without naming the change. With the watch on files switched off, the same test finds 26 bad approvals of 169.
- 33 tests pass, three of them showing the gaps above.

## The run that would answer the real question

Would a model save facts and list them, or keep everything on pages? `python -m smallest.week RESULTS --short --model bridge:LABEL`
plays five checks, one fresh worker each. Rehearsed without a model. About 400,000 plan tokens, going by 82,000 a worker in the
last meeting week, and about 90,000 for a fresh reader. No API charges. Not started. One pass gives no rates.
