"""The owner's command line."""
import argparse
import shlex
import sqlite3
import sys
import unicodedata

from .desk import AnswerFirst, Desk, Refused, ReviewFirst, figures, still_said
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
    sub = commands.add_parser("answer", help="say whether one of your entries changed, as asked")
    sub.add_argument("number", type=int)
    sub.add_argument("answer", choices=("yes", "no"))
    sub.add_argument("--text", help="with yes: your own wording, in place of the assistant's")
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
    if look.asked:
        head.append(f"WAITS FOR YOUR ANSWER to {', '.join(f'question #{q.number}' for q in look.asked)}")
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


def asking(questions, desk="DESK"):
    """The open questions, with what the owner needs to see that the assistant took them right."""
    parts, desk = [], shlex.quote(str(desk))
    for q, told in questions:
        lines = [f"QUESTION #{q.number}: did this change?", "You had saved:"]
        for was in q.was:
            lines += _barred(was.text)
        lines += ["It would now say:", *_barred(q.text), "Because you told the assistant:", *_barred(told)]
        if strange := figures(q.text) - figures(told).union(*(figures(w.text) for w in q.was)):
            lines.append(f"CHECK: you did not write {', '.join(sorted(strange))}.")
        lines += [f"It changed: leanagent {desk} answer {q.number} yes   (or: yes --text \"your own words\")",
                  f"It did not: leanagent {desk} answer {q.number} no"]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def listing(drafts):
    """What `drafts` prints: every draft with what it needs, then each change once."""
    drafts = list(drafts)
    kinds = [(look, (look.changed, look.unlisted)) for _, look in drafts]
    every = {(c.source, c.change): c for _, kind in kinds for changes in kind for c in changes}
    names, users, parts = {}, {}, []
    for c in _together(every.values()):
        names.setdefault(c.change, f"change {len(names) + 1}")
    for number, look in drafts:
        lines = [_head(number, look), *_barred(look.text)]
        for about, changes in (("Has to be done again, because of", look.changed),
                               ("Changed since it was approved:" if look.state.startswith("approved") else
                                "Changed since, and not on its list of sources:", look.unlisted)):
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
            if asked := asking(desk.questions(), args.desk):
                print(f"\n{asked}")
            if done.ended != "done":
                sys.exit(f"The job did not finish. It {_visible(done.ended)}.")
        case "drafts":
            print("\n\n".join(filter(None, [asking(desk.questions(), args.desk), listing(desk.drafts())])))
        case "answer":
            if args.text is not None and args.answer == "no":
                sys.exit("--text goes with yes.")
            new = desk.answer(args.number, args.answer == "yes", args.text)
            print(f"Saved as your entry #{new}." if new else "Nothing changed.")
            held = [f"#{n}" for n, look in desk.drafts() if "on hold" in look.state]
            print(f"To be done again: {', '.join(held) or 'nothing'}.")
        case "approve":
            try:
                path = desk.approve(args.number, args.unchanged)
            except AnswerFirst as first:
                asked = {q.number for q in first.look.asked}
                print(f"{first}\n\n" + asking([x for x in desk.questions() if x[0].number in asked], args.desk))
                sys.exit(3)
            except ReviewFirst as first:
                print(review(first, args.desk))
                sys.exit(3)
            print(f"Approved: {path}. Nothing was sent.")


def main():
    args = _parser().parse_args()
    try:
        _run(args)
    except (Refused, ValueError, OSError, ImportError, sqlite3.Error) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
