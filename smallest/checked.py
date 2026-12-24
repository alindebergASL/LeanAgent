"""Plain files with one check: no letter goes out while there is a file that the assistant hasn't read as it is now.

Nothing is listed and nothing is linked. The program only remembers what the assistant read or wrote last, file by file.
What a change means for a letter is for the assistant: it reads the change, and rewrites the letter, removes it or leaves it.
"""
import json

from .plain import INSTRUCTIONS, Plain

UNREAD = "not read as it is now"
LOOK = "The owner wants to send {name}, but these files are new or changed: {files}. Read them, and put right every letter and page they matter for. If nothing matters, change nothing."
BROKEN = "a job that was not finished"


class Stopped(Exception):
    """The letter does not go out."""


class Checked(Plain):
    instructions = INSTRUCTIONS.replace("The owner's rules come", f"No letter can go out while a file is marked \"{UNREAD}\". Read those files first in every job, "
                                        "and then look at each letter that waits.\nThe owner's rules come")

    def __init__(self, top):
        super().__init__(top)
        self.path = self.top / "read.json"
        self.known = json.loads(self.path.read_text()) if self.path.exists() else {}

    def unread(self):
        """What is new, changed or gone since the assistant last read or wrote it. The letters themselves don't count."""
        now = {n: p.read_text() for n, p in self.names().items() if not n.startswith(("letters/", "sent/"))}
        return sorted(n for n in now.keys() | self.known.keys() if now.get(n) != self.known.get(n))

    def call(self, name, given, now):
        answer = super().call(name, given, now)
        if name == "files":
            unread, there = self.unread(), self.names()
            self.known = {n: t for n, t in self.known.items() if n in there}        # it sees here that a file is gone
            return "\n".join(x + f" · {UNREAD}" * (x.rpartition(" · ")[0] in unread) for x in answer.split("\n"))
        file = str(given.get("name", "")).removeprefix("./") if isinstance(given, dict) else ""
        if name == "read" and file in self.names():
            self.known[file] = answer
        elif answer == "Written.":
            path = (self.desk / file).resolve()
            self.known[path.relative_to(self.desk.resolve()).as_posix()] = path.read_text()
        elif answer == "Removed.":
            self.known.pop(file, None)
        return answer

    def work(self, job, model, now, rules, steps=40):
        """What a job read counts once the job is finished. If it breaks off, nothing goes out until another one is."""
        self.path.write_text(json.dumps({**self.known, BROKEN: ""}))
        self.known.pop(BROKEN, None)
        try:
            said = super().work(job, model, now, rules, steps)
        except BaseException:
            self.known = json.loads(self.path.read_text())
            raise
        self.known = {n: t for n, t in self.known.items() if not n.startswith(("letters/", "sent/"))}
        self.path.write_text(json.dumps(self.known))
        return said

    def send(self, name, text, look=None):
        """The owner's yes to one letter, with the text they read, since a job may have changed it meanwhile. With `look`, which does a job, the assistant reads the news first: the same letter then goes out,
        and one it changed waits to be read again."""
        letter = self.desk / "letters" / name
        same = lambda: letter.exists() and letter.read_text() == text
        if not same():
            raise Stopped("This letter isn't what you read. Read it again.")
        if (files := self.unread()) and look:
            look(LOOK.format(name=f"letters/{name}", files=", ".join(files)))
            if not same():
                raise Stopped("The assistant changed this letter because of something new. Read it again.")
            files = self.unread()
        if files:
            raise Stopped(f"The assistant hasn't read this as it is now: {', '.join(files)}")
        letter.rename(self.desk / "sent" / f"{len([*(self.desk / 'sent').iterdir()]) + 1}-{name}")
