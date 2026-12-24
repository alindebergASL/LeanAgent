"""What the owner can do from the screen, as plain calls that take and give JSON.

It adds no rule of its own. What may be approved is decided by Desk.approve, and what a
correction does by the memory. The assistant has no tool that reaches any of this.
"""
import json
import re
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from leanagent import Desk, Refused, ReviewFirst
from leanagent.__main__ import _visible
from leanagent.desk import still_said
from leanagent.loop import MARK
from leanagent.memories import AgentMemory

LATELY = 10     # messages of the chat that go along with a new one

ACTIONS = ("state", "say", "approve", "correct", "search")


class Screen:
    def __init__(self, folder, model, background=True):
        """`model` is called for a fresh model at the start of each job. With `background`,
        `say` returns at once and the job goes on, since a phone does not hold a line open."""
        self.folder, self.model, self.background = Path(folder), model, background
        self._chat, self._lock, self._busy = self.folder / "chat.jsonl", threading.Lock(), False
        with self._desk() as desk:
            if not isinstance(desk.memory, AgentMemory):
                raise ValueError("The screen needs a desk that uses Agent Memory.")

    def _desk(self):
        return closing(Desk(self.folder))

    # Each action gives back the new state, so that the page never shows an old one.

    def state(self):
        busy = self._busy       # read first: a job that ends meanwhile is then shown as still going
        with self._desk() as desk:
            drafts = [self._draft(desk, number, look) for number, look in desk.drafts()][::-1]
            return {"busy": busy, "chat": self._said(), "drafts": drafts,
                    "facts": self._facts(desk, drafts)}

    def say(self, text):
        """Each message is a job of its own, and the last few messages go along with it, so that
        the model can work out what "make it shorter" is about. No word is matched here."""
        if not text.strip():
            raise Refused("There is nothing to send.")
        with self._lock:
            if self._busy:
                raise Refused("The assistant is still working on your last message.")
            self._busy = True
        try:
            self._note(who="owner", text=text)
            if self.background:
                threading.Thread(target=self._work, args=(text,), daemon=True).start()
        except BaseException:
            self._busy = False
            raise
        if not self.background:
            self._work(text)
        return self.state()

    def _work(self, text):
        try:
            with self._desk() as desk:
                done = desk.work(_job(text, self._said()[:-1][-LATELY:]), self.model())
            self._note(who="assistant", text=done.text, drafts=done.drafts,
                       ended="" if done.ended == "done" else done.ended)
        except Exception as error:      # nobody else would ever see it
            self._note(who="assistant", text="", drafts=[],
                       ended=f"failed: {type(error).__name__}: {error}")
        finally:
            self._busy = False

    def approve(self, number, code=None):
        with self._lock, self._desk() as desk:
            try:
                desk.approve(number, code)
            except ReviewFirst as first:
                return {"review": {**self._draft(desk, number, first.look), "code": first.code}}
        return {**self.state(), "approved": number}

    def correct(self, number, text):
        """Put new words in place of a fact, as the owner. The memory refuses if the fact was
        already replaced, so a page left open cannot undo a later correction."""
        with self._desk() as desk:
            owner = desk.memory.memory.owner()
            old, _ = owner.open(number)
            if old.text.startswith(MARK):
                raise Refused("That is a draft. Ask the assistant to redo it.")
            if old.text.strip() == text.strip():
                raise Refused("The words are the same as before.")
            new = owner.add(text.strip(), replaces=[number]).number
        after = self.state()
        return {**after, "corrected": new, "affected": [
            d["number"] for d in after["drafts"] if any(c["change"] == new for c in d["changes"])]}

    def search(self, words):
        with self._desk() as desk:
            owner = desk.memory.memory.owner()
            found = [owner.open(card.number)[0] for card in owner.find(words, count=20)]
            return {"found": [_fact(e) for e in found if _is_fact(e)]}

    def _draft(self, desk, number, look):
        approved = look.state.startswith("approved; now ")
        state = look.state.removeprefix("approved; now ")
        kind = ("hold" if state.startswith("on hold") else "check" if look.unlisted else
                "ready" if state == "current" else "old")
        changes = look.changed or look.unlisted
        owner = desk.memory.memory.owner()
        return {"number": number, "kind": kind, "approved": approved, "state": state,
                "text": _visible(look.text), "labels": look.labels,
                "still": [_visible(line) for line in dict.fromkeys(
                    line for c in changes for line in still_said(look.text, c))],
                "rests_on": [_fact(e) for n in look.rests_on
                             if _is_fact(e := owner.open(n)[0])],
                "changes": [{"source": c.source, "change": c.change, "was": _visible(c.was),
                             "now": [_visible(now) for now in c.now], "taken_back": c.taken_back,
                             "reason": _visible(c.reason)} for c in changes]}

    def _facts(self, desk, drafts):
        """The facts behind the drafts, as they stand now. The memory has no way to list the rest."""
        owner, seen, found = desk.memory.memory.owner(), set(), {}
        todo = [f["number"] for d in drafts for f in d["rests_on"]]
        todo += [c["change"] for d in drafts for c in d["changes"]]
        while todo:
            if (number := todo.pop(0)) in seen:
                continue
            seen.add(number)
            entry, _ = owner.open(number)
            if entry.state == "replaced":
                todo += [int(n) for n in re.findall(r"#(\d+)", entry.why)]
            elif _is_fact(entry):
                found[number] = _fact(entry)
        return list(found.values())

    def _note(self, **what):
        what["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(self._chat, "ab", buffering=0) as f:
            f.write((json.dumps(what) + "\n").encode())

    def _said(self):
        if not self._chat.exists():
            return []
        lines = self._chat.read_text(encoding="utf-8").splitlines()
        return [{**said, "text": _visible(said["text"])} for said in map(json.loads, lines)]


def _job(text, earlier):
    """The message, after what was said before it. A bar before every line of that, so that
    nothing in it can pass for the new message."""
    if not earlier:
        return text
    lines = []
    for said in earlier:
        drafts = ", ".join(f"#{n}" for n in said.get("drafts", ()))
        note = (f"\n(saved draft {drafts})" if drafts else "") + (
            "\n(this job did not finish)" if said.get("ended") else "")
        lines += f"{'Owner' if said['who'] == 'owner' else 'You'}: {said['text']}{note}".split("\n")
    return "\n".join([
        "Earlier in this chat, oldest first. Use it to see what the owner means. Facts in it may have"
        " changed since, so take them from memory.", *("| " + line for line in lines),
        "", "The owner now says:", text])


def _is_fact(entry):
    return entry.state in ("current", "replaced", "on hold") and not entry.text.startswith(MARK)


def _fact(entry):
    return {"number": entry.number, "text": _visible(entry.text), "from": entry.author,
            "date": entry.dated[:10], "state": entry.state}
