"""The owner's command line."""
import argparse
import difflib
import shlex
import sqlite3
import sys
import time
import unicodedata
from contextlib import nullcontext
from datetime import date, datetime, timedelta

from .code import Code
from .files import GONE, MARK as FILE, PART
from .desk import Desk, Refused, ReviewFirst, figures, still_said
from .memories import MEMORIES
from .models import choose


def _parser():
    parser = argparse.ArgumentParser(prog="leanagent", description=__doc__)
    parser.add_argument("desk", help="the folder that holds the rules, memory and drafts")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("init", help="make a new desk")
    sub.add_argument("--memory", choices=MEMORIES, default="agent")
    sub.add_argument("--files", metavar="FOLDER", help="a folder the assistant may read")
    sub = commands.add_parser("meeting", help="see how the meeting stands, or begin to watch for one")
    sub.add_argument("what", nargs="?", help="what the meeting is, in your words")
    sub.add_argument("--until", type=datetime.fromisoformat, metavar="2027-01-21T10:00",
                     help="when to stop, by this computer's clock")
    sub = commands.add_parser("done", help="take an item off the page of open items")
    sub.add_argument("number", type=int)
    sub.add_argument("what", help="what became of it")
    for name, what in (("work", "do one job; only the commands with --model use a model"),
                       ("check", "look at the folder once and bring the agenda up to date"),
                       ("watch", "check again and again until the meeting's time"),
                       ("resume", "go on with a job that stopped partway; with no name, list them")):
        sub = commands.add_parser(name, help=what)
        if name in ("work", "resume"):
            sub.add_argument("job", nargs="?" if name == "resume" else None)
        if name == "watch":
            sub.add_argument("--every", type=float, default=15, metavar="MINUTES")
        sub.add_argument("--model", required=name != "resume", help="claude:MODEL or openai:MODEL")
        sub.add_argument("--effort", help="how hard the model thinks, if it takes that setting")
        sub.add_argument("--steps", type=int, default=40, help="most requests to the model")
        sub.add_argument("--tokens", type=int, default=300_000,
                         help="ask the model nothing more once this many are used")
        sub.add_argument("--code", action="store_true",
                         help="let it write small programs that read memory (needs the extra 'code')")
    commands.add_parser("drafts", help="read every draft and see whether it still stands")
    commands.add_parser("page", help="read the page of open items that the assistant always sees")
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
        head.append(f"DEPENDS ON YOUR ANSWER to {', '.join(f'question #{q.number}' for q in look.asked)}")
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
        if c.was.startswith((FILE, PART)) and len(c.now) == 1 and c.now[0].startswith((FILE, PART, GONE)):
            lines += _file_change(c.was, c.now[0])
            continue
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


def _file_change(was, now):
    """Only the lines that differ, since nobody would find them in two whole files."""
    gone, (name, *was), (_, *now) = now.startswith(GONE), was.split("\n"), now.split("\n")
    lines = [f"The file {_visible(name.split(' ', 1)[1])} changed:"]
    if gone:
        return [*lines, "This is no longer in it:", *_barred("\n".join(was))]
    for tag, a, b, c, d in difflib.SequenceMatcher(None, was, now, False).get_opcodes():
        if tag != "equal":
            for what, part in (("Before", was[a:b]), ("Now", now[c:d])):
                lines += [f"{what}:", *_barred("\n".join(part))] if part else [f"{what}: nothing here."]
    return lines


def _once(changes):
    """Without the changes to a part of a file where the change to the whole file is there too."""
    whole = {c.was.split("\n")[0].removeprefix(FILE) for c in changes if c.was.startswith(FILE)}
    return tuple(c for c in changes
                 if not c.was.startswith(PART) or c.was.split("\n")[0].removeprefix(PART) not in whole)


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
        lines += ["It would now say:", *_barred(q.text),
                  *(["Because you told the assistant:", *_barred(told)] if told else
                    ["You did not say this. The assistant concluded it in a check of the meeting."])]
        if strange := figures(q.text) - figures(told).union(*(figures(w.text) for w in q.was)):
            lines.append(f"CHECK: you did not write {', '.join(sorted(strange))}.")
        lines += [f"It changed: leanagent {desk} answer {q.number} yes   (or: yes --text \"your own words\")",
                  f"It did not: leanagent {desk} answer {q.number} no"]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def listing(drafts):
    """What `drafts` prints: every draft with what it needs, then each change once. Versions that
    were replaced are only counted."""
    every = list(drafts)
    drafts = [(n, look) for n, look in every if not look.state.startswith("replaced")]
    old = len(every) - len(drafts)
    kinds = [(look, (_once(look.changed), _once(look.unlisted))) for _, look in drafts]
    every = {(c.source, c.change): c for _, kind in kinds for changes in kind for c in changes}
    names, users, parts = {}, {}, []
    for c in _together(every.values()):
        names.setdefault(c.change, f"change {len(names) + 1}")
    for number, look in drafts:
        lines = [_head(number, look), *_barred(look.text)]
        for about, changes in (("Has to be done again, because of", _once(look.changed)),
                               ("Changed since it was approved:" if look.state.startswith("approved") else
                                "Changed since, and not on its list of sources:", _once(look.unlisted))):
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
    if old:
        parts.append(f"Not shown: {old} earlier version{'s' * (old != 1)} that a later draft replaced.")
    return "\n\n".join(parts)


def review(first, desk="DESK", questions=()):
    """What `approve` prints when it stops for a ReviewFirst. `questions` are the desk's."""
    look = first.look
    asked = asking([q for q in questions if q[0] in look.asked], desk)
    desk = shlex.quote(str(desk))
    return "\n".join([
        f"NOT APPROVED YET. Draft #{first.number} may be out of date.", *_still(look, look.unlisted), "",
        *(["Whether it is right depends on this:", asked, ""] if asked else []),
        *(["The assistant had read this before it wrote the draft, and it has changed since. It is not on the"
        " draft's list of sources, so check whether the draft depends on it.",
        *_changes(_together(_once(look.unlisted))), ""] if look.unlisted else []),
        "The whole draft:", *_barred(look.text), "",
        f"Wrong now? Have it done again: leanagent {desk} work \"Redo draft #{first.number}. ...\" --model MODEL",
        f"Still right? Approve it as it is: leanagent {desk} approve {first.number} --unchanged {first.code}"])


def _watch(folder, model, every, **limits):
    """Print only what the owner has not been told yet. Ends with the meeting's watch."""
    told = None
    while True:
        desk = Desk(folder)
        try:
            report = desk.meeting.check(model, datetime.now(), **limits)
            text, news, over = report.text, report.news, desk.meeting.state["over"]
        except (Refused, ValueError, OSError, sqlite3.Error) as error:     # it may pass, so keep trying
            text, over = f"This check could not be done. {error}", desk.meeting.state is None
            news = text != told
        finally:
            desk.close()
        if news:
            print(f"{datetime.now():%A %H:%M}\n{_visible(text)}\n", flush=True)
            told = text
        if over:
            return
        # A last look just before the end, then the end itself.
        end, soon = desk.meeting.until, datetime.now() + timedelta(minutes=every)
        last = end - timedelta(minutes=1)
        time.sleep(max(0, ((min(soon, last) if datetime.now() < last else end) - datetime.now()).total_seconds()))


def _run(args):
    if args.command == "init":
        Desk.init(args.desk, args.memory, args.files).close()
        print(f"Ready. Write your rules in {args.desk}/rules.txt.")
        return
    desk = Desk(args.desk)
    match args.command:
        case "resume" if args.job is None:
            for name, job, why in desk.unfinished():
                print(f"{name} · {_visible(why)}\n" + "\n".join(_barred(job)))
        case "meeting" if args.what is None:
            if not desk.meeting.state:
                sys.exit("There is no meeting yet. Begin one with: meeting WHAT --until TIME")
            desk.meeting.fold()
            print(_visible(desk.meeting.status(datetime.now())))
        case "meeting":
            if not args.until or args.until.tzinfo:
                sys.exit("Say when to stop, by this computer's clock, such as --until 2027-01-21T10:00")
            desk.meeting.begin(args.what, args.until, datetime.now())
            print(f"Watching for {_visible(args.what)}. Nothing is checked until you run check or watch.")
        case "done":
            print(f"Saved as #{desk.settle(args.number, args.what)}. #{args.number} is off the page.")
        case "work" | "resume" | "check" | "watch":
            if not args.model:
                sys.exit("Name the model with --model, the one the job was begun with.")
            try:
                model = choose(args.model, args.effort)
            except Exception as error:   # each provider raises its own kinds, such as no key
                sys.exit(f"The model could not be used. {error}")
            with Code() if args.code else nullcontext() as code:
                limits = {"steps": args.steps, "tokens": args.tokens, "code": code}
                if args.command == "watch":
                    desk.close()
                    return _watch(args.desk, model, args.every, **limits)
                if args.command == "check":
                    return print(_visible(desk.meeting.check(model, datetime.now(), **limits).text))
                done = getattr(desk, args.command)(args.job, model, **limits)
            print(_visible(done.text))
            print(f"\nDrafts: {', '.join(f'#{n}' for n in done.drafts) or 'none'}"
                  f" · {done.tokens:,} tokens")
            if done.unsaved:
                print("\n".join(["NOT SAVED. The assistant tried these and never managed to:",
                                 *(bar for what in done.unsaved for bar in _barred(what))]))
            if asked := asking(desk.questions(), args.desk):
                print(f"\n{asked}")
            if done.ended != "done":
                sys.exit(f"The job did not finish. It {_visible(done.ended)}."
                         f" See `resume` to go on with it.")
        case "drafts":
            print("\n\n".join(filter(None, [asking(desk.questions(), args.desk), listing(desk.drafts())])))
        case "page":
            print(_visible(desk.memory.page(date.today().isoformat()) or "Nothing is on the page."))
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
            except ReviewFirst as first:
                print(review(first, args.desk, desk.questions()))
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
