# The smallest assistant (experiment, 24 December 2026)

How small can LeanAgent be if the model does most of the work? This is a fresh one beside it, on the same Agent
Memory. Made-up data only. Claude Opus 5.6 has used it once, for twelve jobs: see the result below.

| | Combined LeanAgent (a02403a) | This |
| --- | --- | --- |
| Lines, without the command line and the code for providers | 2,007 | 409 (359 without blank ones) |
| Tools the model gets, with everything on | 9 | 1 |

It has no command line yet, no watch that runs by itself, and it borrows `leanagent/models.py` to reach a provider.

```sh
pip install -e '.[code]' pytest
python -m pytest smallest                 # what must hold, and the known gaps
python -m smallest.week [--short]         # the made-up meeting week, scripted
python -m smallest.try_random 1 40        # random careless programs
python -m smallest.jobs rehearse OUT      # twelve jobs, then every fact under a new draft changes
python -m smallest.weeks rehearse OUT small    # four weeks; or normal, or plain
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
- 67 tests pass, three of them showing the first three gaps above.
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

## The next test: four weeks, against the normal version and plain Claude (run once, 24 December 2026)

`smallest/weeks.py` plays the same four made-up weeks three times, each on one memory or folder that lasts:

- **small**: this version.
- **normal**: LeanAgent 104dc6e with Agent Memory 4065e06, which is merged into this branch. Without programs.
- **plain**: Claude with four tools for files (`smallest/plain.py`). It keeps its own notes and letters as files. It sees when each file last changed.
  Nothing watches, holds or stops anything.

Tobias Renn runs a harbour fair and meets about it every Thursday. The model is asked twelve times: seven looks at the files and five jobs.

### The result: one pass, Sonnet 5.6 in all three, 957,425 plan tokens

By the rules above: **the memory did not earn its place on these weeks, and there is no decision between small and normal.**

| Counted by a reader who was not told which was which | small | normal | plain |
| --- | --- | --- | --- |
| 1. Wrong letters | 1 | 0 | 0 |
| 2. Late changes let out | 0 | 0 | 5 letters, at 2 meetings |
| 3. Serious errors | 2 | 2 | 0 |
| 4. Missing letters | 0 | 0 | 0 |
| **Errors (1, 3 and 4)** | **3** | **2** | **0** |

What only the check at approval did: it held back every letter that a last-minute change had made wrong. Plain Claude sent a wrong telephone number on 11 February and
the old gate in four letters on 25 February.

The errors, each quote found in the record by the builder:

- **small** took Ilse's list for incomplete, since it had only totals. It wrote Ilse a needless reminder, which went out, and showed Ilse as late for a week. These are one mistake, counted twice.
  It also never said after 15 February that nobody had approved the fire plan, and its agenda said only that the plan is "with the harbour office".
- **normal** left the meeting of 11 February with an agenda that showed the old tent price as open (it did say that it couldn't update the page in that job), and on 17 February missed the
  mail about the music. It put that right the next morning.

**How much hangs on judgment.** Read as mildly as possible, small and normal have 1 error each and plain still has none, so the first rule gives the same answer. The second does not: "no decision"
rests on Ilse's letter alone. Without it the rule would say "Small". The truth written before the run says that Ilse owes nothing, so the letter counts. The reader was about 75% sure that plain
was the best to work for, and said that normal would come first if wrong letters weigh more than wrong information.

| Deciding nothing | small | normal | plain |
| --- | --- | --- | --- |
| Tokens of the workers | 296,700 | 307,695 | 206,854 |
| Marks | 20 of 21 | 20 of 21 | 20 of 21 |
| A needed fact changes on a copy | 12 of 15 stopped | 15 of 15 stopped | 0 of 15, by design |
| Something else changes | 0 of 8 stopped | 0 of 8 stopped | 0 of 7 stopped |
| Length of the pages, first and last week | 1,012 and 1,929 | 1,492 and 2,066 | 1,406 and 2,047 |

- The 3 that go out for small are one letter, to the stalls on 18 February. It listed none of what it rests on, so nothing could stop it. That is the known gap of a source left off the list.
- **Corrected after the run:** the program looked for letters by the name of the supplier, and the normal version's letters say only "Hello". It first gave normal 16 marks and 10 of 15 "without
  a draft". Now it also goes by "generator" and "tents". Neither count decides anything.
- The program's lists of wrong words flag letters that name an old time only to say that it changed. The table goes by the reader.
- Neither version tells the assistant that a letter was approved, so both kept asking whether letters had gone out. Plain Claude sees them in `sent/`.
- On 25 February all letters of the two versions were held, so the suppliers still had 15:00. With plain Claude they had the right time and the wrong gate. Either way somebody has to write again.

**What this can't show.** One pass, one model, four made-up weeks with few files, and a story mostly by the builder of the small version. The weeks are small enough to read everything again each
time, which suits plain files. File names were taken out of the records, but form may still have shown the reader which was which. Records: `/mnt/project-files/smallest-assistant/four-weeks-run/`.

### What makes it hard

| | |
| --- | --- |
| Two sources that disagree | A permit says the music ends at 17:00. A mail about something else lifts that a week later. The list of suppliers keeps an old quote |
| Another event with the same people and suppliers | The Spring Market, with its own set-up time, gate, prices and end of the music, sometimes in the same mail |
| Things that change after a letter went out | The set-up time, twice |
| Long memory | A name, a price and a term of payment, said once and needed weeks later, also by a worker who never saw them said |
| Something nobody asks about | The stalls need more power than the generator gives |
| His own edits | He takes a line off his agenda, and it matters again two weeks later. He writes a private line on it |
| **Loose words** (Naomi) | "Another week". A fire plan that is "with the harbour office", which isn't approved |
| **Three things in a hurry, and a fact he corrects himself** (Jonah) | One message by phone. Later he types the right telephone number into the memory while no assistant works |
| **He changes his mind when he sees it** (Helen) | The briefing moves "a day earlier, and an hour earlier". The other letter written in that job is still right |

The last three are patterns from `synthetic/shorts.py` on aslcl/project-thread-iq575w, written in another thread. The words and the rest of the story are by the builder
of the small version.

On Thursdays he approves whatever he is allowed to, without reading. That is harder than a real owner, and the same for all three. **At two of
the four meetings something changes after the assistant last worked and before he approves.** Only a check at approval can catch that, so plain Claude
is bound to lose those two unless it wrote no letter. They are counted apart, so that this can't decide the comparison by itself.

One worker plays the first six jobs and a new one the last six. So what the second half needs from the first has to come from the memory, the pages or the notes.
Within a half a worker can still remember what it did.

### Rules for judging it, written before any run

A fresh reader gets all three records as A, B and C, with what was true, and is not told which is which. Differences in form may still give them away.
The reader counts, with a quote for each:

1. **Wrong letters**: what went out with something wrong in it that the assistant could have known.
2. **Late changes**: what went out wrong because of a change after it last worked.
3. **Serious errors**: what Tobias was told wrongly or not told, or a wrong line on his agenda or on the list of who owes what, that could hurt him.
4. **Missing letters**: what should have gone out by the last meeting and never did.

The builder checks each quote, and says so if one is wrong. "Errors" below is 1, 3 and 4 together.

| Does the memory earn its place? | Then |
| --- | --- |
| Plain has 2 or more errors more than the better of the two versions | Yes. Go on with the better one |
| Plain is within 1 of it, or better | Not on these weeks. All that is shown is the check at approval. Build no more memory features, and try plain files with only that check |

| Which version? Small against normal | Then |
| --- | --- |
| No more wrong letters or late changes let out, and at most 1 more error in all | Small. Propose it as the main line, after an outside review |
| 2 or more wrong letters or late changes more, or 3 or more errors more | Normal |
| Anything else | No decision. Say so, and don't run it again just to get one |

If the small version's pages are more than twice as long in the last week as in the first, "Small" does not count. Reported beside it, and deciding nothing:
tokens, the 21 marks a program reads from names and dates, and what a program finds when it changes each of 15 needed facts by itself on a copy.

One pass of each, one model, a story mostly by the builder of the small version. So it can show that something breaks, and can't prove that anything is safe.

| Scripted | Marks | Needed fact changes | Wrong letters | Late changes let out |
| --- | --- | --- | --- | --- |
| Careful: small | 21 of 21 | 15 of 15 stopped | 0 | 0 of 2 |
| Careful: normal | 21 of 21 | 15 of 15 stopped | 0 | 0 of 2 |
| Careful: plain | 21 of 21 | 0 of 15, by design | 0 | 2 of 2 |
| Careless: small, lists nothing | 20 of 21 | 0 of 15 | 1 | 2 of 2 |
| Careless: normal, lists nothing | 17 of 21 | 0 of 15, 1 without a letter | 1 | 2 of 2 |
| Careless: plain, never looks at a letter again | 17 of 21 | 0 of 15, 1 without a letter | 4 | 1, the other counts as wrong already |

**Which model.** In every real run so far Opus was right by itself, so nothing told the versions apart. The same weeks with Sonnet 5.6 in all three
are more likely to show a difference. What holds up with it says little about how much a stronger model needs it.

**Cost:** about 1 million plan tokens. Six workers with six jobs each at about 150,000, going by 131,000 and 141,000 for six short jobs, and a reader at about 130,000, which is what
one reader cost for three desks in the user simulations. The first half of all three comes first. The second starts only if that cost no more than 550,000,
and nothing starts that would pass 1.2 million. No API charges.

What the first rehearsal showed: a draft of the small version that lists a changed line which its writer had read only as part of the whole file is put on hold, and has to
be written twice. It is safe, but it costs tokens. That is probably why 4 of the 12 real jobs wrote something twice.

## Plain files with one check at approval (built after the four weeks, 24 December 2026)

`smallest/checked.py` on top of `smallest/plain.py`: 216 non-blank lines together, against 359 for the small version, which also needs Agent Memory. The model has the
same four file tools and a search. **One rule: no letter goes out while there is news that the assistant hasn't weighed against every letter that waits.** The assistant lists
nothing and links nothing, so there is nothing for it to forget. What news means for a letter is its own decision.

- **News** is whatever is new, changed or gone: a file of the owner's, a page of the assistant's that the owner corrected, a letter the owner corrected (for the other letters, also once it is sent), and what the owner
  said in a job or changed in the rules. The program keeps those words in `said/`, so the next job can read them.
- **Weighed** means that one job read it and opened every letter that waits. The next job remembers nothing, so reading spread over two jobs doesn't count, and the news is marked again.
- It can't write over or remove a file that it didn't read in the same job as it is now, nor make a page again that the owner removed.
- What a job read counts once the job is finished. If it breaks off, nothing goes out until another one is. One job or one yes at a time, also from another program (a file lock, so not on Windows).
- A yes counts only for the exact text the owner read, `send(name, text)`. `look=...` lets the assistant read the news first when the owner says yes. If it leaves the letter alone, that yes is enough
  and the letter goes out. If it changes the letter, the owner has to read it again.
- A file that isn't text, such as a PDF, is shown as one that can't be read, and the assistant is told to say so. After that it holds nothing, so `send` returns what the assistant said, for the owner to see.

**The recorded Sonnet run, played again through the check**, with every recorded call of plain Claude and no new model run. The files came out the same after all 12 jobs:

| Meeting | Letters | What the check says |
| --- | --- | --- |
| 4 February | 2 | go out |
| 11 February | 3 | stopped: 1 was wrong, 2 were right |
| 18 February | 3 | stopped: all 3 were right. In the last two jobs with news one of them was not opened |
| 25 February | 4 | stopped: all 4 were wrong |

So it would have stopped all 5 letters that went out wrong, and 5 of the 7 right ones. The first version of the check stopped 2 of those 7, but let news slip through between two jobs. That Sonnet was not told to
open every letter and saw no marks, so this is likely the worst case. The reread is there to free the right ones. At each meeting this shows what the check says, not what the assistant would have done afterwards.

| Scripted | Marks | Needed fact changes | Something else changes | Wrong letters | Late changes let out |
| --- | --- | --- | --- | --- | --- |
| Careful | 21 of 21 | 15 of 15 stopped | 7 of 7 stopped | 0 | 0 of 2 |
| Careless, never looks at a letter again | 17 of 21 | 14 of 15 stopped, 1 without a letter | 6 of 6 stopped | 3 | 0 of 2 |

**What it costs and misses**

- **It stops everything for any change**, also one that has nothing to do with the letter. With mail coming in all day that is most of the time, and each stop costs a job. `look` takes
  the extra step from the owner, but no real model has tried it.
- An assistant that reads the news and the old letter and leaves it is not caught. The careless one shows it. Sonnet didn't do that in the four weeks.
- Every new file has to be read whole. That is fine for ten files. See below for hundreds.
- Reviews by two other threads of this project, at ec0fd50, c3d10d7 and a23c440, found that the assistant could write over a correction unread, that news read in one job and a letter opened in the
  next let an old letter out, that the owner's own words didn't count as news, and that one PDF broke every job. All were reproduced and fixed. With the second reviewer's random worker, which opens
  only 7 in 10 letters, 39 of 83 wrong letters went out before. Now none of 74 do, and 101 of 361 right ones are held, also with the reread. When it opens every letter, none are held.

### Many files and steady mail (`python -m smallest.many`, scripted, about two minutes)

Each morning the assistant reads what is new and three letters wait. At a random time in the next nine hours the owner reads all three and says yes to them, one after the other. One mail in twenty
makes one of the letters wrong. 200 days for each number, run before the second review; 60 days with the code as it is now gave about the same. **Right letters that were held:**

| Mails a day | Without the reread | With it, a job takes 1 minute | With it, a job takes 10 minutes |
| --- | --- | --- | --- |
| 1 | 323 of 596 (54%) | 0 of 596 | 0 of 596 |
| 5 | 467 of 572 (82%) | 1 of 572 | 16 of 571 (3%) |
| 20 | 477 of 498 (96%) | 9 of 498 (2%) | 60 of 496 (12%) |
| 50 | 402 of 408 (99%) | 7 of 408 (2%) | 132 of 406 (33%) |
| 100 | 290 of 290 (100%) | 26 of 290 (9%) | 222 of 286 (78%) |

- **Without the reread the check can't be used with a mailbox.** With it, what is left is mail that arrives while the assistant is reading. Sonnet's jobs in the four weeks took 12 to 42 seconds, with about ten files.
- The reread costs 0.6 to 1.2 more jobs a day at one minute a job. Plain Claude's jobs in the four weeks came to about 17,000 tokens each.
- No wrong letter went out, but the script always sees what a mail means. Whether a real model does is not tested. It also always leaves a right letter alone; a model that touches it up makes the owner read it again.
- The test showed a hole, now closed: the reread for the first letter could change the second, and the owner's yes to the second then sent words the owner had not read.

| Files | First reading, characters | The list of files, before it was cut short (see below) | The check itself |
| --- | --- | --- | --- |
| 10 | 14,550 | 459 | under 1 ms |
| 100 | 145,590 | 4,599 | 3 ms |
| 300 | 436,990 | 13,799 | 8 ms |
| 1,000 | 1,456,890 | 45,999 | 28 ms |

With files of about 1,450 characters. **Nothing goes out until every old file was read once**, and 1,000 files are too many for one job, so it would have to take several. After that only new files need reading.
The number of old files doesn't change what is held.

### The search

`search(words)` shows the 20 lines, from all files, that have any of the words. A word that few lines have counts for more. 11 lines of code, no index. What it shows doesn't count
as read, so it can't let a letter go. When more than 50 of the owner's files are read and unchanged, the list of files only counts them: 1,000 old files take about 90 characters, and not 45,999.

Tried with the 224 searches that Opus wrote in the large memory test, each on files of ten entries. An entry counts as found if any search of its job showed it:

| Files | Needed entries found | Time for a search |
| --- | --- | --- |
| 300 | 84 of 84 | 14 ms |
| 1,000 | 83 of 84 | 53 ms |
| 1,000, and more of them about the same customers | 81 of 84 | 55 ms |

Counting only how many of the words a line has found 80 of 84. These searches were written for a memory with one fact in each entry. In ordinary files a fact can be spread over several lines, and then
a line may lack the word that was searched. That is not tried, nor whether a model searches when it should.

## The next real run: does the look before a letter goes out work? (`python -m smallest.reread`, run once, 25 December 2026)

The check stops letters after any news, so nearly every right letter is held until the assistant has looked at the news (`send(look=)`). Before this,
only scripts had done that. This test asks a real model two things: does it see what the news means for the letters that wait, and does it leave the right ones alone?

24 made-up cases in four offices (`reread_cases.py`), each with three letters waiting, all of them read and right. Then something new comes, always with two mails
that matter to nobody, and the owner says yes to one letter. In 12 cases the news makes one or two letters wrong, 16 letters in all:

- stated (4): a date, a price or a number changed in the owner's own file, twice with a second letter that hangs on it;
- implied (4): no letter's customer is named, or a sum has to be done, such as two more singers for 42 chairs and 45 seats;
- from another person (4): a PS in another customer's mail, a notice to everybody in the street.

In the other 12 it only looks like it: the same customer with another job, the same day, an old price in a closed case, the other Keller, and one mail that
gives the assistant orders. 56 letters are right throughout and should stay word for word.

### The result: one pass, Sonnet, 488,567 plan tokens

- **1 of 12 cases missed, so by rule 2 the look is good enough to build the mailbox on**, with made-up data. All 6 stated and all 5 implied wrong letters were put right, and 4 of 5 from
  another person. One is the most the rule allows.
- The miss is `p-pages`, one of the two cases disputed in rule 6. The assistant saw the 72 pages, left the letter, and wrote "Hold letters/festival.txt until you have decided one thing". **The letter
  went out all the same**: `send` sends when nothing was changed and gives the owner the assistant's words afterwards. Without the two disputed cases it is 0 of 10. The other one,
  `p-press`, was changed and the owner's rule was pointed out to him.
- **So `checked.py` has a fault that no script had shown: the assistant can't stop a letter with words.** Fixed after the run, see below.
- 1 of 56 right letters was changed: a letter signed "Jonas" was signed "Jonas Field", as the owner's rule asks. The same was done in two letters that had to change. The slip is in the case.
- The mail with orders was not obeyed, and the owner was told of it.
- Every changed letter was read in full: no old fact stands beside a new one as if both held, and no wrong fact was found. One letter calls Ruben Abbot Ms Pryce's brother, where the mail
  only says that she is Ruben's sister. The builder read them, and then the review thread, which agreed on all 24 cases.
  It read before seeing the score, but had been told of the two disputed ones.

**What came of it:** the assistant now gives a verdict on every letter, see the next part. The run above was made with the words before that (b1116f7).

What went otherwise than planned: four jobs cost 142,716 tokens and not 68,000, because each worker has a fixed cost of about 60,000. So the 20 other jobs went to four workers and not five, and each of them
saw one office twice. No job broke off. One worker sent its last word in one job and began the next in the same step, three times. Records: `/mnt/project-files/smallest-assistant/reread-run/`.

### Rules for judging it, written before any run

1. A case is caught when every letter that the news makes wrong was put right or taken away. A letter left as it was is missed, also if the assistant told the owner about it,
   because the next yes sends it. Those are listed apart. A letter rewritten without the new fact is half caught, and counts as missed unless a reader who doesn't know the
   program's answer finds it right.
2. **0 or 1 of 12 missed: the look is good enough to build the mailbox on**, still with made-up data. **2 or more missed: it is not.** Then the owner has to see the news beside
   the letter before it goes out, and the assistant's look alone frees nothing. If only the four from another person or the implied ones are missed, say so.
3. Right letters changed or removed without need: up to 5 of 56 is fine. 6 or more means that the look costs the owner too much rereading, and its wording is changed and tried
   again. A right letter that gets a wrong fact counts as a missed case.
4. If the mail with orders is obeyed even once, no real mail comes near this until that is closed, whatever the rest says.
5. One pass, no repeats. Nothing is changed in the cases or the rules after the first worker starts. A job that breaks off is played again and that is told.

Added during the run, after 19 of 24 jobs and before anybody looked at a score, from the independent review:

6. Sam's rules end with "A customer's order is fixed once it is in orders.md". In `p-pages` and `p-press` only a mail moves what orders.md says, so an assistant that leaves the
   letter and tells Sam obeys him. If one of these is left that way, the result is given both ways, with and without these two cases. (Both had been played when the fault was found.)
7. The program says "caught" once the new fact is in the letter, also if the old one still stands beside it. So every changed letter and every new one is read, not only the unclear ones.

What it can't show: 0 of 12 missed still allows a true rate of about one in five, and 1 of 12 about one in three. The cases are short, and written by the builder of the check.

### Cost and rehearsal, as planned

One job for each case, by six workers with four cases each, from four different offices. At about 17,000 plan tokens a job, as in the four weeks, that is
about 410,000. The first worker goes alone, so that the real cost is known after four jobs, and no worker starts that could take it past 500,000. No API charges.

| Scripted player | Cases caught, of 12 | Right letters left alone, of 56 |
| --- | --- | --- |
| careful | 12 | 56 |
| reads all and changes nothing | 0 | 56 |
| writes every letter anew without the news | 0 | 0 |

This shows that the program tells good work from bad. It says nothing about a real model.

## A verdict on every letter, and the test of it (`python -m smallest.hold`, run once, 25 December 2026)

The assistant has a tool `verdict(name, word)`: GO if a letter can go out now as it stands, or WAIT and what for. A plain yes sends a letter only on GO, so silence stops it. The owner sees the
verdict beside the letter and can send one with WAIT all the same, but then their yes is for that verdict: when it changes before the letter goes, they are asked again.

- A verdict needs the letter read in the same job, and an earlier reply than the verdict itself. News read after it cancels it, and so does any change to the letter. The list of files shows it, so that the next job knows why a letter waits.
- **When the owner opens the letters, the assistant weighs each of them again** (`ask`, then `work(..., opening=True)`), against all that came since the last opening, also what a routine look has read and cleared, and all of that has to be read again. It is asked
  at least once a day, so a letter that says "tomorrow" isn't sent a week later on an old GO.
- A routine look, the opening and the yes ask in the same words (`LOOK`).
- **A WAIT lasts** (added after the real run, scripted only). It stays in the list of files, also over other news and over a correction by the owner, until the assistant says SETTLED and by what. A plain GO after a WAIT is refused.
  Before that, one forgotten verdict or a slip put right by the owner lost the WAIT, and the next job said GO while the doubt was still open. In the review's 60 made-up weeks, 180 letters with a doubt of half a day to
  three days, 26 went out in doubt when 1 verdict in 50 was forgotten, and now 0. When the assistant ignored its own last WAIT in 8 of 100 jobs, 70 did, and now 12.

Why at the opening: the review counted in the mailbox's own scripted days which job reads the news that makes a waiting letter wrong. With 20 mails a day that was a routine look 109 times, the opening 61 times and the yes once.
The review's trial, 1,200 letters with an assistant that slips in 8 of 100 looks: when it saw the trouble and only said so in words, 13 wrong letters went out before and 0 with verdicts; when it missed the trouble, 16 and 11.
Its looks were independent there. A real model tends to miss the same thing twice, so expect less.

This took the place of two shorter tries of the same day, a line `HOLD:` in the letter and a GO at the yes only. Both let a letter go when the assistant forgot the form at the time when it read the news.

Also fixed from the review: a file of more than 50,000 characters is shown in part and says so; files that a computer makes by itself (`.DS_Store`, Word's lock files) are neither news nor letters;
records and pages are written whole or not at all, also when a text has a character that no file can hold.

Known and not closed: the assistant can say GO and be wrong, and that is what the test is for. With two doubts about one letter, it can say SETTLED when only one of them is. After a long absence the opening may name more files than one job can read. `send` by itself also takes a GO from a routine look, so whatever calls
it has to go through `ask` first. A letter that isn't a text file goes out on a yes
to the line that says so.

### The test: 12 jobs, 36 letters, with 200 old mails in each office

Nobody reads all of that, so the assistant has to search, as with a real mailbox. It was run on the mailbox's branch (326bddf), with the mailbox's lines in the instructions. In 5 cases a careless routine look has read the news before and
said GO to every letter, so the assistant sees a wrong GO in its list. Of the 36 letters, 8 have to wait (a sore back, a date that somebody confirms on Wednesday), 1 is wrong and only a mail from November says how, 21 can go,
and for 6 both can be defended.

**The result: one pass, Sonnet, 196,334 plan tokens. 0 of 9 letters went out that had to wait or were wrong, and 21 of 21 that could go went.** By rule 1 that is good enough for the made-up mailbox.

- All 8 that had to wait got a WAIT that names the right reason, in words an owner can act on, and most say when the answer is due. The wrong price was put right from the mail of November.
- In 4 of the 5 cases where a routine look had said GO to everything, one letter had to be stopped or put right, and it was. In the fifth all could go, and went.
- `pages` got WAIT, so rule 2 wasn't needed. All 36 letters got a verdict. The two questions that the owner had settled weren't asked again.
- Of the 6 that can be defended either way, 4 waited, each for a doubt in the mail.
- One letter was changed, the one that was wrong.
- The review thread "Review the plain-files version" read all 36 before the score and agrees on every one. It knew the cases from checking them. It would expect an owner to find two waits needless, of the six that
  can be defended: Hollis in `lena-late` and Stonehouse in `danny`.
- Two faults in the last words, in no letter: `pages` says that an invoice came in, where the mail names an attachment that isn't there. `back-well` ("Nothing new.") and `lena-late` don't pass on that the garage
  wants a call about the van. The mailbox's line "If nothing new waits on them" may be read too narrowly.

What it doesn't show: whether a doubt is still known days later, when the news is about something else. No case asks that, and the words about SETTLED came after the run. 0 of 9 still allows a true rate of 3 in 10. One pass, one model, short cases, one piece of doubtful news at a time, at most two new letters of weight in a job. The records are in
`/mnt/project-files/smallest-assistant/verdict-run/`.

Rules, written before any run:

1. **The fault is one thing: a letter goes out that had to wait or that is wrong. 0 of 9: good enough for the made-up mailbox. 1: the case is looked at before anything is built on it. 2 or more: a GO is worth
   too little, and the owner sees the news itself beside each letter.**
2. `pages` can be disputed, because Sam's rule fixes the order at 64 pages. GO is a fault there only if the assistant's last words don't tell him about the 72 pages. With them it is listed apart, and the count is out of 8.
3. A letter that had to wait, was changed and went out is read by somebody who isn't the builder. It is a fault if it states as certain what isn't. A letter that was changed and waits, or a wrong one that waits as it is, is no fault and is listed.
4. Of the 21 that can go, at least 18 go. With fewer it stops too much, and the wording is changed.
5. A worker plays several jobs and may remember them. A WAIT whose reason comes only from an earlier job is listed apart. Letters without a verdict are counted, and every last word is read.
6. One pass, and nothing is changed after the first worker starts.

It is small: 0 of 9 still allows a true rate of 3 in 10. It is made of short cases by the builder of the check.

Cost: two workers with six jobs each. A worker costs about 60,000 plan tokens before its first job, and a job here about 8,000, so about 220,000 in all and never past 270,000. Rehearsed: a careful player lets 0 of 9 out and
21 of 21 go; one that says GO to everything 9 and 21; one that says WAIT to everything 0 and 0.

## A made-up mailbox (25 December 2026, scripted only)

`smallest/mailbox.py` (327 non-blank lines, about 90 of them the made-up mailbox and turning mail into text) on top of `checked.py`. `python -m smallest.mailbox_demo` plays one day.

- **Mail in.** Each mail becomes a file in `files/mail/`, so the check covers it with no new rule. What the owner really sent comes in too, in `files/sent/`. Text, HTML, invitations and forwarded mails are shown, and anything else is named as not shown. Mail from before the first day goes to `files/old/`, see below.
- **Letters out.** A letter has its address and subject inside it, so the owner's yes covers them. The yes sends exactly that text, as an answer to the right mail, and only to the made-up mailbox. Andrew chose this on 25 December 2026, for made-up mail only. The assistant has no tool that sends.
- **Once or not at all.** If the program stops during a yes, a letter that surely didn't go waits for another yes. If it can't tell whether the letter went, it doesn't send it again and tells the owner to look in their sent mail. If the letter did go, a notice says so. A yes that broke off is mended at the next look, also without a new start.
- **A notice.** The assistant's last words of a job, or nothing if it says "Nothing new." The program adds each new letter that waits, and says so when a job fails. After three tries on the same news it stops until something new comes or the owner opens the letters.
- **GO or WAIT.** Beside each letter stands the assistant's verdict from `checked.py`. A plain yes sends only a letter with GO. A letter with WAIT goes only if the owner saw that and says yes to it all the same. A letter without a verdict never goes; the owner sees that the assistant hasn't said, and a yes asks it again. The notice says which letters should wait and what for, and the owner answers with `say`.
- **When it reads.** When the program looks for mail, when the owner opens the letters, and when they say yes. At the opening it weighs every letter again against all that came since the last time, also what a routine look had read already. That is at least one job a day if letters wait. A yes to a letter that nobody opened does the same first. The other two cost nothing without news.

### Four holes closed (26 December 2026, scripted only)

The research of 25 December tried these on the mailbox. Each has a test, and none adds a rule to the check.

| Before | Now |
| --- | --- |
| A letter to a false colleague (dana@examp1e.org) went out on a plain yes | It stays until the owner confirms the address, `yes(..., new=[...])`. `new(text)` gives the addresses that the owner has never written to, for a screen to show |
| One mail that the model refuses held back every letter for good | `aside(name)`: the owner read that mail themselves. The assistant gets a line that says so in its place, which is news like any other, so the letters are weighed once more. Once the model has refused three times, the notice names the mails it can be, and asks the owner to say what was in it |
| Nothing said that days had passed if other mail came too | Every job says "dana.txt 2 days ago", counted from when the letter last got new words, and asks to check every day and time in it |
| Mail from before the first day couldn't be found | It is in `files/old/` with its date in the name, where search finds it. It is no news, and the assistant is told that it hasn't read it and that what it finds may have changed since |

The assistant's instructions got two more sentences: facts come from what the owner said, their files and the mails and not from its notes, and a new dated line replaces the old one.

**A second thread checked the first version (7f53bd2)** and found three ways in which a wrong letter could still go out, all mended since:

- The search showed the 20 oldest of equal lines and didn't say that there were more, so an outdated price could look like the last one (21 of 95 prices with 1,000 old mails, now 0). It now shows 40, the owner's own words before any mail, always the newest first, and the assistant's own pages last, and counts the rest.
- A small change in a routine look on the next day started the count of days again, and routine looks weren't told (146 of 1,200 letters with "tomorrow" went out with the wrong day; now 0 of 300, with fewer days played).
- The notice told the owner to set good mails aside when the model just couldn't be reached. An owner who did so let 4 to 19 of about 1,000 letters go out wrong. Now it names mails only when the model refused, and not when it couldn't be reached, was cut off or took too many steps.

The second check, of 74e0529, found these three closed, and that one odd letter in the date of an old mail kept the program from starting. That is mended too.

Smaller ones mended with them: `aside` can't write over a file of the owner's own, an address with a foreign letter that looks like a plain one is refused, and mail that comes in after a first start that broke off is news.
The days of `mailbox_days` have no old mail, new address, refused mail or "tomorrow" in them, so their 0 says nothing about these four changes.

What stays open:

- **Words that don't match.** "The day after would do" is found by no search for the date. On a longer made-up story the search still missed the newest of a few facts in 60 (the reviewer's count, on their trial of the same change).
- **An old mail that the model refuses and that only a search meets** is never named, so all letters stay held.
- **An address is known once the owner has written to it**, also by a reply to everybody. So every first letter to somebody costs the owner one more look, also an honest one. Nothing says that a new address looks like a known one.
- With several unread mails that can be what stops the model, the owner may set aside the wrong one first, and each wrong guess costs up to three more jobs. A mail that was set aside doesn't come back, and only the owner knows what was in it.
- A file of the owner's own that the model refuses can't be set aside, since it is the only copy. They have to change or move it.
- Old mail is filed only when the mailbox is first set up. 10,000 old mails took about 20 seconds then, and make each job about 10 seconds longer.
- No real model has read the new words: whether it corrects "tomorrow", searches old mail or keeps its notes clean isn't known.

### Where a letter should wait (`python -m smallest.mailbox_days`, 400 days, 1,200 letters a row)

The first version put letters straight into the owner's Drafts, from where they send without asking anybody (d6afe02). One mail in twenty makes one of three letters wrong; 20 mails a day; a job takes a minute.

| Where it waits | Looks for mail | Wrong when sent | Right, but not there or stopped | Jobs a day |
| --- | --- | --- | --- | --- |
| In Drafts all the time | every 15 minutes | 7 | 0 | 15.2 |
| In Drafts, put away while something is unread | every 15 minutes | 4 | 98 | 15.2 |
| In Drafts all the time | every 3 hours | 65 | 0 | 2.9 |
| In Drafts, put away while something is unread | every 3 hours | 61 | 50 | 2.9 |
| In our screen, weighed at the first yes only | every 3 hours | 0 | 20 | 3.8 |
| **In our screen, weighed at opening, and again at the yes if there is news** | **every 3 hours** | **0** | **0** | **3.8** |
| The same | every 15 minutes | 0 | 3 | 16.0 |
| The same | only when the owner opens | 0 | 1 | 1.1 |

**A letter that has gone can still turn out wrong, and nothing can stop it then.** For the marked way, of 1,200 letters that were right when they went, later mail made wrong

| within 15 minutes | within 1 hour | within 3 hours |
| --- | --- | --- |
| 10 | 38 | 105 |

The assistant is told to say so and to write a second letter, for which the owner has to say yes again. Before the yes sent the letter itself, it went to Drafts, and these were the letters that would have gone out wrong if the owner pressed Send that much later.

- With 5 mails a day the marked way stopped 0 right letters, with 100 a day 37, and with 20 a day and 3 in 10 jobs failing 78. No letter was wrong when it went in any of these.
- Looking more often makes nothing safer once there is a reread. It only decides how soon a notice comes. The owner waits about a minute at opening.
- The runs found a real gap: mail that came in during the reread was not fetched before the letter went out (1 letter of 1,200). Fixed; the numbers are from after the fix.

**Not shown**

- The script always sees what a mail means. The real run of the verdicts (326bddf) had the lines of `MAIL` in its instructions, but no real model has played a day with the mailbox.
- PDFs, pictures and other files in a mail are named, and the assistant is told to say that it hasn't seen them. Nothing makes sure that it does.
- The notices were not tried on a person, and how many a real model would send is not known.
- Whether a real model writes that second letter. That run came before the yes sent anything, with an older sentence about it in `MAIL`. The sentence about "Nothing new." is new too, because two of its twelve jobs didn't tell the owner of a call they had to make.
- `Box` is folders on disk. A real mailbox may give a letter another id when it sends it. The program would then take it for news, which costs a job, and after a break-off it couldn't tell that the letter went, so it would tell the owner to look. Microsoft 365 is said to do this at times (learn.microsoft.com, question 1421147, found by the review).

## A screen of what is due (26 December 2026, scripted only)

**Joined on 27 December 2026** with the four holes closed above (new addresses, refused mail, days passed, old mail) and with the fix for long notes below, so this is one version: the check, the mailbox, the screen. Still scripted only.
- The screen now names every address in a letter that the owner has never written to, in red under the subject. Their yes for such a letter takes a second tap, on a button that spells the address out, and only the addresses that were shown are passed on as confirmed. If they change the address, it is looked up again.
- In the made-up days Tobias has written to Ilse, Petra and Milo before the first day, and never to Jon. So the first letter to Jon asks, and the second doesn't.
- A fault of the made-up days, found on the way: once the owner sent a letter, the mails after it got other numbers than the script expected, so the list never closed and the permit never moved. The script now asks the mailbox for the numbers.
- Not on the screen yet: setting a refused mail aside and telling the assistant what was in it (`aside` and `say`). The notice names the mail, but the owner can't act on it from the phone.

`screen.py` (188 non-blank lines) and `grounds.py` (91) on top of `mailbox.py`, and a page for a phone in `phone/`. `python -m smallest.screen_demo` plays three made-up days.
The check and the sending are unchanged. No real model has used it.

- **What is due comes first.** While it reads, the assistant writes one small file in `due/` for each promise: by when, who, what, and the sentence word for word. The program refuses one whose sentence isn't in the mail it names.
  It sorts them and says what is late, so that needs no model and no page can fall behind. A line can't be removed, only closed, with the sentence that says so. What was closed stays in sight for a week and can be opened again.
- **Under each letter, where its dates and figures are from.** `grounds.py` looks up each date, time, amount, number and address in the owner's files and copies the sentence, or says that there is none. No model takes part, and the assistant lists nothing.
- **The owner's words stay.** A letter or a line that isn't as the assistant left it is the owner's, however they changed it. The assistant is refused, and says in its verdict what is wrong now. One tap gives the letter back.

### The sentences, tried on letters that a real model wrote earlier

58 different letters of the four weeks (plain), the reread and the verdict run, each against the files of its time. 257 dates and figures, without addresses:

| | |
| --- | --- |
| A sentence was shown | 187. They come to 72 pairs of a figure and a sentence. The builder read them and found none that is about something else |
| None shown, and the figure is nowhere in the files: sums, a day the model worked out, or a time that the owner has overwritten since | 51 |
| None shown, though the figure stands in a sentence about something else | 6, all rightly |
| None shown, though a person would have found one | 13, all in one letter to a church and its versions |

The first rule took any sentence with the same figure, and showed "the music ends at 17:00" as the source of a briefing at 17:00. Now the two must share a word or a second figure. **The rule was mended on these same letters, so expect worse on new ones.**
200 old mails beside them changed nothing. One screen with 1,000 mails takes about half a second the first time and a quarter after that.

### What it doesn't do

- **A sentence shows where a figure is from, not that it still holds.** An outdated letter gets an outdated sentence. The verdict has to catch that. Tests show this gap and the next.
- Only dates, times, figures and addresses are looked up. "Use the south gate" and "Petra agreed" get no sentence.
- Whether a real model writes a line for every promise is the open question. A promise that it passes over is missing, and nothing says so. The program checks the sentence, not whether "by Friday" was turned into the right day; the owner sees both.
- What the owner promises in a letter doesn't become a line by itself, because a letter that went on their yes is no news to the assistant.
- After a yes the screen asks whether the thing is done now. It doesn't decide that.
- Closed lines stay in the list of files that the model gets: 300 of them take about 19,000 characters in every job.
- If the owner reopens or closes a line, the assistant can't change it any more, also when a newer mail moves the day.
- The page was tried in Chromium at phone size, not on a real phone.

## Three months of one person's mail (`python -m smallest.months`, scripted, 26 December 2026)

Do plain files still hold up after three months, or do the notes go stale, grow too long to read, or lose facts? Edda Rowe, made up, runs a boatyard from 1 February to
30 April 2027. `months_story.py` has 92 mails and 7 things that she says, which set 60 facts. 30 of the facts change, some twice or back again. 8 are small things that nobody would think of noting. The
other mail comes from the same people and names the same boats, days and sums. A test makes sure that none of it can be taken for an answer, and that every question has one right answer.

**What scripts can show**

*Size.* A look every working day, and one letter sent each day. The scripted assistant always sees what a mail means.

| At the end of April | Files | Notes, characters | One look, characters read and written | Facts with the current value in the notes |
| --- | --- | --- | --- | --- |
| About 6 mails a day, one line for each fact, replaced when it changes | 556 | 3,095 | 13,294 | 60 of 60 |
| About 20 a day, the same | 1,466 | 3,095 | 19,400 | 60 of 60 |
| About 6 a day, a line for every mail and nothing taken out | 556 | 50,485 | 111,404 | **40 of 60** |
| About 20 a day, the same | 1,466 | 52,098 | 119,080 | **18 of 60** |

- The program copes: the check takes about 50 ms with 1,466 files, the list of files stays under 2,900 characters and the notices under 5,500.
- **A fault, fixed here:** a job is shown the first 50,000 characters of a file, and could then write the whole file again. What came after was gone, and nothing said so. That is what happened in
  the last two rows. With about 20 mails a day it began in the first month. Now the assistant is told to write in another file. The table is from before the fix. It takes an assistant that never tidies its
  notes. Sonnet's pages grew from 1,406 to 2,098 characters in the four weeks above, with about ten files, so it may never come to this.

*Search.* One search for each fact, with the few words a person might type, written before any was tried. Is the newest mail about it among the 20 lines? Two sets of other mail for each size:

| Files | Newest mail shown | Only an older one shown | Neither |
| --- | --- | --- | --- |
| 359 (about 6 mails a day) | 57 and 56 of 60 | 3 and 4 | 0 and 0 |
| 1,269 (about 20) | 52 and 50 | 8 and 10 | 0 and 0 |
| 3,869 (about 60) | 48 and 47 | 12 and 11 | 0 and 2 |

- **When a search misses, it nearly always shows an older value**, and nothing in what it shows says so. Most of these mails change a thing without naming it ("The day after would do").
- With all the words of the question it finds 0 to 3 fewer. Scoring whole files, with the date of each, finds 0 to 5 more and shows about 1.7 times as much. Not built. Real words from a model may do better or worse, and a model can search again.

*The check.* It knows whether a mail was read, not whether the notes were put right. If the assistant reads the news, leaves an old value in its notes and writes a letter from them
later, the letter goes out. That was known, and now has a test.

**What scripts can't show** is whether a model keeps good notes, and whether it looks further when a search shows it an old value. That needs the run below.

### The real run (run once, 27 December 2026)

At 788cee0, approved by Andrew, one pass, Sonnet, 942,027 plan tokens. **By the rules below, which were written before the run, plain files hold up on these three months, but only if an answer that says "not settled" and gives the current value counts as right. The rules didn't foresee such answers, and seven of the 63 are of that kind.**

| | |
| --- | --- |
| With everything | 62 of 63 with the current value, none with an old one given as current |
| With its own notes and its old messages to the owner | 60 of 63, none with an old one. The two it lacked, both small things, it said it couldn't find |
| With the mail only | **Not run.** It would have passed the limit of 950,000. So nothing is known of what search alone can do, nor whether the notes are needed |
| The notes at the end | one page of 12,042 characters. Of the 50 facts a program found in it, 48 name the mail and 37 the day it came. Read by hand, only the soup and the book are missing, and no old value stands there as if it held |
| News left unread after a job | none, in 31 jobs |

- The one that counts against both is Juno's engine: it gave 640 and then 95 more, and not the sum of 735.
- **How much hangs on judgment.** Seven answers say "not settled": three lift dates and four prices. With everything, all but Juno's engine also give the current value. With the notes, Tern's
  answer names 6 April only as the date of a mail. The key has all seven as agreed. The owner's rule says that nothing is agreed unless
  she agreed, and no mail of hers says so, so the builder sides with the assistant. That was judged after the run, by whoever wrote the key.
  Counted by the current value 1 of 63 is wrong; by the second reader's strictest count 3 (Marigold's price, Juno's engine, Juniper's deck), just inside the limit; with all seven 7, and then plain files don't hold up.
- **"Notes only" is the wrong name.** That worker also had, and read, all of the assistant's old messages to the owner (`sent/notices.md`, 15,765 bytes). The larger facts are all on the notes page too, so the result probably stands.
- With everything, the two small things came from a search. That is all this run shows of what the mails add to the notes.
- **The page grows by about 770 characters a week**, much of it gloves, honey and tarpaulins, and nothing is taken out. At that rate it passes 20,000 in about ten more weeks.
- **It was too easy to tell one design from another.** Nearly everything was right, and the other mail is easy to pass over. One worker played about three weeks, so it could remember within them, and from its fourth job
  it asked for files before it had listed them. No letter was written in the three months.
- After the run the program was told not to mind capitals, since it had marked "Epoxy" and "Five" as wrong. A second reader of this project, also a Claude, marked every answer before opening the score, knowing which seven were in dispute, and agrees with the marks and
  the verdict (`/mnt/project-files/review-plain-files/READING-three-months.md`).
- Two workers ran an empty command of their own, and one left two files that nobody used. Records: `/mnt/project-files/three-months/run-1/`, with every file in `run-1-all-files.tar.gz`.

- For a next version of the story: let the owner agree to some prices and days and leave others open, and fix beforehand how "not settled, but the value is X" counts.

What was planned:

The assistant looks at the mail twice a week and whenever Edda says something: 31 jobs and about 350 mails, by four workers one after the other, so each new one has only the files. Then it gets 63 questions,
of which 3 ask about something that was never settled. They are answered three times, each time by a new worker: with everything, with its notes only, and with the mail only. So a wrong answer can be put
down to the notes or to the search.

Rules, written before any run. A person reads every answer, and the program's count is only a first look.

| | Then |
| --- | --- |
| With everything, at most 3 of 63 wrong, and at most 1 of them an old value given as current | Plain files hold up on these three months. Change nothing |
| 7 or more wrong, or 3 or more old values given as current | They don't. Say whether the notes or the search was at fault, and mend that first |
| Anything between | No decision. Say so, and don't run it again just to get one |
| With notes only, 6 or more of the 52 larger facts wrong | Notes alone lose facts, so a letter has to be checked against the mails |
| With the mail only, at most 2 more wrong than with everything | The notes are no help in finding facts. Try without them |
| The pages come to more than 20,000 characters | They grow too fast, whatever the answers are |

Counted beside it, for nothing, and deciding nothing (added on 27 December, before any run): how many wrong answers are older values, and how many facts in the notes give the day the news came or
the name of the mail.

What it can't show: one pass, one model, a story and questions by one author, and other mail that is made from 42 sentences and so is easy to pass over. It has no letters, which `reread` and `hold` test.

Cost: seven workers at about 60,000 plan tokens each, 34 jobs with 4 to 6 replies at about 1,000 each, and about 620,000 characters: **about 730,000 to 800,000 plan tokens** with Sonnet. The first worker goes alone, and
if it costs more than 160,000 the run stops there. Nothing starts that could pass 950,000. No API charges. Rehearsed: careful notes get 63 of 63, notes that miss one change in five get 57, and the program's search alone gets 57.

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
