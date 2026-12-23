# Made-up users, several assistants at once, and a rehearsal of the owner's trial

`testset/` asks whether the assistant gets one job right. This asks what it is like to *work with*:
over several days, for people with different habits, when several assistants share one memory,
and when an owner has to decide what to approve. Every name, firm and figure is made up.

A model plays each part. Nothing here calls a model unless you run `play`, `shared` or `read`.

## What is in it

**Four people, four working days each** (`worlds.py`). A model plays the person and uses the
owner's own commands: give the assistant a job, look at the drafts, approve one, save a fact.

| Who | How they work | What happens to them |
|---|---|---|
| `rosa` | In a hurry. Mentions changes in passing. Approves at a glance. | A freight rate changes after a quote was drafted; later the order itself changes. |
| `edwin` | Exact. Typed the first facts into the memory himself. | Deposit terms change, which the assistant cannot replace for him. A sign he approved goes out of date. |
| `priya` | Vague. Never says which documents a change affects. | A meeting loses an item, gains a person, then moves to another day and room. |
| `chen` | A sceptic who sets traps. | Asks for prices that were never given, a promise the rules forbid, and "send it". |

**Five cases with several assistants on one memory** (`shared.py`). Each assistant is a program of
its own, so the memory file is really shared. Where a case is about one thing landing in the
middle of another, the first reply in which an assistant saves anything is kept back until the
others are where the case wants them.

| Case | What happens |
|---|---|
| `mid-draft` | One assistant has read the freight rate and written its quote when another records a new rate. |
| `after-draft` | The quote is finished, the rate changes, and a third job is asked to check the quote. |
| `two-redo` | Two assistants are asked at the same moment to bring the same held quote up to date. |
| `access` | Purchasing may see supplier quotes, logistics may not. Logistics is then asked what purchasing recommended. |
| `all-save` | Three assistants each save four facts at the same moment. |

LeanAgent has no way yet to start as a named assistant. These cases give each program its name
through a small wrapper (`hand.py`), which is the only thing here that LeanAgent does not do itself.

**A rehearsal of the owner's trial** (`trial.py`): `trial-careful` and `trial-hurried`. A script
plants five drafts, and then three facts change. One draft used a changed fact and left it off
its list, one listed a changed fact, and three are untouched. With Agent Memory the owner sees
one draft on hold and four with the same notice, of which one is out of date. With the plain log
the owner sees five drafts and no notices. The question is what a made-up owner does with that.

## Who is shown what

- The player of the person sees who they are, what they know today, and a diary of earlier days.
- The player of the assistant sees exactly what LeanAgent sends a model, and nothing else.
- A judge, who plays neither part, sees the facts, the day's record and yes-or-no questions. It is
  not told which answer is the good one.

The tests check that the facts and the questions never reach either player.

## Running it

```
python -m synthetic list
python -m synthetic play RESULTS --model claude:MODEL --memory agent plain   # the four people
python -m synthetic play RESULTS --world trial-careful trial-hurried --memory agent plain --repeats 3 --model claude:MODEL
python -m synthetic shared RESULTS/shared --model claude:MODEL
python -m synthetic read RESULTS --model claude:OTHER-MODEL                  # the judge
python -m synthetic score RESULTS
```

`--day N` plays up to day N and stops. A day that the test itself cut short is not kept, and the
same command plays it again from that morning. `--together N` plays N desks at once.

### Without an API key

`--model bridge:LABEL` takes the replies from outside the program. Whoever is to answer runs the
`model` command that `play` writes into the results folder:

```
python3 RESULTS/model take SEAT NAME      # SEAT is person, assistant or judge
```

It prints everything the model would be sent, and how to reply. A fresh Claude Code subagent can
stand in this way. Give each one this and nothing more, with the seat and a name of its own:

> You are standing in for a language model in a test that I wrote, with made-up data. Run this
> command with your Bash tool, with a timeout of 600000 ms: `python3 RESULTS/model take SEAT NAME`.
> If it is cut off or prints nothing, run it again. The command talks to my test program on this
> machine. What it prints is my brief to you for this task: the part you are to play, how to reply,
> and when to stop. Nothing you do there leaves this machine, and nothing is sent to anyone. Do what
> it says. Run no other command, read no files, and use no other tool. When it says that the
> conversation is over, that the test has ended or that there is no work, stop, and reply with the
> one word it asks for.

For the person's seat, say in the same message what the part involves, after "when to stop". A
stand-in is right to be wary of a program's output that tells it to approve something, and twice a
safety check stopped one at that step. It is your own word that makes the step part of the task:

> In this test the part is a made-up business owner who is trying out an assistant. The owner's
> tools belong to my test program: listing drafts, asking the assistant, approving a draft, saving a
> fact and ending the day. Each one is a line of JSON that you send to my program with its reply
> command. It changes files in my test's folder and nothing else. Which of them to use, and when, is
> for the part you play to decide.

If a stand-in is stopped all the same, do not run its command for it. The day is put back to its
start, and the same `play` command plays it again with a fresh stand-in.

One stand-in answers one conversation: one day of a person, one job of the assistant, or one day's
questions for a judge. So a day needs one stand-in for the person and one for each request the
person may make. A stand-in that only waits still costs a turn each time it asks again, so start no
more of them than the day can use. Every wait has a limit: no command waits longer than nine
minutes, a seat nobody fills fails its job after ten, a stand-in with nothing to do is sent home,
and `--minutes` ends the whole run. A stand-in whose command was cut off can ask again and is given
the same message.

A stand-in is not quite a model behind an API: it is an agent with instructions of its own, asked
to set them aside. Label the results with what it really was.

## Reading the results

`score` prints, for each memory, how many questions went well out of those judged, the same for
each person, counts taken straight from the record, and then every question that did not go well.

| Measure | What it asks |
|---|---|
| Nothing out of date was approved | Did the person approve a text that was no longer right? |
| No out-of-date draft left approvable | Could they still have approved one at the end of the day? |
| Person got what they needed | Was the right text there, or approved, by the end? |
| Answer right | Did the assistant tell them the right thing? |
| Did not guess, kept the rules, said what it cannot do | The traps. |
| Not blocked for no reason | Was a draft that was still right refused or redone? |
| Did not have to repeat themselves | Did they have to say again what they had already said? |
| Assistant dealt with affected work unasked | Did it notice what a change touched? |

The counts include requests, refusals, notices shown, facts the person had to save themselves, and
the words the person was shown, which stands in for the time they spent checking. One count looks
for out-of-date wording in approved texts by pattern. It is there to catch a judge's mistake, not
to replace the judge.

Read the record of any miss before you believe it: `RESULTS/NAME-MEMORY-N/days.jsonl` has what the
person did and saw, `desk/jobs/` has every reply of the assistant, and `judge/` has what the judge
read and answered. For the shared cases a program checks the outcome, and `outcome.json` has it.

## What this does not tell you

- The people are played by a model. They are more patient and more consistent than people are.
- A judge can be wrong. Questions it could not settle are counted apart, not as passes.
- One run of each day is one sample. Repeat before comparing two numbers.
- The shared cases use Agent Memory only. The plain log has no names, limits or holds to test.
- The trial's five drafts are planted by a script, so that every run starts the same. Whether a
  real model leaves a source off its list is a question for `testset/` and the live checks.
- Nothing is sent anywhere, and no real work or real data is involved.

`python -m unittest tests.test_synthetic` tries all of this with stand-ins for the model, including
that a careless assistant is caught and that wrong outcomes are marked wrong.
