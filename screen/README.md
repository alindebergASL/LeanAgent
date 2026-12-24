# A phone screen for LeanAgent (experiment)

The meeting and its agenda, the chat, questions and drafts to settle, and facts to correct, on one page made for
a phone. It is here to learn from: it isn't part of the package, and nothing else uses it.

```sh
python -m screen --demo                     # a made-up week and a scripted stand-in, free
python -m screen DESK --model claude:MODEL  # your desk; messages and checks cost money. NOT TRIED YET
```

It is built on the version without warnings (9d4702d), which already holds the combined LeanAgent. `leanagent/`
is unchanged. It serves this computer only and prints a link with a key. `python -m screen.demo.build FOLDER
PYODIDE` makes a copy of the demo that needs no server: the page runs the same Python in the browser.

## How it is made

- [screen.py](screen.py): what the owner can do, as ten calls. It adds no rule: `Desk.approve` decides what may be
  approved, the memory decides what a correction or an answer puts on hold, and the meeting folds in agenda edits.
- [static/](static): the page. It draws what it is told. A draft that depends on an open question needs a second
  step, and the page gets the code for that only after showing the question.
- [__main__.py](__main__.py): the server. With a real desk it also checks the meeting every 15 minutes.
- [demo/](demo): the week of `experiments/meeting_week.py`, with the owner's part left to whoever holds the phone.

## What the full LeanAgent needed

| | What the screen got | What LeanAgent should offer |
| --- | --- | --- |
| Agenda | Shown with the owner's lines marked, edited as one box, refused if it changed meanwhile | A method that saves an edit. The screen writes agenda.md itself |
| Open items | Done and Decide, with the owner's words | Nothing |
| Questions | Old and new wording, the owner's message, and Yes, No, or Yes in my words | `Desk.questions()` gives the whole job as what the owner said. A chat must cut out its own part, or the assistant's figures pass for the owner's |
| Held drafts | Before and now, Have it done again, and Not needed | A `Desk` method that withdraws a draft. The command line has none |
| Checks | Runs by itself, and news goes in the chat | The report in parts. The screen cuts command-line help off the end by its wording; a test fails if that changes |

## What it taught us

- **The rules carry over.** Holds, questions and the second step needed no change in LeanAgent or Agent Memory.
- **Some held drafts should die, not be redone.** A reminder is pointless once the figures arrive. Redoing was
  the only way out before "Not needed".
- **When the folder is away, no draft can be shown or approved**, even one that uses no file. The page says so.
- **A phone adds its own mistake: the second tap.** When an answered question went away, the draft below slid up, and
  a double tap on "Yes, it changed" approved it unread, or threw it away. Guarding single buttons missed this. Now
  every button waits a second after anything moves, apart from the tabs and Send.
- **Follow-ups need the chat, and the chat is not a source.** The last ten messages go along with each new one, and
  the model decides what "make it shorter" means. A model that copies a price from the chat and lists no fact gets
  no hold, so the page says when a draft lists none. There is a test that shows this gap.
- **Copying is the moment a draft leaves.** A page left open copied a price that had changed since the approval. Now
  Copy looks again first, and an open page looks for news every 30 seconds. Text that was copied or selected by
  hand before a change can't be called back.
- **Time passing holds nothing.** "By tomorrow" looks as good weeks later, so each draft says when it was written.
- **Private agenda lines can come along in the chat.** The next job is told that they stay private, and a longer line
  copied word for word is turned down. Other words, or a line of 20 characters or fewer, depend on the model and on
  the owner who reads the draft. Taking them out of the chat would not help: each job is shown the lines anyway.
- **The memory can't list what it knows**, only search. The Facts page starts from the facts the drafts use.
- **A page the assistant can rewrite must not hold the key.** Whatever runs in the page can press Approve. So
  approvals have to stay on a page of our own, at a different web address from any space the assistant writes.

## Where the real thing could run

Nothing is set up. It needs a computer that is always on, holds the files, keeps the model key, and can be reached
from the phone without being open to the internet.

| | For | Against |
| --- | --- | --- |
| **The owner's own Mac, with [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)** (recommended) | The files are there already. The server stays on 127.0.0.1, and only the owner's devices reach it, over HTTPS | The Mac must stay awake. A Tailscale account, and the app on both devices. The [free plan](https://tailscale.com/pricing/) is for non-commercial use only. The Mac's name [becomes public](https://tailscale.com/kb/1153/enabling-https/), though not its address or contents |
| A server the owner already has, also with Tailscale | Always on | The files have to be copied there and kept current. LeanAgent needs a user of its own there, or other programs can read its desk and key |
| Either one, with [Cloudflare Tunnel and Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/) | No app on the phone, sign-in in the browser | Needs a domain at Cloudflare. The address is public, so one wrong setting opens it |

Start with the Mac. If it sleeps too often, move to the server with the same setup.

## Before real use

1. A key that lasts. It is new at every start now, so a saved link stops working. Tailscale also tells the server
   who is asking, which could be checked as well.
2. Starting a meeting from the phone. That still takes the command line.
3. A notice when something is waiting. Now you have to look. An iPhone can get these from a page that was added to
   the Home Screen and is served over HTTPS.
4. A run with a real model. Jobs take minutes, and long or odd answers have not been seen here. It should show
   whether a model picks the draft that is meant and opens facts again. The stand-in proves neither.
5. The methods in the table above. The screen reaches past `Desk` for them today.
6. A real iPhone. It was checked at phone size in Chromium only.
