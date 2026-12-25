"""Plain files with one check: no letter goes out while there is news that the assistant hasn't weighed against every letter that waits.

The assistant can also hold a letter itself, with a line in it that begins with HOLD:.

News is whatever is new, changed or gone since the assistant last read or wrote it: a file of the owner's, a page of its own that the
owner corrected, or what the owner said. It is weighed once one job has read it and opened every letter that waits, because the next job
remembers nothing. Nothing is listed and nothing is linked. What news means for a letter is for the assistant.
"""
import fcntl
import hashlib
import json
import posixpath
import re
from contextlib import contextmanager

from .plain import INSTRUCTIONS, TOOLS, Plain, _tool, save, show

UNREAD = "not read as it is now"
LOOK = ("The owner wants to send {name}, but this is new, changed or gone: {files}. Look at the list of files, read what is new, and read every letter that waits. "
        "Put right every letter and page it matters for. Hold a letter that has to wait for the owner's decision. If nothing matters, change nothing. "
        "Begin your last words with GO if {name} can go out now as it stands, and otherwise with WAIT and why.")
HELD = re.compile(r"^\W*(?:(?i:hold)\W*:|(?:ON )?HOLD\b)", re.M)      # a line of the assistant's in a letter: it waits for the owner's decision
BROKEN = "a job that was not finished"
FOUND, LISTED = 20, 50      # lines a search shows, and how many of the owner's files the list names when all are read


def mark(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Stopped(Exception):
    """The letter does not go out, or the job does not begin."""


class Checked(Plain):
    instructions = INSTRUCTIONS.replace("The owner's rules come", f"""said/ has what the owner told you in earlier jobs, and their rules. You can't write there.
No letter can go out while something is marked "{UNREAD}". In every job, read that first and then read every letter that waits: only then does it count as read. Read a file before you use what a search shows of it, and before you write over it.
To hold a letter until the owner has decided something, write a first line in it that begins with HOLD: and says what they have to decide. Only that line stops it: the owner may send any other letter before reading what you tell them. Take the line out once it is decided.
The owner's rules come""")
    tools = [*TOOLS, _tool("search", "Find lines in all files by any of these words. Lines with the rarest words come first.", "words")]
    theirs = (*Plain.theirs, "said")

    def __init__(self, top):
        super().__init__(top)
        self.path = self.top / "read.json"
        self.known, self.seen, self.news = {}, {}, set()        # as last weighed; read or written in this job; what of it was news
        self._load()

    def _load(self):
        self.known = json.loads(self.path.read_text()) if self.path.exists() else {}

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

    def search(self, words):
        """The lines with these words. A word that few lines have counts for more. This doesn't count as reading a file."""
        lines = [(n, " ".join(x.split())) for n, p in self.names().items() for x in show(p).split("\n") if x.strip()]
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
        is_now = mark(show(there[file])) if file in there else None
        if name in ("write", "remove") and is_now and is_now != self.seen.get(file):
            return "Not done. Read this file first, as it is now, in this job."
        if name == "write" and not is_now and file in self.known:
            return "Not done. The owner removed this file. Look at the list of files first."
        answer = super().call(name, given, now)
        if name == "files":
            unread, gone = self.unread(), [n for n in self.known if n not in there]
            self.news.update(gone)
            self.known = {n: m for n, m in self.known.items() if n in there}
            rows = [(x.rpartition(" · ")[0], x) for x in answer.split("\n")]
            old = [n for n, _ in rows if n.startswith(("files/", "said/")) and n not in unread]
            hidden = set(old) if len(old) > LISTED else set()
            return "\n".join([x + f" · {UNREAD}" * (n in unread) for n, x in rows if n not in hidden] + [f"{n} · gone since you last looked" for n in gone]
                             + [f"And {len(hidden)} files of the owner that you have read and that haven't changed. Search finds them."] * bool(hidden))
        if name == "read" and is_now and (not file.startswith("sent/") or file in self.known):
            self._see(file, show(there[file]), is_now != self.known.get(file))
        elif answer == "Written.":
            self._see(file, show(self.desk / file))
        elif answer == "Removed.":
            self.known.pop(file, None)
        return answer

    def _see(self, file, text, new=False):
        self.known[file] = self.seen[file] = mark(text)
        self.news.update([file] * new)

    def _say(self, file, text):
        """The owner's words are kept as a file, so that they are news like any other, also for the next job."""
        path = self.desk / "said" / file
        path.parent.mkdir(exist_ok=True)
        if not path.exists() or show(path) != text:
            save(path, text)
        text = show(path)
        self._see(f"said/{file}", text, mark(text) != self.known.get(f"said/{file}"))        # this job has it in front of it

    def work(self, job, model, now, rules, steps=40, owner=True):
        """`owner` is whether these are the owner's words, and not a routine look. What was read counts once the job is finished."""
        with self._alone():
            save(self.path, json.dumps({**self.known, BROKEN: ""}))        # if it breaks off, nothing goes out until another one is finished
            self.known.pop(BROKEN, None)
            self.seen, self.news = {}, set()
            try:
                self._say("rules.txt", rules)
                if owner:
                    self._say(f"{now:%Y-%m-%d %H.%M}, {len([*(self.desk / 'said').iterdir()])}.txt", job)
                said = super().work(job, model, now, rules, steps)
            except BaseException:
                self._load()
                raise
            if any(n.startswith("letters/") and n not in self.seen for n in self.names()):
                self.known.update(dict.fromkeys(self.news, ""))         # not weighed against every letter, so it stays news
            self.known = {n: m for n, m in self.known.items() if not (m and n.startswith("sent/"))}
            save(self.path, json.dumps(self.known))
            return said

    def send(self, name, text, look=None):
        """The owner's yes to one letter, with the text they read, since a job may have changed it meanwhile. With `look`, which does a
        job, the assistant reads the news first: the same letter then goes out, and one it changed waits to be read again. Returns what the assistant said in that job, for the owner."""
        letter = self.desk / "letters" / name
        said = None
        for may_look, wrong in ((look, "This letter isn't what you read."), (None, "The assistant changed this letter because of something new.")):
            with self._alone():
                if not letter.exists() or show(letter) != text:
                    raise Stopped(f"{wrong} Read it again. {said or ''}".rstrip())
                if HELD.search(text):
                    raise Stopped("The assistant holds this letter until you have decided. Tell it what you decide, or take the HOLD line out yourself.")
                files = self.unread(but=f"letters/{name}")
                if said is not None and not files and not re.match(r"\W*GO\b", said):       # the yes came before these words
                    raise Stopped(f"The assistant doesn't say that this letter can go. {said}")
                if not files:
                    numbers = [int(m[0]) for p in (self.desk / "sent").iterdir() if (m := re.match(r"\d+", p.name))]
                    copy = f"sent/{max(numbers, default=0) + 1}-{name.replace('/', '-')}"
                    letter.rename(self.desk / copy)
                    if self.known.pop(f"letters/{name}", None) != mark(text):
                        self.known[copy] = ""       # the owner's own words in it are news for the letters that still wait
                    save(self.path, json.dumps(self.known))
                    return said
            if not may_look:
                raise Stopped(f"The assistant hasn't weighed this against the letters yet: {', '.join(files)}. {said or ''}".rstrip())
            said = str(look(LOOK.format(name=f"letters/{name}", files=", ".join(files))) or "")
