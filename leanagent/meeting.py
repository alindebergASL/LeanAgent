"""One meeting: a folder that is watched until a set time, and one agenda that is kept current.

A check compares the folder with how it was at the last check, and asks the model for work only
if something is different. The agenda is a draft like any other, so the memory's own rules decide
whether it still stands. A copy of it is in agenda.md, which the owner may edit at any time. The
program works out what they changed, and turns down any agenda that loses one of their lines.
"""
import fcntl
import hashlib
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from . import page
from .files import parts
from .loop import MARK, Outcome

BANNER = "> LeanAgent: "     # starts the program's own lines at the top of agenda.md

PRIVATE = ("The owner wrote these lines on their agenda, now or earlier. They are private. Put nothing from them in a "
           "draft for anyone else, in the memory or on the page, in any words, unless you also have it from "
           "somewhere else:\n")

INSTRUCTIONS = """You keep one agenda current for a meeting. It is for the owner alone.
agenda TEXT USES: save the whole agenda, in place of the last one. In uses, list every part, entry and item it relies on. It also goes on relying on what the last one did, so nothing has to be opened again for that.
Open only what is different, and what you need to deal with it.
The agenda is the overview of all this, so save no other.
On the agenda, keep apart what has only been promised, what has arrived and what the owner has approved. Arriving is not being approved. Take out what was withdrawn.
Keep who owes what by when on the page of open items, one entry for each thing, and never more than one entry for the same thing. Give each one short sentence, and what is owed or asked first. When news settles, moves or cancels an item, replace the item in this job, or it stays open.
What only the owner can decide goes on the page as something to decide, with who as "the owner", and on the agenda as a question. Never decide it for them, and never write that they have.
The owner's own lines on the agenda stay exactly as they are, even if one looks out of date: then tell the owner.
Write drafts for other people last, in a reply of their own, once everything else is saved.
Leave out what belongs to another meeting or customer, and say that you did.
If the news changes nothing and nothing is on hold, save nothing and say so.
Your last words are a message to a busy person who may read nothing else, in place of the usual report. You decide what they need to know now: what changed, what they have to do, what is due or late, what you are unsure of. Be brief, but never at the cost of something they could miss or get wrong. Only new drafts are listed under your message by the program; the rest is up to you."""

TOOLS = [{
    "name": "agenda", "description": "Save the whole agenda, in place of the last one.",
    "input_schema": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "The whole agenda, without a title."},
            "uses": {"type": "array", "items": {"type": "integer"},
                     "description": "The numbers of every part of a file, entry and open item it relies on."}},
        "required": ["text", "uses"], "additionalProperties": False}}]


class Busy(ValueError):
    """Another program is at work on this meeting."""


@dataclass(frozen=True)
class Report:
    text: str
    news: bool       # False if the owner was already told exactly this


def _lines(text):
    return dict.fromkeys(line.strip() for line in text.split("\n") if line.strip())


def _day(when):
    return f"{when:%A} {when.day} {when:%B %Y}"


def _time(when):
    return f"{_day(when)}, {when:%H:%M}"


class Meeting:
    def __init__(self, desk):
        self.desk, self.path = desk, desk.folder / "meeting.json"
        self._load()

    def _load(self):
        self.state = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else None

    @contextmanager
    def alone(self):
        """One program at a time. Raises Busy if another is at work on this meeting."""
        with open(self.path.with_suffix(".lock"), "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)      # let go if the program dies
            except BlockingIOError:
                raise Busy("A check of this meeting is at work. Try again when it is done.") from None
            self._load()
            yield

    def keeper(self, name, session):
        """What looks after the agenda during one job, or None without a meeting. Only a check may
        write the agenda. Every job is told which lines are the owner's own, and so private."""
        if self.state:
            self.session, job = session, self.state["job"] or {}
            if checks := job.get("name") == name:
                session.show(job.get("shown", ()))
            self.instructions, self.tools = ([INSTRUCTIONS], TOOLS) if checks else ([], [])
            if own := self._own():
                self.instructions = [*self.instructions, PRIVATE + _barred("\n".join(own))]
            return self

    def _own(self):
        """Every line the owner wrote on an agenda, also those of earlier meetings and those they took out since."""
        return [*dict.fromkeys(x for key in ("private", "kept", "dropped") for x in self.state.get(key, ()))]

    @property
    def file(self):
        return self.desk.folder / "agenda.md"

    @property
    def until(self):
        return datetime.fromisoformat(self.state["until"])

    def begin(self, what, until, now):
        """Watch the folder for this meeting. For the one that is being watched, move its end."""
        with self.alone():
            self._begin(what, until, now)

    def _begin(self, what, until, now):
        if not self.desk.files:
            raise ValueError("A meeting needs a folder to watch. Make the desk with init --files FOLDER.")
        what = " ".join(what.split())
        if not what or not what.isprintable():
            raise ValueError("Say in plain words what the meeting is.")
        if until <= now:
            raise ValueError("That time has passed.")
        old = self.state
        if old and old["what"] == what and not old["over"]:
            return self._save(until=until.isoformat())
        if old and not old["over"]:
            raise ValueError(f"{old['what']} is still being watched. One desk keeps one agenda.")
        if old and self.file.exists():
            self._fold()             # so that what they last wrote is not lost
            self.file.rename(self.file.with_name(f"agenda-{old['until'][:16].replace(':', '')}.md"))
        self.state = {
            "what": what, "until": until.isoformat(), "over": False,
            "title": f"# {what}, {_day(until)}\n",
            "last": self.number() if old else None,       # the agenda of the meeting before
            "written": "", "banner": "",                  # what the program last put in agenda.md
            # Their lines for the meetings before stay private, but don't belong on this agenda.
            "private": self._own() if old else [],
            "kept": [], "cut": [],                        # the owner's own lines, and what they took out
            "dropped": [],                                # those of their own that they took out: still private
            "seen": {"files": old["seen"]["files"] if old else {}},   # what the last check dealt with
            "left": None,                                 # what a check that was given up had to look at
            "job": None,                                  # the check at work: its name and what it looks at
            "told": "",                                   # the assistant's last message to the owner
            "checked": None, "down": None, "said": ""}
        self._save()

    def _save(self, **changes):
        self.state.update(changes)
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(self.state, indent=1), encoding="utf-8")
        part.replace(self.path)

    # The agenda, and what the owner wrote on it.

    def number(self):
        """The number of the agenda that stands, or None. The memory knows it, whatever was cut short."""
        for number in reversed(self.desk.memory.marked(MARK + self.state["title"])):
            if not self.desk.memory.glance(number).state.startswith("replaced"):
                return number

    def text(self, number):
        return self.desk.memory.glance(number).text.removeprefix(MARK).removeprefix(self.state["title"]).strip("\n")

    def _on_disk(self):
        """The words in agenda.md without the lines at the top, or None if there is no such file."""
        try:
            text = self.file.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return None
        lines = text.split("\n")
        while lines and lines[0].startswith(BANNER):
            lines.pop(0)
        text = "\n".join(lines).strip("\n")
        return (text + "\n").removeprefix(self.state["title"]).strip("\n") if text else None

    def fold(self):
        """Take in what the owner changed in agenda.md, unless a check is at work: that does it next time."""
        if self.state:
            try:
                with self.alone():
                    self._fold()
            except Busy:
                pass

    def _fold(self):
        """Needs no model."""
        now, before = self._on_disk(), self.state["written"]
        if now is None or now == before:
            return
        new, old = _lines(now), _lines(before)
        added, gone = [x for x in new if x not in old], [x for x in old if x not in new]
        kept = [x for x in dict.fromkeys(self.state["kept"] + added) if x not in gone]
        cut = [x for x in dict.fromkeys(self.state["cut"] + gone) if x not in new]
        if (number := self.number()) is not None and self.text(number) == before:
            # If the last agenda was never written out, the next check puts the two together.
            self.desk.replace(number, self.state["title"] + now)
        dropped = [*self.state.get("dropped", ()), *(x for x in self.state["kept"] if x in gone)]
        self._save(written=now, kept=kept, cut=cut, dropped=dropped)

    def _changes(self, number):
        """The entries that put the agenda on hold."""
        return [*dict.fromkeys(now.number for _, now in self.desk.memory.memory.owner().why_held(number))]

    def before(self, name, arguments):
        """The tool and arguments to save with, or raises ValueError with why it may not be saved."""
        text, uses = arguments.get("text"), arguments.get("uses")
        if name == "agenda" and not self.tools:
            raise ValueError("Only a check of the meeting can write the agenda.")
        if name != "agenda":
            if name == "draft" and str(text).removeprefix(MARK).startswith(self.state["title"].strip("\n")):
                raise ValueError("That begins with the heading of the agenda. Begin it in another way.")
            if isinstance(text, str):
                said = " ".join(text.split())
                if any(len(line) > 20 and " ".join(line.lstrip("-*+ ").split()) in said for line in self._own()):
                    raise ValueError("That has a line the owner wrote on their agenda, which is private.")
            if name == "draft" and arguments.get("replaces") is not None and arguments["replaces"] == self.number():
                raise ValueError("That is the agenda. Only the agenda tool can redo it, in a check of the meeting.")
            return name, arguments
        if arguments.keys() != {"text", "uses"} or not isinstance(text, str) or not isinstance(uses, list):
            raise ValueError("An agenda takes text, and the numbers of all it uses.")
        text = text.strip("\n").removeprefix(self.state["title"].strip("\n")).strip("\n")
        lines = _lines(text)
        if past := [x for x in self.state.get("private", ()) if x in lines and x not in self.state["kept"]]:
            raise ValueError("The owner wrote these lines for an earlier meeting. Leave them out:\n"
                             + _barred("\n".join(past)))
        if lost := [x for x in self.state["kept"] if x not in lines]:
            raise ValueError("The owner wrote these lines. Keep each as a line of its own, word for word:\n"
                             + _barred("\n".join(lost)))
        if back := [x for x in self.state["cut"] if x in lines]:
            raise ValueError("The owner took these lines out. Leave them out:\n" + _barred("\n".join(back)))
        number, more = self.number(), {}
        if number is not None:
            # The memory goes on counting what the last one relied on. So a change to that is only
            # dealt with once it is listed, and it is if the assistant has read it in this job.
            read = [n for n in self._changes(number) if n in self.session.read]
            uses, more = [*dict.fromkeys([*uses, *read])], {"replaces": number}
        return "draft", {"text": self.state["title"] + text, "uses": uses, **more}

    def _unmerged(self, number):
        """Whether the agenda was written before an edit of the owner's, and so is without it."""
        lines = _lines(self.text(number)) if number is not None else ()
        return number is not None and (any(x not in lines for x in self.state["kept"])
                                       or any(x in lines for x in self.state["cut"]))

    def _write(self):
        """Put the agenda that stands in agenda.md, unless that would undo an edit of the owner's."""
        on_disk, number = self._on_disk(), self.number()
        if on_disk is not None and on_disk != self.state["written"] or self._unmerged(number):
            return
        text = self.state["written"] if number is None else self.text(number)
        banner = self._banner(number)
        if on_disk is None or (text, banner) != (self.state["written"], self.state["banner"]):
            if number is None and not text:
                return
            part = self.file.with_suffix(".part")
            part.write_text(f"{BANNER}{banner}\n\n{self.state['title']}\n{text}\n", encoding="utf-8")
            part.replace(self.file)
            self._save(written=text, banner=banner)

    def _banner(self, number):
        s = self.state
        said = []
        if number is not None and (look := self.desk.memory.glance(number)).state != "current":
            said.append("OUT OF DATE: something this rests on has changed.")
        if s["left"]:
            said.append("NOT EVERYTHING IS IN HERE: a check was given up.")
        if s["down"]:
            said.append(f"The folder can't be reached since {_time(datetime.fromisoformat(s['down']))}.")
        if s["over"]:
            said.append("The watch has ended.")
        if s["down"] or s["over"]:
            said.append(self._last())
        return " ".join(said or ["Kept current by LeanAgent. Edit it as you like: your lines stay."])

    # Checking.

    def _files(self):
        """{name: a mark for each part}, or raises OSError if the folder can't be trusted now."""
        names, files = self.desk.files.names(), self.desk.files
        if not names and self.state["seen"]["files"]:
            raise FileNotFoundError("The folder is suddenly empty.")
        mark = lambda part: hashlib.sha256(part.encode()).hexdigest()[:16]
        return {n: [mark(p) for p in parts(files.now(n).partition("\n")[2])] for n in names}

    def _standing(self, today):
        """What besides the files can call for work: no agenda, an edit that isn't in it, why it is on
        hold, and what is overdue."""
        number = self.number()
        look = self.desk.memory.glance(number) if number is not None else None
        return {"agenda": number is not None, "unmerged": self._unmerged(number),
                "held": look.state if look and look.state != "current" else "",
                "late": [i.number for i in self.desk.memory.items()
                         if i.kind == "owed" and i.due and i.due < today]}

    def check(self, model, now, **limits):
        """Look at the folder once, and have the agenda brought up to date if anything calls for it."""
        if self.state is None:
            raise ValueError("There is no meeting yet.")
        with self.alone():
            return self._check(model, now, limits)

    def _check(self, model, now, limits):
        self._fold()
        if self.state["over"] or now >= self.until:
            self._save(over=True, job=None)
            return self._report(f"The watch on {self.state['what']} has ended, and nothing more will be done. "
                                + self._last() + (" It could not be reached at the end, so anything newer is "
                                                  "not in the agenda." if self.state["down"] else ""))
        try:
            files = self._files()
            self.desk._catch_up()
        except OSError:
            return self._down(now)
        back = "The folder can be reached again.\n" if self.state["down"] else ""
        self._save(down=None)
        job, done, today = self.state["job"], None, now.date().isoformat()
        try:
            if job:
                done = self._go_on(job, model, today, limits)
            if not done:
                job = self._plan(files, now)
                if not job:
                    self._save(checked=now.isoformat())
                    return self._report(back + "Nothing has changed.", quiet=not back)
                self._save(job=job)
                done = self.desk.work(job["text"], model, today, name=job["name"], **limits)
        except OSError:
            return self._down(now)
        return self._after(done, job, now, back)

    def _go_on(self, job, model, today, limits):
        """Finish a check that broke off. None if it has to be begun again."""
        name, ended = job["name"], self.desk.ended(job["name"])
        if name not in [n for n, *_ in self.desk.unfinished()]:
            return ended and Outcome(ended, "A check that broke off had finished.", (), 0)
        try:
            return self.desk.resume(name, model, today, **limits)
        except PermissionError:      # it had read something that was erased since
            return None

    def _down(self, now):
        self._save(down=self.state["down"] or now.isoformat())
        return self._report("The folder with your files can't be reached, so the agenda may be out of date. "
                            + self._last() + f" Trying again until {_time(self.until)}. You will hear when it"
                            " is back.")

    def _last(self):
        at = self.state["checked"]
        return f"The folder was last checked {_time(datetime.fromisoformat(at))}." if at else (
            "The folder was never checked.")

    def _plan(self, files, now):
        """The job for this check, or None if nothing calls for one."""
        sees, s = {"files": files, **self._standing(now.date())}, self.state
        if sees in (s["seen"], s["left"]):
            return None
        news, fresh, number = [], [], self.number()
        shown = [] if number is None else [number]
        for name in sorted(files.keys() | s["seen"]["files"].keys()):
            was, marks = s["seen"]["files"].get(name), files.get(name)
            if was == marks:
                continue
            if marks is None:
                news.append(f"{name}: no longer there")
                continue
            found = [p for p, m in zip(parts(self.desk.files.now(name).partition("\n")[2]), marks)
                     if m not in (was or ())]
            fresh += found
            gone = len(set(was or ()) - set(marks))
            news.append(f"{name}: " + ("new" if was is None else "changed")
                        + (f", {gone} earlier part{'s' * (gone != 1)} changed or gone" if gone else ""))
            # Only what the memory has, so that whatever is written from it can list its number.
            known, had = self.desk.files.known.get(name), self.desk.files.parts.get(name)
            for p in found if known and was is not None else ():
                if numbers := had.get(p) if had else [known[0]]:
                    shown.append(numbers[-1])
                    news += [f"#{numbers[-1]}", *("| " + line for line in p.split("\n"))]
        items = self.desk.memory.items()
        named = [i.number for i in items if page.mentioned(i, "\n".join(fresh)) and i.kind == "owed"]
        return {"name": self.desk.new_name(), "files": files, "shown": shown, "at": now.isoformat(), "news": news,
                "items": [i.number for i in items], "named": named, "drafts": [*self.desk._drafts],
                "text": self._words(sees, news, named, now)}

    def _words(self, sees, news, named, now):
        s = self.state
        said = [f"It is {_time(now)}. Keep the agenda current for this meeting: {s['what']}, {_time(self.until)}."]
        number = self.number()
        if number is None:
            said.append("There is no agenda yet. Write the first one. The files are: "
                        + (", ".join(sees["files"]) or "none") + ".")
            if s["last"]:
                said.append(f"The agenda of the last meeting is #{s['last']}.")
            if s.get("private"):
                said.append("These lines on earlier agendas were the owner's own, for those meetings. Leave them "
                            "off this one:\n" + _barred("\n".join(s["private"])))
        else:
            said.append(f"The agenda now, #{number}. List that number in anything else you base on it:\n" + _barred(self.text(number)))
        if number is None and s["written"]:
            said.append("The owner has begun one:\n" + _barred(s["written"]))
        if s["kept"]:
            said.append("These lines on it are the owner's own:\n" + _barred("\n".join(s["kept"])))
        if s["cut"]:
            said.append("The owner took these out:\n" + _barred("\n".join(s["cut"])))
        if s.get("told"):
            said.append("What the owner was told last time:\n" + _barred(s["told"]))
        if news:
            said.append("What is different in the files since the last check. Each part shown has its number, "
                        "to list in uses. Read a file before you rely on anything else in it:\n" + "\n".join(news))
        if named:
            said.append("The news names the people of these open items, so see whether it settles or moves them: "
                        + ", ".join(f"#{n}" for n in named) + ".")
        if sees["held"]:
            said.append("The agenda is on hold until you save it again with these changes in uses. Open those you were not shown: "
                        + ", ".join(f"#{n}" for n in self._changes(number)) + ".")
        if late := set(sees["late"]) - set(s["seen"].get("late", ())):
            said.append("Overdue since the last check: " + ", ".join(f"#{n}" for n in sorted(late)) + ".")
        if due := [i for i in self.desk.memory.items() if i.kind != "preference" and i.due and i.due <= now.date()]:
            said.append("Due today or overdue, for you to weigh when you write to the owner:\n"
                        + "\n".join(f"- {_item(i)}" for i in due))
        return "\n\n".join(said)

    def _after(self, done, job, now, back):
        """Write down what the check has dealt with, and say what the owner needs to know."""
        if done.ended != "done" and not done.ended.startswith("stopped: "):
            why = ("The next check goes on with it." if done.ended.startswith("failed: ") else
                   "It goes on when you allow it more, with --steps or --tokens.")
            self._write()
            return self._report(f"{back}A check did not finish: it {done.ended}. {why}")
        sees = {"files": job["files"], **self._standing(now.date())}
        if done.ended != "done":
            self._save(job=None, left=sees)      # not tried again until something else changes
            self._write()
            return self._report(f"{back}A check was given up: the model {done.ended}. These changes are not"
                                " in the agenda:\n" + "\n".join(job["news"]))
        self._save(job=None, left=None, seen=sees, checked=job["at"], told=done.text)
        said, number = [back + done.text], self.number()
        if number is None:
            said.append("NO AGENDA was written.")
        elif sees["held"]:
            said.append(f"THE AGENDA IS OUT OF DATE, and this check did not put that right: {sees['held']}.")
        if sees["unmerged"]:
            said.append("YOUR LAST EDITS ARE NOT TAKEN IN YET. They are safe in agenda.md, which was left as it is.")
        items = self.desk.memory.items()
        if stale := [i for i in items if i.held]:
            said.append("On hold on the page, because something changed: " + "; ".join(map(_item, stale)))
        if left := [i for i in items if i.number in job["named"] and not i.held]:
            said.append("Left as it was, though the news names them. Is it still open? "
                        + "; ".join(map(_item, left)))
        if done.unsaved:
            said.append("NOT SAVED. The assistant tried these and never managed to:\n" + _barred("\n".join(done.unsaved)))
        if asked := [q for q in self.desk.memory.questions() if q.job == job["name"]]:
            said.append("QUESTIONS, because only you can change what you saved. `drafts` shows how to answer:\n"
                        + "\n".join(f"#{q.number}, would replace {', '.join(f'#{w.number}' for w in q.was)}:\n"
                                    + _barred(q.text) for q in asked))
        agendas = self.desk.memory.marked(MARK + self.state["title"])
        new = [(n, self.desk.memory.glance(n)) for n in self.desk._drafts if n not in job["drafts"] and n not in agendas]
        if new := [f"#{n} ({look.text.removeprefix(MARK).strip().split(chr(10))[0][:60]})" for n, look in new
                   if not look.state.startswith(("replaced", "withdrawn"))]:
            said.append("Drafts to read: " + ", ".join(new))
        return self._report("\n".join(said), always=True)

    def _report(self, text, quiet=False, always=False):
        """`always` is for work that was done: two checks may end on the same words."""
        self._write()
        news = always or not quiet and text != self.state["said"]
        if not quiet:
            self._save(said=text)
        return Report(text, news)

    def status(self, now):
        """Where things stand, for the owner. Changes nothing."""
        s, number = self.state, self.number()
        said = [f"{s['what']} · watched until {_time(self.until)}" + (" · ended" * s["over"])]
        said.append(self._last())
        try:
            files = self._files()
            differ = [n for n in sorted(files.keys() | s["seen"]["files"].keys())
                      if files.get(n) != s["seen"]["files"].get(n)]
            said.append("Different since then: " + ", ".join(differ) if differ else "No file is different since then")
        except OSError:
            said.append("The folder can't be reached now")
        said.append("Agenda: " + (f"#{number} · {self.desk.memory.glance(number).state} · {self.file}"
                                  if number is not None else "none yet"))
        if s["job"]:
            said.append("A check is not finished")
        text = self.desk.memory.page(now.date().isoformat())
        return "\n".join(said) + (f"\n\n{text}" if text else "")


def _item(item):
    """An item in one line. Of something to decide that is the question, wherever in the text it is."""
    text, asks = item.text, [x for x in re.split(r"(?<=[.?!]) ", item.text) if x.endswith("?")]
    if item.kind == "to decide" and asks:
        text = asks[-1]
    due = f", due {_day(item.due)}" if item.due else ""
    who = "" if item.kind == "to decide" else f" {item.who}"
    return f"#{item.number}{who}{due}: " + (text if len(text) <= page.LINE else text[:page.LINE].rstrip() + "…")


def _barred(text):
    return "\n".join("| " + line for line in text.split("\n"))
