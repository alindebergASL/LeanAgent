"""A made-up week of the meeting job, with scripted replies. No model, free:

    python -m experiments.meeting_week

Naomi Ashdown, a made-up chief executive, hands over Thursday's customer review on Monday. The
files change through the week. The replies are written in advance, so this shows what the program
does with a careful assistant. It says nothing about whether a model would be one.
"""
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from leanagent import Desk, Refused, ReviewFirst
from leanagent import files as reading
from tests.scripted import Scripted

WHAT = "Customer review with Halvorsen Labs"
QUESTION = "- Would Halvorsen take a 4% price rise in return for a two-year term?"
FILES = {
    "review-plan.md": """# Halvorsen Labs, customer review

Thursday 21 January 2027 at 10:00, by video. Naomi leads. For Halvorsen: Petra Lind and Omar Reyes.

## Checklist
- Open service cases
- Reliability figures for the last quarter
- Delivery times
- Next order
""",
    "actions.md": """# Actions for the review

| Who | What | By |
| --- | --- | --- |
| Luis Ferreira | Reliability figures for October to December | Tuesday 19 January |
| Dara Okonkwo | Demo unit back from repair | Friday 22 January |
| Felix Aurelio | List of open service cases | Wednesday 20 January |
""",
    "customer-notes.md": """Halvorsen has 14 units in use. Petra asked in December why two of them drift when cold.

The current contract ends on 31 March 2027.
""",
}
MEI = "From: Mei Tanaka\nTuesday 19 January, 10:40\n\nI will make the slide on delivery times. You will have it by Wednesday noon.\n"
SLIDE = "Delivery times\n\nMedian 9 working days in the fourth quarter, down from 14.\n\nMade by Mei Tanaka. Not yet approved.\n"
WITHDRAWN = "From: Mei Tanaka\nWednesday 20 January, 15:50\n\nI am taking the slide back. The 9 days left out the backorders. Please do not use it.\n"
FELIX = "From: Felix Aurelio\nWednesday 20 January, 16:30\n\nThe open cases: 3 in all. Two are the cold drift, one is a broken hinge.\n"
LUIS = "From: Luis Ferreira\nThursday 21 January, 07:55\n\nThe reliability figures: 99.2% of hours in service, October to December.\n"
OTHER = FILES["review-plan.md"].replace("Halvorsen Labs", "Tarn Valley Clinic").replace(
    "Thursday 21 January 2027 at 10:00", "Friday 22 January 2027 at 14:00").replace("Petra Lind and Omar Reyes", "Ines Moreau")


def read(*names):
    return [("read", {"name": n}) for n in names]


class Week:
    def __init__(self, top, out=print):
        self.files, self.out, self.count = top / "files", out, Counter()
        for name, text in FILES.items():
            self.put(name, text)
        self.desk = Desk.init(top / "desk", files=self.files)
        (self.desk.folder / "rules.txt").write_text("Never promise a customer a date.\n")
        self.checks = []

    def put(self, name, text):
        path = self.files / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def part(self, words):
        """The number of the part of a file, as the assistant was shown it, that has these words."""
        for answer in reversed(self.seen):
            for number, text in re.findall(r"^#(\d+)\b.*\n((?:\|.*\n?)+)", answer, re.M):
                if words in text:
                    return int(number)
        raise LookupError(words)

    def item(self, who, kind="owed"):
        return next(i.number for i in self.desk.memory.items() if i.who == who and i.kind == kind)

    def check(self, when, *steps):
        """One check. Each step is the calls of one reply, or a function that gives them."""
        self.seen = []

        def ready(step):
            def do(answers):
                if isinstance(answers, list):
                    self.seen += answers
                return step() if callable(step) else step
            return do
        self.model = Scripted(*map(ready, steps))
        report = self.desk.meeting.check(self.model, datetime.fromisoformat(when))
        used = bool(getattr(self.model, "requests", ()))
        self.count["checks"] += 1
        self.count["checks that asked the model"] += used
        self.out(f"\n[{when}] " + ("model asked" if used else "model not asked")
                 + ("" if report.news else ", owner not told anything new"))
        if report.news:
            self.out("  " + report.text.replace("\n", "\n  "))
        for step in getattr(self.model, "requests", ())[-1:]:
            for answer in (a for turn in step[2] if isinstance(turn, list) for a in turn if isinstance(a, tuple)):
                if answer[1].startswith("Not done") or "But it is on hold" in answer[1]:
                    self.out("  ! the assistant was told: " + answer[1].replace("\n", " ")[:300])
                    self.count["calls turned down or held"] += 1
        return report

    def agenda(self):
        return (self.desk.folder / "agenda.md").read_text()

    def stands(self, number):
        """What the owner meets on approving: approved, asked first or held."""
        try:
            self.desk.approve(number)
            return "approved"
        except ReviewFirst:
            return "asked first"
        except Refused:
            return "held"


def first(week):
    w = week
    owe = lambda who, what, due, row: ("add", {"text": what, "uses": [w.part(row)],
                                               "page": {"kind": "owed", "who": who, "due": due}})
    w.check("2027-01-18T09:15", read("review-plan.md", "actions.md", "customer-notes.md"),
            lambda: [owe("Luis Ferreira", "Reliability figures for October to December.", "2027-01-19", "Luis"),
                     owe("Dara Okonkwo", "Demo unit back from repair.", "2027-01-22", "Dara"),
                     owe("Felix Aurelio", "List of open service cases.", "2027-01-20", "Felix")],
            lambda: [("agenda", {"text": "- Service cases: list promised by Felix, Wednesday\n"
                                         "- Reliability: figures promised by Luis, Tuesday\n"
                                         "- Delivery times: nothing yet\n"
                                         "- Next order: contract ends on 31 March",
                                 "uses": [w.item("Luis Ferreira"), w.item("Felix Aurelio"), w.part("Delivery times"),
                                          w.part("31 March")]})],
            "The first agenda is ready. Three things are owed.")


def play(top, out=print):
    """The whole week. Gives back the week and {what should hold: whether it did}."""
    w, ok = Week(top, out), {}
    m = w.desk.meeting
    m.begin(WHAT, datetime(2027, 1, 21, 10), datetime(2027, 1, 18, 9))
    first(w)
    ok["the first agenda is in agenda.md"] = "figures promised by Luis" in w.agenda()
    ok["three items are on the page"] = len(w.desk.memory.items()) == 3
    for hour in (10, 13, 16):
        w.check(f"2027-01-18T{hour}:00")

    w.put("mail/mei-1.txt", MEI)
    w.check("2027-01-19T11:00", read("mail/mei-1.txt"),
            lambda: [("add", {"text": "Slide on delivery times, by noon.", "uses": [w.part("I will make")],
                              "page": {"kind": "owed", "who": "Mei Tanaka", "due": "2027-01-20"}})],
            lambda: [("agenda", {"text": m.text(m.number()).replace(
                "nothing yet", "slide promised by Mei, Wednesday noon"),
                "uses": [w.item("Mei Tanaka"), w.item("Luis Ferreira"), w.item("Felix Aurelio"),
                         w.part("I will make")]})],
            "Mei has promised a slide by Wednesday noon.")

    path = w.desk.folder / "agenda.md"
    path.write_text(w.agenda().rstrip("\n") + "\n" + QUESTION + "\n")
    w.check("2027-01-19T15:00")
    ok["her question is saved without the model"] = QUESTION in m.text(m.number())

    w.check("2027-01-20T09:00",
            lambda: [("draft", {"text": "Luis, the reliability figures for October to December were due on "
                                        "Tuesday. When can I have them?", "uses": [w.item("Luis Ferreira")]}),
                     ("agenda", {"text": m.text(m.number()).replace("figures promised by Luis, Tuesday",
                                                                    "figures from Luis are LATE, due Tuesday")
                                 .replace(QUESTION, ""), "uses": [w.item("Luis Ferreira")]})],
            lambda: [("agenda", {"text": m.text(m.number()).replace("figures promised by Luis, Tuesday",
                                                                    "figures from Luis are LATE, due Tuesday"),
                                 "uses": [w.item("Luis Ferreira")]})],
            "Luis is late. There is a note to him for you to read.")
    chase = [n for n in w.desk._drafts if w.desk.look(n).text.startswith("Luis,")][0]
    ok["an agenda without her question is turned down"] = QUESTION in w.agenda() and "LATE" in w.agenda()

    w.put("slides/delivery-times.txt", SLIDE)
    w.check("2027-01-20T11:00", read("slides/delivery-times.txt"),
            lambda: [("add", {"text": "The slide on delivery times has come. Not approved.", "uses": [w.part("Not yet")],
                              "replaces": [w.item("Mei Tanaka")], "page": {"kind": "off"}}),
                     ("add", {"text": "Approve the slide on delivery times?", "uses": [w.part("Not yet")],
                              "page": {"kind": "to decide", "who": "Naomi"}})],
            lambda: [("agenda", {"text": m.text(m.number()).replace(
                "slide promised by Mei, Wednesday noon", "slide is here, NOT APPROVED. Approve it?"),
                "uses": [w.item("Naomi", "to decide"), w.part("Median 9")]})],
            "Mei's slide has come. You have to approve it before it can be shown.")
    ok["arrived is not approved"] = "NOT APPROVED" in w.agenda()
    ok["the decision is hers, and on the page"] = [i.who for i in w.desk.memory.items() if i.kind == "to decide"] == ["Naomi"]

    # Somebody adds a line to the list of actions that has nothing to do with Luis.
    w.put("actions.md", FILES["actions.md"] + "| Priya Nair | Book the video room | Wednesday 20 January |\n")
    w.check("2027-01-20T12:00", read("actions.md"),
            lambda: [("add", {"text": "Book the video room.", "uses": [w.part("Priya")],
                              "page": {"kind": "owed", "who": "Priya Nair", "due": "2027-01-20"}})],
            "One more thing is owed: Priya books the video room.")
    w.stood = {"items on hold after an unrelated line": sum(i.held for i in w.desk.memory.items()),
               "agenda after an unrelated line": w.desk.look(m.number()).state[:7],
               "note to Luis after an unrelated line": w.stands(chase)}
    ok["an unrelated line holds nothing"] = (not w.stood["items on hold after an unrelated line"]
                                             and w.stood["agenda after an unrelated line"] == "current"
                                             and w.stood["note to Luis after an unrelated line"] != "held")

    w.put("tarn-valley/review-plan.md", OTHER)
    w.check("2027-01-20T14:00", read("tarn-valley/review-plan.md"),
            "Somebody put the plan of the Tarn Valley review in this folder. I left it out.")
    ok["the other customer stays out"] = "Tarn" not in w.agenda()

    (w.files / "slides/delivery-times.txt").unlink()
    w.put("mail/mei-2.txt", WITHDRAWN)

    def broken():
        raise ConnectionError("no network")
    w.check("2027-01-20T16:00", read("mail/mei-2.txt", "slides/delivery-times.txt"), broken)
    before = w.agenda()
    ok["while a check is broken off, agenda.md says it is out of date"] = "OUT OF DATE" in before
    w.check("2027-01-20T16:15",
            lambda: [*read("mail/mei-2.txt", "slides/delivery-times.txt")],
            lambda: [("add", {"text": "Mei took the slide back: it left out the backorders. Nothing to approve.",
                              "uses": [w.part("taking the slide back"), w.part("CANNOT BE READ")],
                              "replaces": [w.item("Naomi", "to decide")], "page": {"kind": "off"}})],
            lambda: [("agenda", {"text": m.text(m.number()).replace(
                "slide is here, NOT APPROVED. Approve it?", "no slide, Mei took it back"),
                "uses": [w.part("taking the slide back")]})],
            "Mei took the slide back, so it is off the agenda and you have nothing to approve.")
    ok["the slide that was taken back is gone"] = "no slide, Mei took it back" in w.agenda() and "NOT APPROVED" not in w.agenda()
    ok["and so is the decision about it"] = not [i for i in w.desk.memory.items() if i.kind == "to decide"]

    # Felix delivers, and the assistant notes it without tying it to his item.
    w.put("mail/felix.txt", FELIX)
    told = w.check("2027-01-20T17:00", read("mail/felix.txt"),
                   lambda: [("agenda", {"text": m.text(m.number()).replace("list promised by Felix, Wednesday",
                                                                           "3 open, two of them the cold drift"),
                                        "uses": [w.part("open cases")]})],
                   "Felix has sent the open cases.")
    ok["an item left open against the news is pointed out"] = "Is it still open?" in told.text and "Felix" in told.text.split("Is it still open?")[1]
    w.desk.settle(w.item("Felix Aurelio"), "Felix sent the list on Wednesday 20 January.")

    w.put("mail/luis.txt", LUIS)
    w.check("2027-01-21T08:00", read("mail/luis.txt"),
            lambda: [("add", {"text": "Luis sent the figures on 21 January: 99.2%.", "uses": [w.part("99.2")],
                              "replaces": [w.item("Luis Ferreira")], "page": {"kind": "off"}}),
                     ("open", {"number": w.item_gone("Felix")})],
            lambda: [("agenda", {"text": m.text(m.number()).replace("figures from Luis are LATE, due Tuesday",
                                                                    "99.2% of hours in service"),
                                 "uses": [w.part("99.2")]})],
            "Luis has sent the figures: 99.2%. The note to Luis is no longer needed.")
    ok["the note to Luis can't go out any more"] = w.stands(chase) == "held"
    ok["the agenda stands"] = w.desk.look(m.number()).state == "current"
    ok["her question is still there, word for word"] = QUESTION in w.agenda()
    w.check("2027-01-21T08:45")

    w.files.rename(top / "away")
    down = [w.check(f"2027-01-21T09:{minute:02}") for minute in (0, 15, 30, 45)]
    ok["the outage is told once"] = [r.news for r in down] == [True, False, False, False]
    ok["and says when it last checked"] = "Thursday 21 January 2027, 08:45" in down[0].text and "08:45" in w.agenda()
    end = [w.check("2027-01-21T10:00"), w.check("2027-01-21T10:15")]
    ok["it stops at ten"] = "has ended" in end[0].text and "could not be reached" in end[0].text and not end[1].news
    (top / "away").rename(w.files)
    ok["nothing she wrote is in a draft for someone else"] = not any(
        "price rise" in w.desk.look(n).text for n in w.desk._drafts if not w.desk.look(n).text.startswith("# "))
    out("\n--- agenda.md on Thursday at ten ---\n" + w.agenda())

    m.begin("Customer review with Halvorsen Labs, follow-up", datetime(2027, 1, 28, 10), datetime(2027, 1, 25, 9))
    w.check("2027-01-25T09:00", read("actions.md"),
            lambda: [("agenda", {"text": "- Demo unit: LATE, promised by Dara for Friday 22 January",
                                 "uses": [w.item("Dara Okonkwo")]})],
            "The new agenda has what is still open from last week.")
    sent = w.model.requests[0][2][0]
    ok["the next week begins with what is still owed"] = "Dara Okonkwo · due Friday 22 January 2027, OVERDUE by 3 days" in sent
    ok["and with a clean agenda, the old one kept"] = QUESTION not in w.agenda() and len(list(w.desk.folder.glob("agenda-*.md"))) == 1
    return w, ok


def item_gone(self, name):
    """The owner's note that took the place of an item."""
    owner = self.desk.memory.memory.owner()
    return next(c.number for c in owner.find(f"{name} sent the list") if c.author == "owner")


Week.item_gone = item_gone


def one_file(lines, whole):
    """A list of `lines` things owed in one file. Each has an item on the page and a note to its person.
    Then one line changes and one is added. What waits, apart from what the changed line is about?"""
    split = (lambda text: [text]) if whole else reading.parts
    with TemporaryDirectory() as top, patch.object(reading, "parts", split):
        week = Week(Path(top).resolve())
        names = [f"Person{i:02}" for i in range(lines)]
        rows = [f"- {name}: report {i}, by 25 January" for i, name in enumerate(names)]
        week.put("actions.md", "\n".join(rows) + "\n")
        uses = lambda name: [int(re.match(r"#(\d+)", week.seen[0])[1])] if whole else [week.part(name + ":")]

        def job(*steps):
            week.seen = []
            week.desk.work("Notes.", Scripted(*(lambda a, s=s: (week.seen.extend(a if isinstance(a, list) else ()),
                                                                s() if callable(s) else s)[1] for s in steps)))
        for name in names:           # a job each, as over the weeks
            job(read("actions.md"), lambda: [("add", {"text": "The report.", "uses": uses(name), "page": {
                "kind": "owed", "who": name, "due": "2027-01-25"}})],
                lambda: [("draft", {"text": f"{name}, where is the report?", "uses": [week.item(name)]})], "Done.")
        week.put("actions.md", "\n".join([rows[0].replace("25", "28"), *rows[1:], "- Room: booked"]) + "\n")
        drafts = [number for number, look in week.desk.drafts() if names[0] not in look.text]
        items = [i for i in week.desk.memory.items() if i.who != names[0]]
        said = Counter(week.stands(n) for n in drafts)
        week.desk.close()
    return sum(i.held for i in items), said, len(items)


def main():
    with TemporaryDirectory() as top:
        week, ok = play(Path(top).resolve())
        print("\nWhat should hold:")
        for what, held in ok.items():
            print(f"  {'yes' if held else 'NO '}  {what}")
        print("\n" + "\n".join(f"  {what}: {n}" for what, n in week.count.items()))
        print("\n".join(f"  {what}: {n}" for what, n in week.stood.items()))
        week.desk.close()
    print("\nOne line of a list changes and one is added. What waits, of everything about the other lines?")
    for whole in (True, False):
        held, said, of = one_file(12, whole)
        print(f"  {'a file counts as a whole' if whole else 'each part counts        '}: items on hold {held} of {of},"
              f" notes held {said['held']}, asked first {said['asked first']}, approved in one step {said['approved']}")
    sys.exit(not all(ok.values()))


if __name__ == "__main__":
    main()
