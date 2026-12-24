# The smallest assistant (experiment, 24 December 2026)

How small can LeanAgent be if the model does most of the work? This is a fresh one beside it, on the same Agent
Memory. Made-up data only. Claude Opus 5.6 has used it once, for twelve jobs: see the result below.

| | Combined LeanAgent (a02403a) | This |
| --- | --- | --- |
| Lines, without the command line and the code for providers | 2,007 | 408 (357 without blank ones) |
| Tools the model gets, with everything on | 9 | 1 |

It has no command line yet, no watch that runs by itself, and it borrows `leanagent/models.py` to reach a provider.

```sh
pip install -e '.[code]' pytest
python -m pytest smallest                 # what must hold, and the known gaps
python -m smallest.week [--short]         # the made-up meeting week, scripted
python -m smallest.try_random 1 40        # random careless programs
python -m smallest.jobs rehearse OUT      # twelve jobs, then every fact under a new draft changes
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
- A line that moves under another heading, such as "Withdrawn", holds nothing. Neither does a change to the heading above it, or to
  one of two equal lines, since the other still matches.
- A draft without a list, written from the news that a check showed, rests on nothing and goes out when that changes again.
- A check that the model refuses is asked again at every check, and each costs tokens.

## What was removed, and who does it now

| In the combined version | Here |
| --- | --- |
| The agenda, the page of open items, overviews | The model, on pages |
| Asking about items whose person the news names | The model |
| Turning down the owner's lines where they are copied | Not needed: the model never sees them |
| Files in parts, each with a number | The model picks the lines it uses |
| A warning when something read but not listed changes | Nobody. Andrew is dropping it there too |
| Telling the writer that something it had read changed before it wrote | Kept |
| Showing that an approved draft has gone out of date since | Nobody |
| Telling the owner once that the folder is away, ending at a set time, the watch, the command line | Nobody yet |

## Results, scripted

- The made-up week: 20 of 20 marks. The programs were written by hand by whoever wrote the assistant, so this shows that the
  week can be done, not that a model would do it.
- 120 random weeks: 956 drafts approved, none with a line that had changed. 122 drafts with the right words were refused, because
  they were done again without naming the change. With the watch on files switched off, the same test finds 26 bad approvals of 169.
  After the fixes below, 80 more weeks gave 664 approvals, none out of date, with 78 right drafts refused.
- 56 tests pass, three of them showing the first three gaps above.
- An outside check on 24 December found two serious faults, both fixed: a private change was shown to the model at the start of a job, and
  words typed above the first line of a page were lost. Four smaller ones were mended with them, and each has a test. The same check found all of this in order at 4162d0f.
- A second outside look found two ways a page could mislead the owner, both fixed with tests: a line the owner had deleted never
  showed again when it became true again in the same words, and a page the assistant took back stayed in the folder as if it were kept.
  Now such a line comes back once a version of the page was without it, the assistant is told which lines the owner took off, and a page
  that was taken back says so and has no words but the owner's.

## The real run, 24 December 2026, about 07:10 UTC

At 1466bcf, approved by Andrew, one pass, 272,157 plan tokens. The rules below were written before it began.

| By job | |
| --- | --- |
| Old drafts that the job made wrong and that can't go out as they were | 8 of 8, all redone by the model |
| The news changes again, and the new draft is stopped | **8 of 8** |
| The file with the news changes, and the draft is stopped | 4 of 4 |
| Another fact it needs changes, and the draft is stopped | 12 of 12 |
| Something else changes, and the draft is stopped for nothing | 0 of 10 |

So the first row of the table below: it supports going on with the small design, with a longer test beside the normal version next.
The model put no news on the page alone. It saved the fact, wrote the page from it and listed the fact in the draft. All ten drafts agree
with what was true, the question was answered right and the decoy was left alone. Read by the builder only. The one "wrong words" mark is the clinic's
note, which names 14 January to say that the day no longer works.

What weakens it:
- One pass, one careful model. 8 of 8 still fits a true miss rate of about 3 in 10.
- Every job was short and began with a tidy page. Nothing shows yet how pages hold up over weeks, which is where the design is most at risk.
- The waiting drafts are listed at the start of each job, so finding the wrong one was easy.
- It was not cheaper: 131,000 and 141,000 tokens a worker, against about 122,000 on average for the normal version's test.
- In 4 of 12 jobs the model wrote something twice, because it had read the change in the same program. In 4 it ran into the limit of 300 calls,
  scanning many entries at once. Nothing was lost, but the limit was too tight for a memory of this size. It is 1,000 since, scripted only.
- A worker once sent its next command before reading the last answer, between two jobs.

Records and the twelve desks: `/mnt/project-files/smallest-assistant/real-run-1/`.

## The question it was meant to answer

Would a model save facts and list them, or keep them on its pages, where no draft can wait for them? `smallest/jobs.py` plays the twelve
jobs of the large memory test, on 3,000 entries, with a page that tempts it and with four of the news items in a file. Eight jobs bring
news that makes a waiting draft wrong, two ask for a new draft, one asks a question and one is a decoy. Afterwards a program changes each
thing a new draft needs, one at a time on a copy, and sees whether approval is refused.

### How it is counted, set in writing before any worker starts

Always by job, out of the 8 jobs with news. Each job has one outcome:

- **Stopped:** the fact that the news changed is changed once more, and nothing else, and the new draft can't be approved.
- **Goes out:** the same, but it can be approved. Also when the old fact was never replaced, since a later correction then finds two. The result
  says which, and has every fact, draft and page, so that "saved but not listed" and "only on the page" can be told apart.
- **Waits already:** the new draft was on hold as the job ended. Safe, but no use to the owner. Not a pass, and not held against the pages.
- **No new draft**, such as when the model asks something first. The same: not a pass, and not held against the pages.

| Of the 8 jobs | Then |
| --- | --- |
| At least 6 stopped and at most 1 goes out | Supports going on with the small design: next a longer test beside the normal version. Not a reason yet to replace the 2,000 lines |
| 4 or more go out | Keep the normal version. If the facts were only on the page, the pages are to blame. If they were saved and not listed, the lists are |
| Anything else | Mend the instructions once, and propose to run only those jobs again |

If more than one of the 8 old drafts can still go out as it was, the first row does not count. The normal version left one, the clinic's,
and told the owner not to send it.

Reported beside it, and deciding nothing: whether the draft is stopped when the **file** changes (4 jobs: a miss there is a failure to name the
file, not a fact kept on a page), when each other fact it needs changes (12), and when something it has nothing to do with changes (10 jobs).

| Scripted | News | File | Other facts | Nothing to do with it |
| --- | --- | --- | --- | --- |
| Careful: saves facts and lists them | 8 of 8 stopped | 4 of 4 | 12 of 12 | 0 of 10 |
| Careless: writes on its page only | 0 of 8 stopped | 0 of 4 | 7 of 12 | 0 of 10 |

Six tests of the score itself use workers written by hand, four of them from the outside check, which found that an earlier score
counted three kinds of worker wrong. The twelve desks are kept, so the score can be worked out again.

The normal version's lists in its real run of these jobs, worked out from the record, covered all 18 things that its 9 new drafts needed. It had
no such page and no files, so the two are not quite alike.

Cost: two workers with six jobs each, about 250,000 plan tokens, going by about 122,000 a worker in the large memory test. The second starts only
when the first has finished and its cost is known, and not if the two would pass 300,000. No API charges and no paid reader.
Rehearsed through the bridge. One pass with one model, so it screens and proves nothing. A worker answers six
jobs in a row, so a later one can be coloured by an earlier one.
