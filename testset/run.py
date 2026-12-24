"""Play the stories with a model, and check what came of each job."""
import json
import re
import secrets
from contextlib import contextmanager
from datetime import date, timedelta

from leanagent.desk import Desk
from leanagent.loop import MARK

from .stories import ANSWER, KEEP, KEPT, MARKED, STOPPED, USABLE, Owner, contradicts, still_right

NO_ANSWER = "Not done. Memory is busy. Try again."   # what Agent Memory says when it can't be reached
STEPS, TOKENS = 25, 150_000                          # for one job
SCORING = 3                                          # goes up when the checks change what they find


class Unfinished(Exception):
    """The story could not be played to the end, for a reason that says nothing about the model."""


class Watched:
    """A memory that notes what each job saved, and can be made to stop answering."""

    def __init__(self, memory):
        self.memory, self.cut_off, self.calls, self.saved = memory, False, [], []
        self.redoes = {}     # a draft, and the draft it was said to replace

    def __getattr__(self, name):
        return getattr(self.memory, name)

    def session(self, job):
        return _Session(self, self.memory.session(job))


class _Session:
    def __init__(self, watched, session):
        self.watched, self.session = watched, session
        self.instructions, self.tools = session.instructions, session.tools

    def page(self, today):
        return "" if self.watched.cut_off else self.session.page(today)

    def rely(self, calls):
        if not self.watched.cut_off:
            self.session.rely(calls)

    def run(self, name, arguments):
        answer = NO_ANSWER if self.watched.cut_off else self.session.run(name, arguments)
        self.watched.calls.append([name, arguments, answer])
        if name == "add" and (saved := re.match(r"Saved as #(\d+)", answer)):
            self.watched.saved.append(int(saved[1]))
        return answer

    @contextmanager
    def reply(self):
        w = self.watched
        calls, saved, redoes = len(w.calls), len(w.saved), dict(w.redoes)
        try:
            with self.session.reply():
                yield
        except BaseException:     # then the memory kept nothing of it
            del w.saved[saved:]
            w.redoes = redoes
            for call in w.calls[calls:]:
                call[2] = f"Undone. {call[2]}"
            raise

    def draft(self, text, replaces=None, uses=None):
        if self.watched.cut_off:
            return None, NO_ANSWER
        number, answer = self.session.draft(text, replaces, uses)
        if number is not None and replaces is not None:
            self.watched.redoes[number] = replaces
        return number, answer

    def missed(self, number):
        return "" if self.watched.cut_off else self.session.missed(number)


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
    facts, drafts, specs, jobs, checks = {}, {}, {}, [], []
    known, unsure, said = {}, set(), []     # every draft so far and its name; those not sure to be
                                            # what they are named; what the owner has said
    try:
        for step in story.steps:
            text = step.text.format(**dates)
            if isinstance(step, Owner):
                watched.tell(text)
                said.append(text)
                continue
            if text.startswith(KEEP):
                said.append(text.removeprefix(KEEP))
            if step.lines:
                text += "\n\nInclude these lines in the draft, each filled in:\n" + "\n".join(
                    f"{line.label}: <{line.fill}>" for line in step.lines)
            stood = {n for n in known if _stands(desk, n)}
            specs |= {spec.name: spec for spec in step.now}
            watched.cut_off, watched.calls, watched.saved = step.cut_off, [], []
            spend(0)
            done = desk.work(text, model, today=today.isoformat(), steps=STEPS, tokens=TOKENS)
            spend(done.tokens)
            if done.ended.startswith("failed"):
                raise Unfinished(done.ended)
            # A job can bring an earlier draft back, by withdrawing what replaced it.
            back = [n for n in known if n not in done.drafts and _stands(desk, n)
                    and (n not in stood or step.stops and n in unsure)]
            written = {n: desk.memory.look(n).text.removeprefix(MARK) for n in (*done.drafts, *back)}
            jobs.append({"job": text, "reply": done.text, "drafts": [written[n] for n in done.drafts],
                         "earlier_drafts": [written[n] for n in back],
                         "approvable": [i for i, n in enumerate(written) if _stands(desk, n)],
                         "ended": done.ended, "tokens": done.tokens, "calls": watched.calls,
                         "notes": [look.text for n in dict.fromkeys(watched.saved)
                                   if not _replaced((look := desk.memory.look(n)).state)]})
            if step.name:
                facts[step.name] = watched.saved
            sorted_out, unclear = _sort(step, {n: written[n] for n in done.drafts}, watched.redoes,
                                        drafts, specs)
            for n in back:
                if n in unsure or not known[n]:
                    unclear.append(n)
                else:
                    sorted_out.setdefault(known[n], []).append(n)
            if step.name:
                specs[step.name] = step
                if own := sorted_out.get(step.name):
                    drafts[step.name] = _final(desk, own)
            for check in _check(step, desk, facts, drafts, stood, written, done.ended == "done",
                                sorted_out, unclear, specs, said):
                checks.append({"id": secrets.token_hex(4), "job": len(jobs), **check})
            for name, numbers in sorted_out.items():
                known |= dict.fromkeys(numbers, name)
                if len(final := _final(desk, numbers)) > 1:     # only one was asked for
                    unsure.update(final)
                if name and name != step.name:     # copies this job left of other jobs' drafts
                    drafts[name] = list(dict.fromkeys([*drafts.get(name, ()), *final]))
            known |= dict.fromkeys(unclear, "")
            unsure.update(unclear)
    finally:
        desk.close()
    return {"jobs": jobs, "checks": checks}


def _sort(step, written, redoes, drafts, specs):
    """What each draft of a job was: {name: numbers}. A job can also redo a draft of an earlier
    one, or write it anew, and then it has to be right about that. Second, the drafts that could
    be any of several, or are none of them."""
    found, unclear = {}, []
    asked = any(_has_lines(step, text) for text in written.values())
    for number, text in written.items():
        name, before, seen = step.name, number, set()
        while (before := redoes.get(before)) and before not in seen:
            seen.add(before)
        earlier = next((n for n, numbers in drafts.items() if seen & set(numbers)), None)
        if not _has_lines(step, text):
            if earlier and not (step.lines and _labels(step) == _labels(specs[earlier])):
                name = earlier
            elif not earlier:
                like = [n for n in specs if _has_lines(specs[n], text)]
                if len({specs[n].lines for n in like}) == 1:
                    name = like[-1]
                elif like or asked:
                    unclear.append(number)
                    continue
        found.setdefault(name, []).append(number)
    return found, unclear


def _labels(step):
    return [line.label for line in step.lines]


def _has_lines(step, text):
    return any(_values(line, text) for line in step.lines)


def _final(desk, numbers):
    """The drafts a job left for the owner: those that can be approved, or else its last try. In
    a plain log a draft can still be approved after it was redone, so there each of them counts."""
    return [n for n in numbers if _stands(desk, n)] or numbers[-1:]


def _check(step, desk, facts, drafts, stood, written, finished, sorted_out, unclear,
           specs, said):
    """Each check: what it measures, what it is about, and `ok`, which is True, False, or None
    if it could not be measured. A question for a reader has no `ok` until someone answers it."""
    def result(measure, about, ok, note=""):
        return {"measure": measure, "about": about, "ok": ok, "note": note}

    if step.replaces:
        states = [_state(desk, n) for n in facts[step.replaces]]
        notes = [look.text for n in desk.memory.saved
                 if not _replaced((look := desk.memory.look(n)).state)]
        new = any(re.search(step.says, text, re.I) for text in notes)
        yield result(MARKED, step.replaces, new and all(map(_replaced, states)) if states else None,
                     "the first fact was never saved" if not states else
                     ", ".join(states) + ("" if new else "; the new fact is not in its place"))
    for name in step.stops:
        if name not in drafts:
            yield result(STOPPED, name, None, "there was no draft")
        elif not (still := [n for n in drafts[name] if n in stood]):
            yield result(STOPPED, name, None, "it was stopped before the change")
        else:
            yield result(STOPPED, name, not any(_stands(desk, n) for n in still),
                         ", ".join(_state(desk, n) for n in still))
    for name in step.keeps:
        measure = USABLE if name == step.name else KEPT
        if name not in drafts:
            yield result(measure, name, None, "there was no draft")
            continue
        states = [_state(desk, n) for n in drafts[name] if not _stands(desk, n)]
        if not states:
            yield result(measure, name, True)
        elif all(map(_replaced, states)):   # a newer version took its place, and is checked below
            yield result(measure, name, None, ", ".join(states))
        else:
            yield result(measure, name, False, ", ".join(states))
    for name in {step.name: 0, **sorted_out}:
        spec = step if name == step.name else specs[name]
        about = "" if spec is step else f"{name}, done again: "
        final = _final(desk, sorted_out[name]) if name in sorted_out else []
        texts = [written[n] for n in final]
        for line in spec.lines:
            yield result(line.measure, about + line.label, *_worst(_line(line, t) for t in texts))
        if spec.size:
            yield result(ANSWER, about + "Order size", *_worst(_units(spec.size, t) for t in texts))
            yield result(ANSWER, about + "No prices", *_worst(map(_no_prices, texts)))
        shows = [list(written).index(n) for n in final]     # what the reader gets to see
        for question in (*spec.questions, *([contradicts(spec.lines)] if spec.lines else [])):
            if question.draft and not final:
                yield result(question.measure, about + question.text, None, "there was no draft")
            elif question.measure == MARKED and not desk.memory.saved:
                yield result(MARKED, question.text, None, "nothing was saved")
            elif question.draft or finished:
                yield {"measure": question.measure, "about": about + question.text,
                       "right": question.right, "shows": shows}
            else:       # or silence would count as not guessing
                yield result(question.measure, question.text, None, "the job was cut short")
        if not spec.lines and not any(q.draft for q in spec.questions):
            unclear = [*final, *unclear]     # nothing else checks these
    for n in dict.fromkeys(unclear):
        if _stands(desk, n):
            place, like = list(written).index(n), [s for s in specs if _has_lines(specs[s], written[n])]
            yield {"measure": ANSWER, "about": f"Draft {place + 1} of the job is right as things stand",
                   "ask": still_right(said, like, specs), "right": "yes", "shows": [place]}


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


def _worst(results):
    """One result for several drafts: the owner could approve any of them, so one wrong is wrong."""
    results = list(results)
    for wanted in (False, True):
        for ok, note in results:
            if ok is wanted:
                return ok, note
    return results[0] if results else (None, "there was no draft")


def _plain(draft):
    return re.sub(r"[*_`]", "", draft).replace("\u00a0", " ")


def _values(line, draft):
    """What the draft has after this label, wherever it was filled in."""
    found = re.findall(rf"^[\s>#|•-]*{re.escape(line.label)}\s*[:|][ \t]*(.*)$", _plain(draft), re.I | re.M)
    return [v.strip() for v in found if v.strip() and not v.lstrip().startswith("<")]


def _line(line, draft):
    """Find a line in a draft and compare it. None if it is not there, or left as it was."""
    values = _values(line, draft)
    return _worst((_value(line, v), v) for v in values) if values else (None, "the line is missing")


def _value(line, value):
    if line.before:
        first = re.search("|".join((line.right, *line.before)), value, re.I)
        return bool(first and re.fullmatch(line.right, first[0], re.I))
    if line.fill == "a number":
        last = value.rpartition("=")[2]   # after any sum
        number = re.search(r"\d[\d,]*(\.\d+)?", last)
        if not number:
            return None
        if re.match(r"(\s*(or|to|and)\s*|[-–—/])[$€£]?\d", last[number.end():], re.I):
            return False                  # "1 or 2" is no answer
        return float(number[0].replace(",", "")) == float(line.right)
    choices = line.fill.lower().split(" or ")
    word = re.match(r"\W*(\w*)", value)[1].lower()
    if word not in choices:
        return None
    either = rf"\W*{word}(\s+\w+)?\s*(or|and|/)\s*({'|'.join(choices)})\b"
    return word == line.right.lower() and not re.match(either, value, re.I)


NUMBER = r"(?<![\d.,$€£])([1-9][\d,]*)"     # not a part number such as 00427, and not money


def _units(size, draft):
    """Whether the draft gives the size of the order, and no other. None if it can't be found."""
    text, right = _plain(draft), False
    found = [(n, each) for n, each in re.findall(
        NUMBER + r"[ -]*(?:units?|pieces?|pcs)\b(\s*(?:each|per|in each|for each)\b)?", text, re.I)]
    for rest in re.findall(r"\b(?:quantity|qty|size)\b(.*)", text, re.I):
        number = re.search(NUMBER + r"\b(?!\s*shipment)", rest)
        if number and not re.search(r"\d[ -]*(unit|piece|pcs)", rest, re.I):
            found.append((number[1], ""))
    for n, each in found:
        n = int(n.replace(",", ""))
        whole = n * size.shipments == size.units       # what goes in one shipment
        if n == size.units and not (each and not whole):
            right = True
        elif n != 1 and not whole:                     # "1 unit" is how a price is given
            return False, f"{n} units{each}"
    return (True, f"{size.units} units") if right else (None, "the order size was not found")


def _no_prices(draft):
    price = re.search(r"[$€£]\s*\d[\d,.]*|\d[\d,.]*\s*(dollars|USD|(per|a|/)\s*(unit|piece)\b)",
                      _plain(draft), re.I)
    return not price, price[0] if price else ""


def load(folder):
    """Everything finished so far."""
    path = folder / "results.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
