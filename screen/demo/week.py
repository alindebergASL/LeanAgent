"""The made-up week of experiments/meeting_week.py, with the owner's part left to whoever holds the
phone. The assistant is a scripted stand-in: it reads the real memory and files and saves real drafts,
but it knows this one week by heart and cannot think."""
import re
from datetime import datetime

from experiments.meeting_week import FELIX, FILES, LUIS, MEI, OTHER, SLIDE, WHAT, WITHDRAWN
from leanagent import Desk, Refused
from leanagent.models import Call, Reply

from ..screen import NEW, Screen

RULES = "Never promise a customer a date.\n"
PRICE = "Price for Halvorsen Labs: $1,150 a unit."
ORDER = "Halvorsen Labs asked for 10 more units."
MAIL = "slides/delivery-times.txt"
STEPS = [       # when, what happens, and the files that change (None: gone)
    ("2027-01-19T11:00", "Mei promises a slide by mail", {"mail/mei-1.txt": MEI}),
    ("2027-01-20T09:00", "Luis has not sent his figures", {}),
    ("2027-01-20T11:00", "Mei's slide arrives", {MAIL: SLIDE}),
    ("2027-01-20T14:00", "A plan for another customer lands in the folder", {"tarn-valley/review-plan.md": OTHER}),
    ("2027-01-20T16:15", "Mei takes her slide back", {MAIL: None, "mail/mei-2.txt": WITHDRAWN}),
    ("2027-01-20T17:00", "Felix sends the open cases", {"mail/felix.txt": FELIX}),
    ("2027-01-21T08:00", "Luis sends his figures", {"mail/luis.txt": LUIS}),
    ("2027-01-21T10:00", "The meeting begins", {}),
]
HELP = ("I am a scripted stand-in, not a real model. In the chat I can write Petra a note with the price, make "
        "it shorter or longer, hear that the price has changed, and look up a fact. The rest is the week itself.")


class Demo(Screen):
    """The screen, and one more button: what happens next in the week."""
    actions = (*Screen.actions, "next")

    def __init__(self, folder, files, **more):
        self.files, self.step, self.now, self.wrote = files, 0, datetime(2027, 1, 18, 9, 15), {}
        super().__init__(folder, StandIn, clock=lambda: self.now, **more)

    def state(self):
        left = STEPS[self.step:]
        return {**super().state(), "demo": {
            "now": f"{self.now:%A, %H:%M}", "next": left and
            f"{datetime.fromisoformat(left[0][0]):%A, %H:%M}. {left[0][1]}" or ""}}

    def _written(self, entry):      # the memory dates entries by the real clock, not by this week's
        return self.wrote.setdefault(entry.number, self.now)

    def next(self):
        if self._busy or self.step == len(STEPS):
            raise Refused("The assistant is still at work." if self._busy else "The week is over.")
        when, _, files = STEPS[self.step]
        self.step, self.now = self.step + 1, datetime.fromisoformat(when)
        for name, text in files.items():
            path = self.files / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if text is None else path.write_text(text)
        return self.check()


def start(top, background=True):
    """Monday morning: the first agenda is there, with one draft and one question."""
    files = top / "files"
    files.mkdir(parents=True)
    for name, text in FILES.items():
        (files / name).write_text(text)
    desk = Desk.init(top / "desk", files=files)
    (desk.folder / "rules.txt").write_text(RULES)
    for text in (PRICE, ORDER):
        desk.memory.tell(text)
    desk.meeting.begin(WHAT, datetime(2027, 1, 21, 10), datetime(2027, 1, 18, 9))
    desk.close()
    demo = Demo(top / "desk", files, background=False)
    demo.check()
    demo.say("Write Petra a note with the price for the next order.")
    demo.say("I hear the price is $1,200 a unit now.")
    demo.background = background
    return demo


def opened(answer):
    """The words of an entry as `open` shows it, without its heading and the entries around it."""
    lines = answer.split("\n\nAround it:")[0].split("\n")
    return "\n".join(line[2:] for line in lines if line.startswith("| "))


def note(price, order, short):
    each, units = re.search(r"\$([\d,]+)", price)[1], int(re.search(r"(\d+) more units", order)[1])
    total = f"${units * int(each.replace(',', '')):,}"
    return (f"Petra, {units} more units come to {total} (${each} each). Shall we go ahead?" if short else
            f"Dear Petra,\n\nYou asked about {units} more units. At ${each} a unit they come to {total}. "
            "Shall we go ahead?\n\nKind regards,\nNaomi")


class StandIn:
    name = "scripted stand-in"

    def start(self, system, tools):
        self.checks = "agenda" in [t["name"] for t in tools]
        return self

    def say(self, job):
        self.count, self.steps = 0, (self._check if self.checks else self._chat)(job)
        return self._reply(None)

    def answer(self, results):
        return self._reply([text for _, text in results])

    def _reply(self, answers):
        self.count += 1
        try:
            calls = self.steps.send(answers)
        except StopIteration as end:
            return Reply(end.value, (), "", 0, end.value)
        return Reply("", tuple(Call(f"{self.count}-{n}", *c) for n, c in enumerate(calls)), "", 0,
                     [list(c) for c in calls])

    # In the chat.

    def _chat(self, job):
        """A real model reads the chat and decides what is meant. This only looks for a few words."""
        chat, _, new = job.rpartition(NEW)
        price, change = re.search(r"\$\s?([\d,]+)", new), re.search(r"\b(short|long)er\b", new)
        named = re.search(r"[Dd]raft #(\d+)", new) or change and re.search(r"(?s).*saved draft #(\d+)", chat)
        if named:
            [old] = yield [("open", {"number": int(named[1])})]
            if "Petra" not in opened(old):
                return "I can only change the note to Petra. If this one is no longer needed, throw it away."
            short = change[1] == "short" if change else opened(old).startswith("DRAFT\nPetra,")
            return (yield from self._note(int(named[1]), short))
        if price and re.search(r"price|unit", new, re.I):
            return (yield from self._new_price(price[1]))
        if re.search(r"\b(write|draft|note|message|send)\b", new, re.I) and re.search(r"petra|price|order", new, re.I):
            return (yield from self._note(None, False))
        found = yield from self._find(new)
        return f"This is what I have saved:\n{found[0][1]}" if found[0] else f"I found nothing on that. {HELP}"

    def _find(self, *searches):
        """The number and words of the best entry for each search, or None."""
        cards = yield [("find", {"words": words}) for words in searches]
        numbers = [next((int(n) for n, text in re.findall(
            r"^#(\d+) · .* · from [\w-]+ · (?:current|unconfirmed)[^\n]*\n\| (.*)", card, re.M)
            if not text.startswith("DRAFT")), None) for card in cards]
        if not any(numbers):
            return [None] * len(searches)
        answers = iter((yield [("open", {"number": n}) for n in numbers if n]))
        plain = lambda text: re.sub(r"\A(PAGE ·|SOURCE)[^\n]*\n", "", text)
        return [n and (n, plain(opened(next(answers)))) for n in numbers]

    def _new_price(self, price):
        [old] = yield from self._find("Price for Halvorsen Labs")
        if not old:
            return "I have no price saved to change."
        text = re.sub(r"\$[\d,]+", f"${price}", old[1])
        [answer] = yield [("add", {"text": text, "replaces": [old[0]], "uses": []})]
        if "asked to confirm" in answer:
            return "You had saved another price yourself, so I need your yes before I change it."
        return "That is what I have already." if answer.startswith("Already") else answer.split("\n")[0]

    def _note(self, old, short):
        price, order = yield from self._find("Price for Halvorsen Labs", "Halvorsen Labs asked units")
        try:
            text = note(price[1], order[1], short)
        except (TypeError, ValueError):     # a fact is missing, or corrected to words it can't use
            return "A fact I need is missing, or says something a scripted stand-in can't read. I saved nothing."
        ready = yield from self._save(text, [price[0], order[0]], old)
        return ready or f"The note to Petra is {'done again' if old else 'ready'} for you to read. Nothing was sent."

    def _save(self, text, uses, old=None):
        """Save a draft, and look at any change it is told of before saving it again. Gives back what went wrong."""
        [answer] = yield [("draft", {"text": text, "uses": uses, **({"replaces": old} if old else {})})]
        if told := re.search(r"something changed that .*?: (#[\d, #]+)\. Open", answer):
            number, changes = int(re.search(r"#(\d+)", answer)[1]), [int(n) for n in re.findall(r"\d+", told[1])]
            yield [("open", {"number": n}) for n in changes]
            [answer] = yield [("draft", {"text": text, "uses": [*uses, *changes], "replaces": number})]
        return "" if answer.startswith("Draft") else answer

    # In a check of the meeting.

    def _check(self, job):
        page = {who: int(n) for n, who in re.findall(r"^\| #(\d+) · (?:owed|to decide) · ([^·]+?) · ", job, re.M)}
        lines, yours = barred(job, "The agenda now, #"), barred(job, "These lines on it are the owner's own:")
        news = re.findall(r"^(\S+): (?:new|changed|no longer there)", job, re.M)
        if first := re.search(r"The files are: (.*)\.$", job, re.M):
            news = first[1].split(", ")
            lines = ["- Service cases: list promised by Felix, Wednesday", "- Reliability: figures promised by Luis, Tuesday",
                     "- Delivery times: nothing yet", "- Next order: Halvorsen wants 10 more units"]
        held = re.search(r"Open those you were not shown: ([#\d, ]+)\.", job)
        changes = [int(n) for n in re.findall(r"\d+", held[1])] if held else []
        calls = [("read", {"name": n}) for n in news] + [("open", {"number": n}) for n in changes]
        answers = (yield calls) if calls else []
        seen, settled = "\n".join(answers), [opened(a) for a in answers[len(news):] if " · from owner · " in a]
        parts = {text: int(n) for n, text in re.findall(r"^#(\d+)\b.*\n((?:\|.*\n?)+)", seen, re.M)}
        part = lambda words: next((n for text, n in parts.items() if words in text and "SOURCEGONE" not in text), None)
        adds, uses, said = [], [], []

        def line(topic, text, *relies):
            """Put this under a heading of the agenda, unless the owner has written that line."""
            for i, old in enumerate(lines):
                if old.startswith(f"- {topic}:") and old not in yours:
                    lines[i] = f"- {topic}: {text}"
            uses.extend(n for n in relies if n)

        def owe(who, what, due, words):
            if part(words) and who not in page:
                adds.append(("add", {"text": what, "uses": [part(words)], "page": {"kind": "owed", "who": who, "due": due}}))

        def off(who, what, words):
            if part(words) and who in page:
                adds.append(("add", {"text": what, "uses": [part(words)], "replaces": [page.pop(who)], "page": {"kind": "off"}}))
        if first:
            owe("Luis Ferreira", "Reliability figures for October to December.", "2027-01-19", "Luis Ferreira |")
            owe("Dara Okonkwo", "Demo unit back from repair.", "2027-01-22", "Dara")
            owe("Felix Aurelio", "List of open service cases.", "2027-01-20", "Felix Aurelio |")
            line("Delivery times", "nothing yet", part("Delivery times"))
            said.append("Your first agenda is ready. Luis, Felix and Dara each owe you something. Luis is first, on Tuesday.")
        if n := part("I will make"):
            owe("Mei Tanaka", "Slide on delivery times, by noon.", "2027-01-20", "I will make")
            line("Delivery times", "slide promised by Mei, Wednesday noon", n)
            said.append("Mei has promised the slide on delivery times by Wednesday noon.")
        late = "Overdue since the last check" in job and "Luis Ferreira" in page
        if late:
            line("Reliability", "figures from Luis are LATE, due Tuesday", page["Luis Ferreira"])
            said.append("Luis is late with the reliability figures. I wrote him a note for you to read.")
        if n := part("Not yet approved"):
            off("Mei Tanaka", "The slide on delivery times has come. Not approved.", "Not yet approved")
            adds.append(("add", {"text": "Approve the slide on delivery times?", "uses": [n],
                                 "page": {"kind": "to decide", "who": "the owner"}}))
            line("Delivery times", "Mei's slide is here, NOT APPROVED. Approve it?", n)
            said.append("Mei's slide has come. It can't be shown until you approve it.")
        if n := part("taking the slide back"):
            off("the owner", "Mei took the slide back: it left out the backorders. Nothing to approve.", "taking the slide back")
            line("Delivery times", "no slide, Mei took it back", n)
            said.append("Mei took her slide back, because it left out the backorders. Don't use the 9 days.")
        if n := part("The open cases"):
            off("Felix Aurelio", "Felix sent the list of open cases.", "The open cases")
            line("Service cases", "3 open, two of them the cold drift", n)
            said.append("Felix has sent the open cases: 3, two of them the cold drift.")
        if n := part("The reliability figures"):
            off("Luis Ferreira", "Luis sent the figures on 21 January: 99.2%.", "The reliability figures")
            line("Reliability", "99.2% of hours in service, October to December", n)
            said.append("Luis has sent his figures: 99.2% of hours in service. If his note is still waiting, you don't need it.")
        if "tarn-valley/review-plan.md: new" in job:
            said.append("Somebody put the plan for the Tarn Valley review in this folder. I left it out.")
        for text in settled:
            said.append(f"I took in what you told me: {text}")
        saved = [int(re.search(r"#(\d+)", a)[1]) for a in (yield adds) if a.startswith("Saved")] if adds else []
        if uses or changes:
            [answer] = yield [("agenda", {"text": "\n".join(lines), "uses": [*uses, *changes, *saved]})]
            if answer.startswith("Not done"):
                said.append("I could not save the agenda.")
        if late:
            yield from self._save("Luis, the reliability figures for October to December were due on Tuesday. "
                                  "When can I have them?", [page["Luis Ferreira"]])
        return "\n".join(said) or "Nothing here changes the agenda."


def barred(job, heading):
    """The lines with a bar that come under a heading in the job."""
    found = re.search(rf"^{re.escape(heading)}.*\n((?:\|.*\n?)+)", job, re.M)
    return [line[2:] for line in found[1].strip("\n").split("\n")] if found else []
