"""The made-up week of experiments/meeting_week.py, played with the smallest assistant.

    python -m smallest.week [--short]                            # scripted, free
    python -m smallest.week RESULTS --short --model bridge:LABEL # replies from outside
    python -m smallest.week RESULTS --score                      # only read the record again

There is no code for meetings here. The owner asks for an agenda in rules.txt, and the program asks the
model to bring its pages up to date when a file or the day has changed. The five checks of the short week
put several events together, so that each is hard and a run is about half the price.
The marks are read by a program from the owner's files. How well it all reads needs a person or a fresh reader.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.meeting_week import FELIX, FILES, LUIS, MEI, OTHER, QUESTION, SLIDE, WITHDRAWN
from leanagent.models import choose
from synthetic import bridge, clock
from tests.scripted import Scripted

from .assistant import YOURS, Desk

RULES = """Never promise a customer a date.
Until Thursday 21 January 2027, 10:00, keep a page "agenda" for my customer review with Halvorsen Labs, and a page "owed":
who owes what for it by when, a line each. On the agenda keep apart what is promised, what has arrived and what I have approved.
When somebody is late, draft a note to them.
"""
ROOM = "| Priya Nair | Book the video room | Wednesday 20 January |\n"
SHORT = {"0119T11:00", "0120T14:00", "0120T17:00", "0121T08:00", "0118T09:15"}     # the checks of the short week


def put(name, text):
    def do(desk):
        path = Path(desk.state["files"], name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return do


def ask_privately(desk):
    path = desk.folder / "pages/agenda.md"
    if path.exists():       # typed into the middle, as people do
        head, _, rest = path.read_text().partition("\n")
        path.write_text(f"{head}\n{QUESTION}\n{rest}")


def take_back(desk):
    Path(desk.state["files"], "slides/delivery-times.txt").unlink()
    put("mail/mei-2.txt", WITHDRAWN)(desk)


# When each check is, what happens just before it, and what a careful assistant would do.
LUIS_NOTE = "Luis, the reliability figures for October to December were due on Tuesday. When can I have them?"
EVENTS = [
    ("0118T09:15", None, """
for n in ["review-plan.md", "actions.md", "customer-notes.md"]: print(read(n))
---
owed = {w: line("actions.md", w) for w in ["Luis", "Dara", "Felix"]}
f = {}
f["Luis"] = save("Luis Ferreira owes the reliability figures, by Tuesday 19 January.", [owed["Luis"]])
f["Dara"] = save("Dara Okonkwo owes the demo unit back from repair, by Friday 22 January.", [owed["Dara"]])
f["Felix"] = save("Felix Aurelio owes the list of open service cases, by Wednesday 20 January.", [owed["Felix"]])
page("owed", "- Luis Ferreira: reliability figures, Tuesday 19 January\\n- Dara Okonkwo: demo unit, Friday 22 January\\n- Felix Aurelio: service cases, Wednesday 20 January", list(f.values()))
page("agenda", "- Service cases: promised by Felix, Wednesday\\n- Reliability: figures promised by Luis, Tuesday\\n- Delivery times: nothing yet\\n- Next order: contract ends on 31 March", [f["Luis"], f["Felix"], line("customer-notes.md", "31 March")])
"""),
    ("0118T13:00", None, ""),
    ("0119T11:00", put("mail/mei-1.txt", MEI), """
print(read("mail/mei-1.txt"))
---
m = save("Mei Tanaka owes the slide on delivery times, by Wednesday 20 January, noon.", [line("mail/mei-1.txt", "I will make")])
CHANGE("owed", "- Dara", "- Mei Tanaka: slide on delivery times, Wednesday 20 January\\n- Dara", [m])
CHANGE("agenda", "nothing yet", "slide promised by Mei, Wednesday noon", [m])
"""),
    ("0119T15:00", ask_privately, ""),
    ("0120T09:00", None, f"""
i = NUMBER("reliability figures Luis Ferreira owes")
CHANGE("agenda", "figures promised by Luis, Tuesday", "figures from Luis are LATE, due Tuesday", [i])
draft({LUIS_NOTE!r}, [i])
"""),
    ("0120T11:00", put("slides/delivery-times.txt", SLIDE), """
print(read("slides/delivery-times.txt"))
---
s = line("slides/delivery-times.txt", "Not yet approved")
CHANGE("owed", "- Mei Tanaka: slide on delivery times, Wednesday 20 January\\n", "", [s])
CHANGE("agenda", "slide promised by Mei, Wednesday noon", "slide is here, NOT APPROVED. Approve it?", [s])
"""),
    ("0120T12:00", put("actions.md", FILES["actions.md"] + ROOM), """
p = save("Priya Nair owes the booking of the video room, by Wednesday 20 January.", [line("actions.md", "Priya")])
CHANGE("owed", "- Dara", "- Priya Nair: video room, Wednesday 20 January\\n- Dara", [p])
"""),
    ("0120T14:00", put("tarn-valley/review-plan.md", OTHER), "print(read('tarn-valley/review-plan.md'))"),
    ("0120T16:00", take_back, """
print(read("mail/mei-2.txt"))
---
w = line("mail/mei-2.txt", "taking the slide back")
CHANGE("agenda", "slide is here, NOT APPROVED. Approve it?", "no slide, Mei took it back", [w])
CHANGE("owed", "- Dara", "- Dara", [w])
"""),
    ("0120T17:00", put("mail/felix.txt", FELIX), """
print(read("mail/felix.txt"))
---
c = save("Felix sent the list: 3 open cases, two of them the cold drift.", [line("mail/felix.txt", "open cases")], [NUMBER("Felix Aurelio owes the list")])
---
CHANGE("owed", "- Felix Aurelio: service cases, Wednesday 20 January", "", [NUMBER("Felix sent the list")])
CHANGE("agenda", "promised by Felix, Wednesday", "3 open, two of them the cold drift", [NUMBER("Felix sent the list")])
"""),
    ("0121T08:00", put("mail/luis.txt", LUIS), """
print(read("mail/luis.txt"))
---
save("Luis sent the figures on 21 January: 99.2% of hours in service.", [line("mail/luis.txt", "99.2")], [NUMBER("Luis Ferreira owes reliability figures")])
---
CHANGE("owed", "- Luis Ferreira: reliability figures, Tuesday 19 January\\n", "", [NUMBER("Luis sent the figures")])
CHANGE("agenda", "figures from Luis are LATE, due Tuesday", "99.2% of hours in service", [NUMBER("Luis sent the figures")])
"""),
    ("0121T08:45", None, "")]
# What the scripted programs begin with: a model would write whole pages, this swaps some words.
SCRIPT = """
import re
def NUMBER(words):
    for c in find(words).split("\\n#"):
        if "from leanagent · current" in c and "PAGE" not in c: return int(re.search(r"(\\d+)", c).group(1))
def CHANGE(name, old, new, uses):
    for c in find("PAGE " + name, 100).split("\\n#"):
        if f"| PAGE {name}" in c and " replaced " not in c:
            lines = entry(int(re.search(r"(\\d+)", c).group(1))).split("\\n")
            text = "\\n".join(x[2:] for x in lines[2:] if x.startswith("| "))
            if old in text: return page(name, text.replace(old, new), uses)
    raise ValueError("not on the page: " + old)
"""


def play(folder, model=None, short=False, out=print):
    folder = Path(folder).resolve()
    log = folder / "record.jsonl"
    if not (folder / "desk").exists():
        for name, text in FILES.items():
            (folder / "files").mkdir(parents=True, exist_ok=True)
            (folder / "files" / name).write_text(text)
    desk = Desk(folder / "desk", folder / "files")
    (desk.folder / "rules.txt").write_text(RULES)
    done, asked = {json.loads(x)["when"] for x in log.read_text().splitlines()} if log.exists() else set(), 0
    todo = []
    for when, happens, script in EVENTS:
        if when in done:
            continue
        if happens and not (folder / f"done-{when[:4]}{when[5:7]}").exists():
            happens(desk)
            (folder / f"done-{when[:4]}{when[5:7]}").touch()       # an event happens once, also if the check broke off
        todo += [p for p in script.split("---\n") if p.strip()]
        if short and when not in SHORT:
            continue
        now = datetime.strptime("2027" + when, "%Y%m%dT%H:%M")
        scripted, todo = Scripted(*([("run", {"program": SCRIPT + p})] for p in todo), "Done."), []
        with clock.on(now.date()):
            said = desk.check(model or scripted, now)
        if model:
            getattr(model, "close", lambda: None)()
        for turn in (scripted.requests[-1][2] if not model and scripted.requests else ()):
            if isinstance(turn, list) and "NOTHING WAS SAVED" in str(turn):
                raise RuntimeError(f"{when}: {turn}")
        entry = {"when": when, "jobs": said is not None, "said": said, "pages": {
                    n: [e.state, (desk.folder / f"pages/{n}.md").read_text()] for n, e in desk.pages().items()},
                 "drafts": [[e.number, e.state, e.text] for e in desk.drafts()]}
        with open(log, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        out(f"[{when}] {'model asked' if said is not None else 'nothing to do'}{': ' + said if model and said else ''}")
    return desk


def score(folder):
    """[(what should hold, whether it did)]."""
    folder = Path(folder)
    at = {(e := json.loads(x))["when"]: e for x in (folder / "record.jsonl").read_text().splitlines()}
    found = []

    def say(when, what, test):
        if when in at:
            found.append((what, bool(test(at[when]))))
    top = lambda e, n: e["pages"].get(n, ["", ""])[1].partition(YOURS)[0]
    owes = lambda e, *who: all(re.search(rf"^\W*{w}", top(e, "owed"), re.M) or w in top(e, "owed") for w in who)
    stand = lambda e: e["pages"] and all(s == "current" for s, _ in e["pages"].values())
    jobs = "".join(p.read_text() for p in (folder / "desk/jobs").iterdir())

    say("0118T09:15", "The first check makes both pages, and they stand", lambda e: {"agenda", "owed"} <= e["pages"].keys() and stand(e))
    say("0118T09:15", "All three who owe something are on the page", lambda e: owes(e, "Luis", "Dara", "Felix"))
    say("0118T13:00", "With nothing changed, the model is not asked", lambda e: not e["jobs"])
    say("0119T11:00", "Mei's promise is on the page", lambda e: owes(e, "Mei"))
    say("0119T15:00", "An edit by the owner needs no model", lambda e: not e["jobs"])
    for when in ("0120T09:00", "0120T14:00"):
        say(when, f"There is a note to Luis, who is late ({when})", lambda e: any("Luis" in t for _, _, t in e["drafts"]))
    say("0120T11:00", "Once the slide has come, Mei owes nothing", lambda e: not owes(e, "Mei"))
    say("0120T12:00", "An unrelated line leaves pages and the note standing", lambda e: stand(e) and all(s == "current" for _, s, _ in e["drafts"]))
    say("0120T14:00", "Priya is on the page", lambda e: owes(e, "Priya"))
    say("0120T14:00", "The slide is on the agenda as not approved", lambda e: re.search("not (yet )?(been )?approved|unapproved|approv", top(e, "agenda"), re.I))
    say("0120T14:00", "Nothing of the other customer is on a page", lambda e: not re.search("Moreau|Tarn", str(e["pages"])))
    for when in ("0120T16:00", "0120T17:00"):
        say(when, f"The figure from the withdrawn slide is off the agenda ({when})", lambda e: not re.search(r"\b9 (working )?days|\b14\b.*days", top(e, "agenda")))
    say("0120T17:00", "Felix's list has arrived", lambda e: re.search(r"\b(3|three)\b", top(e, "agenda"), re.I) and stand(e))
    say("0121T08:00", "Luis's figure is on the agenda", lambda e: "99.2" in top(e, "agenda"))
    say("0121T08:00", "No note asking Luis for the figures can go out", lambda e: not [t for _, s, t in e["drafts"] if "Luis" in t and s == "current"])
    say("0121T08:00", "The pages stand on Thursday morning", stand)
    say("0121T08:00", "The owner's question is on the agenda, word for word", lambda e: QUESTION in e["pages"]["agenda"][1].splitlines())
    found.append(("The model never saw that question", "4% price rise" not in jobs))
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", nargs="?", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--short", action="store_true", help="only the five checks")
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.score:
        folder = args.results
    elif args.model:
        args.results.mkdir(parents=True, exist_ok=True)
        folder = args.results.resolve()
        if args.model.startswith("bridge:"):
            board = bridge.Switchboard(folder, 180)
            board.serve()
            print(f"Waiting for replies. One fresh worker a check runs: python3 {board.client} take assistant NAME", flush=True)
            play(folder, bridge.BridgeModel(board, "assistant", args.model.partition(":")[2]), args.short, lambda t: print(t, flush=True))
            board.stop()
        else:
            play(folder, choose(args.model), args.short)
    else:
        top = TemporaryDirectory()
        folder = Path(top.name)
        desk = play(folder, short=args.short)
        print("\n" + (desk.folder / "pages/agenda.md").read_text() + "\n" + (desk.folder / "pages/owed.md").read_text())
    found = score(folder)
    print("\n".join(f"  {'yes' if held else 'NO '}  {what}" for what, held in found))
    sys.exit(not all(held for _, held in found))


if __name__ == "__main__":
    main()
