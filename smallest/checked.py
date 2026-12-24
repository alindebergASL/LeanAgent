"""Plain files with one check: no letter goes out while there is a file that the assistant hasn't read as it is now,
or while it hasn't looked at that letter in the job in which it last read something new, or later.

Nothing is listed and nothing is linked. The program only remembers what the assistant read or wrote last, file by file.
What a change means for a letter is for the assistant: it reads the change, and rewrites the letter, removes it or leaves it.
"""
import hashlib
import json
import posixpath
import re

from .plain import INSTRUCTIONS, TOOLS, Plain, _tool

UNREAD = "not read as it is now"
LOOK = ("The owner wants to send {name}, but you haven't looked at this as it is now: {files}. Read that, and read every letter that waits. "
        "Put right every letter and page it matters for. If nothing matters, change nothing.")
BROKEN = "a job that was not finished"
FOUND, LISTED = 20, 50      # lines a search shows, and how many of the owner's files the list names when all are read


def mark(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Stopped(Exception):
    """The letter does not go out."""


class Checked(Plain):
    instructions = INSTRUCTIONS.replace("The owner's rules come", f"No letter can go out while a file is marked \"{UNREAD}\". Read those files first in every job, "
                                        "and then read each letter that waits. Read a file before you use what a search shows of it.\nThe owner's rules come")
    tools = [*TOOLS, _tool("search", "Find lines in all files by any of these words. Lines with the rarest words come first.", "words")]

    def __init__(self, top):
        super().__init__(top)
        self.path = self.top / "read.json"
        self.seen, self.news = set(), False         # in this job
        self._load()

    def _load(self):
        """What it knows of each file, and the letters it looked at since the last news."""
        self.known, self.looked = json.loads(self.path.read_text()) if self.path.exists() else ({}, [])

    def unread(self):
        """What is new, changed or gone since the assistant last read or wrote it. The letters themselves don't count."""
        now = {n: mark(p.read_text()) for n, p in self.names().items()}
        return sorted(n for n in now.keys() | self.known.keys() if now.get(n) != self.known.get(n) and not n.startswith(("letters/", "sent/")))

    def search(self, words):
        """The lines with these words. A word that few lines have counts for more. This doesn't count as reading a file."""
        lines = [(n, " ".join(x.split())) for n, p in self.names().items() for x in p.read_text().split("\n") if x.strip()]
        score = dict.fromkeys(range(len(lines)), 0)
        for word in set(re.findall(r"\w+", words.lower())):
            hits = [i for i, x in enumerate(lines) if word in " ".join(x).lower()]
            for i in hits:
                score[i] += 1 / len(hits)
        best = [i for i in sorted(score, key=lambda i: -score[i])[:FOUND] if score[i]]
        return "\n".join(f"{lines[i][0]}: {lines[i][1][:300]}" for i in best) or "No line has any of these words."

    def call(self, name, given, now):
        if name == "search":
            return self.search(str(given.get("words", ""))) if isinstance(given, dict) else "Not done. It needs words."
        file = posixpath.normpath(str(given.get("name", ""))) if isinstance(given, dict) else ""
        there = self.names()
        if name in ("write", "remove") and file in there and mark(there[file].read_text()) != self.known.get(file):
            return "Not done. This file is new or was changed since you last read it. Read it first."
        answer = super().call(name, given, now)
        if name == "files":
            unread = self.unread()
            self.news |= any(n not in there for n in unread)
            self.known = {n: m for n, m in self.known.items() if n in there}        # it sees here that a file is gone
            rows = [(x.rpartition(" · ")[0], x) for x in answer.split("\n")]
            old = [n for n, _ in rows if n.startswith("files/") and n not in unread]
            hidden = set(old) if len(old) > LISTED else set()
            return "\n".join([x + f" · {UNREAD}" * (n in unread) for n, x in rows if n not in hidden]
                             + [f"And {len(hidden)} files of the owner that you have read and that haven't changed. Search finds them."] * bool(hidden))
        if name == "read" and file in there:
            self.news |= file in self.unread()
            self.known[file] = mark(answer)
            self.seen.add(file)
        elif answer == "Written.":
            self.known[file] = mark((self.desk / file).read_text())
            self.seen.add(file)
        elif answer == "Removed.":
            self.known.pop(file, None)
        return answer

    def work(self, job, model, now, rules, steps=40):
        """What a job read counts once the job is finished. If it breaks off, nothing goes out until another one is."""
        self.path.write_text(json.dumps(({**self.known, BROKEN: ""}, self.looked)))
        self.known.pop(BROKEN, None)
        self.seen, self.news = set(), False
        try:
            said = super().work(job, model, now, rules, steps)
        except BaseException:
            self._load()
            raise
        self.looked = sorted(self.seen | set([] if self.news else self.looked))
        self.path.write_text(json.dumps((self.known, self.looked)))
        return said

    def send(self, name, text, look=None):
        """The owner's yes to one letter, with the text they read, since a job may have changed it meanwhile. With `look`, which does a
        job, the assistant reads the news first: the same letter then goes out, and one it changed waits to be read again."""
        letter = self.desk / "letters" / name
        missing = lambda: self.unread() + [f"letters/{name}"] * (f"letters/{name}" not in self.looked)
        same = lambda: letter.exists() and letter.read_text() == text
        if not same():
            raise Stopped("This letter isn't what you read. Read it again.")
        if (files := missing()) and look:
            look(LOOK.format(name=f"letters/{name}", files=", ".join(files)))
            if not same():
                raise Stopped("The assistant changed this letter because of something new. Read it again.")
            files = missing()
        if files:
            raise Stopped(f"The assistant hasn't looked at this as it is now: {', '.join(files)}")
        letter.rename(self.desk / "sent" / f"{len([*(self.desk / 'sent').iterdir()]) + 1}-{name.replace('/', '-')}")
