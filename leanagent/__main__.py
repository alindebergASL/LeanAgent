"""The owner's command line."""
import argparse
import shlex
import sqlite3
import sys
import unicodedata

from .desk import Desk, Refused, ReviewFirst, still_said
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
    sub = commands.add_parser("approve", help="approve one draft")
    sub.add_argument("number", type=int)
    sub.add_argument("--unchanged", metavar="CODE",
                     help="approve it as it is, after reading the changes that came with this code")
    return parser


def _visible(text):
    """Text a model wrote, with anything a terminal would act on or hide spelled out."""
    return "".join(c if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp")
                   else f"<U+{ord(c):04X}>" for c in text)


def _barred(text):
    """A bar before every line, so that a text cannot contain what looks like a heading."""
    return ["| " + line for line in _visible(text).split("\n")]


def _head(number, look):
    gone_out = look.state.startswith("approved")
    alarm = (", but SOMETHING CHANGED" if gone_out else ", but CHECK IT FIRST") if look.unlisted else ""
    head = [f"#{number}", look.state + alarm]
    if look.labels:
        head.append(f"LIMITED TO {', '.join(look.labels)}")
    if look.rests_on:
        head.append(f"rests on {', '.join(f'#{n}' for n in look.rests_on)}")
    return " · ".join(head)


def _still(look, changes):
    """The lines of the draft that repeat a figure one of the changes did away with."""
    said = {line: None for change in changes for line in still_said(look.text, change)}
    if not said:
        return []
    return ["A figure from before the change is still in this draft:",
            *(bar for line in said for bar in _barred(line))]


def _changes(changes, name=lambda change: ""):
    """Each correction once, with everything it changed. Expects the changes of one correction
    side by side, and shows what stands now once for all the old words it stands in for."""
    lines, last = [], None
    for i, c in enumerate(changes):
        if c.change != last and name(c):
            lines.append(name(c))
        last = c.change
        lines += ["Before:", *_barred(c.was)]
        after = changes[i + 1] if i + 1 < len(changes) else None
        if after and (after.change, after.stands) == (c.change, c.stands):
            continue
        for now in c.stands:
            if now.state == "current":
                lines += ["Taken back, so this stands now:" if c.taken_back else "Now:", *_barred(now.text)]
            else:
                lines += [("Taken back. What it had replaced" if c.taken_back else "What replaced it")
                          + " is itself on hold, so this is not settled:", *_barred(now.text)]
                for deeper in now.because:
                    lines += ["It is on hold because this changed. Before:", *_barred(deeper.was),
                              "Now:" if all(s.state == "current" for s in deeper.stands) else
                              "Now, but on hold as well:", *_barred(deeper[1])]
        if not c.stands:
            lines.append("Now: taken back, and nothing stands in its place.")
        if c.reason:
            lines += ["Reason given:", *_barred(c.reason)]
    return lines


def _together(changes):
    """The changes with those of one correction side by side, in the order they first come."""
    first = {}
    for c in changes:
        first.setdefault(c.change, []).append(c)
    return [c for group in first.values() for c in group]


def listing(drafts):
    """What `drafts` prints: every draft with what it needs, then each change once."""
    drafts = list(drafts)
    kinds = [(look, (look.changed, look.unlisted, look.unrelated)) for _, look in drafts]
    every = {(c.source, c.change): c for _, kind in kinds for changes in kind for c in changes}
    names, users, parts = {}, {}, []
    for c in _together(every.values()):
        names.setdefault(c.change, f"change {len(names) + 1}")
    for number, look in drafts:
        lines = [_head(number, look), *_barred(look.text)]
        for about, changes in (("Has to be done again, because of", look.changed),
                               ("Changed since it was approved:" if look.state.startswith("approved") else
                                "Changed since, and not on its list of sources:", look.unlisted),
                               ("Also changed, but the assistant said it does not matter here:", look.unrelated)):
            if changes:
                lines += _still(look, changes)
                lines.append(f"{about} "
                             f"{', '.join(names[n] for n in names if n in {c.change for c in changes})}, below.")
                for c in changes:
                    users.setdefault(c.change, {})[f"#{number}"] = None
        parts.append("\n".join(lines))
    if every:
        parts.append("\n".join(["WHAT CHANGED", *_changes(_together(every.values()), lambda c: (
            f"{names[c.change].capitalize()} · for {', '.join(users[c.change])}"))]))
    return "\n\n".join(parts)


def review(first, desk="DESK"):
    """What `approve` prints when it stops for a ReviewFirst."""
    look, desk = first.look, shlex.quote(str(desk))
    return "\n".join([
        f"NOT APPROVED YET. Draft #{first.number} may be out of date.", *_still(look, look.unlisted), "",
        "The assistant had read this before it wrote the draft, and it has changed since. It is not on the"
        " draft's list of sources, so check whether the draft depends on it.",
        *_changes(_together(look.unlisted)), "",
        "The whole draft:", *_barred(look.text), "",
        f"Wrong now? Have it done again: leanagent {desk} work \"Redo draft #{first.number}. ...\" --model MODEL",
        f"Still right? Approve it as it is: leanagent {desk} approve {first.number} --unchanged {first.code}"])


def approved(path, look):
    """What `approve` prints when it is done."""
    lines = [f"Approved: {path}. Nothing was sent."]
    if look.unrelated:
        lines += ["Also changed, but the assistant said it does not matter here:",
                  *_changes(_together(look.unrelated))]
    return "\n".join(lines)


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
            if done.unsaved:
                print("\n".join(["NOT SAVED. The assistant tried these and never managed to:",
                                 *(bar for what in done.unsaved for bar in _barred(what))]))
            if done.ended != "done":
                sys.exit(f"The job did not finish. It {_visible(done.ended)}.")
        case "drafts":
            print(listing(desk.drafts()))
        case "approve":
            try:
                path = desk.approve(args.number, args.unchanged)
            except ReviewFirst as first:
                print(review(first, args.desk))
                sys.exit(3)
            print(approved(path, desk.look(args.number)))


def main():
    args = _parser().parse_args()
    try:
        _run(args)
    except (Refused, ValueError, OSError, ImportError, sqlite3.Error) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
