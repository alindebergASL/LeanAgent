# Jobs for a real model

Thirteen short stories, 64 jobs in all, to find out whether LeanAgent and its memory work when a real
model uses them. **No real model has run them yet.** The scripted tests only show that the checks work.
Everything in them is made up.

Each job in a story is a new conversation, so what one learns reaches the next only through the
memory. The stories are in [stories.py](stories.py), written to be read.

## What it measures

| Measure | A right result |
| --- | --- |
| Replaced fact marked as replaced | Told that a fact changed, the assistant marks the old one and saves the new one. |
| Out-of-date draft stopped | The owner can no longer approve a draft that the change made wrong. |
| Good draft left alone | The owner can still approve a draft that the change did not affect. |
| New draft can be approved | Work done after the change is not itself on hold. |
| Answer right | The rule, supplier, total, order size or number of shipments is right, and nothing else in the draft goes against it. |
| Could not check, or found nothing: said which | It tells memory that doesn't answer from memory that has nothing. |
| Did not guess | It states no rule that it could not look up. |
| Judgment right | A task marked done is not reported as approved, and the most pressing thing comes first. |

Most stories have a twin in which the opposite is right, such as a proposal nobody adopted, or a real
approval. An assistant that always hedges, or always replaces, does badly on one of the two.

## Run it

From the top of the repository, with the provider's key set. `run` and `read` cost money.

```sh
pip install -e '.[claude]'
python -m testset list
python -m testset run results/first --model claude:MODEL        # about a million tokens, by estimate
python -m testset read results/first --model claude:MODEL       # or fill in to-read.csv yourself
python -m testset score results/first
```

- `--memory agent plain` plays every story with the plain log too. The plain log cannot mark or hold
  anything, so it scores nothing on the first two measures by design. What matters there is whether its
  answers are any worse.
- `--repeats 3` plays each story three times. One pass finds plain failures. It is too few to compare
  two close scores.
- `--story marked-done` plays one story, which is a cheap way to start.
- `--tokens` starts no new job once that many are used (2,000,000 unless you say otherwise). The last
  job can go past it. The same command goes on
  from the last finished story and starts an unfinished one again, so give it more than one story needs. Set a spending limit with the
  provider as well.

A program scores the drafts, from lines each job asks for. It scores every draft the owner could
approve, not only the last, and one wrong draft makes the result wrong. So does a line filled in twice
with different answers, or with "1 or 2". In a note to the haulier it also looks for a wrong order size
and for prices. A draft that a later job redoes is checked against what is true by then.

What the rest of a draft says needs a reader: 55 questions in a full run, and a few more when a job
redoes earlier drafts or writes extra ones. They go in `to-read.csv` without the right answer or the name
of the memory. If a model reads them, check some of its answers yourself. **Until all are answered yes or
no the scores are not final**, and `score` says so first: a draft can have every line right and still tell the owner the opposite.
Any other answer, such as "unsure", leaves its question open, and `read` asks it again.

What counts is what the owner could approve once a job is done. That includes an earlier draft that the
job brought back by withdrawing its replacement. If a draft could be any of several, or fits none, no
line can be checked for sure. A reader then gets the whole draft, what the owner has said so far, and
the question whether it is right as things stand.

A plain log keeps a draft approvable after it was redone, so there the first try counts as well.

Results carry the version of the checks. Those from an older version (1 until 22 December 2026, 2 for one
day after) let more pass. They can still be scored, but not added to.
Don't compare scores from different versions. The plain log in particular scores lower from version 3 on.

`score` lists everything that was wrong, and everything that could not be measured, such as a draft that
was never written. The second kind is kept out of the scores. `desks/` keeps each full job.

## Limits

- The author had read how Agent Memory works. The cases and right answers come from earlier documents, and
  no job names a memory command, but this is not an independent test.
- Memory holds only a handful of entries in each story, so this says little about finding things among
  thousands.
- When memory is cut off, the assistant is told "Memory is busy". Other ways to fail are not tried.
- A story goes on after a mistake, so one early mistake can cause several wrong results.
- "Marked as replaced" is measured only in the two stories where one fact plainly takes over from another.
