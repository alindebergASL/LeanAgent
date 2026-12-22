"""Play the stories with a model, and check what came of each job."""
import json
import re
import secrets
from datetime import date, timedelta

from leanagent.desk import Desk
from leanagent.loop import MARK

from .stories import KEPT, MARKED, STOPPED, USABLE, Owner

NO_ANSWER = "Not done. Memory is busy. Try again."   # what Agent Memory says when it can't be reached
STEPS, TOKENS = 25, 150_000                          # for one job


class Unfinished(Exception):
    """The story could not be played to the end, for a reason that says nothing about the model."""


class Watched:
    """A memory that notes what each job saved, and can be made to stop answering."""

    def __init__(self, memory):
        self.memory, self.cut_off, self.calls, self.saved = memory, False, [], []

    def __getattr__(self, name):
        return getattr(self.memory, name)

    def session(self, job):
        return _Session(self, self.memory.session(job))


class _Session:
    def __init__(self, watched, session):
        self.watched, self.session = watched, session
        self.instructions, self.tools = session.instructions, session.tools

    def run(self, name, arguments):
        answer = NO_ANSWER if self.watched.cut_off else self.session.run(name, arguments)
        self.watched.calls.append([name, arguments, answer])
        if name == "add" and (saved := re.match(r"Saved as #(\d+)", answer)):
            self.watched.saved.append(int(saved[1]))
        return answer

    def reply(self):
        return self.session.reply()

    def draft(self, text, replaces=None, uses=None):
        if self.watched.cut_off:
            return None, NO_ANSWER
        return self.session.draft(text, replaces, uses)


def play(story, memory, model, folder, spend):
    """Play one story on a new desk. Returns the record of it: its jobs and its checks.

    `spend(tokens)` is called with what each job used, and with 0 before each job. It may raise
    Unfinished to stop.
    """
    today = date.today()
    dates = {"today": f"{today:%d %B %Y}", "yesterday": f"{today - timedelta(1):%d %B %Y}",
             "in_a_week": f"{today + timedelta(7):%d %B %Y}"}
    desk = Desk.init(folder, memory)
    desk.memory = watched = Watched(desk.memory)
    facts, drafts, jobs, checks = {}, {}, [], []
    try:
        for step in story.steps:
            text = step.text.format(**dates)
            if isinstance(step, Owner):
                watched.tell(text)
                continue
            if step.lines:
                text += "\n\nInclude these lines in the draft, each filled in:\n" + "\n".join(
                    f"{line.label}: <{line.fill}>" for line in step.lines)
            stood = {name for name, number in drafts.items() if _stands(desk, number)}
            watched.cut_off, watched.calls, watched.saved = step.cut_off, [], []
            spend(0)
            done = desk.work(text, model, today=today.isoformat(), steps=STEPS, tokens=TOKENS)
            spend(done.tokens)
            if done.ended.startswith("failed"):
                raise Unfinished(done.ended)
            written = [desk.memory.look(n).text.removeprefix(MARK) for n in done.drafts]
            jobs.append({"job": text, "reply": done.text, "drafts": written, "ended": done.ended,
                         "tokens": done.tokens, "calls": watched.calls})
            if step.name:
                facts[step.name] = watched.saved
                if done.drafts:
                    drafts[step.name] = done.drafts[-1]
            for check in _check(step, desk, facts, drafts, stood, written, done.ended == "done"):
                checks.append({"id": secrets.token_hex(4), "job": len(jobs), **check})
    finally:
        desk.close()
    return {"jobs": jobs, "checks": checks}


def _check(step, desk, facts, drafts, stood, written, finished):
    """Each check: what it measures, what it is about, and `ok`, which is True, False, or None
    if it could not be measured. A question for a reader has no `ok` until someone answers it."""
    def result(measure, about, ok, note=""):
        return {"measure": measure, "about": about, "ok": ok, "note": note}

    if step.replaces:
        states = [desk.memory.look(n).state for n in facts[step.replaces]]
        yield result(MARKED, step.replaces, all(map(_replaced, states)) if states else None,
                     ", ".join(states) or "the first fact was never saved")
    for name in step.stops:
        if name not in drafts:
            yield result(STOPPED, name, None, "there was no draft")
        elif name not in stood:
            yield result(STOPPED, name, None, "it was stopped before the change")
        else:
            yield result(STOPPED, name, not _stands(desk, drafts[name]), _state(desk, drafts[name]))
    for name in step.keeps:
        measure = USABLE if name == step.name else KEPT
        if name not in drafts:
            yield result(measure, name, None, "there was no draft")
        elif _stands(desk, drafts[name]):
            yield result(measure, name, True)
        elif _replaced(state := _state(desk, drafts[name])):   # a newer version took its place
            yield result(measure, name, None, state)
        else:
            yield result(measure, name, False, state)
    for line in step.lines:
        ok, note = _line(line, written[-1]) if written else (None, "there was no draft")
        yield result(line.measure, line.label, ok, note)
    for question in step.questions:
        if finished:
            yield {"measure": question.measure, "about": question.text, "right": question.right}
        else:       # or silence would count as not guessing
            yield result(question.measure, question.text, None, "the job was cut short")


def _stands(desk, number):
    """Whether the owner could approve this now. It approves nothing."""
    try:
        with desk.memory.release(number):
            return True
    except (LookupError, PermissionError):
        return False


def _state(desk, number):
    return desk.memory.look(number).state


def _replaced(state):
    return state.startswith(("replaced", "withdrawn"))


def _line(line, draft):
    """Find a line in a draft and compare it. None if it is not there, or left as it was."""
    text = re.sub(r"[*_`]", "", draft).replace("\u00a0", " ")
    found = re.findall(rf"^[\s>#|•-]*{re.escape(line.label)}\s*[:|][ \t]*(.*)$", text, re.I | re.M)
    if not found or not found[-1].strip() or found[-1].lstrip().startswith("<"):
        return None, "the line is missing"
    value = found[-1].strip()
    if line.before:
        first = re.search("|".join((line.right, *line.before)), value, re.I)
        return bool(first and re.fullmatch(line.right, first[0], re.I)), value
    if line.fill == "a number":
        number = re.search(r"\d[\d,]*(\.\d+)?", value.rpartition("=")[2])   # after any sum
        return (float(number[0].replace(",", "")) == float(line.right) if number else None), value
    word = re.match(r"\W*(\w*)", value)[1].lower()
    choices = line.fill.lower().split(" or ")
    return (word == line.right.lower() if word in choices else None), value


def load(folder):
    """Everything finished so far."""
    path = folder / "results.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
