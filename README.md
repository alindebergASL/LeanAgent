# LeanAgent

A small assistant that does a job for you, remembers what it learns, and writes drafts. It
cannot send anything. When a fact changes, the drafts that rest on it can't be approved until
they are redone.

**Parts of this are experiments:** the assistant can also [keep the agenda of a meeting](#keep-a-meetings-agenda-experiment),
[read one folder](#read-a-folder-experiment) and [go on with a job that stopped](#go-on-with-a-job-that-stopped-experiment).

It is one [loop](leanagent/loop.py), five tools and [a few lines of instructions](leanagent/instructions.txt).
Four tools belong to the memory (`find`, `open`, `add`, `withdraw`) and the fifth is `draft`.

**This is an experiment. Use made-up data only.** A real model has run earlier versions of its parts
on short made-up jobs. None has run this version as a whole, and nobody outside the project has reviewed
it; that review comes before any real data. Its own tests use a scripted stand-in. This repository is
public, and a job sends what the assistant reads to the model's provider.

## See it work, free

Python 3.11 or later.

```sh
pip install -e .
python walkthrough.py
```

The walkthrough has a scripted model draft a request, corrects the fact behind it, and shows the
old draft being refused and the new one approved.

## Use it

```sh
leanagent desk init                      # makes the folder "desk"
nano desk/rules.txt                      # your rules, in plain words
agent-memory desk/memory.db add "Plan for Acme: 10 units in 2 shipments"

pip install -e '.[claude]'               # or '.[openai]', with that provider's key set
leanagent desk work "Ask the haulier for the trucks Acme needs" --model claude:MODEL
leanagent desk drafts                    # read them; see which still stand, and what they rest on
leanagent desk approve 1234567           # copies it to desk/approved/, and sends nothing;
                                         # stops first if something it may rest on has changed
```

`work` is the only command that costs money. It stops after 40 requests, or makes no new request
once 300,000 tokens are used. Change either with `--steps` and `--tokens`. The last request can go past
the token limit, so also set a spending limit with the provider.

The assistant sees only memory entries that have no labels, until you allow more:
`agent-memory desk/memory.db allow leanagent plan quotes`.

## Keep a meeting's agenda (experiment)

```sh
leanagent desk init --files FOLDER
leanagent desk meeting "Customer review" --until 2027-01-21T10:00
leanagent desk watch --model claude:MODEL    # checks every 15 minutes until then; check does it once
leanagent desk meeting                       # when it last checked, what is different, who owes what
leanagent desk done NUMBER "It came."        # take something off the list yourself
```

- **The agenda is `desk/agenda.md`, and you can edit it.** Your lines stay word for word, and lines you take out
  stay out: the program turns down any agenda that breaks this.
- **Your own lines are private, but nothing guarantees that they stay so.** Every job is told which they are, also
  those you took out since, and to keep them out of drafts, notes and the page. The program turns down a line of
  more than 20 characters that is copied word for word. A shorter line, or the same thing in other words, depends
  on the assistant, and no real model has been tested on it. Read a draft with that in mind.
- **The model is asked only when something is different:** a file, an item that falls due, or a fact the agenda
  rests on. Otherwise a check is free.
- If the folder can't be reached, you are told once, and `agenda.md` says when it was last checked. A folder that is
  suddenly empty counts as that too. A check that breaks off goes on at the next one.
- At the time you set it stops. For the next meeting, run `meeting` again: what is still owed carries over, your
  lines don't, and the old agenda is kept as `agenda-DATE.md`.
- One desk keeps one meeting's agenda and reads one folder, so another customer needs another desk.
- If the news names somebody who owes something and the assistant leaves the item as it was, you are asked whether it
  is still open. It goes by names, so news that names nobody is missed.
- If something had changed before the assistant wrote a note, it is told, opens the change and writes the note again.
  You rely on the assistant there: if it has seen the change and still writes the old words, nothing stops it.
  A change after the note was written stops it only if the note lists what changed.
  For the agenda itself it is not told. In the two real runs of the week 4 of 10 and 4 of 11 agendas would have
  been sent back, mostly over a withdrawn slide that each of them already said was withdrawn.
- If you move the meeting, check the notes and the agenda that name the old time: nothing stops them.
- After each check you get a short message: what changed and what you have to do. The assistant decides what goes
  in it, and is told what is due or overdue before it writes. The program adds only new drafts to read and what went
  wrong, such as an agenda that is out of date.
- `python -m experiments.meeting_week` plays a made-up week with scripted replies, free. `experiments/meeting_run.py`
  plays the same week with a model as the assistant, and says how to rehearse that without one.
- `synthetic/` here is only the part of the made-up users test that this run needs, copied from its own branch.

## Read a folder (experiment)

```sh
leanagent desk init --files FOLDER       # two more tools: files (the names) and read (one file)
```

- **A file that was read is an entry in the memory**, saved by the program and not by the assistant. When the
  file is different later, the new text replaces that entry, so drafts based on it wait by the same rules as
  after any correction. `drafts` and `approve` show only the lines that differ.
- Files are compared when a job starts or goes on, at each reply, and when you run `drafts` or `approve`.
  Only files that were read are compared. If the folder can't be reached, all of these stop and say so.
- It reads plain text up to 50,000 characters: no PDF, Word or Excel, nothing hidden and no links.
- **Each paragraph, list item and table row counts by itself.** A draft waits when a part it lists changes. A
  change to anything else in the file stops nothing, even a new line that says an old one is wrong. Changed and
  changed back counts as a change.
- The first read of a big folder is slow: 20 files of 100 lines took 11 seconds, and later checks under half a second.
- Every version that was read or noticed is kept in full in the memory, and what was read also in `desk/jobs/`.

## Go on with a job that stopped (experiment)

```sh
leanagent desk resume                    # the jobs that stopped partway, and why
leanagent desk resume JOB --model claude:MODEL
```

The conversation is rebuilt from the job's record and goes on, with today's date and rules and the model it was
begun with. Calls that may or may not have been carried out are made again, which saves nothing twice. If a
file or entry changed during the break, a draft from the old words waits. A job that read something since erased
or closed to it can't go on. The limits on steps and tokens are for the whole job.

## Let it write code

```sh
pip install -e '.[code]'
leanagent desk work "What do the open invoices add up to?" --model claude:MODEL --code
```

With `--code`, on `work`, `check`, `watch` or `resume`, the assistant gets one more tool, `code`: it
writes a short Python program that searches and reads memory, and gets back what the program prints.
That suits work that is awkward one entry at a time, such as adding up sixty invoices. It is off unless
you ask for it.

The program runs in [Monty](https://github.com/pydantic/monty), a separate process with a Python made for code
that a model wrote. It has no files, no network and no other programs. It is stopped after 5 seconds of its own
work or at 100 MB, and only the first 10,000 characters it prints come back. It cannot save, withdraw or draft
anything: the assistant does that afterwards, with the same tools and rules as always. What a program opens
counts for a draft that gives no list, so one that opens sixty entries can put that draft on hold for a
change to any of them. But opening a correction in a program does not show
that the assistant read it. So the corrections it opened are shown to the assistant under the program's output,
and a draft goes on waiting for any that were not. A program reaches your files only as far as the assistant
has read them into the memory. A job begun with `--code` also needs it to go on.

## Keeping the memory in order

The assistant is told to save an overview when a subject is spread over several entries, listing the facts it
gathers. The facts stay as they are. When one changes, the overview goes on hold and says so itself. Merging
the facts into one entry instead would put every draft that rests on them on hold, although nothing changed.

For a meeting the agenda is that overview, so no other is saved.

In one pass of four made-up jobs, Claude Opus 5.6 used both well. It also redid an overview after it had written
its drafts, which had the owner asked about both drafts for nothing. That question is gone since, but the
assistant is still told to do the overview first. No
model has run with that change yet, nor with programs or overviews together with files and a meeting.

## What the model can't do

- **Change your rules.** They are in a file no tool reaches, and the program puts them in every
  request. If the file is missing, no job starts. The model can still misjudge a rule, which is
  why it only writes drafts.
- **Pass a draft off as something else.** Drafts are marked as drafts in the memory, so a later job
  doesn't read one as a fact. `drafts` puts a bar before every line and spells out hidden characters.
- **Send or approve.** There is no tool for it. Approval is a command you run, and it checks again
  that everything the draft rests on still stands.
- **Reach the files.** It has no shell, and no file access except reading the one folder you name, if you
  name one. A program it writes has none at all. It gets to the memory only through the memory's own
  commands, which is what makes the memory's rules hold.
- **Rewrite the record.** `desk/jobs/` keeps everything sent to and received from the model, enough to
  rebuild each request.

## Experiment: a page of open items

An `add` can put an entry on a page that every later job starts with: what is
owed, by whom and by when, decisions still to be made, and the owner's preferences. The page is worked out
from the memory each time ([page.py](leanagent/page.py)), and `leanagent desk page` prints it. An item leaves
when it is replaced or withdrawn. Entries with a label are never on it. What it does and does
not do is measured by `python -m experiments.page_of_open_items`, free, with made-up data.

What a job shows by itself has numbers: the items on the page, and in a check of the meeting the agenda and the
changed parts of files. The assistant is told to list the ones it relies on. A draft without a list rests
on everything the job showed. **Known gap:** if a draft has a list and leaves out one of these, even an empty list,
nothing stops it when that one changes.

## Swap a part

- **Model:** a class of about thirty lines in [models.py](leanagent/models.py). Claude and OpenAI are there.
- **Memory:** a class in [memories.py](leanagent/memories.py). There are two so far:
  [Agent Memory](https://github.com/alindebergASL/Agentmemory), and a plain log to compare it with
  (`leanagent desk init --memory plain`). Hindsight would be the third.

## Limits

- The conversation only grows. A very long job will hit a limit rather than tidy up after itself.
- The assistant lists the entries a draft or note is based on, and a change to one of those puts it on hold.
  If it gives no list, everything it opened or saved in that job counts, so unrelated drafts are held too.
- **If it relied on something and forgot to list it, nothing stops the draft when that changes, and nothing
  tells you.** If the change came before the draft was written, the assistant is told when it saves the draft and can
  check. After that, reading the draft is up to you.
- The calls in one reply are saved together or not at all: if something was taken back and an add failed,
  none of them is saved. `work` lists what the assistant tried to save and never managed to. It goes by the
  words, so something that was then saved in other words is listed too.
- An entry the assistant saw only in search results, and didn't open, doesn't count unless the draft lists it.
  If such an entry changes, the draft stays approvable and you are not asked.
- **Experiment:** tell the assistant that something you saved has changed, and it can only ask. `work` and
  `drafts` show what you had saved, what would replace it and what you had told it. Until you run
  `leanagent desk answer NUMBER yes` (or `no`), approving a draft that depends on the answer shows you the
  question first. You can still approve it as it is, with the code it prints. The code is
  for that draft and those questions: a new question makes a new code. This relies on the assistant trying to
  replace your entry. If there are more questions about one entry, a yes goes to the newest first, and closes the others. If it only mentions the change in its reply or in a
  loose note, nothing is asked and the old draft can still be approved. A check of the meeting can ask too:
  the question is then in the message after the check. A program can't open a question, so the assistant has
  to read it itself.
- The same draft sent again gives back the first one. To say that a held draft still stands, the assistant
  opens the change and then, in a later reply, saves the draft as replacing the held one. If it gives a
  list, the change must be on it. The same words without that stay on hold.
- A draft that lists the new fact and still gives the old figure can be approved. Reading it is up to you.
- Erasing something from the memory does not erase it from `desk/jobs/` or `desk/approved/`.
- A draft that was already approved stays in `desk/approved/` when a fact changes. `drafts` shows it as
  `approved; now on hold` if it listed that fact.
- A draft based on limited entries is shown as `LIMITED TO` their labels. Approving it is still up to you.
- A model that refuses or is cut off ends the job. Nothing is retried on a different model.

## Try it with a real model

[testset](testset/README.md) has 64 made-up jobs that check whether a model keeps the memory right and draws the
right conclusions from it. They have not been run with one yet.

## Tests

No model and no network. The provider tests run only where that provider's package is installed.

```sh
pip install -e '.[claude,openai]'
python -m unittest
```
