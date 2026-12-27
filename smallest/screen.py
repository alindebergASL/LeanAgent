"""What the owner sees when they open the assistant: first what is due, then the letters that wait for a yes, each with the sentences it rests on.

The assistant writes one small file in due/ for each promise, while it reads the mail that has it, with the sentence word for word. The program refuses one
whose sentence isn't there, sorts them and says what is late, so no page can fall behind. Under a letter the program copies the sentences itself
(grounds.py). What the owner has written in a letter the assistant can't change. Sending and the check stay as they are in mailbox.py and checked.py.
"""
import json
import posixpath
import re
from datetime import datetime

from .checked import Stopped, mark
from .grounds import grounds, source
from .mailbox import NONE, Mailroom, wrong
from .plain import save, show

DUE = """due/ has one small file for each thing that somebody promised, or that the owner has to do, with or without a day. The owner sees them as a list, put together by the program. Write one as soon as you read the mail that says so:
By: 2027-02-04, or with a time, 2027-02-04 15:00, or no date
Who: me, if it is the owner, or else the name
What: a few words
From: the name of the file that says so
"The sentence, word for word as it stands there."
When a newer mail moves the day, write the file again with the newer sentence. When it is done or no longer needed, write it again with two more lines: "Closed: " with the name of the file that says so, and its sentence. Don't write in due/ what is only news.
What the owner wrote or changed themselves in letters/ or due/ you can't change. If news makes such a letter wrong, say WAIT and what is wrong in it, and don't write a second letter beside it.
"""
OWNERS = "Not done. The owner has written in this one, and their words stay. If something in it is wrong now, say so in your verdict and in your last words."
KEEP = 7        # days for which the owner still sees what was closed


def _as(text):
    """The same for a file with and without empty lines at its end."""
    return mark(text.rstrip())


def _plain(text):
    return " ".join(re.sub("[“”]", '"', text).replace("’", "'").split())


def promise(text):
    """A file of due/ as its parts, or why it isn't one."""
    lines = [x.strip() for x in text.strip().split("\n") if x.strip()]
    if len(lines) not in (5, 6, 7) or [x.partition(": ")[0] for x in lines[:4]] != ["By", "Who", "What", "From"]:
        return "It needs the lines By, Who, What and From, and then the sentence in quotation marks."
    by, who, what, file = (x.partition(": ")[2].strip() for x in lines[:4])
    part = {"by": by, "who": who, "what": what, "from": file, "words": lines[4].strip('"“”'), "closed": "", "why": ""}
    if by != "no date":
        try:
            datetime.fromisoformat(by)
        except ValueError:
            return "Write the day as 2027-02-04, or 2027-02-04 15:00, or no date."
    if len(lines) > 5:
        if not lines[5].startswith("Closed: "):
            return "After the sentence there can only be a line Closed and its sentence."
        part.update(closed=lines[5][8:].strip(), why=lines[6].strip('"“”') if len(lines) > 6 else "")
    return part


class Desk(Mailroom):
    instructions = Mailroom.instructions.replace("The owner's rules come", DUE + "The owner's rules come")

    def __init__(self, *given, **more):
        super().__init__(*given, **more)
        self.notes = self.top / "screen.json"
        # wrote: file -> how the assistant left it, and the last mail that was there then. shown: what the owner saw last. before: and until the opening before that. ended: when a line of due/ was closed.
        self.my = json.loads(self.notes.read_text()) if self.notes.exists() else {
            "wrote": {n: [_as(show(p)), ""] for n, p in self.names().items() if n.startswith(("letters/", "due/"))}, "shown": {}, "before": {}, "ended": {}}

    def _note(self):
        save(self.notes, json.dumps(self.my))

    def owners(self, file):
        """Whether the owner has written in this file: it isn't as the assistant left it."""
        path = self.names().get(file)
        return bool(path) and self.my["wrote"].get(file, [""])[0] != _as(show(path))

    def call(self, name, given, now):
        file = posixpath.normpath(str(given.get("name"))) if isinstance(given, dict) else ""
        kept = name in ("write", "remove") and file.startswith(("letters/", "due/"))
        if kept and self.owners(file):
            return OWNERS
        if kept and file.startswith("due/"):
            if name == "remove":
                return "Not done. The owner has to see how it ended. Write it again with a line Closed."
            if why := self._wrong_promise(str(given.get("text", ""))):
                return f"Not done. {why}"
        answer = super().call(name, given, now)
        if kept and answer == "Written.":
            self.my["wrote"][file] = [_as(show(self.desk / file)), max((n for n in self.names() if n.startswith("files/mail/")), default="")]
            self._note()
        elif kept and answer == "Removed.":
            self.my["wrote"].pop(file, None)
            self._note()
        return answer

    def _wrong_promise(self, text):
        part, names = promise(text), self.names()
        if isinstance(part, str):
            return part
        for file, words in ((part["from"], part["words"]), (part["closed"], part["why"])):
            if (file or words) and (not file.startswith(("files/", "said/")) or file not in names):
                return f"There is no mail or file of the owner called {file}."
            if (file or words) and (len(words) < 8 or _plain(words) not in _plain(show(names[file]))):
                return f"That sentence isn't in {file}. Copy it word for word."
        return ""

    # What the owner sees. No model takes part.

    def view(self, opening=False):
        """All of the screen. With `opening` it marks what is new and changed since the owner looked last."""
        if opening:
            self.my["before"] = self.my["shown"]
        names, now = self.names(), self.clock().replace(tzinfo=None)
        texts = {n: show(p) for n, p in names.items() if n.startswith(("letters/", "due/"))}
        theirs = {n: show(p) for n, p in names.items() if n.startswith(("files/", "said/")) and not n.startswith("files/sent/")}
        waits = {self._head(x, "Answers"): n[8:] for n, x in texts.items() if n.startswith("letters/")} | {"": ""}
        went = {self._head(show(p), "Answers") for n, p in names.items() if re.match(r"sent/\d", n)} - {""}
        rows = [self._row(n, x, now, names, waits, went) for n, x in texts.items() if n.startswith("due/")]
        page = {"now": f"{now:%A} {now.day} {now:%B}, {now:%H:%M}",
                "due": sorted((r for r in rows if not r["closed"]), key=lambda r: (r["sort"], r["name"])),
                "closed": sorted((r for r in rows if r["closed"] and r["age"] <= KEEP), key=lambda r: r["age"]),
                "letters": [self._letter(n[8:], x, theirs) for n, x in texts.items() if n.startswith("letters/")],
                "sent": [self._sent(n, show(p)) for n, p in names.items() if re.match(r"sent/\d", n)][-5:]}
        self.my["shown"] = texts
        self._note()
        return page

    @staticmethod
    def _head(text, field):
        return (re.findall(rf"^{field}: (.*)$", text.partition("\n\n")[0], re.M) or [""])[0].strip()

    def _said(self, name, names):
        """Who says it and when. Of the owner's own words it says so."""
        return "" if name not in names else "You" if name.startswith("said/") else source(name, show(names[name]))[0]

    def _row(self, name, text, now, names, waits, went):
        part, old = promise(text), promise(self.my["before"].get(name, ""))
        if isinstance(part, str):       # the owner has written in it, and it can't be read any more. It mustn't get lost
            return {"name": name, "what": " ".join(text.split()), "who": "", "when": "I can't read this line", "sort": "", "late": True, "closed": "You" * text.rstrip().endswith("Closed: You"), "ended": "You", "age": 0}
        by = None if part["by"] == "no date" else datetime.fromisoformat(part["by"]).replace(tzinfo=None)
        timed = by and len(part["by"]) > 10
        days = (by.date() - now.date()).days if by else None
        late = bool(by) and (by < now if timed else days < 0)
        when = "No date" if by is None else {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(days) or f"{by:%A} {by.day} {by:%B}"
        row = {**part, "name": name, "sort": by.isoformat() if by else "9", "late": late, "days": days, "when": when + (f", {by:%H:%M}" if timed else ""),
               "says": self._said(part["from"], names), "ended": self._said(part["closed"], names) or part["closed"], "age": 0,
               "new": bool(self.my["before"]) and name not in self.my["before"], "was": "", "letter": waits.get(part["from"], ""), "answered": part["from"] in went}
        if not isinstance(old, str) and old["by"] != part["by"]:
            row["was"] = "without a date" if old["by"] == "no date" else f"{datetime.fromisoformat(old['by']):%-d %B}"
        if part["closed"]:
            row["age"] = (now - datetime.fromisoformat(self.my["ended"].setdefault(name, now.isoformat()))).days
        else:
            self.my["ended"].pop(name, None)
        return row

    def _letter(self, name, text, theirs):
        found, missing = grounds(text, theirs)
        file, last = f"letters/{name}", self.my["wrote"].get(f"letters/{name}", ["", ""])[1]
        before = self.my["before"].get(file)
        since = [{"file": n, "who": source(n, x)[0], "subject": self._head(x, "Subject")} for n, x in theirs.items() if n.startswith("files/mail/") and n > last]
        lines = text.partition("\n\n")[2].strip().split("\n")
        return {"name": name, "text": text, "to": self._head(text, "To"), "cc": self._head(text, "Cc"), "subject": self._head(text, "Subject"), "body": "\n".join(lines),
                "word": self.word(name) or NONE, "fresh": bool(self.word(name)), "new": self._strange(text), "yours": self.owners(file), "grounds": found, "missing": missing,
                "since": since if last else [], "changed": [x for x in lines if x.strip() and before and x not in before.split("\n") and not self.owners(file)]}

    def _strange(self, text):
        """The addresses the owner has never written to. A line that can't be read as addresses is shown as it stands, so that the screen still opens. No yes sends it."""
        try:
            return self.new(text)
        except Exception:
            return [self._head(text, "To") or "an address that can't be read"]

    def _sent(self, name, text):
        return {"name": name, "to": self._head(text, "To"), "subject": self._head(text, "Subject")}

    def file(self, name):
        """One mail or file of the owner, whole, to read around a sentence."""
        path = self.names().get(name)
        if not path or not name.startswith(("files/", "said/")):
            raise Stopped("That file is gone.")
        return {"name": name, "text": show(path)}

    # What the owner does.

    def start(self):
        """The assistant weighs the letters again. This may take a minute, so the screen shows view(opening=True) first."""
        self.open()
        return self.view()

    def edit(self, name, old, to, subject, body):
        """The owner writes in a letter. `old` is the text they began with, so nothing that came meanwhile is lost unseen."""
        line = lambda x: " ".join(x.split())
        new = "\n".join([f"To: {line(to)}", *[f"{f}: {self._head(old, f)}" for f in ("Cc",) if self._head(old, f)], f"Subject: {line(subject)}",
                         *[f"Answers: {self._head(old, f)}" for f in ("Answers",) if self._head(old, f)], "", body.strip()])
        if why := wrong(new):
            raise Stopped(why)
        self._put(f"letters/{name}", old, new)

    def back(self, name, text):
        """The assistant may change this letter again."""
        with self._alone():
            if self.letters().get(name) != text:
                raise Stopped("This letter has changed. Read it again.")
            self.my["wrote"][f"letters/{name}"] = [_as(text), self.my["wrote"].get(f"letters/{name}", ["", ""])[1]]
            self._note()

    def done(self, name):
        text = show(self.names()[name])
        self._put(name, text, f"{text.rstrip()}\nClosed: You\n")

    def reopen(self, name):
        """If the owner had closed it, it is again as the assistant left it, and the assistant may go on with it."""
        text = show(self.names()[name])
        self._put(name, text, text.split("\nClosed: ")[0] + "\n")

    def _put(self, file, old, new):
        with self._alone():
            path = self.names().get(file)
            if not path or show(path) != old:
                raise Stopped("This has changed while you had it open. Your words are still here. Look at the new one first.")
            save(path, new)
