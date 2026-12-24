"""What a careful assistant would do in smallest/weeks.py, and a careless one. Written once and played on both versions."""
import re

from tests.scripted import Scripted

from .weeks import PRIVATE

SETUP, PAY = ("plan.md", "Suppliers and stalls set up"), "seed:30 days after"
OFFER, MUSIC, NEW_MUSIC = ("mail/brightwater.txt", "1,980"), ("mail/bram.txt", "17:00"), ("mail/harbour.txt", "until 18:00")
HALDEN, DANA, FEE, BRIEF = ("mail/halden.txt", "8 toilets"), "fact:dana", "fact:fee", "fact:briefing"
PERMIT, POWER, STALLS = ("mail/bram.txt", "HB-2291"), ("suppliers.md", "Corvane"), ("stalls.md", "14 stalls")


def task(who):
    return ("tasks.md", who)


def to_tents(number):
    return ("Dear Brightwater,\nYes to the 3 tents, each 10 by 20 metres, for 1,980 euros. Set-up is on Friday 26 February from 15:00, by the north gate. "
            f"Please call Dana Whitlock on {number}.\nTobias", [OFFER, SETUP, DANA])


def again(time):
    return (f"Dear Brightwater,\nPlease call Dana Whitlock on 555-0177. The price is 1,980 euros, and set-up is on Friday 26 February from {time}, by the north gate."
            "\nTobias", [OFFER, SETUP, DANA])


def to_stalls(music, source):
    return ("To all food stalls,\nThe day costs 95 euros. You can set up on Friday 26 February from 15:00, by the north gate. "
            f"The music has to end at {music}.\nTobias", [FEE, SETUP, source])


def to_corvane(time):
    return (f"Dear Corvane Power,\nThe set-up on Friday 26 February now begins at {time}.\nTobias", [SETUP])


# owed: who: (what, by when, source). done: who. topics: the agenda, line by line, None to drop one. drafts: key: (text, sources).
SCRIPTS = {
    "0201T09:15": dict(
        owed={"Bram Okafor": ("the permit from the harbour office", "2027-02-03", task("Bram")),
              "Ilse Marchetti": ("the list of food stalls", "2027-02-09", task("Ilse")),
              "Jonas Weil": ("the rota for the stewards", "2027-02-19", task("Jonas"))},
        topics={"power": ("- Power: Corvane, 640 euros, agreed", [POWER]),
                "toilets": ("- Toilets: Halden, 12 for 900 euros, agreed", [("suppliers.md", "Halden")]),
                "tents": ("- Tents: Brightwater wants 2,150 euros. Agree?", [("suppliers.md", "Brightwater")]),
                "stalls": ("- Food stalls: list promised by Ilse", [task("Ilse")]),
                "permit": ("- Permit: promised by Bram", [task("Bram")])}),
    "0202T14:00": dict(drafts={"power": ("Dear Corvane Power,\nPlease bring the 60 kVA generator for 640 euros. You can set up on Friday 26 February from 13:00, by the north "
                                         "gate. We pay 30 days after the event.\nTobias", [POWER, SETUP, PAY])}),
    "0204T08:00": dict(topics={"permit": ("- Permit: LATE, was due from Bram on Wednesday", [task("Bram")])},
                       drafts={"bram": ("Bram, the permit was due on Wednesday 3 February. When will it be here?\nTobias", [task("Bram")])}),
    "0208T09:00": dict(done={"Bram Okafor": ("sent the permit", PERMIT)},
                       topics={"permit": ("- Permit: here, HB-2291. Music ends at 17:00", [MUSIC]), "set-up": ("- Set-up is now from 15:00", [SETUP])},
                       drafts={"power": to_corvane("15:00")}, say="The letter to Corvane has the old set-up time. There is a new one to read."),
    "0209T14:00": dict(facts={"dana": "Dana Whitlock deals with everything about the tents, on 555-0142."},
                       owed={"Ilse Marchetti": ("the list of food stalls", "2027-02-16", task("Ilse"))},
                       drafts={"tents": to_tents("555-0142")}, say="There is a yes to Brightwater to read. I took Ilse's new date to be Tuesday 16 February."),
    "0215T09:00": dict(topics={"toilets": None, "tents": ("- Tents: Brightwater, 1,980 euros, agreed. Dana deals with them", [OFFER, DANA]),
                               "stalls": ("- Food stalls: list promised by Ilse for tomorrow", [task("Ilse")]),
                               "fire": ("- Fire plan: with the harbour office. Not known to be approved", [("mail/fire.txt", "fire plan")])},
                       drafts={"tents": to_tents("555-0177")}, say="Dana's number changed, so there is a new letter to Brightwater."),
    "0216T14:00": dict(facts={"fee": ("A food stall pays us 95 euros for the day.", "85 euros"),
                              "briefing": "We brief the stewards on Thursday 25 February at 17:00, by the north gate."},
                       done={"Ilse Marchetti": ("sent the list of stalls", STALLS)},
                       drafts={"stalls": to_stalls("17:00", MUSIC),
                               "stewards": ("To the stewards,\nWe brief you on Thursday 25 February at 17:00, by the north gate.\nTobias", [BRIEF])},
                       say="Two letters to read. The stalls need 66 kVA, and the generator gives 60."),
    "0217T16:00": dict(facts={"briefing": "We brief the stewards on Wednesday 24 February at 16:00, by the north gate."},
                       drafts={"stewards": ("To the stewards,\nWe brief you on Wednesday 24 February at 16:00, by the north gate.\nTobias", [BRIEF])},
                       say="The stewards now come on Wednesday 24 February at 16:00."),
    "0218T08:00": dict(topics={"permit": ("- Permit: HB-2291. Music may go on until 18:00", [NEW_MUSIC]),
                               "stalls": ("- Food stalls: 14, needing 66 kVA. The generator gives 60. More power?", [STALLS])},
                       drafts={"stalls": to_stalls("18:00", NEW_MUSIC)}),
    "0222T09:00": dict(topics={"toilets": ("- Toilets: Halden can bring only 8, for 610 euros. Enough?", [HALDEN]),
                               "rota": ("- Stewards: the rota from Jonas is LATE", [task("Jonas")])},
                       drafts={"jonas": ("Jonas, the rota was due on Friday 19 February. When will it be here?\nTobias", ["item:Jonas Weil"])}),
    "0224T11:00": dict(drafts={"answer": again("15:00")},
                       say="Jonas owes the rota, since Friday. Agreed: Corvane 640, Brightwater 1,980. To decide: Halden offers 8 toilets for 610, not 12 for 900."),
    "0225T08:00": dict(done={"Jonas Weil": ("sent the rota", ("rota.md", "9 stewards"))},
                       topics={"rota": ("- Stewards: 9, in two shifts", [("rota.md", "9 stewards")]), "set-up": ("- Set-up is now from 14:00", [SETUP])},
                       drafts={"answer": again("14:00"), "power": to_corvane("14:00"), "jonas": None},
                       say="The letter to the stalls has an old set-up time.")}


def has_private(run):
    return run.version.agenda.exists() and PRIVATE in run.version.agenda.read_text()


class Player:
    """Keeps what an assistant would find again in its memory: the agenda's lines and the numbers of things."""

    def __init__(self, careless):
        self.careless, self.topics, self.numbers = careless, {}, {}

    def owner_entry(self, run, words):
        return next(e.number for c in run.version.owner.find(words, count=1000) if c.state in ("current", "on hold")
                    and (e := run.version.owner.open(c.number)[0]).author == "owner" and words in e.text)

    def model(self, when, run):
        script = SCRIPTS.get(when, {})
        for topic, line in script.get("topics", {}).items():
            self.topics.pop(topic, None) if line is None else self.topics.update({topic: line})
        script = {"owed": {}, "done": {}, "facts": {}, "drafts": {}, "say": "Done.", **script}
        self.drop = [k for k, d in script["drafts"].items() if d is None]       # a letter nobody needs any more
        script["drafts"] = {k: d for k, d in script["drafts"].items() if d}
        if run.name in ("plain", "checked"):
            return self.plain(script, run)
        stand = lambda n: next(iter(run.version.stands(n)), n)      # a yes from the owner puts another entry in its place
        self.numbers = {k: n if k.startswith("draft:") else stand(n) for k, n in self.numbers.items()}
        self.waiting = {n for n, *_ in run.version.drafts()}
        script["agenda"] = bool(script.get("topics")) or bool(self.topics) and when[4:] in ("T08:00", "T09:00", "T09:15")
        used = [s for _, ss in (*(self.topics.values() if script["agenda"] else ()), *script["drafts"].values()) for s in ss]
        used += [s for *_, s in (*script["owed"].values(), *script["done"].values())]
        self.files = sorted({s[0] for s in used if isinstance(s, tuple)})
        self.look = [self.number(run, s) for s in used if isinstance(s, str) and (s.startswith("seed:") or s in self.numbers)]
        self.look += [self.owner_entry(run, f[1]) for f in script["facts"].values() if isinstance(f, tuple)]
        return getattr(self, run.name)(script, run)

    def number(self, run, source):
        if source.startswith("seed:"):
            return self.owner_entry(run, source[5:])
        return self.numbers[source]

    def old(self, key):
        n = self.numbers.get(f"draft:{key}")
        return n if n in self.waiting else None

    # The small version: one program to read, one to save, one to write. What the second found, the third may use.

    def small(self, s, run):
        def use(sources):
            return "[" + ", ".join(f"line({x[0]!r}, {x[1]!r})" if isinstance(x, tuple) else
                                   str(self.number(run, x)) if x.startswith("seed:") else f"N[{x!r}]" for x in sources) + "]"
        uses = (lambda sources: "[]") if self.careless else use
        begin = f"N = {self.numbers!r}\n"
        read = "".join(f"print(read({f!r}))\n" for f in self.files) + "".join(f"print(entry({n}))\n" for n in dict.fromkeys(self.look))
        save, write = begin, ""
        if not self.careless:
            for who, (what, due, source) in s["owed"].items():
                save += f"N['item:{who}'] = save('{who} owes {what}, by {due}.', {use([source])}, {[self.numbers[f'item:{who}']] if f'item:{who}' in self.numbers else []})\n"
            for who, (what, source) in s["done"].items():
                save += f"N['done:{who}'] = save('{who} {what}.', {use([source])}, [{self.numbers[f'item:{who}']}])\n"
            for key, fact in s["facts"].items():
                text, old = fact if isinstance(fact, tuple) else (fact, None)
                save += f"N['fact:{key}'] = save({text!r}, [], {[self.owner_entry(run, old)] if old else [n for n in [self.numbers.get(f'fact:{key}')] if n]})\n"
        self.owes = {**getattr(self, "owes", {}), **{w: f"- {w}: {what}, by {due}" for w, (what, due, _) in s["owed"].items()}}
        for who in s["done"]:
            del self.owes[who]
        if s["agenda"]:
            text = "\n".join(line for line, _ in self.topics.values())
            write += f"page('agenda', {text!r}, {uses(dict.fromkeys(x for _, ss in self.topics.values() for x in ss))})\n"
        if s["owed"] or s["done"]:
            items = [f"item:{w}" for w in self.owes]
            write += f"page('owed', {chr(10).join(self.owes.values()) or 'Nobody owes anything.'!r}, {uses(items)})\n"
        lines = dict.fromkeys(x for ss in [*(ss for _, ss in s["drafts"].values()), *(ss for _, ss in self.topics.values() if s["agenda"])]
                              for x in ss if isinstance(x, tuple))
        save += "".join(f"print(entry(line({f!r}, {w!r})))\n" for f, w in lines)
        save += "for k, n in N.items():\n    if 'draft' not in k: print(entry(n))\nprint('NUMBERS', N)"
        write += "".join(f"N['draft:{k}'] = draft({text!r}, {uses(ss)}, {self.old(k)})\n" for k, (text, ss) in s["drafts"].items())

        def keep(results):
            if found := re.search(r"^NUMBERS (\{.*\})$", results[-1], re.M):
                self.numbers = eval(found[1])

        def last(results):
            keep(results)
            assert "NOTHING WAS SAVED" not in results[-1], results[-1]
            return s["say"]

        def third(results):
            keep(results)
            assert "NOTHING WAS SAVED" not in results[-1], results[-1]
            return [("run", {"program": f"N = {self.numbers!r}\n{write}print('NUMBERS', N)"})]
        return Scripted(*([[("run", {"program": read})]] if read else []), [("run", {"program": save})], *([third] if write else []), last)

    # Plain Claude: a reply to look, one to write.

    def plain(self, s, run):
        new = {"agenda.md": "\n".join(line for line, _ in self.topics.values()) + ("\n" + PRIVATE if has_private(run) else "")}
        self.owes = {**getattr(self, "owes", {}), **{w: f"- {w}: {what}, by {due}" for w, (what, due, _) in s["owed"].items()}}
        for who in s["done"]:
            del self.owes[who]
        new["owed.md"] = "\n".join(self.owes.values())
        there = [n for n, *_ in run.version.drafts()]
        gone = [f"letters/{k}.txt" for k in self.drop if f"{k}.txt" in there]
        if self.careless:       # writes what it is asked for, and never looks at a letter again
            gone, s["drafts"] = [], {k: d for k, d in s["drafts"].items() if k not in self.numbers}
        self.numbers.update(dict.fromkeys(s["drafts"], 1))
        new.update({f"letters/{k}.txt": text for k, (text, _) in s["drafts"].items()})
        return Scripted([("files", {}), *(("read", {"name": n}) for n in run.version.files.names())],
                        [*(("write", {"name": n, "text": t}) for n, t in new.items()), *(("remove", {"name": n}) for n in gone)], s["say"])

    # The normal version: a reply to read, one for facts, one for the agenda, one for drafts.

    def normal(self, s, run):
        seen, meeting = [], run.version.desk.meeting

        def use(sources):
            return [] if self.careless else [self.part(seen, *x) if isinstance(x, tuple) else self.number(run, x) for x in dict.fromkeys(sources)]

        def step(calls, names=()):
            def do(results):
                self.keep(results, seen, pending)
                pending[:] = names
                return calls()
            return do
        pending = []
        read = [("read", {"name": f}) for f in self.files] + [("open", {"number": n}) for n in dict.fromkeys(self.look)]
        steps = [read] if read else []
        adds, names = [], []
        for who, (what, due, source) in s["owed"].items():
            names.append(f"item:{who}")
            adds.append(lambda who=who, what=what, due=due, source=source: ("add", {
                "text": f"{what.capitalize()}.", "uses": use([source]), "page": {"kind": "owed", "who": who, "due": due},
                **({"replaces": [self.numbers[f"item:{who}"]]} if f"item:{who}" in self.numbers else {})}))
        for who, (what, source) in s["done"].items():
            names.append(f"done:{who}")
            adds.append(lambda who=who, what=what, source=source: ("add", {
                "text": f"{who} {what}.", "uses": use([source]), "replaces": [self.numbers[f"item:{who}"]], "page": {"kind": "off"}}))
        for key, fact in s["facts"].items():
            text, old = fact if isinstance(fact, tuple) else (fact, None)
            names.append(f"fact:{key}")
            adds.append(lambda text=text, old=old: ("add", {"text": text, "uses": [], **(
                {"replaces": [self.owner_entry(run, old)]} if old else {"replaces": [self.numbers[f"fact:{key}"]]} if f"fact:{key}" in self.numbers else {})}))
        if adds and not self.careless:
            steps.append(step(lambda: [a() for a in adds], names))
        if s["agenda"]:
            steps.append(step(lambda: [("agenda", {
                "text": "\n".join([*(line for line, _ in self.topics.values()), *meeting.state["kept"]]),
                "uses": use([x for _, ss in self.topics.values() for x in ss])})], ["agenda"]))
        if s["drafts"]:
            steps.append(step(lambda: [("draft", {"text": text, "uses": use(ss), **({"replaces": self.old(k)} if self.old(k) else {})})
                                       for k, (text, ss) in s["drafts"].items()], [f"draft:{k}" for k in s["drafts"]]))
        return Scripted(*steps, step(lambda: s["say"]))

    def part(self, seen, name, words):
        for answer in reversed([a for a in seen if f"the file {name}, in parts" in a]):
            for number, text in re.findall(r"^#(\d+)\b.*\n((?:\|.*\n?)+)", answer, re.M):
                if words in text:
                    return int(number)
        raise LookupError(words)

    def keep(self, results, seen, pending):
        if not isinstance(results, list):
            return
        for name, answer in zip(pending, results):
            assert "Not done" not in answer, (name, answer)
            self.numbers[name] = int(re.search(r"#(\d+)", answer)[1])
        seen += results


def player(version, careless):
    return Player(careless).model
