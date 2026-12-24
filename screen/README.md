# A phone screen for LeanAgent (experiment)

Chat, drafts to approve, and facts to correct, on one page made for a phone. It is here to learn from:
it isn't part of the package, and nothing else uses it.

```sh
python -m screen --demo                     # made-up data and a scripted stand-in, free
python -m screen DESK --model claude:MODEL  # your desk; each message costs money. NOT TRIED YET
```

It serves this computer only and prints a link with a key. `python -m screen.demo.build FOLDER PYODIDE`
makes a copy of the demo that needs no server: the page runs the same Python in the browser.

## How it is made

- [screen.py](screen.py): what the owner can do, as five calls. It adds no rule: `Desk.approve` decides what may
  be approved, and the memory decides what a correction puts on hold.
- [static/](static): the page. It draws what it is told and holds no key to a warned draft until the owner has
  asked to approve it once and been shown the changes.
- [demo/](demo): made-up deliveries, and a stand-in that reads the real memory and saves real drafts.

## What it taught us

- **The rules carry over.** Holds, warnings and the second step needed no change in LeanAgent or Agent Memory.
- **A phone adds its own mistake: the second tap.** When an approved draft moved away, the next draft's Approve
  button could slide under the same finger. The list now stays in place, and the button that approves a
  warned draft wakes up after a second. The command line has neither problem.
- **Follow-ups need the chat, and the chat is not a source.** Each message is a job of its own. The last ten
  messages go along with it, with the numbers of the drafts they saved, and the model decides what "make it
  shorter" means. The program matches no words. It asks the model to take facts from memory, not from the
  chat. A model that copies a price from the chat and lists no fact gets no hold and no warning, so the page
  says when a draft lists none. There is a test that shows this gap.
- **The memory can't list what it knows**, only search. The Facts page starts from the facts the drafts use.
- **A page the assistant can rewrite must not hold the key.** Whatever runs in the page can press Approve. So
  approvals and corrections have to stay on a page of our own, at a different web address from any space the
  assistant writes.

## Before real use

1. Hosting and sign-in. The key in the link is enough on one computer and not on the internet.
2. A run with a real model: jobs take minutes, and long or odd answers have not been seen on this page.
3. That same run should show whether a model picks the draft that is meant, and opens facts again instead of
   copying them from the chat. The scripted stand-in looks for a few words, so it proves neither.
4. `Desk` methods for correcting, searching and listing facts. The screen reaches past `Desk` for these today.
5. A message when a draft is ready. Now you have to look.
6. A real iPhone. It was checked at phone size in Chromium only.
