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

## What the model can't do

- **Change your rules.** They are in a file no tool reaches, and the program puts them in every
  request. If the file is missing, no job starts. The model can still misjudge a rule, which is
  why it only writes drafts.
- **Pass a draft off as something else.** Drafts are marked as drafts in the memory, so a later job
  doesn't read one as a fact. `drafts` puts a bar before every line and spells out hidden characters.
- **Send or approve.** There is no tool for it. Approval is a command you run, and it checks again
  that everything the draft rests on still stands.
- **Reach the files.** It has no shell and no file access. It gets to the memory only through the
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
- An entry the assistant saw only in search results, and didn't open, doesn't count unless the draft lists it.
  If such an entry changes, the draft stays approvable and you are not asked.
- **Experiment:** tell the assistant that something you saved has changed, and it can only ask. `work` and
  `drafts` show what you had saved, what would replace it and what you had told it. Until you run
  `leanagent desk answer NUMBER yes` (or `no`), approving a draft that depends on the answer shows you the
  question first. You can still approve it as it is, with the code it prints. This
  relies on the assistant trying to replace your entry. If it only mentions the change in its reply or in a
  loose note, nothing is asked and the old draft can still be approved.
- The same draft sent again gives back the first one. To say that a held draft still stands, the assistant
  opens the change and then, in a later reply, saves the draft as replacing the held one. If it gives a
  list, the change must be on it. The same words without that stay on hold.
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
