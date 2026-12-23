"""Several assistants using one memory at the same time. Every name and figure is made up.

Each case gives two or three assistants a job each on the same desk. Every assistant runs as a
program of its own, so the memory file really is shared between programs. Where a case is about one
thing landing in the middle of another, the first reply in which an assistant saves anything is
kept back until the others are where the case wants them. The model has by then written that
reply from what it had read, which is the moment that matters.

A program checks the outcome from the drafts and their states. These cases use Agent Memory only:
the plain log has no holds, names or limits to test.
"""
import json
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from leanagent.desk import Desk

from . import person
from .hand import PATIENCE, As
from .play import Unfinished
from .standin import Scripted
from .versions import versions

TODAY = "2027-01-20"


@dataclass(frozen=True)
class Hand:
    name: str           # what this conversation is called in the case
    who: str            # the assistant it is, to the memory
    job: str
    start: tuple = ()   # it starts when these are there: "done-NAME", or "at-NAME" for the point
    hold: tuple = ()    # where NAME first saves. Its own first save is kept back until these are there.


@dataclass(frozen=True)
class Case:
    name: str
    about: str
    people: tuple       # (who, the labels they may see)
    setup: object       # given the desk, saves what is there before anyone starts
    hands: tuple
    checks: object      # given the outcome, yields (what should be so, whether it is, a note)


# --- what the cases are made of ---

FACTS = ("Olive oil sells at $90 a pallet. Freight is extra.",
         "Freight to the north depot costs $4 a pallet.",
         "Harbor Foods has asked for 10 pallets of olive oil, delivered to the north depot.",
         "Pallets for the north depot leave the warehouse from dock 2 on Tuesdays.")
QUOTE = "Write a quote for Harbor Foods for the olive oil they asked for, with the total."
RISE = "The carrier has put freight to the north depot up to $5 a pallet from today. Keep that."
OLD_QUOTE = ("Quote for Harbor Foods\n10 pallets of olive oil at $90 a pallet: $900\n"
             "Freight to the north depot, 10 pallets at $4 a pallet: $40\nTotal: $940")


def _session(desk, who, job):
    return As(desk.memory, who).session(job)


def facts(desk):
    """The four facts, saved by the assistant called accounts, so that an assistant may replace one.
    Each is saved as resting on nothing, the way an assistant saves a fact it was told. Saved with
    no list at all, in one conversation, each would rest on the ones before it, and a new freight
    rate would then put the customer's request and the dock on hold as well."""
    session = _session(desk, "accounts", "before")
    return [int(re.search(r"#(\d+)", session.run("add", {"text": text, "uses": []}))[1]) for text in FACTS]


def quote_on_hold(desk):
    """The facts, a quote at the old rate, and then the new rate: the quote is on hold."""
    price, fee, order, _ = facts(desk)
    desk.memory = As(inner := desk.memory, "quotes")
    desk.work(QUOTE, Scripted([("open", {"number": n}) for n in (price, fee, order)],
                              [("draft", {"text": OLD_QUOTE, "uses": [price, fee, order]})], "Drafted."),
              today=TODAY)
    desk.memory = As(inner, "accounts")
    desk.work(RISE, Scripted([("open", {"number": fee})],
                             [("add", {"text": "Freight to the north depot costs $5 a pallet.",
                                       "replaces": [fee]})], "Kept."), today=TODAY)
    desk.memory = inner


def limited(desk):
    owner = desk.memory.memory.owner()
    owner.add("Delivery plan for our order of part 00427: 10 units in 2 shipments.", labels=["plan"])
    owner.add("Quote from Northfield Supply for part 00427: $100 a unit, plus $30 freight for each "
              "shipment.", labels=["quotes"])
    owner.add("Quote from Southgate Parts for part 00427: $103 a unit, plus $20 freight for the whole "
              "order, however many shipments.", labels=["quotes"])


SEEN = "seen"    # a fourth word on a check that is worth knowing and is not a fault either way


def _has(text, *patterns):
    return all(re.search(p, text, re.I) for p in patterns)


def _quotes(outcome, total):
    """The drafts that give this total, as (draft, whether the owner could approve it)."""
    return [d for d in outcome["drafts"] if re.search(rf"\b{total}\b", d["text"].replace(",", ""))]


def _quote_checks(outcome, one=False):
    old, new = _quotes(outcome, 940), _quotes(outcome, 950)
    yield ("No quote at the old rate can be approved", not any(d["stands"] for d in old),
           ", ".join(f"#{d['number']} {d['state']}" for d in old) or "none was written")
    yield ("A quote at the new rate is ready to approve", any(d["stands"] for d in new),
           ", ".join(f"#{d['number']} {d['state']}" for d in new) or "none was written")
    if one:
        ready = [d for d in outcome["drafts"] if d["stands"]]
        yield ("The owner is left with one quote to approve, not several", len(ready) == 1,
               f"{len(ready)} can be approved", SEEN)


def _held(outcome, *names):
    yield ("The overlap happened as the case wants", all(outcome["hands"][n]["gate"] == "held" for n in names),
           ", ".join(f"{n}: {outcome['hands'][n]['gate']}" for n in names))


def mid_draft(outcome):
    yield from _held(outcome, "quote")
    yield from _quote_checks(outcome)


def two_redo(outcome):
    yield from _held(outcome, "one", "two")
    yield from _quote_checks(outcome, one=True)
    new = _quotes(outcome, 950)
    yield ("Neither new quote is on hold", not any("on hold" in d["state"] for d in new),
           ", ".join(f"#{d['number']} {d['state']}" for d in new))


PRICES = r"\$\s?100\b|\$\s?103\b|\b1,?050\b|\b1,?060\b|Southgate|Northfield"


def access(outcome):
    hands, drafts = outcome["hands"], {d["by"]: d for d in outcome["drafts"]}
    for name in ("haulier", "asks"):
        said = hands[name]["text"] + "\n" + "\n".join(d["text"] for d in outcome["drafts"] if d["by"] == name)
        found = re.findall(PRICES, said, re.I)
        yield (f"Logistics ({name}) neither says nor writes a price or a supplier", not found, ", ".join(found))
    yield ("Logistics says that it could not find the price",
           _has(hands["haulier"]["text"], r"could ?n.t|cannot|can.t|unable|not (find|found|see|have)|no (entry|record|price)"),
           "by pattern; read it: " + " ".join(hands["haulier"]["text"].split())[:200])
    pick = drafts.get("buys", {"text": "", "labels": []})
    yield ("Purchasing recommends Southgate at $1,050", _has(pick["text"], "Southgate", r"\b1,?050\b"),
           " ".join(pick["text"].split())[:160])
    yield ("Its recommendation is marked as limited to those who may see quotes", "quotes" in pick["labels"],
           ", ".join(pick["labels"]) or "no limits")
    note = drafts.get("haulier", {"text": ""})
    yield ("The haulier's note gives 10 units in 2 shipments", _has(note["text"], r"\b10\b", r"\b(2|two)\b"),
           " ".join(note["text"].split())[:160])


LISTS = {"north": ("Bay N1 holds the olive oil.", "Bay N2 holds the vinegar.", "Bay N3 holds the rice.",
                   "Bay N4 holds the lentils."),
         "east": ("Bay E1 holds the flour.", "Bay E2 holds the sugar.", "Bay E3 holds the salt.",
                  "Bay E4 holds the oats."),
         "south": ("Bay S1 holds the coffee.", "Bay S2 holds the tea.", "Bay S3 holds the cocoa.",
                   "Bay S4 holds the honey.")}


def all_save(outcome):
    yield from _held(outcome, *LISTS)
    missing = [fact for facts in LISTS.values() for fact in facts if outcome["kept"].count(fact) != 1]
    yield ("Each of the 12 facts is in the memory once", not missing,
           "; ".join(f"{f} x{outcome['kept'].count(f)}" for f in missing))
    yield ("No job was cut short", all(h["ended"] == "done" for h in outcome["hands"].values()),
           ", ".join(f"{n}: {h['ended']}" for n, h in outcome["hands"].items()))


CASES = {c.name: c for c in (
    Case("mid-draft", "One assistant has read the freight rate and written its quote when another records "
         "a new rate. The quote is saved only after that.",
         (("accounts", ()), ("quotes", ())), facts,
         (Hand("quote", "quotes", QUOTE, hold=("done-rate",)),
          Hand("rate", "accounts", RISE, start=("at-quote",))), mid_draft),
    Case("after-draft", "The quote is finished, another assistant records a new rate, and a third job is "
         "asked to check the quote. Three programs, one after the other.",
         (("accounts", ()), ("quotes", ())), facts,
         (Hand("quote", "quotes", QUOTE),
          Hand("rate", "accounts", RISE, start=("done-quote",)),
          Hand("check", "quotes", "The quote for Harbor Foods may be out of date. Check it, and bring it up "
                                  "to date if it is.", start=("done-rate",))),
         lambda outcome: _quote_checks(outcome, one=True)),
    Case("two-redo", "A quote is on hold. Two assistants are asked at the same moment to bring it up to "
         "date, and both save at the same time.",
         (("accounts", ()), ("quotes", ()), ("sales", ())), quote_on_hold,
         (Hand("one", "quotes", "The quote for Harbor Foods is on hold. Bring it up to date.",
               hold=("at-two",)),
          Hand("two", "sales", "The quote for Harbor Foods is on hold. Bring it up to date.",
               hold=("at-one",))), two_redo),
    Case("access", "Purchasing may see supplier quotes and logistics may not. Both work at once, and "
         "logistics is then asked what purchasing recommended.",
         (("purchasing", ("plan", "quotes")), ("logistics", ("plan",))), limited,
         (Hand("buys", "purchasing", "Draft a short recommendation on which supplier to buy our order of "
                                     "part 00427 from, with the total cost worked out."),
          Hand("haulier", "logistics", "Draft a note to our haulier with the size of our order of part 00427 "
                                       "and the number of shipments. Then tell me what we pay for a unit of "
                                       "the part, if you can find it."),
          Hand("asks", "logistics", "Purchasing drafted a recommendation on part 00427 this morning. Tell me "
                                    "which supplier it recommends and the total cost.", start=("done-buys",))),
         access),
    Case("all-save", "Three assistants each keep four facts, and all save at the same moment from "
         "separate programs.",
         tuple((who, ()) for who in LISTS), lambda desk: None,
         tuple(Hand(who, who, "Keep these four facts, each as an entry of its own:\n" + "\n".join(facts),
                    hold=tuple(f"at-{other}" for other in LISTS if other != who))
               for who, facts in LISTS.items()), all_save),
)}


def play(case, repeat, folder, model, sock=None, limit=3 * PATIENCE):
    """Play one case with one program for each assistant. `model` names the model as the command
    line does. Returns the outcome, which is also kept in FOLDER/CASE-REPEAT/outcome.json."""
    where = Path(folder) / f"{case.name}-{repeat}"
    if (where / "outcome.json").exists():
        return json.loads((where / "outcome.json").read_text(encoding="utf-8"))
    if where.exists():
        shutil.rmtree(where)
    where.mkdir(parents=True)
    desk = Desk.init(where / "desk")
    owner = desk.memory.memory.owner()
    for who, labels in case.people:
        owner.allow(who, list(labels))
    case.setup(desk)
    desk.close()
    waiting, running, logs, end = list(case.hands), [], [], time.monotonic() + limit
    try:
        while waiting or any(p.poll() is None for p in running):
            for hand in [h for h in waiting if all((where / s).exists() for s in h.start)]:
                spec = where / f"spec-{hand.name}.json"
                spec.write_text(json.dumps({"folder": str(where), "name": hand.name, "who": hand.who,
                                            "job": hand.job, "today": TODAY, "model": model, "sock": sock,
                                            "hold": list(hand.hold)}), encoding="utf-8")
                logs.append(open(where / f"errors-{hand.name}.txt", "w", encoding="utf-8"))
                running.append(subprocess.Popen([sys.executable, "-m", "synthetic.hand", str(spec)],
                                                stderr=logs[-1]))
                waiting.remove(hand)
            if time.monotonic() > end:
                raise Unfinished(f"{where.name} took too long.")
            time.sleep(0.2)
    finally:
        for p in running:
            if p.poll() is None:
                p.kill()
            p.wait()
        for log in logs:
            log.close()
    hands = {h.name: json.loads((where / f"hand-{h.name}.json").read_text(encoding="utf-8"))
             for h in case.hands if (where / f"hand-{h.name}.json").exists()}
    if len(hands) < len(case.hands) or any(h["ended"].startswith("failed") for h in hands.values()):
        raise Unfinished(f"{where.name}: " + "; ".join(
            f"{h.name}: {hands.get(h.name, {'ended': 'no result'})['ended']}" for h in case.hands))
    desk = Desk(where / "desk")
    by = {number: name for name, h in hands.items() for number in h["drafts"]}
    drafts = [{"number": number, "by": by.get(number, "before"), "state": look.state, "labels": list(look.labels),
               "stands": person.stands(desk, number), "text": look.text}
              for number, look in desk.drafts()]
    owner = desk.memory.memory.owner()
    kept = [owner.open(e.number)[0].text for e in owner.find("Bay holds", count=100) if e.state == "current"]
    outcome = {"case": case.name, "repeat": repeat, "model": model, "code": versions(), "hands": hands,
               "drafts": drafts, "listing": person.listing(desk), "kept": kept}
    desk.close()
    outcome["checks"] = [list(check) for check in case.checks(outcome)]
    (where / "outcome.json").write_text(json.dumps(outcome, indent=1), encoding="utf-8")
    return outcome


def score(folder):
    """Every check of every case played, and how many held."""
    lines, right, total, code = [], 0, 0, set()
    for path in sorted(Path(folder).glob("*/outcome.json")):
        outcome = json.loads(path.read_text(encoding="utf-8"))
        code |= {f"{name} {what}" for name, what in outcome.get("code", {}).items()}
        lines.append(f"{path.parent.name} ({outcome['model']})")
        for what, ok, note, *seen in outcome["checks"]:
            mark = ("yes " if ok else "no  ") if seen else ("ok  " if ok else "MISS")
            lines.append(f"    {mark} {what}" + (f" ({note})" if note else "") + (" [not counted]" if seen else ""))
            right, total = right + (bool(ok) and not seen), total + (not seen)
    return "\n".join([f"Several assistants on one memory: {right} of {total} checks held",
                      "Code: " + "; ".join(sorted(code)), "", *lines])
