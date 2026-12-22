"""The owner's command line."""
import argparse
import sqlite3
import sys
import unicodedata

from .desk import Desk, Refused
from .memories import MEMORIES
from .models import choose


def _parser():
    parser = argparse.ArgumentParser(prog="leanagent", description=__doc__)
    parser.add_argument("desk", help="the folder that holds the rules, memory and drafts")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("init", help="make a new desk")
    sub.add_argument("--memory", choices=MEMORIES, default="agent")
    sub = commands.add_parser("work", help="do one job; this is the only command that uses a model")
    sub.add_argument("job")
    sub.add_argument("--model", required=True, help="claude:MODEL or openai:MODEL")
    sub.add_argument("--effort", help="how hard the model thinks, if it takes that setting")
    sub.add_argument("--steps", type=int, default=40, help="most requests to the model")
    sub.add_argument("--tokens", type=int, default=300_000,
                     help="ask the model nothing more once this many are used")
    commands.add_parser("drafts", help="read every draft and see whether it still stands")
    commands.add_parser("approve", help="approve one draft").add_argument("number", type=int)
    return parser


def _visible(text):
    """Text a model wrote, with anything a terminal would act on or hide spelled out."""
    return "".join(c if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp")
                   else f"<U+{ord(c):04X}>" for c in text)


def _show(number, look):
    """A heading, then the draft with a bar before every line, so that a draft cannot
    contain what looks like another one."""
    head = [f"#{number}", look.state]
    if look.labels:
        head.append(f"LIMITED TO {', '.join(look.labels)}")
    if look.rests_on:
        head.append(f"rests on {', '.join(f'#{n}' for n in look.rests_on)}")
    lines = [" · ".join(head), *_barred(look.text)]
    for was, now in look.changed:
        lines += _change("Check it against this change, which came after it was written.", was, now)
    for was, now in look.unlisted:
        lines += _change(UNLISTED, was, now)
    return "\n".join(lines)


def _barred(text):
    return ["| " + line for line in _visible(text).split("\n")]


def _change(about, was, now):
    return [f"{about} Before:", *_barred(was), "Now:", *_barred(now)]


UNLISTED = ("Note: the assistant had read something that has since changed, and did not list it as used in"
            " this draft.")


def _warn(was, now):
    print("\n".join(_change(UNLISTED, was, now)))


def _run(args):
    if args.command == "init":
        Desk.init(args.desk, args.memory).close()
        print(f"Ready. Write your rules in {args.desk}/rules.txt.")
        return
    desk = Desk(args.desk)
    match args.command:
        case "work":
            try:
                model = choose(args.model, args.effort)
            except Exception as error:   # each provider raises its own kinds, such as no key
                sys.exit(f"The model could not be used. {error}")
            done = desk.work(args.job, model, steps=args.steps, tokens=args.tokens)
            print(_visible(done.text))
            print(f"\nDrafts: {', '.join(f'#{n}' for n in done.drafts) or 'none'}"
                  f" · {done.tokens:,} tokens")
            if done.ended != "done":
                sys.exit(f"The job did not finish. It {_visible(done.ended)}.")
        case "drafts":
            for number, look in desk.drafts():
                print(_show(number, look) + "\n")
        case "approve":
            print(f"Approved: {desk.approve(args.number, _warn)}. Nothing was sent.")


def main():
    args = _parser().parse_args()
    try:
        _run(args)
    except (Refused, ValueError, OSError, ImportError, sqlite3.Error) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
