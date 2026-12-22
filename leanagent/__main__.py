"""The owner's command line."""
import argparse
import sys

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


def _run(args):
    if args.command == "init":
        Desk.init(args.desk, args.memory).close()
        print(f"Ready. Write your rules in {args.desk}/rules.txt.")
        return
    desk = Desk(args.desk)
    match args.command:
        case "work":
            try:
                done = desk.work(args.job, choose(args.model, args.effort),
                                 steps=args.steps, tokens=args.tokens)
            except Exception as error:   # providers raise many kinds, and the record has it
                sys.exit(f"The job failed. {error}")
            print(done.text)
            if done.ended != "done":
                print(f"\nThe job did not finish. It {done.ended}.")
            print(f"\nDrafts: {', '.join(f'#{n}' for n in done.drafts) or 'none'}"
                  f" · {done.tokens:,} tokens")
        case "drafts":
            for number, state, text in desk.drafts():
                print(f"#{number} · {state}\n{text}\n")
        case "approve":
            print(f"Approved: {desk.approve(args.number)}. Nothing was sent.")


def main():
    args = _parser().parse_args()
    try:
        _run(args)
    except (Refused, ValueError, OSError, ImportError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
