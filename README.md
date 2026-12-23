# LeanAgent

A small assistant that does a job for you, remembers what it learns, and writes drafts. It
cannot send anything. When a fact changes, the drafts that rest on it can't be approved until
they are redone.

**This branch is an experiment:** the assistant can also [read one folder](#read-a-folder-experiment) and
[go on with a job that stopped](#go-on-with-a-job-that-stopped-experiment).

It is one [loop](leanagent/loop.py), five tools and [a few lines of instructions](leanagent/instructions.txt).
Four tools belong to the memory (`find`, `open`, `add`, `withdraw`) and the fifth is `draft`.

**This is a first version. No real model has used it yet.** Everything here has been checked
with a scripted stand-in. Use made-up data only: this repository is public, and a job sends what
the assistant reads to the model's provider.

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
- **A file counts as a whole.** A change to any line holds every draft that lists the file, and a file that
  was changed and changed back holds them too.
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

## What the model can't do

- **Change your rules.** They are in a file no tool reaches, and the program puts them in every
  request. If the file is missing, no job starts. The model can still misjudge a rule, which is
  why it only writes drafts.
- **Pass a draft off as something else.** Drafts are marked as drafts in the memory, so a later job
  doesn't read one as a fact. `drafts` puts a bar before every line and spells out hidden characters.
- **Send or approve.** There is no tool for it. Approval is a command you run, and it checks again
  that everything the draft rests on still stands.
- **Reach the files.** It has no shell, and no file access except reading the one folder you name, if you
  name one. It gets to the memory only through the memory's own commands, which is what makes the
  memory's rules hold.
- **Rewrite the record.** `desk/jobs/` keeps everything sent to and received from the model, enough to
  rebuild each request.

## Experiment: a page of open items

Only on this branch. An `add` can put an entry on a page that every later job starts with: what is
owed, by whom and by when, decisions still to be made, and the owner's preferences. The page is worked out
from the memory each time ([page.py](leanagent/page.py)), and `leanagent desk page` prints it. An item leaves
when it is replaced or withdrawn. Entries with a label are never on it. What it does and does
not do is measured by `python -m experiments.page_of_open_items`, free, with made-up data.

## Swap a part

- **Model:** a class of about thirty lines in [models.py](leanagent/models.py). Claude and OpenAI are there.
- **Memory:** a class in [memories.py](leanagent/memories.py). There are two so far:
  [Agent Memory](https://github.com/alindebergASL/Agentmemory), and a plain log to compare it with
  (`leanagent desk init --memory plain`). Hindsight would be the third.

## Limits

- The conversation only grows. A very long job will hit a limit rather than tidy up after itself.
- The assistant lists the entries a draft or note is based on, and a change to one of those puts it on hold.
  If it gives no list, everything it opened or saved in that job counts, so unrelated drafts are held too.
- If it had read something that has since changed and did not list it, `approve` shows you the old and new
  words and approves nothing. You can still approve the draft as it is, with the code it prints. The code
  is for that draft and those changes: if anything else changes, you are asked again.
- A draft goes on hold only if the assistant *opened* or listed the entry that changed. If it worked from
  a search result alone, the draft stays approvable.
- The same draft sent again gives back the first one. To say that a held draft still stands, the assistant
  opens the change and then, in a later reply, saves the draft as replacing the held one.
- A draft that lists the new fact and still gives the old figure can be approved. Reading it is up to you.
- Erasing something from the memory does not erase it from `desk/jobs/` or `desk/approved/`.
- A draft that was already approved stays in `desk/approved/` when a fact changes. `drafts` shows it as
  `approved; now on hold`.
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
