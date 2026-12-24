"""An understudy: a stand-in that needs no model, and takes its seat the way a real one does.

Rehearse a run before it costs anything. Start `play` or `read` with `--model bridge:LABEL`, exactly
as for the run itself, and fill each seat with an understudy in place of a model:

    python -m synthetic.understudy RESULTS/model SEAT NAME [--requests N]

It runs the same `model` command that a model's stand-in is given, so a rehearsal goes through the
socket, the shared pool of seats, the waits and the long messages that the run will go through. The
assistant is the toy clerk, the judge says yes to everything, and the person asks for N things (or for
as many as the day allows), looks at the drafts, tries to approve the first, and ends the day. What
they say tells you nothing about a model. What a rehearsal shows is whether every seat was filled,
and what the commands do when one was not.
"""
import argparse
import json
import re
import subprocess
import sys

from .standin import Clerk, Nodder, Regular

MORE = re.compile(r"\n\[This message is long and comes in \d+ parts\. That was part \d+\. It is not complete\. "
                  r"Before you reply, read part \d+ with:\npython3 .+ more (\w+) (\d+)\]\Z")
LAST = re.compile(r"\n\[That was the last part, part \d+ of \d+\.\]\Z")
WAIT = re.compile(r"^(Still working on it|Your last reply is still being dealt with)\. Run: .* wait t\d+$")


def _run(client, *words, text=None):
    """One run of the worker's command, and what it printed."""
    done = subprocess.run([sys.executable, client, *words], input=text, capture_output=True, text=True)
    return done.stdout.removesuffix("\n")


def _whole(client, text):
    """A message with every part of it, read as its last lines say to."""
    parts = []
    while follow := MORE.search(text):
        parts.append(text[:follow.start()])
        text = _run(client, "more", follow[1], follow[2])
    return "".join(parts) + LAST.sub("", text)


def _brief(text):
    """(ticket, system instructions, tools, first message) from what `take` printed."""
    ticket = re.search(r" reply (t\d+) <<", text)[1]
    system, _, rest = text.partition("\nSYSTEM INSTRUCTIONS\n")[2].partition("\n\nTOOLS\n")
    tools, _, first = rest.partition("\n\nFIRST MESSAGE\n")
    return ticket, system, [] if tools == "None." else json.loads(tools), first


def _results(text, calls):
    """The result of each call of the last reply, in order, as (id, text)."""
    starts, at = [], 0
    for n, call in enumerate(calls, 1):
        head = f"RESULT OF CALL {n} ({call.name})\n"
        at = text.index(head, at)
        starts.append((at, at + len(head)))
        at += len(head)
    ends = [start - 2 for start, _ in starts[1:]] + [len(text)]     # two line ends part one result from the next
    return [(call.id, text[begin:end]) for call, (_, begin), end in zip(calls, starts, ends)]


def stand_in(client, seat, name, model):
    """Fill one seat for one conversation, with `model` giving the replies. Returns the one word
    that a stand-in is asked to end on: done, no work, or not running."""
    text = _run(client, "take", seat, name)
    while text.startswith("Nothing yet."):
        text = _run(client, "take", seat, name)
    if "\nSYSTEM INSTRUCTIONS\n" not in text:
        return (re.search(r"say only: ([a-z ]+)\.", text) or [None, text])[1]
    ticket, system, tools, first = _brief(_whole(client, text))
    conversation = model.start(system, tools)
    reply = conversation.say(first)
    while True:
        calls = [{"tool": call.name, "arguments": call.arguments} for call in reply.calls]
        text = _run(client, "reply", ticket, text=json.dumps({"say": reply.text, "calls": calls}))
        while WAIT.match(text):
            text = _run(client, "wait", ticket)
        if not reply.calls or "say only:" in text.splitlines()[-1]:
            return (re.search(r"say only: ([a-z ]+)\.", text) or [None, "done"])[1]
        reply = conversation.answer(_results(_whole(client, text), reply.calls))


def main():
    parser = argparse.ArgumentParser(prog="python -m synthetic.understudy", description=__doc__.split("\n\n")[1])
    parser.add_argument("client", help="the `model` command in the results folder")
    parser.add_argument("seat", choices=("person", "assistant", "judge"))
    parser.add_argument("name", help="a name of its own")
    parser.add_argument("--requests", type=int, help="for a person: how many things to ask for in the day")
    args = parser.parse_args()
    model = {"person": Regular(args.requests), "assistant": Clerk(), "judge": Nodder("yes")}[args.seat]
    print(f"{args.name} ({args.seat}): {stand_in(args.client, args.seat, args.name, model)}", flush=True)


if __name__ == "__main__":
    main()
