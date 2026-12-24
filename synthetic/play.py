"""Play a world: one person, one desk, one day after another, and keep the record of each day.

Each world is played on a desk of its own, in FOLDER/NAME-MEMORY-REPEAT/. A day that was cut short
by the test itself (a seat nobody filled, a provider that failed) is not kept: the desk goes back
to how it was that morning, and the day is played again.
"""
import json
import shutil
from datetime import timedelta
from pathlib import Path

from leanagent.desk import Desk

from . import clock, person
from .standin import Scripted
from .versions import versions
from .worlds import Change, Staged, Tell


class Unfinished(Exception):
    """A day could not be played to the end, for a reason that says nothing about the assistant."""


def home(folder, world, memory, repeat):
    return Path(folder) / f"{world.name}-{memory}-{repeat}"


def days(home):
    """The record of every day played so far on this desk."""
    path = Path(home) / "days.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def play(world, memory, repeat, folder, models, upto=None, say=print):
    """Play the days of this world that have not been played yet, up to day `upto` (counted from
    1). `models` has a "person" and an "assistant". Returns the records of the days it played."""
    where = home(folder, world, memory, repeat)
    played = days(where)
    last = min(upto or len(world.sittings), len(world.sittings))
    new = []
    for n in range(len(played) + 1, last + 1):
        sitting, before = world.sittings[n - 1], where / "before"
        if where.exists() and n == 1:       # left by a first day that was cut short
            shutil.rmtree(where)
        if before.exists():                 # left by a later day that was cut short: go back to it
            shutil.rmtree(where / "desk")
            before.rename(where / "desk")
        if n == 1:
            where.mkdir(parents=True)
            Desk.init(where / "desk", memory).close()
            (where / "desk" / "rules.txt").write_text(world.rules, encoding="utf-8")
            keys = {}
        else:
            keys = json.loads((where / "keys.json").read_text(encoding="utf-8"))
        shutil.copytree(where / "desk", before)
        desk = Desk(where / "desk")
        try:
            record = _day(world, n, sitting, desk, keys, played + new, models)
        finally:
            desk.close()
        failed = [record["ended"], *(str(a.get("ended", "")) for a in record["actions"])]
        if failed := [why for why in failed if why.startswith("failed")]:
            raise Unfinished(f"{where.name}, day {n}: {'; '.join(failed)}")
        shutil.rmtree(before)
        (where / "keys.json").write_text(json.dumps(keys), encoding="utf-8")
        with open(where / "days.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        new.append(record)
        say(f"{where.name} · day {n} · {record['ended']} · "
            f"{sum(a['tool'] == 'ask' for a in record['actions'])} requests", flush=True)
    return new


def _day(world, n, sitting, desk, keys, earlier, models):
    today = sitting.day.isoformat()
    for step in sitting.before:
        then = sitting.day - timedelta(step.days_ago)
        with clock.on(then):
            match step:
                case Tell(key, text):
                    keys[key], _ = person.tell(desk, text)
                case Change(key, text):
                    keys[key], _ = person.tell(desk, text, keys[key])
                case Staged(job, steps):
                    done = desk.work(job, Scripted(*steps(keys, person.plain(desk))), today=then.isoformat())
                    if done.ended != "done":
                        raise Unfinished(f"The staged job {done.ended}.")
    so_far = diary(earlier) or ("It is in today's notes." if sitting.before else "Nothing yet.")
    brief = (f"WHO YOU ARE\n{world.person}\n\nWHAT HAS HAPPENED SO FAR\n{so_far}\n\n"
             f"TODAY\n{sitting.brief}\nYou have time for at most {sitting.asks} "
             f"request{'s' * (sitting.asks != 1)} to the assistant today.")
    side = person.Side(desk, models["assistant"], today, sitting.asks)
    with clock.on(sitting.day):
        ended, said = person.sit(models["person"], brief, side)
    numbers = [number for number, _ in desk.drafts()]
    return {"world": world.name, "day": n, "date": today, "ended": ended, "said": said,
            "person": models["person"].name, "assistant": models["assistant"].name, "code": versions(),
            "end": side.ended, "actions": side.actions, "listing": person.listing(desk),
            "asked": [q.number for q, _ in desk.questions()], "page": desk.memory.page(today),
            "open": [number for number in numbers if person.stands(desk, number)
                     and not (desk.folder / "approved" / f"{number}.txt").exists()]}


def diary(earlier):
    """What the person remembers of earlier days: what they asked, were told and approved."""
    lines = []
    for record in earlier:
        lines.append(f"On {record['date']}:")
        for a in record["actions"]:
            match a["tool"]:
                case "ask":
                    lines += [f"- You asked: {a['arguments'].get('text', '')}",
                              f"  The assistant answered: {_short(a['output'], 1500)}"]
                case "approve" if a.get("approved"):
                    lines.append(f"- You approved draft #{a['arguments'].get('number')}: {_short(a['text'], 160)}")
                case "approve":
                    lines.append(f"- You tried to approve draft #{a['arguments'].get('number')} and were told: "
                                 f"{_short(a['output'], 300)}")
                case "save_fact":
                    lines.append(f"- You saved a fact yourself: {a['arguments'].get('text', '')}")
                case "answer" if a.get("answered"):
                    lines.append(f"- Asked whether an entry of yours had changed, you answered "
                                 f"{a['arguments'].get('answer')}.")
                case "done" if a.get("settled"):
                    lines.append(f"- You took item #{a['arguments'].get('number')} off the page of open "
                                 f"items: {a['arguments'].get('what', '')}")
                case "drafts":
                    lines.append("- You looked at the drafts.")
        if record["end"]:
            lines.append(f"- You stopped for the day. Your note: {record['end']['notes']}")
    return "\n".join(lines)


def _short(text, most):
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most] + " ..."
