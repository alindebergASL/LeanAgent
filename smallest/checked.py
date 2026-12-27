"""Plain files with one check: no letter goes out while there is news that the assistant hasn't weighed against every letter that waits.

And none goes on a plain yes without the assistant's GO for it as it stands, given after that news. The owner sees the verdict beside the letter, and can send it all the same.

News is whatever is new, changed or gone since the assistant last read or wrote it: a file of the owner's, a page of its own that the
owner corrected, or what the owner said. It is weighed once one job has read it and opened every letter that waits, because the next job
remembers nothing. Nothing is listed and nothing is linked. What news means for a letter is for the assistant.
"""
import fcntl
import hashlib
import json
import posixpath
from email.utils import parsedate_to_datetime
import re
from contextlib import contextmanager
from datetime import date

from .plain import INSTRUCTIONS, LONG, TOOLS, Plain, _tool, save, show

UNREAD = "not read as it is now"
LOOK = ("This is new, changed or gone: {files}. Look at the list of files, read what is new, and read every letter that waits. "
        "Put right every letter and page it matters for. If nothing matters, change nothing. Then give a verdict on every letter that waits.")
BROKEN = "a job that was not finished"
FOUND, LISTED = 40, 50      # lines a search shows, and how many of the owner's files the list names when all are read


def mark(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Stopped(Exception):
    """The letter does not go out, or the job does not begin."""


def _day(name, text):
    """The day of a mail, for a line that a search shows, unless the name of the file has it."""
    found = re.search(r"^Date: (.+)$", text.partition("\n\n")[0], re.M)
    try:
        day = f"{parsedate_to_datetime(found[1]):%Y-%m-%d}" if found else ""
    except (TypeError, ValueError):
        return ""
    return f"({day}) " if day and day not in name else ""


class Checked(Plain):
    instructions = INSTRUCTIONS.replace("The owner's rules come", f"""said/ has what the owner told you in earlier jobs, and their rules. You can't write there.
No letter can go out while something is marked "{UNREAD}". In every job, read that first and then read every letter that waits: only then does it count as read. Read a file before you use what a search shows of it, and before you write over it.
In every job, when you have read the news and the letters, give a verdict on every letter that waits: GO if it can go out now as it stands, or WAIT and what for, such as news that isn't certain or something the owner has to decide. The owner sees it beside the letter. The list of files shows your last one. If your last one was WAIT, say in every job either WAIT again, with everything that is still open, or SETTLED and by what, which counts as GO.
The owner's rules come""")
    tools = [*TOOLS, _tool("search", "Find lines in all files by any of these words. Lines with the rarest words come first. A line from a mail begins with the day of that mail.", "words"),
             _tool("verdict", "Say of one letter that waits: GO, or WAIT and what for, or, after a WAIT, SETTLED and by what. Read it first in this job. News that you read afterwards cancels it.", "name", "word")]
    theirs = (*Plain.theirs, "said")

    def __init__(self, top):
        super().__init__(top)
        self.path = self.top / "read.json"
        self.known, self.seen, self.news = {}, {}, set()        # as last weighed; read or written in this job; what of it was news
        self.words, self.given = {}, {}                         # letter: [mark, verdict], as they stand, or a last WAIT without a mark; and those of this job
        self.turn, self.asked = 0, -1                           # which reply this is, and the last one that asked to see something
        self.since, self.day = [], ""                           # news weighed since the owner last opened the letters, and when that was
        self._load()

    def _load(self):
        kept = json.loads(self.path.read_text()) if self.path.exists() else {"known": {}, "words": {}, "since": [], "day": ""}
        if not isinstance(kept.get("words"), dict):
            kept = {"known": kept, "words": {}, "since": [], "day": ""}         # from before the verdicts: no letter has one
        self.known, self.words, self.since, self.day = kept.values()

    def _keep(self, **more):
        save(self.path, json.dumps({"known": {**self.known, **more}, "words": self.words, "since": self.since, "day": self.day}))

    @contextmanager
    def _alone(self):
        """One job or one yes at a time, also from another program. What the last one left is read again."""
        with open(self.top / "lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Stopped("The assistant is working. Try again when it has finished.") from None
            self._load()
            yield

    def unread(self, but=None):
        now = {n: mark(show(p)) for n, p in self.names().items() if not n.startswith("sent/") or n in self.known}
        return sorted(n for n in now.keys() | self.known.keys() if now.get(n) != self.known.get(n) and n != but)

    def word(self, name):
        """The assistant's verdict on this letter as it stands: GO, WAIT and what for, or nothing."""
        path, (of, word) = self.desk / "letters" / name, self.words.get(name, ["", ""])
        return word if path.is_file() and mark(show(path)) == of else ""

    def last(self, name):
        """Its last verdict, also when that no longer counts."""
        return self.words.get(name, ["", ""])[1]

    def _verdict(self, name, word):
        name, word = posixpath.normpath(name).removeprefix("letters/"), " ".join(word.split())
        path = self.names().get(f"letters/{name}")
        if not path or mark(show(path)) != self.seen.get(f"letters/{name}"):
            return "Not done. Read this letter first, as it is now, in this job."
        if not re.fullmatch(r"GO\W*|(WAIT|SETTLED)\W+\w.*", word):
            return "Not done. Say only GO, or WAIT and what for, or SETTLED and by what."
        if word[:2] == "GO" and self.last(name)[:4] == "WAIT":
            return f"Not done. You last said {self.last(name)}. Say SETTLED and by what, if it is, or WAIT and what for."
        if self.asked == self.turn:
            return "Not done. You haven't seen yet what you asked for in this same reply. Give the verdict in the next one."
        self.given[name] = [mark(show(path)), word if word[:4] == "WAIT" else "GO"]
        return "Noted."

    def ask(self, now):
        """What to ask the assistant when the owner opens the letters, before they see them, or nothing. It weighs them again against all that
        came since the last time, also what a routine look has read, and once a day in any case. Give it to `work` with opening=True."""
        letters, files = [n[8:] for n in self.names() if n.startswith("letters/")], sorted({*self.unread(), *self.since})
        if letters and (files or self.day != f"{now:%Y-%m-%d}" or not all(map(self.word, letters))):
            return LOOK.format(files=", ".join(files) or "nothing, but the letters are not from today or have no verdict")
        return ""

    def _ages(self, now):
        """How many days ago each letter got its words, since "tomorrow" in it is then another day."""
        path = self.top / "times.json"
        times, names = json.loads(path.read_text()) if path.exists() else {}, self.names()
        rows = [(n[8:], times.get(n, [])) for n in names if n.startswith("letters/")]        # a row from before this has no day, and one with other words is newer
        days = {n: (now.date() - date.fromisoformat(row[2])).days for n, row in rows if len(row) > 2 and row[0] == show(names[f"letters/{n}"])}
        old = [f"{n} {'yesterday' if d == 1 else f'{d} days ago'}" for n, d in days.items() if d > 0]
        return f" Days have passed since these letters were written: {', '.join(old)}. Check every day and time in them against today." if old else ""

    def search(self, words):
        """The lines with these words. A word that few lines have counts for more. Of equal lines the owner's own come first, then mail, then old mail,
        always the newest first, and then what the assistant wrote. A line of a mail begins with the day the mail came. This doesn't count as reading a file."""
        names = self.names()
        def order(n):
            return n.startswith(("files/", "said/")), not n.startswith("files/old/"), not re.match("files/(old/)?(mail|sent)/", n), n.split("/")[-1]
        lines = [(n, " ".join(x.split()), day) for n in sorted(names, key=order, reverse=True) for text in [show(names[n])] for day in [_day(n, text)] for x in text.split("\n") if x.strip()]
        score = dict.fromkeys(range(len(lines)), 0)
        for word in set(re.findall(r"\w+", words.lower())):
            hits = [i for i, x in enumerate(lines) if word in " ".join(x[:2]).lower()]
            for i in hits:
                score[i] += 1 / len(hits)
        best = [i for i in sorted(score, key=lambda i: -score[i]) if score[i]]
        more = [f"{len(best) - FOUND} more lines have one of these words."] * (len(best) > FOUND)
        return "\n".join([f"{lines[i][0]}: {lines[i][2]}{lines[i][1][:300]}" for i in best[:FOUND]] + more) or "No line has any of these words."

    def call(self, name, given, now):
        if name in ("read", "search", "files"):
            self.asked = self.turn
        if name == "search":
            return self.search(str(given.get("words", ""))) if isinstance(given, dict) else "Not done. It needs words."
        if name == "verdict":
            return self._verdict(str(given.get("name", "")), str(given.get("word", ""))) if isinstance(given, dict) else "Not done. It needs a name and a word."
        file = posixpath.normpath(str(given.get("name", ""))) if isinstance(given, dict) else ""
        there = self.names()
        is_now = mark(show(there[file])) if file in there else None
        if name in ("write", "remove") and is_now and is_now != self.seen.get(file):
            return "Not done. Read this file first, as it is now, in this job."
        if name == "write" and is_now and len(show(there[file])) > LONG:
            return "Not done. You have seen only the first part of this file, and the rest would be lost. Write what is new in another file."
        if name == "write" and not is_now and file in self.known:
            return "Not done. The owner removed this file. Look at the list of files first."
        answer = super().call(name, given, now)
        if name == "files":
            unread, gone = self.unread(), [n for n in self.known if n not in there]
            self._new(gone)
            self.known = {n: m for n, m in self.known.items() if n in there}
            rows = [(x.rpartition(" · ")[0], x) for x in answer.split("\n")]
            old = [n for n, _ in rows if n.startswith(("files/", "said/")) and n not in unread]
            mail = [n for n in old if re.match(r"files/(old/)?(mail|sent)/", n)]
            hidden = {n for some in (mail, [n for n in old if n not in mail]) if len(some) > LISTED for n in some}      # many mails don't hide the owner's own files
            return "\n".join([x + f" · {self.last(n[8:])}" * bool(n.startswith("letters/") and (self.word(n[8:]) or self.last(n[8:])[:4] == "WAIT")) + f" · {UNREAD}" * (n in unread) for n, x in rows if n not in hidden] + [f"{n} · gone since you last looked" for n in gone]
                             + [f"And {len(hidden)} more files of the owner, none of them new. Search finds them."] * bool(hidden))
        if name == "read" and is_now and (not file.startswith("sent/") or file in self.known):
            self._see(file, show(there[file]), is_now != self.known.get(file))
        elif answer == "Written.":
            self._see(file, show(self.desk / file))
        elif answer == "Removed.":
            self.known.pop(file, None)
        return answer

    def _see(self, file, text, new=False):
        self.known[file] = self.seen[file] = mark(text)
        self._new([file] * new)

    def _new(self, files):
        if files:
            self.given = {}
        self.news.update(files)

    def _say(self, file, text):
        """The owner's words are kept as a file, so that they are news like any other, also for the next job."""
        path = self.desk / "said" / file
        path.parent.mkdir(exist_ok=True)
        if not path.exists() or show(path) != text:
            save(path, text)
        text = show(path)
        self._see(f"said/{file}", text, mark(text) != self.known.get(f"said/{file}"))        # this job has it in front of it

    def work(self, job, model, now, rules, steps=40, owner=True, opening=False):
        """`owner` is whether these are the owner's words, and not a routine look. `opening` is for the words of `ask`: only verdicts of this job count then. What was read counts once the job is finished."""
        with self._alone():
            if opening:     # what a routine look has read is news once more, so it has to be read again with every letter
                self.known.update(dict.fromkeys(self.since, ""))
            self.asked = -1
            self._keep(**{BROKEN: ""})        # if it breaks off, nothing goes out until another one is finished
            self.known.pop(BROKEN, None)
            self.seen, self.news, self.given = {}, set(), {}
            try:
                self._say("rules.txt", rules)
                if owner:
                    self._say(f"{now:%Y-%m-%d %H.%M}, {len([*(self.desk / 'said').iterdir()])}.txt", job)
                said = super().work(job + self._ages(now), model, now, rules, steps)
            except BaseException:
                self._load()
                raise
            if any(n.startswith("letters/") and n not in self.seen for n in self.names()):
                self.known.update(dict.fromkeys(self.news, ""))         # not weighed against every letter, so it stays news
            self.known = {n: m for n, m in self.known.items() if not (m and n.startswith("sent/"))}
            if self.news or opening:        # what it said before the news no longer counts, but a WAIT is remembered until it is settled
                self.words = {n: ["", word] for n, (_, word) in self.words.items() if word[:4] == "WAIT" and f"letters/{n}" in self.names()}
            self.words.update(self.given)
            self.day = f"{now:%Y-%m-%d}" if opening else self.day
            self.since = [] if opening and all(self.word(n[8:]) for n in self.names() if n.startswith("letters/")) else sorted({*self.since, *self.news})
            self._keep()
            return said

    def send(self, name, text, look=None, word="GO"):
        """The owner's yes to one letter, with the text and the verdict they saw, since a job may have changed both meanwhile. With `look`, which
        does a job, the assistant reads the news first. The same letter then goes out, if the verdict is GO or still the one that the owner saw. Without a verdict it stays.
        Returns what the assistant said in that job, for the owner."""
        letter = self.desk / "letters" / name
        said = None
        for may_look, wrong in ((look, "This letter isn't what you read."), (None, "The assistant changed this letter because of something new.")):
            with self._alone():
                if not letter.exists() or show(letter) != text:
                    raise Stopped(f"{wrong} Read it again. {said or ''}".rstrip())
                files, verdict = self.unread(but=f"letters/{name}"), self.word(name)
                if not files and verdict and verdict in ("GO", word):
                    numbers = [int(m[0]) for p in (self.desk / "sent").iterdir() if (m := re.match(r"\d+", p.name))]
                    copy = f"sent/{max(numbers, default=0) + 1}-{name.replace('/', '-')}"
                    letter.rename(self.desk / copy)
                    self.words.pop(name, None)
                    if self.known.pop(f"letters/{name}", None) != mark(text):
                        self.known[copy] = ""       # the owner's own words in it are news for the letters that still wait
                    self._keep()
                    return said
            if verdict and not files:
                raise Stopped(f"The assistant says {verdict} {said or ''}".rstrip())
            if not may_look:
                raise Stopped((f"The assistant hasn't weighed this against the letters yet: {', '.join(files)}." if files else "The assistant gave no verdict on this letter.") + f" {said or ''}".rstrip())
            said = str(look(LOOK.format(files=", ".join(files) or f"nothing, but letters/{name} has no verdict")) or "")
