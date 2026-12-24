# LeanAgent

A small assistant that does a job for you, remembers what it learns, and writes drafts. It
cannot send anything. When a fact changes, the drafts that rest on it can't be approved until
they are redone.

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

## Let it write code

```sh
pip install -e '.[code]'
leanagent desk work "What do the open invoices add up to?" --model claude:MODEL --code
```

With `--code` the assistant gets a sixth tool, `code`: it writes a short Python program that searches and
reads memory, and gets back what the program prints. That suits work that is awkward one entry at a
time, such as adding up sixty invoices. It is off unless you ask for it.

The program runs in [Monty](https://github.com/pydantic/monty), a separate process with a Python made for code
that a model wrote. It has no files, no network and no other programs. It is stopped after 5 seconds of its own
work or at 100 MB, and only the first 10,000 characters it prints come back. It cannot save, withdraw or draft
anything: the assistant does that afterwards, with the same tools and rules as always. What a program opens
counts as read, so a draft made from it is held or warned about like any other, and a program that
opens sixty entries can bring warnings about all sixty.

## Keeping the memory in order

The assistant is told to save an overview when a subject is spread over several entries, listing the facts it
gathers. The facts stay as they are. When one changes, the overview goes on hold and says so itself. Merging
the facts into one entry instead would put every draft that rests on them on hold, although nothing changed.

In one pass of four made-up jobs, Claude Opus 5.6 used both well. It also redid an overview after it had written
its drafts, which had the owner asked about both drafts for nothing, so it is now told to do that first. No
model has run with that change yet.

## What the model can't do

- **Change your rules.** They are in a file no tool reaches, and the program puts them in every
  request. If the file is missing, no job starts. The model can still misjudge a rule, which is
  why it only writes drafts.
- **Pass a draft off as something else.** Drafts are marked as drafts in the memory, so a later job
  doesn't read one as a fact. `drafts` puts a bar before every line and spells out hidden characters.
- **Send or approve.** There is no tool for it. Approval is a command you run, and it checks again
  that everything the draft rests on still stands.
- **Reach the files.** It has no shell and no file access, also not from a program it writes. It gets to the memory only through the
  memory's own commands, which is what makes the memory's rules hold.
- **Rewrite the record.** `desk/jobs/` keeps everything sent to and received from the model, enough to
  rebuild each request.

## Swap a part

- **Model:** a class of about thirty lines in [models.py](leanagent/models.py). Claude and OpenAI are there.
- **Memory:** a class in [memories.py](leanagent/memories.py). There are two so far:
  [Agent Memory](https://github.com/alindebergASL/Agentmemory), and a plain log to compare it with
  (`leanagent desk init --memory plain`). Hindsight would be the third.

## Limits

- The conversation only grows. A very long job will hit a limit rather than tidy up after itself.
- A job can't be paused and resumed. Its drafts and notes are kept, so start another job from those.
- The assistant lists the entries a draft or note is based on, and a change to one of those puts it on hold.
  If it gives no list, everything it opened or saved in that job counts, so unrelated drafts are held too.
- If it had read something that has since changed and did not list it, `approve` shows you the old and new
  words and approves nothing. You can still approve the draft as it is, with the code it prints. The code
  is for that draft and those changes: if anything else changes, you are asked again.
- The calls in one reply are saved together or not at all: if something was taken back and an add failed,
  none of them is saved. `work` lists what the assistant tried to save and never managed to. It goes by the
  words, so something that was then saved in other words is listed too.
- A draft goes on hold only if the assistant *opened* or listed the entry that changed. If it worked from
  a search result alone, the draft stays approvable.
- The same draft sent again gives back the first one. To say that a held draft still stands, the assistant
  opens the change and then, in a later reply, saves the draft as replacing the held one.
- A draft that lists the new fact and still gives the old figure can be approved. Reading it is up to you.
- Erasing something from the memory does not erase it from `desk/jobs/` or `desk/approved/`.
- A draft that was already approved stays in `desk/approved/` when a fact changes. `drafts` shows it as
  `approved; now on hold`, or shows what changed after you approved it.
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
