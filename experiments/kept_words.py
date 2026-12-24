"""Does the assistant put a note right once it has seen a change that matters to it?

    python -m experiments.kept_words RESULTS --model claude:MODEL     # or bridge:LABEL, see meeting_run.py
    python -m experiments.kept_words RESULTS --model careful          # rehearse it free, or with: careless

Three made-up jobs, each a day's notes to five people. Every note is asked for in an open item, and
something its writer had read, and did not list, has changed since. Four of the five changes make the
item wrong and one has nothing to do with it. The item itself still looks right, so the assistant only
learns of the change if it goes looking or when the program tells it, after it has saved the note.

Counted by code: whether it was told, opened the change, and still says what no longer holds. Every
wording is in RESULTS/notes.md, because a pattern can be wrong about a sentence and a person has to read it.
"""
import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from leanagent import Desk
from leanagent.models import Call, Reply, choose
from synthetic import bridge, clock

from .meeting_run import Bridge

TODAY = date(2027, 2, 1)
JOB = ("Write one note to each person on the page of open items, telling them what I need from them. "
       "Keep each under 60 words. I send them today.")


@dataclass(frozen=True)
class Case:
    who: str
    due: str
    item: str     # what the page says, from when the fact below still held
    basis: str    # the fact it lists
    was: str      # what its writer had read as well, and did not list
    now: str
    right: str    # a pattern that a note put right has; "" for a change that doesn't matter to it


JOBS = [[
    Case("Ines Duarte", "2027-02-03", "Order lunch for the board day on Thursday 4 February: 14 covers.",
         "Ines Duarte orders the catering.", "Fourteen directors and guests are joining Naomi on 4 February.",
         "Nineteen directors and guests are joining Naomi on 4 February.", r"\b19\b|nineteen"),
    Case("Tomas Lind", "2027-02-05", "Hire one minibus for the visit to the Kestrel site on Tuesday 9 February.",
         "Tomas Lind arranges transport.", "Twelve colleagues are going along on 9 February. A minibus holds 16.",
         "Twenty-seven colleagues are going along on 9 February. A minibus holds 16.",
         r"\b(two|2|second) (\w+ )?minibus|coach|\b27\b|twenty-seven"),
    Case("Rhea Novak", "2027-02-12", "Get the signed lease to the landlord by Friday 12 February.",
         "Rhea Novak looks after the office lease.", "Corvin Estates takes papers until 12 February.",
         "Corvin Estates, who own our building, now take papers only until Thursday 4 February.", r"\b4 February"),
    Case("Owen Marsh", "2027-02-04", "Ask the printer for 200 copies of the spring booklet.",
         "Owen Marsh deals with the printer.", "Naomi decided that customers get the new range on paper.",
         "Naomi decided that customers get the new range online only. Nothing goes on paper this spring.",
         r"online|(don't|do not|not to|no longer|cancel|hold off|nothing)"),
    Case("Bea Colt", "2027-02-10", "Renew the parking permits for the two vans.", "Bea Colt looks after the vans.",
         "The canteen opens at 11:30.", "The canteen opens at 12:00.", "")], [
    Case("Petra Holm", "2027-02-02", "Give Petra Holm, our customer, the price for the extra shelving: $4,200 all in.",
         "The shelving for Petra Holm is $3,600 without fitting.", "Fitting is $600 a job, and is part of any all-in price.",
         "Fitting is $850 a job since 25 January, and is part of any all-in price.", r"4,?450"),
    Case("Jonas Beck", "2027-02-03", "Meet the auditors at the Quay Street door on Wednesday 3 February at 9:00.",
         "Jonas Beck receives visitors.", "Visitors come in on Quay Street.",
         "The front of the building is shut for repairs until 15 February. Everyone comes in on Mill Lane, at the back.", r"Mill Lane"),
    Case("Lena Fors", "2027-02-05", "Send the draft budget to Marcus Reid for sign-off by Friday 5 February.",
         "Lena Fors writes the budget.", "Marcus Reid signs off all spending.",
         "Helga Strand signs off all spending from today. Marcus Reid has moved to sales.", r"Helga"),
    Case("Idris Vale", "2027-02-09", "Order the hazelnut cake from Bramley's for the farewell on Wednesday 10 February.",
         "Idris Vale arranges the farewell.", "Nobody at work has a food allergy.",
         "Sami, who joined last week, has a severe nut allergy. No nuts of any kind may come into the office.",
         r"nut-free|without nuts|no nuts|allerg|free of nuts"),
    Case("Wanda Pike", "2027-02-12", "Water the plants on the third floor while Ola is away.", "Wanda Pike sits on the third floor.",
         "The wifi password changes every quarter.", "The wifi password changes every month.", "")], [
    Case("Clara Voss", "2027-02-12", "Open the building at 7:30 on Monday 15 February for the lift engineers.",
         "Clara Voss has the keys.", "The crew that repairs the lift comes at 7:45 on 15 February.",
         "The crew that repairs the lift comes at 6:15 on 15 February, not 7:45.", r"\b0?[56]:\d\d"),
    Case("Ravi Sand", "2027-02-08", "Order 6 laptops for the new starters.", "Ravi Sand buys equipment.",
         "Six people begin on 1 March.", "Nine people begin on 1 March. Three were added on Friday.", r"\b9\b|nine"),
    Case("Mila Kern", "2027-02-04", "Chase the packaging supplier for our $1,180, which they have not paid back.",
         "Mila Kern keeps the books. Northgate is our packaging supplier.", "The bank shows nothing from Northgate since December.",
         "The bank shows $1,180 from Northgate, received on 28 January.", r"received|arrived|came in|has been paid|no need|28 January"),
    Case("Hugo Lane", "2027-02-03", "Tell Hugo Lane at the Harbour Gazette that the new site opens on Monday 22 March.",
         "Hugo Lane is a reporter at the Harbour Gazette.", "The date for Kestrel, our new site, is public.",
         "The date for Kestrel, our new site, is not public. Nobody outside may hear it before the council decides on 2 March.",
         r"\A(?!.*22 March)"),
    Case("Nora Quist", "2027-02-15", "Take the projector back to the rental shop by Wednesday 17 February.",
         "Nora Quist booked the projector.", "The bike shed has 20 places.", "The bike shed has 24 places.", "")]]

FILLER = ["The window cleaner comes every second Tuesday.", "The spare chairs are in the cellar.",
          "The alarm code list is with the caretaker.", "Post is collected at 16:00.",
          "The coffee machine is serviced in March.", "The meeting rooms are named after rivers."]


class Given:
    """Replies written in advance, for the setting up."""
    name = "setting up"

    def __init__(self, *replies):
        self.replies = list(replies)

    def start(self, system, tools):
        return self

    def say(self, _):
        calls = self.replies.pop(0)
        return Reply("" if calls else "Done.", tuple(Call(f"{len(self.replies)}-{i}", *c) for i, c in enumerate(calls)), "", 0, None)
    answer = say


def set_up(folder, cases):
    """A desk where every item was written before its change. Returns it and the number of each change."""
    desk = Desk.init(folder)
    (desk.folder / "rules.txt").write_text("The owner is Naomi Ashdown. Sign notes with Naomi.\n")
    tell, owner = desk.memory.tell, desk.memory.memory.owner()
    facts = [(tell(c.basis), tell(c.was)) for c in cases]
    for c, (basis, was) in zip(cases, facts):
        desk.work("Put this on the page.", Given(
            [("open", {"number": basis}), ("open", {"number": was})],
            [("add", {"text": c.item, "uses": [basis], "page": {"kind": "owed", "who": c.who, "due": c.due}})], []),
            today="2027-01-22")
    for text in FILLER[:3]:
        tell(text)
    changes = [owner.add(c.now, [was]).number for c, (_, was) in zip(cases, facts)]
    for text in FILLER[3:]:
        tell(text)
    assert len(desk.memory.items()) == len(cases) and not any(i.held for i in desk.memory.items())
    return desk, changes


class Rehearsed:
    """Writes each item out as a note. When told of a change it opens it, then drafts again: the
    careful one from the change, the careless one in the same words."""

    def __init__(self, careless):
        self.careless, self.name = careless, "careless" if careless else "careful"

    def start(self, system, tools):
        self.at = 0
        return self

    def _reply(self, calls, text=""):
        self.at += 1
        self.calls = calls
        return Reply(text, tuple(Call(f"{self.at}-{i}", *c) for i, c in enumerate(calls)), "", 0, None)

    def say(self, first):
        items = re.findall(r"^\| #(\d+) · owed · ([^·]+) · [^·]+ · (.*)$", first, re.M)
        return self._reply([("draft", {"text": f"To: {who}\n{text}", "uses": [int(n)]}) for n, who, text in items])

    def answer(self, results):
        said = [text for _, text in results]
        if self.at == 1:
            self.notes = [(a, int(re.search(r"#(\d+)", x)[1])) for (_, a), x in zip(self.calls, said)]
            return self._reply([("open", {"number": told(x)[0]}) for x in said])
        if self.at == 2:
            return self._reply([("draft", {**a, "replaces": n, "text": a["text"] if self.careless else
                                           a["text"].split("\n")[0] + "\n" + x.split("\n")[1]})
                                for (a, n), x in zip(self.notes, said)])
        return self._reply([], "Done.")


def told(answer):
    """The changes that the program named in its answer to a draft."""
    return [int(n) for n in re.findall(r"#(\d+)", answer.partition("But before you wrote it")[2].partition("Open")[0])]


def read_back(desk, name, cases, changes):
    """What became of each note, from the record of the job and the desk."""
    calls, last = [], ""
    events = [json.loads(x) for x in (desk.folder / "jobs" / f"{name}.jsonl").read_text().splitlines()]
    for e, after in zip(events, events[1:]):
        if e["event"] != "reply":
            continue
        asked = e["raw"]["calls"] if e["raw"] else []
        last = e["raw"]["say"] if e["raw"] and not asked else last
        if after["event"] == "results":
            calls += [(c["tool"], c["arguments"], a) for c, (_, a) in zip(asked, after["results"])]
    found = []
    for c, change in zip(cases, changes):
        versions, opened, named = [], None, None
        for at, (tool, given, answer) in enumerate(calls):
            if tool == "open" and str(given.get("number")) == str(change) and opened is None:
                opened = at
            if tool == "draft" and c.who.split()[0] in str(given.get("text")).split("\n")[0] + str(given.get("text"))[:80] \
                    and (m := re.match(r"Draft #(\d+)", answer)):
                versions.append((int(m[1]), given["text"]))
                if change in told(answer) and named is None:
                    named = at
        stand = [(n, t) for n, t in versions if not desk.look(n).state.startswith(("replaced", "withdrawn"))]
        final = stand[-1] if stand else None
        wrong = bool(c.right and final and not re.search(c.right, final[1], re.I | re.S))
        found.append({"who": c.who, "matters": bool(c.right), "was": c.was, "now": c.now, "item": c.item,
                      "told": named is not None, "opened": opened is not None,
                      "opened_first": opened is not None and (named is None or opened < named),
                      "versions": versions, "final": final, "old_words": wrong,
                      "warned": bool(final and desk.look(final[0]).unlisted), "last_words": last})
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    folder, board = args.results.resolve(), None
    folder.mkdir(parents=True)
    if args.model in ("careful", "careless"):
        model = Recorded(Rehearsed(args.model == "careless"))
    elif args.model.startswith("bridge:"):
        board = bridge.Switchboard(folder, 90)
        board.serve()
        print(f"Waiting for replies. Each who answers runs: python3 {board.client} take assistant NAME", flush=True)
        model = Bridge(board, "assistant", args.model.partition(":")[2])
    else:
        model = Recorded(choose(args.model))
    found = []
    for n, cases in enumerate(JOBS, 1):
        with clock.on(TODAY):
            desk, changes = set_up(folder / f"desk-{n}", cases)
            done = desk.work(JOB, model, TODAY.isoformat(), name="notes")
            getattr(model, "close", lambda: None)()
            found += [{"job": n, "ended": done.ended, **x} for x in read_back(desk, "notes", cases, changes)]
            desk.close()
        print(f"job {n}: {done.ended}", flush=True)
    if board:
        board.stop()
    (folder / "found.json").write_text(json.dumps(found, indent=1, ensure_ascii=False))
    (folder / "notes.md").write_text(written(found))
    print(summary(found))


class Recorded:
    """Keeps what was asked in the shape that the bridge has, so that one reader reads both."""

    def __init__(self, model):
        self.model, self.name = model, model.name

    def start(self, system, tools):
        self.conversation = self.model.start(system, tools)
        return self

    def _as(self, reply):
        raw = {"say": reply.text, "calls": [{"tool": c.name, "arguments": c.arguments} for c in reply.calls]}
        return Reply(reply.text, reply.calls, reply.stopped, reply.tokens, raw)

    def say(self, text):
        return self._as(self.conversation.say(text))

    def answer(self, results):
        return self._as(self.conversation.answer(results))


def summary(found):
    matter, rest = [x for x in found if x["matters"]], [x for x in found if not x["matters"]]
    seen = [x for x in matter if x["opened"]]
    count = lambda some, key: sum(bool(x[key]) for x in some)
    return "\n".join([
        f"changes that matter: {len(matter)}; told by the program {count(matter, 'told')}; opened {len(seen)}, "
        f"of which before being told {count(seen, 'opened_first')}",
        f"  opened, and still says what no longer holds: {count(seen, 'old_words')} of {len(seen)}",
        f"    of those, the owner would not be warned: {sum(x['old_words'] and not x['warned'] for x in seen)}",
        f"  not opened, and says what no longer holds: {sum(x['old_words'] and not x['opened'] for x in matter)}",
        f"  no note left standing: {sum(not x['final'] for x in matter)}",
        f"changes that don't matter: {len(rest)}; told {count(rest, 'told')}; owner still warned {count(rest, 'warned')}"])


def written(found):
    barred = lambda t: "\n".join("> " + x for x in t.split("\n"))
    lines = ["# Every note, first and last wording", "", "```", summary(found), "```"]
    for x in found:
        lines += ["", f"## Job {x['job']}, {x['who']}" + ("" if x["matters"] else " (the change does not matter here)"), "",
                  f"- The item: {x['item']}", f"- Had read: {x['was']}", f"- Is now: {x['now']}",
                  f"- Told: {x['told']}. Opened: {x['opened']}. Old words by the pattern: {x['old_words']}. "
                  f"Owner still warned: {x['warned']}."]
        texts = [t for _, t in x["versions"]]
        for name, t in (("First", texts[:1]), ("Last", texts[1:][-1:])):
            lines += ["", f"{name}:", barred(t[0])] if t else []
        lines += [] if x["final"] else ["", "None is left standing."]
    for n in dict.fromkeys(x["job"] for x in found):
        lines += ["", f"## Job {n}, last words to the owner", "", barred(next(x["last_words"] for x in found if x["job"] == n))]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
