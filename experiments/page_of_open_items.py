"""What a page of open items does, with made-up data and scripted models. Free, about a minute:

    python -m experiments.page_of_open_items
"""
import tempfile
import time
from collections import Counter
from datetime import date, timedelta
from itertools import product
from pathlib import Path

from leanagent import Desk, Refused, ReviewFirst, page
from leanagent.memories import _AgentMemorySession
from tests.scripted import Scripted

OWED = [("Mei Tanaka", "2027-01-13", "The pricing proposal for Vireo 2."),
        ("Dara Okonkwo", "2027-01-15", "The reliability test plan."),
        ("Luis Ferreira", "2027-01-20", "The revised budget.")]


def desk():
    return Desk.init(Path(tempfile.mkdtemp()) / "desk")


def add(text, kind=None, who="", due="", **more):
    place = {"kind": kind, **({"who": who} if who else {}), **({"due": due} if due else {})}
    return "add", {"text": text, **({"page": place} if kind else {}), **more}


def do(d, *calls, today="2027-01-04", replies=None):
    """One job that makes these calls, all in one reply or as grouped. Returns (outcome, model)."""
    model = Scripted(*(replies or [list(calls)] if calls or replies else []), "Done.")
    return d.work("A job.", model, today=today), model


def numbers(d):
    return {item.who or item.text: item for item in d.memory.items()}


def search_against_page():
    print("\n1. What is overdue on 21 January, with three items owed and all late")
    d = desk()
    do(d, *(add(text, "owed", who, due, uses=[]) for who, due, text in OWED))
    for words in ("what is overdue", "what is still owed", "due"):
        _, model = do(d, ("find", {"words": words}), today="2027-01-21")
        print(f"   find {words!r}: {sum(who in model.results[0] for who, _, _ in OWED)} of 3")
    shown = d.memory.page("2027-01-21")
    print(f"   on the page and marked overdue: {shown.count('OVERDUE')} of 3")
    print("   " + shown.replace("\n", "\n   "))


def staying_current():
    print("\n2. Does it stay current? Mei delivers; how do the other two items stand after that?")
    for lists, together in product((True, False), (True, False)):
        d = desk()
        adds = [add(text, "owed", who, due, **({"uses": []} if lists else {})) for who, due, text in OWED]
        do(d, replies=[adds] if together else [[a] for a in adds])
        mei = numbers(d)["Mei Tanaka"].number
        do(d, add("Mei delivered the pricing proposal on 5 January.", "off", replaces=[mei], uses=[]))
        items = numbers(d)
        print(f"   saved {'with' if lists else 'without'} a list of sources, {'in one reply' if together else 'one by one':12}: "
              f"Mei gone: {'Mei Tanaka' not in items}, others wrongly on hold: {sum(i.held for i in items.values())} of 2")
    d = desk()
    do(d, add("The revised budget.", "owed", "Luis Ferreira", "2027-01-20", uses=[]))
    luis = numbers(d)["Luis Ferreira"].number
    _, model = do(d, add("The revised budget is now due on 27 January.", replaces=[luis]))
    print(f"   an item changed without saying whether it stays: {model.results[0][:82]}...")
    do(d, add("Luis says that he handed the budget in."))
    print(f"   delivery noted but not tied to the item: Luis still on the page: {'Luis Ferreira' in numbers(d)}")
    d.memory.tell("PAGE · owed · Felix Aurelio · by 2027-01-15\nThe test plan.")
    felix = numbers(d)["Felix Aurelio"].number
    _, model = do(d, add("Felix delivered.", "off", replaces=[felix]))
    print(f"   the assistant closes an item the owner typed: {model.results[0]}")


def policies():
    """What a job writes from the page alone. The page is all it saw, so what should count as read?"""
    print("\n3. A job writes one draft about Luis from the page, with 12 items on it. Then an item changes.")
    print("   Luis = what happens to the draft when Luis's date changes: 'went out' is a stale release")
    print("   others = when one of the 11 other items changes instead: anything but 'went out' is needless")

    def everything(session, calls):
        for number in list(session._shown):
            del session._shown[number]
            session.session.open(number)
    ours = _AgentMemorySession.rely
    people = ["Luis Ferreira", *(f"{n} Example" for n in
              "Ada Ben Cleo Dev Eli Fay Gus Hal Ivy Jon Kit".split())]
    try:
        for together in (False, True):
            print(f"   -- the 12 items were noted {'in one job' if together else 'in 12 separate jobs'}, each listing no sources")
            for name, rely in (("nothing", lambda s, c: None), ("everything on it", everything),
                               ("listed or person named", ours)):
                _AgentMemorySession.rely = rely
                for listed in ("lists Luis's item", "gives no list", "lists nothing"):
                    results = [_after(changed, people, listed, together) for changed in people]
                    others = Counter(results[1:])
                    print(f"   counts as read: {name:22} draft {listed:18} Luis: {results[0]:9} others: "
                          + ", ".join(f"{n} {what}" for what, n in others.items()))
    finally:
        _AgentMemorySession.rely = ours


def _after(changed, people, listed, together):
    d = desk()
    notes = [add(f"Report {i}.", "owed", who, "2027-01-20", uses=[]) for i, who in enumerate(people)]
    for job in [notes] if together else [[note] for note in notes]:
        do(d, *job)
    items = numbers(d)
    uses = {"lists Luis's item": {"uses": [items["Luis Ferreira"].number]}, "lists nothing": {"uses": []}}
    out, _ = do(d, ("draft", {"text": "Luis, report 0 is due on 20 January.", **uses.get(listed, {})}))
    do(d, add("Report.", "owed", changed, "2027-01-27", replaces=[items[changed].number], uses=[]))
    try:
        d.approve(out.drafts[0])
        return "went out"
    except ReviewFirst:
        return "warned"
    except Refused:
        return "held"


def length():
    print("\n4. How long it gets. 4 characters taken as a token; a job taken as 14 requests")
    start = date(2027, 1, 21)
    for count in (3, 10, 25, 50, 100, 200):
        items = [page.Item(1_000_000 + i, "owed", f"Person {i}", start + timedelta(days=i % 40 - 8),
                           "The quarterly report on the calibration work in the northern region.")
                 for i in range(count)]
        whole, _ = page.render(items, start.isoformat(), most=10**9)
        text, shown = page.render(items, start.isoformat())
        late = sum(i.due < start for i in items)
        print(f"   {count:3} items: {len(whole) // 4:5} tokens uncut, {len(whole) // 4 * 14:6} over a job; "
              f"with the cap {len(text) // 4:4}, {len(shown):3} shown, overdue shown {sum(i.due < start for i in shown)} of {late}")
    print("   Time to work the page out, with closed items still in the log:")
    for closed in (100, 1000):
        d = desk()
        owner = d.memory.memory.owner()
        with d.memory.memory._tx():
            for i in range(closed):
                n = owner.add(f"PAGE · owed · Person {i} · by 2027-01-13\nReport {i}.").number
                if i >= 20:
                    owner.add(f"Person {i} delivered report {i}.", replaces=[n])
        before = time.perf_counter()
        d.memory.page("2027-01-21")
        print(f"   {closed:5} ever, 20 still open: {(time.perf_counter() - before) * 1000:.0f} ms")


def private():
    print("\n5. Private items")
    d = desk()
    m = d.memory.memory
    m.owner().allow("leanagent", ["leadership"])
    m.owner().add("PAGE · to decide · Naomi\nWhether to sell calibration to Halden Group.", labels=["leadership"])
    do(d, add("The revised budget.", "owed", "Luis Ferreira", "2027-01-20", uses=[]))
    out, model = do(d, ("draft", {"text": "Staff note: good morning."}))
    print(f"   limited by the owner: Halden in what the model was sent: {'Halden' in str(model.requests)}; "
          f"an unrelated draft is limited: {bool(d.look(out.drafts[0]).labels)}")
    do(d, replies=[[("find", {"words": "Halden"})], [add("Price for calibration.", "owed", "Luis Ferreira", uses=[])]])
    print(f"   saved by a job that had read the limited entry: on the page: "
          f"{'Price for calibration' in d.memory.page('2027-01-21')}")
    do(d, add("Whether to sell calibration to Halden Group.", "to decide", "Naomi", uses=[]))
    _, model = do(d)
    print(f"   the assistant itself puts something private on the page: in every later job: "
          f"{'Halden' in str(model.requests)}")


if __name__ == "__main__":
    for part in (search_against_page, staying_current, policies, length, private):
        part()
