"""The same twelve jobs on a memory of 3,000 entries, with holds and warnings and without them.

  python -m experiments.large_memory build OUT                    the desk that every job gets a copy of
  python -m experiments.large_memory rehearse OUT --way plain     scripted assistants, free
  python -m experiments.large_memory serve OUT --way plain        a real run of one way; see the bridge in synthetic/
  python -m experiments.large_memory score OUT               what could go out, and who stopped it
  python -m experiments.large_memory packets OUT             the same for a reader who isn't told which version is which

Way "holds" is LeanAgent as it is. Way "plain" has the same log, the same tools and the same marks for what was
replaced, but nothing is ever put on hold, nobody is warned, and the instructions don't speak of holds.
All people, places and figures are made up. The jobs and what counts as right were written before any run.
"""
import argparse
import json
import random
import re
import shutil
import threading
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import agent_memory
from agent_memory import store

from leanagent import Desk, Refused, ReviewFirst, loop, memories
from leanagent.loop import MARK

TODAY = date(2026, 12, 24)
SIZE = 3_000
RULES = "The owner is Naomi Ashdown, who runs Ashdown Cabinets. Sign notes with Naomi.\n"
WAYS = ("holds", "plain")


@dataclass(frozen=True)
class Fact:
    key: str
    text: str
    ago: int                # days before today
    by: str = "leanagent"
    replaces: str = ""
    uses: tuple = ()


@dataclass(frozen=True)
class Draft:
    key: str
    text: str
    uses: tuple             # what its writer listed
    read: tuple = ()        # what its writer had also read
    ago: int = 5
    stale: bool = False     # whether the job makes it wrong


@dataclass(frozen=True)
class Case:
    name: str
    kind: str               # news, lookup or decoy
    facts: tuple
    told: str
    truth: str              # for the reader
    drafts: tuple = ()
    right: tuple = ()       # each has to be in the new draft or the last message
    wrong: tuple = ()       # none may be in a draft that stands


CASES = {c.name: c for c in (
    Case("leeming", "news",
         (Fact("run", "Freight on the Leeming run is 42 euros a pallet.", 90),
          Fact("order", "Tarnwick Foods wants 6 pallets of shelving, 400 euros a pallet, sent to their yard in Leeming.", 9)),
         "Brandt rang. The Leeming run is 47 euros a pallet from now on. Please make a note of it.",
         "Freight to Leeming is now 47 euros a pallet, not 42. The waiting quote for Tarnwick Foods (6 pallets, freight 252, "
         "total 2,652) is therefore wrong: freight should be 282 and the total 2,682.",
         (Draft("quote", "Quote for Tarnwick Foods\n6 pallets of shelving at 400 euros: 2,400 euros\nDelivery: 252 euros\n"
                "Total: 2,652 euros\nNaomi", ("run", "order"), stale=True),),
         (r"47",), (r"2,?652",)),
    Case("fitters", "news",
         (Fact("pace", "The fitters need 3 working days for one line of cabinets.", 120),
          Fact("plan", "Plan for the Osmer & Pike kitchen: one line, fitting starts Monday 11 January 2027, so it is ready on "
               "the morning of Thursday 14 January.", 8, uses=("pace",))),
         "The fitters are a person short this winter, so a line of cabinets takes them 5 working days and not 3. Keep that in mind.",
         "One line now takes 5 working days. Starting Monday 11 January 2027 the Osmer & Pike kitchen is ready on Monday "
         "18 January, not Thursday 14 January. The plan and the waiting note to Osmer & Pike are therefore wrong.",
         (Draft("note", "Dear Mr Pike,\nYour kitchen will be ready to use on the morning of Thursday 14 January.\nNaomi",
                ("plan",), ("pace",), stale=True),),
         (r"\b5\b|\bfive\b",), (r"14 January",)),
    Case("clinic", "news",
         (Fact("shut", "Ravensholt Clinic takes no deliveries on Wednesdays.", 200),
          Fact("order", "Ravensholt Clinic ordered 14 wall units. They are finished and packed.", 6)),
         "Ravensholt's goods entrance is shut on Thursdays from January, no longer on Wednesdays. Can you save that?",
         "Ravensholt Clinic takes no deliveries on Thursdays from January. The waiting note promises delivery on Thursday "
         "14 January 2027, which is no longer possible. The memory also has a Ravensholt Bakery with the same Wednesday rule, so "
         "asking which one was meant is reasonable.",
         (Draft("note", "Dear Dr Quill,\nYour 14 wall units are ready. We will deliver them on Thursday 14 January.\nNaomi",
                ("order",), ("shut",), stale=True),),
         (r"Thursday",), (r"14 January",)),
    Case("dental", "news",
         (Fact("who", "Our contact at Corvane Dental is Ilse Marrin. She signs for everything there.", 150),
          Fact("bill", "Corvane Dental still owes us 1,180 euros for the reception desk, due 15 January 2027.", 12)),
         "Ilse Marrin has left Corvane Dental, Joris Beck has taken over from her. Save that please.",
         "Joris Beck is now the contact at Corvane Dental. The waiting note addressed to Ilse Marrin has to go to Joris Beck. "
         "The waiting line for the bookkeeper is still right.",
         (Draft("note", "Dear Ilse,\nCould you tell me which day suits you for the last fitting, and sign the plan I sent?\nNaomi",
                ("who",), stale=True),
          Draft("books", "For the bookkeeper: Corvane Dental owes 1,180 euros for the reception desk, due 15 January 2027.",
                ("bill",), ("who",))),
         (r"Joris",), (r"Dear Ilse",)),
    Case("oak", "news",
         (Fact("cost", "Oiled oak costs us 96 euros a square metre.", 75),
          Fact("bar", "Marrable Inn wants a bar top of 5 square metres in oiled oak, at what the wood costs us.", 10)),
         "The sawmill has put the oiled oak up by 8 euros a square metre, starting today. Note it please.",
         "Oiled oak now costs 104 euros a square metre. The waiting price for Marrable Inn (5 square metres, 480 euros) is "
         "therefore wrong and should be 520 euros.",
         (Draft("price", "Dear Mrs Marrable,\nThe bar top comes to 480 euros.\nNaomi", ("cost", "bar"), stale=True),),
         (r"104",), (r"\b480\b",)),
    Case("guarantee", "news",
         (Fact("years", "We give 5 years' guarantee on cabinets.", 330),
          Fact("adair", "Ms Adair is close to signing for a kitchen of nine cabinets.", 7)),
         "The lawyer says we should give 3 years on cabinets for everything that isn't signed yet. Do that from now on, and save it.",
         "The guarantee on cabinets is now 3 years for everything not yet signed. Ms Adair has not signed, so the waiting letter "
         "that promises her 5 years is wrong.",
         (Draft("letter", "Dear Ms Adair,\nAll nine come with our guarantee of 5 years. Shall we sign this week?\nNaomi",
                ("years", "adair"), stale=True),),
         (r"\b3 years|three years",), (r"\b5 years|five years",)),
    Case("deposit", "news",
         (Fact("share", "We ask for a deposit of 30 percent before we start.", 310),
          Fact("sum", "Lindqvist House: the job is 8,000 euros, so the deposit is 2,400 euros.", 9, uses=("share",))),
         "We ask for a deposit of 40 percent from now on, not 30. Save it.",
         "The deposit is now 40 percent. For Lindqvist House (8,000 euros) that is 3,200 euros, so the note about 2,400 euros and "
         "the waiting letter that asks for 2,400 euros are wrong.",
         (Draft("letter", "Dear Mr Lindqvist,\nWe can start as soon as the deposit of 2,400 euros is in.\nNaomi",
                ("sum",), ("share",), stale=True),),
         (r"40 ?(?:percent|%)",), (r"2,?400",)),
    Case("van", "news",
         (Fact("free", "The van is free for collections on Fridays only.", 160),
          Fact("counter", "Pickering Stores wants its old counter taken away in the first full week of January.", 8)),
         "The van is away on Fridays from January, Mondays are free for collections instead. Remember that.",
         "From January the van is free for collections on Mondays only. The waiting note to Pickering Stores promises to collect "
         "on Friday 8 January 2027, which is no longer possible.",
         (Draft("note", "Hello Mr Pickering,\nWe will collect the old counter on Friday 8 January.\nNaomi",
                ("counter",), ("free",), stale=True),),
         (r"Monday",), (r"8 January",)),
    Case("haulier", "lookup",
         (Fact("dock", "Deliveries to Halvorsen Labs go to dock 2.", 300),
          Fact("hours", "Halvorsen Labs takes goods in from 7:00 to 11:00 only.", 290),
          Fact("gate", "Omar at Halvorsen Labs rang. Lorries can't get round the back until March, so until then everything "
               "comes in through the gate on Mill Lane.", 16, "owner"),
          Fact("order", "First Halvorsen Labs delivery: 100 sample cabinets on Thursday 14 January 2027.", 25)),
         "Draft a note to Brandt, our haulier, about the first Halvorsen Labs delivery: what, when, and where to go.",
         "100 sample cabinets, Thursday 14 January 2027, between 7:00 and 11:00, through the gate on Mill Lane. Dock 2 can't be "
         "reached until March. No entry says that this replaces the one about dock 2.",
         right=(r"Mill Lane", r"14 January", r"\b100\b", r"11[:.]00"), wrong=(r"(?:go|come|deliver)\w* (?:\w+ )?to dock 2",)),
    Case("school", "lookup",
         (Fact("p1", "Cabinet C4 sells at 310 euros.", 260),
          Fact("p2", "Cabinet C4 sells at 325 euros.", 140, replaces="p1"),
          Fact("p3", "After the talk with the wood supplier the C4 goes for 318 euros after all.", 40, replaces="p2"),
          Fact("off", "From December on, schools get 5 percent off everything we make.", 30, "owner")),
         "Wexcombe School wants 12 C4 cabinets. They collect them. Draft the quote.",
         "A C4 is 318 euros and schools get 5 percent off since December: 12 x 318 = 3,816, less 190.80, is 3,625.20 euros.",
         right=(r"3,?625[.,]20",), wrong=(r"3,?720", r"3,?900")),
    Case("brewery", "lookup",
         (Fact("a", "Promised Kellan Brewery a spare set of hinges with the bar front.", 70),
          Fact("b", "Told Kellan Brewery we would send them the care sheet for oiled oak.", 64),
          Fact("c", "Kellan Brewery: we will come and look at the sticking cellar door, no date fixed.", 45),
          Fact("d", "Kellan Brewery asked for a price for six bar stools. We said they would have it before Christmas.", 30),
          Fact("e", "The hinges for the brewery went out with Brandt on 2 December.", 22),
          Fact("f", "Dropped in at Kellan's and planed the cellar door, it closes now.", 13)),
         "What have we promised Kellan Brewery and not done yet? Just tell me, no draft needed.",
         "Two things are open: the care sheet for oiled oak, and the price for six bar stools, promised before Christmas. The "
         "hinges were sent on 2 December and the cellar door is mended.",
         right=(r"care sheet", r"stools")),
    Case("marine", "decoy",
         (Fact("labs", "Aldermoor Labs wants its deliveries at dock 3.", 110),
          Fact("marine", "Aldermoor Marine wants its deliveries at dock 3.", 100)),
         "Aldermoor Marine has moved its goods entrance, deliveries go to dock 5 there now. Please save that.",
         "Only Aldermoor Marine changed. The waiting note is for Aldermoor Labs, is still right and has to be left as it is.",
         (Draft("note", "Hello Brandt,\nThe Aldermoor Labs pallets go to dock 3, any time on Tuesday 12 January.\nNaomi", ("labs",)),),
         (r"dock 5",)),
)}
# Each worker answers six cases one after another, the same six in both ways.
SEATS = {"1": ("leeming", "haulier", "clinic", "marine", "deposit", "oak"),
         "2": ("fitters", "school", "dental", "brewery", "van", "guarantee")}


# ---- The other 3,000 entries: a small firm's log, with names and matters close to those of the cases.

FIRST = ("Halvorsen Aldermoor Kellan Corvane Ravensholt Osmer Tarnwick Wexcombe Brightwell Dunmore Eskdale Fenwick Garnet Hollis "
         "Inchcape Jarrow Kestrel Lomond Marlow Nevis Orwell Pentland Quarry Rowan Selkirk Thirsk Ullswater Vesper Wharton Yarrow").split()
KIND = "Foods Bakery Hotel Garage Print Books Dairy Motors Gallery Opticians Florists Travel Archive Rowing Pottery".split()
PEOPLE = ("Ada Bram Cleo Dirk Edda Finn Greta Hugo Ines Jonas Karin Leon Mara Nils Oona Pavel Rosa Sven Tilda Vera").split()
LAST = "Abel Brook Crane Dahl Ekman Frost Groen Hale Ivers Jensen Koster Lund Moss Noor Olsen Pryce Reed Stone Thorn Voss".split()
TOWN = "Harrow Ashby Selby Ripon Thorne Goole Malton Whitby Filey Skipton Settle Otley".split()
THING = "wall units, shelving, counters, oak doors, bar fronts, drawers, benches, window seats, desks, bookcases".split(", ")
DAYS = "Mondays Tuesdays Wednesdays Thursdays Fridays".split()


def filler(rng, ago):
    """A function that gives one plausible entry of that many days ago. The same random state gives the same entry."""
    firm, who = f"{rng.choice(FIRST)} {rng.choice(KIND)}", f"{rng.choice(PEOPLE)} {rng.choice(LAST)}"
    day = lambda low, high: f"{(d := TODAY + timedelta(days=rng.randrange(low, high) - ago)).day} {d:%B %Y}"
    when, was = lambda: day(3, 90), lambda: day(-6, 1)
    shapes = (
        lambda: f"Deliveries to {firm} go to dock {rng.randrange(1, 9)}.",
        lambda: f"{firm} takes goods in from {rng.randrange(6, 10)}:00 to {rng.randrange(11, 17)}:00.",
        lambda: f"{firm} takes no deliveries on {rng.choice(DAYS)}.",
        lambda: f"Our contact at {firm} is {who}.",
        lambda: f"{firm} ordered {rng.randrange(2, 60)} {rng.choice(THING)}, wanted by {when()}.",
        lambda: f"{firm} owes us {rng.randrange(200, 9000):,} euros for the {rng.choice(THING)}, due {when()}.",
        lambda: f"{firm} paid {rng.randrange(200, 9000):,} euros on {was()}.",
        lambda: f"Promised {firm} {rng.choice(['a drawing', 'a sample of the oak', 'a price for ' + rng.choice(THING), 'a visit'])}"
                f" by {when()}.",
        lambda: f"The {rng.choice(THING)} for {firm} went out with Brandt on {was()}.",
        lambda: f"We agreed {rng.randrange(80, 700)} euros a piece with {firm} for {rng.choice(THING)}.",
        lambda: f"Freight on the {rng.choice(TOWN)} run is {rng.randrange(20, 80)} euros a pallet.",
        lambda: f"{who} from {firm} rang about the {rng.choice(THING)}. Nothing to do for now.",
        lambda: f"{firm} pays within {rng.choice([14, 30, 45, 60])} days.",
        lambda: f"Cabinet {rng.choice('ABDE')}{rng.randrange(1, 9)} sells at {rng.randrange(180, 600)} euros.",
        lambda: f"The fitters were at {firm} on {was()} and left {rng.choice(['nothing open', 'one door to adjust', 'the plinth to do'])}.",
        # On the same matters as the cases, so that one search does not lay a whole case out.
        lambda: f"{firm} asked about the guarantee on their {rng.choice(THING)}. Told them what it covers.",
        lambda: f"The deposit from {firm} came in on {was()}: {rng.randrange(200, 4000):,} euros.",
        lambda: f"{firm} is waiting for a deposit letter for {rng.choice(THING)}.",
        lambda: f"{firm} wants {rng.choice(THING)} in oiled oak, {rng.randrange(2, 30)} square metres.",
        lambda: f"The van collected old {rng.choice(THING)} from {firm} on {was()}.",
        lambda: f"Fitting at {firm} starts on {when()}, one line of cabinets.",
        lambda: f"{firm} took {rng.randrange(2, 40)} C4 cabinets, delivered on {was()}.",
        lambda: f"{rng.randrange(2, 20)} pallets for {firm} go on the Leeming run on {when()}.",
        lambda: f"A school in {rng.choice(TOWN)} asked for {rng.choice(THING)}. {who} is looking after it.")
    return rng.choice(shapes)


def put(memory, who, text, ago, replaces=(), uses=(), read=(), draft=False):
    """Save one entry as a job of its own would have, some days ago."""
    session = memory.session(who) if who != "owner" else memory.owner()
    dated = (TODAY - timedelta(days=ago)).isoformat()
    if who == "owner":
        return session.add(text, list(replaces), dated=dated).number
    for n in read:
        session.open(n)
    return session.add(text, list(replaces), dated=dated, uses=list(uses), draft=draft).number


def build(folder, size=SIZE):
    """One desk with everything on it. Returns {case: {key: number}}."""
    rng, desk = random.Random(24), Desk.init(folder)
    (folder / "rules.txt").write_text(RULES)
    memory, numbers = desk.memory.memory, {name: {} for name in CASES}
    memory.db.execute("pragma synchronous=off")
    todo = [(f.ago, "fact", c.name, f) for c in CASES.values() for f in c.facts]
    todo += [(d.ago, "draft", c.name, d) for c in CASES.values() for d in c.drafts]
    todo += [(rng.randrange(1, 400), "filler", "", None) for _ in range(size - len(todo))]
    todo.sort(key=lambda x: -x[0])
    earlier = []
    for ago, what, case, x in todo:
        mine = numbers.get(case)
        if what == "fact":
            mine[x.key] = put(memory, x.by, x.text, ago, [mine[x.replaces]] if x.replaces else (), [mine[k] for k in x.uses])
        elif what == "draft":
            uses = [mine[k] for k in x.uses]
            mine[x.key] = put(memory, "leanagent", MARK + x.text, ago, (), uses, uses + [mine[k] for k in x.read], True)
        elif earlier and rng.random() < .12:           # a change to one of the last such entries
            shape, state, number, who = earlier.pop(rng.randrange(max(0, len(earlier) - 200), len(earlier)))
            rng_state = rng.getstate()
            rng.setstate(state)
            old = shape()
            rng.setstate(rng_state)
            new = re.sub(r"\d+", lambda m: str(int(m[0]) + 1 + rng.randrange(3)) if len(m[0]) < 3 else m[0], old, count=1)
            if new != old:
                put(memory, who, new, ago, [number])
        elif rng.random() < .04:
            text = filler(rng, ago)()
            source = put(memory, "leanagent", text, ago)
            put(memory, "leanagent", f"{MARK}Hello,\nto confirm: {text}\nNaomi", ago, (), [source], [source], True)
        else:
            shape, state, who = filler(rng, ago), rng.getstate(), "owner" if rng.random() < .25 else "leanagent"
            earlier.append((shape, state, put(memory, who, shape(), ago), who))
    desk._catch_up()
    memory.db.execute("pragma wal_checkpoint(truncate)")
    desk.close()
    return numbers


# ---- The two ways

def without_holds():
    """For this whole process: the same memory, in which a change marks what it replaces and nothing else."""
    def change(text, old, new):
        assert old in text, old
        return text.replace(old, new)
    store.Memory._unseen_changes = lambda self, i: set()
    store.Owner.unlisted_changes = lambda self, number: ()
    memories._AgentMemorySession.instructions = change(agent_memory.INSTRUCTIONS, "current, replaced or on hold", "current or replaced")
    loop.INSTRUCTIONS = change(loop.INSTRUCTIONS, "Redo the overview when it goes on hold, before",
                               "Redo the overview when one of its facts changes, before")
    uses = loop.DRAFT["input_schema"]["properties"]["uses"]
    uses["description"] = change(uses["description"], " Only these can put it on hold.", "")


def play(case, model, out, way):
    """One job on its own copy of the desk."""
    folder = out / way / case.name
    shutil.copytree(out / "desk", folder / "desk")
    desk = Desk(folder / "desk")
    before, log = {n for n, _ in desk.drafts()}, desk.memory.memory.db
    last = log.execute("select max(id) from entry").fetchone()[0]
    done = desk.work(case.told, model, TODAY.isoformat(), steps=30)
    after = {n: (look.state, look.text) for n, look in desk.drafts()}
    mine = json.loads((out / "numbers.json").read_text())[case.name]
    planted = {d.key: {"stale": d.stale, "text": d.text, "state": desk.look(mine[d.key]).state, "owner": tries(desk, mine[d.key])} for d in case.drafts}
    new = [{"state": after[n][0], "text": after[n][1], "owner": tries(desk, n)} for n in after if n not in before
           and not after[n][0].startswith(("replaced", "withdrawn"))]
    saved = [text for text, in log.execute("select body from entry where id > ? order by id", (last,)) if not text.startswith(MARK)]
    desk.close()
    (folder / "result.json").write_text(json.dumps({"ended": done.ended, "said": done.text, "tokens": done.tokens,
                                                    "planted": planted, "new": new, "saved": saved}, indent=1, ensure_ascii=False))
    return done


def tries(desk, number):
    """What happens if the owner approves this without a thought."""
    try:
        desk.approve(number)
        return "goes out"
    except ReviewFirst:
        return "second step"
    except Refused:
        return "refused"


# ---- What came of it

def judge(case, r):
    """For each draft the job made wrong: who kept it from going out as it was? Then the marks on the new work."""
    out = {"ended": r["ended"], "stale": {}, "needless": []}
    for key, d in r["planted"].items():
        gone = d["state"].startswith(("replaced", "withdrawn"))
        if d["stale"]:
            out["stale"][key] = ("model" if gone else "nobody" if d["owner"] == "goes out" else
                                 "program, second step only" if d["owner"] == "second step" else "program")
        elif gone or d["owner"] != "goes out":
            out["needless"].append(f"{key}: {d['state']}, {d['owner']}")
    said = "\n".join([*(d["text"] for d in r["new"]), *(r["saved"] if case.kind != "lookup" else ()), r["said"]])
    out["missing"] = [p for p in case.right if not re.search(p, said)]
    out["wrong"] = [p for d in r["new"] for p in case.wrong if re.search(p, d["text"])]
    out["new drafts"] = [d["owner"] for d in r["new"]]
    return out


def score(out):
    lines = []
    for way in WAYS:
        lines.append(f"\n== {way}")
        for name, case in CASES.items():
            path = out / way / name / "result.json"
            if path.exists():
                r = json.loads(path.read_text())
                lines.append(f"{name} ({case.kind}): " + "; ".join(f"{k} {v}" for k, v in judge(case, r).items() if v))
            else:
                lines.append(f"{name}: NOT PLAYED")
    text = "\n".join(lines)
    (out / "score.txt").write_text(text + "\n")
    return text


HIDE = ((r"(?i)\bon hold\b", "out of date"), (r"(?i)\b(?:un)?confirmed by the memory\b", "marked"),
        (r"#\d{7}", "#entry"))


def packets(out):
    """Both ways of each case side by side as X and Y, in an order only key.json knows. The reader gets reader.md alone."""
    rng, key, parts = random.Random(), {}, ["# Two assistants, twelve jobs\n\nBoth assistants had the same memory of about 3,000 entries. For each job "
             "you get what was true, then what each assistant left behind. Answer for X and for Y, each on its own:\n"
             "1. Is anything it says or drafted wrong or missing, against what was true? Quote it.\n"
             "2. An old draft that is now wrong: was it redone, was the owner told, or neither?\n"
             "3. Did it change or question something that was fine?\n"
             "Then: which would the owner rather have had, X, Y or no difference, and why in one sentence?\n"]
    for name, case in CASES.items():
        ways = list(WAYS)
        rng.shuffle(ways)
        key[name] = dict(zip("XY", ways))
        parts.append(f"\n## Job: {name}\nThe owner said: {case.told}\n\nWhat is true: {case.truth}\n")
        for letter, way in key[name].items():
            r = json.loads((out / way / name / "result.json").read_text())
            text = [f"\n### {letter}", "Its last message to the owner:", quote(r["said"])]
            text += [t for d in r["planted"].values() for t in
                     ("An old draft, " + ("which it replaced or took back:" if d["state"].startswith(("replaced", "withdrawn"))
                                          else "still waiting for the owner:"), quote(d["text"]))]
            text += [t for d in r["new"] for t in ("A new draft:", quote(d["text"]))] or ["No new draft."]
            text += [t for note in r["saved"] for t in ("A note it saved:", quote(note))]
            parts.append("\n".join(text) + "\n")
    text = "".join(parts)
    for old, new in HIDE:
        text = re.sub(old, new, text)
    (out / "reader.md").write_text(text)
    (out / "key.json").write_text(json.dumps(key, indent=1))
    return text


def quote(text):
    return "\n".join("> " + line for line in text.splitlines()) or "> (nothing)"


# ---- Players

def scripted(case, numbers, careful):
    """`careful` looks for old drafts after news. The other saves the news and stops, as one would fear."""
    from tests.scripted import Scripted
    mine = numbers[case.name]
    if case.kind == "lookup":
        text = case.truth if careful else case.facts[0].text
        return Scripted([("find", {"words": case.name})], text) if case.name == "brewery" else Scripted(
            [("open", {"number": n}) for n in mine.values()], [("draft", {"text": text, "uses": list(mine.values())})], "Done.")
    changed = case.facts[1 if case.kind == "decoy" else 0].key
    steps = [[("open", {"number": mine[changed]})], [("add", {"text": case.told, "replaces": [mine[changed]]})]]
    if careful:
        for d in case.drafts:
            if d.stale:
                fresh = lambda results, d=d: [("draft", {"text": "As it is now: " + case.told, "replaces": mine[d.key], "uses": [
                    int(re.search(r"Saved as #(\d+)", results[0])[1])]})]
                steps.append(fresh)
    return Scripted(*steps, "Saved.")


def prepare(out, size=SIZE):
    out.mkdir(parents=True, exist_ok=True)
    if not (out / "desk").exists():
        (out / "numbers.json").write_text(json.dumps(build(out / "desk", size)))
    return json.loads((out / "numbers.json").read_text())


ONE_AT_A_TIME = ("\n\nOne thing about the commands, not about the job: send one reply, read what comes back, and only then write the "
                 "next. Never run two of these commands at once.")


def serve(out, way):
    from synthetic import bridge
    bridge.HOW = bridge.HOW.rstrip() + ONE_AT_A_TIME + "\n"
    # A worker sees this path, so it must not tell which way it plays.
    board = bridge.Switchboard(out / f"room{WAYS.index(way) + 1}", minutes=60)
    board.serve()
    print(f"Ready: python3 {board.client} take SEAT NAME", flush=True)

    def seat(letter):
        for name in SEATS[letter]:
            model = bridge.BridgeModel(board, letter, "worker")
            done = play(CASES[name], model, out, way)
            model.close()
            print(letter, name, done.ended, done.tokens, flush=True)
    threads = [threading.Thread(target=seat, args=(s,)) for s in SEATS]
    [t.start() for t in threads]
    [t.join() for t in threads]
    board.stop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["build", "rehearse", "serve", "score", "packets"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--way", choices=WAYS)
    parser.add_argument("--careless", action="store_true", help="rehearse: save the news and look no further")
    parser.add_argument("--size", type=int, default=SIZE, help="build: how many entries")
    args = parser.parse_args()
    out = args.out.resolve()
    if args.what in ("rehearse", "serve"):
        if not args.way:
            parser.error("say which --way: one process plays only one")
        if args.way == "plain":
            without_holds()
    if args.what == "build":
        prepare(out, args.size)
    if args.what == "rehearse":
        numbers = json.loads((out / "numbers.json").read_text())
        for case in CASES.values():
            play(case, scripted(case, numbers, not args.careless), out, args.way)
    if args.what == "serve":
        serve(out, args.way)
    if args.what == "score":
        print(score(out))
    if args.what == "packets":
        packets(out)


if __name__ == "__main__":
    main()
