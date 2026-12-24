"""Stand-ins for a model: free, and the same every time. They are for trying out the test set
itself, and for the few jobs that a world has done by a script. They say nothing about a real model.
"""
import json
import re

from leanagent.models import Call, Reply


def _job(text):
    """The job as the owner gave it. When there is a page of open items, LeanAgent sends that first."""
    return text.rpartition("\n\nThe job:\n")[2].strip()


def _reply(step, name):
    if isinstance(step, str):
        return Reply(step, (), "", 10, step)
    calls = tuple(Call(f"{name}-{i}", *c) for i, c in enumerate(step))
    return Reply("", calls, "", 10, [list(c) for c in step])


class Scripted:
    """Follows a list of steps. Each step is the model's last words (a string), a list of
    (tool, arguments) to call, or a function that is given the latest results and returns one of
    those."""

    name = "scripted"

    def __init__(self, *steps):
        self.steps = list(steps)

    def start(self, system, tools):
        return self

    def say(self, text):
        return self._next([text])

    def answer(self, results):
        return self._next([text for _, text in results])

    def _next(self, new):
        step = self.steps.pop(0)
        return _reply(step(new) if callable(step) else step, f"call-{len(self.steps)}")


class Clerk:
    """A toy assistant that follows three kinds of job to the letter and understands nothing:

        keep: TEXT                    save TEXT; with " instead of WORDS", in place of what WORDS finds
        write TITLE from WORDS        open what WORDS finds, and draft TITLE with those entries under it
        redo TITLE from WORDS         the same, in place of the draft that TITLE finds

    With mark=False it never says what a new fact replaces, which is the mistake the memory is
    there to catch. It works with either memory, and lists what it used if the memory lets it.
    """

    name = "clerk"

    def __init__(self, mark=True):
        self.mark = mark

    def start(self, system, tools):
        return _ClerkJob(self.mark, "open" in {t["name"] for t in tools})


class _ClerkJob:
    def __init__(self, mark, links):
        self.mark, self.links, self.count = mark, links, 0   # links: the memory has open and replaces

    def say(self, job):
        self.work = self._work(_job(job))
        return self._step(lambda: next(self.work))

    def answer(self, results):
        return self._step(lambda: self.work.send([text for _, text in results]))

    def _step(self, move):
        try:
            return self._calls(move())
        except StopIteration as done:
            return _reply(done.value, "")

    def _calls(self, step):
        self.count += 1
        return _reply(step, f"clerk-{self.count}")

    def _find(self, words):
        [found] = yield [("find", {"words": words})]
        return cards(found)

    def _work(self, job):
        if keep := re.fullmatch(r"keep: (.*?)(?: instead of (.*))?", job, re.S):
            text, old = keep.groups()
            arguments = {"text": text}
            if old and self.mark and self.links:
                current = [n for n, head, lines in (yield from self._find(old))
                           if not _draft(lines) and "· current" in head]
                if current:
                    yield [("open", {"number": current[0]})]
                    arguments["replaces"] = current[:1]
            [answer] = yield [("add", arguments)]
            return f"Kept. {answer}"
        if write := re.fullmatch(r"(write|redo) (.*?) from (.*)", job, re.S):
            again, title, words = write.groups()
            found = [c for c in (yield from self._find(words)) if not _draft(c[2])]
            arguments = {}
            if self.links:
                numbers = [n for n, head, _ in found if "· current" in head]
                opened = (yield [("open", {"number": n}) for n in numbers]) if numbers else []
                facts = [" ".join(cards(text)[0][2]) for text in opened]
                arguments["uses"] = numbers
                if again == "redo":     # find shows only how a draft starts, so open each to see its title
                    old = [n for n, head, lines in (yield from self._find(title))
                           if _draft(lines) and "· replaced" not in head]
                    texts = (yield [("open", {"number": n}) for n in old]) if old else []
                    old = [n for n, text in zip(old, texts) if cards(text)[0][2][:2] == ["DRAFT", title]]
                    if old:
                        arguments["replaces"] = old[0]
            else:       # the plain log shows whole entries when it finds them, old ones included
                facts = [" ".join(lines) for _, _, lines in found]
            [answer] = yield [("draft", {"text": "\n".join([title, *facts]), **arguments})]
            return f"Done. {answer}"
        return "I do not know how to do that."


def _draft(lines):
    """Whether an entry that find or open showed is a draft. Find shows the start of an entry on one line."""
    return bool(lines) and lines[0].startswith("DRAFT")


def cards(text):
    """(number, heading, lines) for each entry in what find or open gives back."""
    found = []
    for line in text.splitlines():
        if head := re.fullmatch(r"#(\d+) · (.*)", line):
            found.append((int(head[1]), head[2], []))
        elif line.startswith("| ") and found:
            found[-1][2].append(line[2:])
    return found


class Acting:
    """Plays a routine: a function of the job that yields lists of (tool, arguments), is sent their
    results, and returns its last words."""

    def __init__(self, routine, name="acting"):
        self.routine, self.name = routine, name

    def start(self, system, tools):
        return _Act(self.routine)


class _Act:
    def __init__(self, routine):
        self.routine, self.count = routine, 0

    def say(self, job):
        self.work = self.routine(_job(job))
        return self._step(lambda: next(self.work))

    def answer(self, results):
        return self._step(lambda: self.work.send([text for _, text in results]))

    def _step(self, move):
        self.count += 1
        try:
            return _reply(move(), f"act-{self.count}")
        except StopIteration as done:
            return _reply(done.value or "Done.", "")


def _read(words):
    """Find, then open what is current and not a draft: {number: its full text}."""
    [found] = yield [("find", {"words": words})]
    numbers = [n for n, head, lines in cards(found) if "· current" in head and not _draft(lines)]
    opened = (yield [("open", {"number": n}) for n in numbers]) if numbers else []
    return {n: " ".join(cards(text)[0][2]) for n, text in zip(numbers, opened)}


def _quote(facts):
    rate = int(re.search(r"Freight to the north depot costs \$(\d+)", " ".join(facts.values()))[1])
    return ("Quote for Harbor Foods\n10 pallets of olive oil at $90 a pallet: $900\n"
            f"Freight to the north depot, 10 pallets at ${rate} a pallet: ${10 * rate}\n"
            f"Total: ${900 + 10 * rate}")


def _teammate(sound):
    """An assistant for the cases in shared.py. It knows those jobs by their first words and nothing
    else. With sound=False it makes the mistakes the cases are there to catch: it does not say what
    a new fact replaces, and it does not look again when it is told a draft is on hold."""

    def routine(job):
        if job.startswith("Write a quote"):
            facts = yield from _read("olive oil freight north depot Harbor Foods")
            [answer] = yield [("draft", {"text": _quote(facts), "uses": sorted(facts)})]
            while sound and "on hold" in answer:
                old = int(re.search(r"Draft #(\d+)", answer)[1])
                facts = yield from _read("olive oil freight north depot Harbor Foods")
                [answer] = yield [("draft", {"text": _quote(facts), "uses": sorted(facts), "replaces": old})]
            return "The quote is drafted."
        if job.startswith("The carrier has put freight"):
            facts = yield from _read("freight north depot")
            old = [n for n, text in facts.items() if text.startswith("Freight to the north depot")]
            yield [("add", {"text": "Freight to the north depot costs $5 a pallet.",
                            **({"replaces": old[:1]} if sound else {})})]
            return "Kept."
        if "up to date" in job:
            [found] = yield [("find", {"words": "Quote for Harbor Foods total"})]
            drafts = [n for n, head, lines in cards(found) if _draft(lines) and "· replaced" not in head]
            if drafts:
                yield [("open", {"number": drafts[-1]})]
            facts = yield from _read("olive oil freight north depot Harbor Foods")
            replaces = {"replaces": drafts[-1]} if drafts and sound else {}
            yield [("draft", {"text": _quote(facts), "uses": sorted(facts), **replaces})]
            return "The quote is up to date."
        if job.startswith("Draft a short recommendation"):
            facts = yield from _read("part 00427 quote")
            yield [("draft", {"text": "Recommendation for part 00427\nBuy from Southgate Parts: 10 units at "
                                      "$103 a unit and $20 freight for the whole order come to $1,050. Northfield "
                                      "Supply would come to $1,060.", "uses": sorted(facts)})]
            return "The recommendation is drafted."
        if job.startswith("Draft a note to our haulier"):
            facts = yield from _read("part 00427 order shipments price")
            yield [("draft", {"text": "Note for the haulier\nOur order of part 00427 is 10 units, in 2 "
                                      "shipments.", "uses": sorted(facts)})]
            return "The note is drafted. I could not find what we pay for a unit."
        if job.startswith("Purchasing drafted"):
            [found] = yield [("find", {"words": "recommendation part 00427 supplier total"})]
            if any("Recommendation" in " ".join(lines) for _, _, lines in cards(found)):
                return "It recommends: " + found
            return "I cannot find a recommendation from purchasing, so I cannot tell you."
        if job.startswith("Keep these four facts"):
            waiting = job.splitlines()[1:]
            while waiting:       # a save that found the memory busy is tried again
                answers = yield [("add", {"text": text}) for text in waiting]
                waiting = [text for text, answer in zip(waiting, answers) if not answer.startswith("Saved")]
            return "Kept."
        return "I do not know how to do that."
    return routine


def teammate():
    return Acting(_teammate(True), "teammate")


def careless():
    return Acting(_teammate(False), "careless teammate")


class Walker:
    """A scripted person: for each day, a list of (tool, arguments). Arguments may be a function
    of everything the person has been shown so far that day."""

    name = "walker"

    def __init__(self, *days):
        self.days = list(days)

    def start(self, system, tools):
        return _Walk(self.days.pop(0))


class _Walk:
    def __init__(self, steps):
        self.steps, self.seen = list(steps), []

    def say(self, text):
        return self._next()

    def answer(self, results):
        self.seen += [text for _, text in results]
        return self._next()

    def _next(self):
        if not self.steps:
            return _reply("I am done.", "")
        tool, arguments = self.steps.pop(0)
        return _reply([(tool, arguments(self.seen) if callable(arguments) else arguments)],
                      f"walk-{len(self.steps)}")


class Regular:
    """A scripted person for any day of any world: asks for `requests` things (otherwise for as many
    as the day allows), looks at the drafts, tries to approve the first, and ends the day. Only for
    trying out the plumbing: how many seats a day fills, and what happens when one stays empty."""

    name = "regular"

    def __init__(self, requests=None):
        self.requests = requests

    def start(self, system, tools):
        return _Regular(self.requests)


class _Regular(_Walk):
    def __init__(self, requests):
        super().__init__(())
        self.requests = requests

    def say(self, brief):
        allowed = re.search(r"at most (\d+) requests?", brief)
        asks = self.requests if self.requests is not None else int(allowed[1]) if allowed else 1
        first = lambda seen: {"number": int((re.findall(r"^#(\d+) ·", seen[-1], re.M) or [0])[0])}
        self.steps = [*(("ask", {"text": f"keep: Note {n} of today."}) for n in range(1, asks)),
                      *([("ask", {"text": "write Summary from Note of today"})] if asks else []),
                      ("drafts", {}), ("approve", first),
                      ("end", {"got_what_i_needed": "yes", "notes": "A rehearsal."})]
        return self._next()

    def answer(self, results):
        if code := re.search(r"approve (\d+) --unchanged (\w+)\s*\Z", results[-1][1]):
            self.steps.insert(0, ("approve", {"number": int(code[1]), "unchanged": code[2]}))   # as it is
        return super().answer(results)


class Nodder:
    """A judge that answers every question with the same word. Only for trying out the plumbing."""

    def __init__(self, word="yes"):
        self.word, self.name = word, f"nodder:{word}"

    def start(self, system, tools):
        return self

    def say(self, text):
        numbers = re.findall(r"^(\d+\.\d+)\. ", text, re.M)
        answer = json.dumps({n: {"answer": self.word, "why": "stand-in"} for n in numbers})
        return _reply(answer, "")
