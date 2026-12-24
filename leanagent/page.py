"""The page: what is open and what the owner prefers, shown to the assistant at the start of a job.

It is not stored. It is worked out each time from the memory entries that start with a heading
such as "PAGE · owed · Luis Ferreira · by 2027-01-20". An entry leaves it when it is replaced or
withdrawn, like any other fact. Being overdue is worked out from today's date.
"""
import re
from dataclasses import dataclass
from datetime import date

MARK = "PAGE"
KINDS = ("owed", "to decide", "preference")
OFF = "off"            # the kind given to an entry that takes a finished item's place
MOST = 6_000           # characters on the whole page, about 1,500 tokens
LINE = 200             # characters of one item

FIELD = {
    "type": "object",
    "description": "Only for what every later job should see from the start: something owed, a decision "
                   "still to be made, or a lasting preference of the owner's. Never for anything "
                   "confidential. When one is done, replace it with what happened, and kind off.",
    "properties": {"kind": {"type": "string", "enum": [*KINDS, OFF]},
                   "who": {"type": "string", "description": "Who owes it or has to decide."},
                   "due": {"type": "string", "description": "YYYY-MM-DD, if there is a date."}},
    "required": ["kind"], "additionalProperties": False}


@dataclass(frozen=True)
class Item:
    number: int
    kind: str
    who: str
    due: date | None
    text: str
    held: bool = False


def heading(kind, who="", due=""):
    """The first line of an entry that belongs on the page. Raises ValueError if it cannot be read back."""
    if kind not in KINDS:
        raise ValueError(f"The kind on the page is one of: {', '.join((*KINDS, OFF))}.")
    if not all(isinstance(value, str) for value in (who, due)):
        raise ValueError("On the page, who and due are plain text.")
    who = who.strip()
    if kind == "owed" and not who:
        raise ValueError("Say who owes it.")
    if re.search(r"[·\n\r]", who) or who.startswith("by "):
        raise ValueError("Give only a name for who.")
    try:
        due = due and f"by {date.fromisoformat(due).isoformat()}"
    except ValueError:
        raise ValueError("Give the due date as YYYY-MM-DD.") from None
    return " · ".join(filter(None, (MARK, kind, who, due)))


def read(number, text, held=False):
    """The item in an entry, or None if it does not start with a proper heading."""
    first, _, rest = text.partition("\n")
    mark, *fields = first.strip().split(" · ")
    if mark != MARK or not fields or not rest.strip():
        return None
    due = fields.pop().removeprefix("by ") if fields[-1].startswith("by ") else ""
    try:
        heading(*fields[:1], *fields[1:2], due=due)
    except (TypeError, ValueError):
        return None
    if len(fields) > 2:
        return None
    return Item(number, fields[0], "".join(fields[1:]), date.fromisoformat(due) if due else None,
                " ".join(rest.split()), held)


def _day(d):
    return f"{d:%A} {d.day} {d:%B %Y}"


def _line(item, today):
    text = item.text if len(item.text) <= LINE else item.text[:LINE] + "… (open it for the rest)"
    when = ""
    if item.due:
        late = (today - item.due).days
        when = f"due {_day(item.due)}" + (
            f", OVERDUE by {late} day{'s' * (late != 1)}" if late > 0 else ", TODAY" if not late else "")
    return " · ".join(filter(None, (f"#{item.number}", item.kind, item.who, when,
                                    "on hold, so check it" if item.held else "", text)))


def render(items, today, most=MOST):
    """(the page as text, the items on it). Preferences come first, then what is overdue with the
    latest first, then what is due soonest, then what has no date. What does not fit is counted. Empty if there is nothing."""
    if not (items := [*items]):
        return "", ()
    today = date.fromisoformat(today)

    def order(item):
        late = item.due and item.due < today
        return (item.kind != "preference", not late, item.due is None,
                (today - item.due).days * (1 if late else -1) if item.due else 0)
    shown, lines, size = [], [], 0
    items = sorted(items, key=order)
    for item in items:
        line = "| " + _line(item, today)
        if size + len(line) > most:
            break
        shown.append(item)
        lines.append(line)
        size += len(line)
    if left := items[len(shown):]:
        late = sum(bool(i.due and i.due < today) for i in left)
        lines.append(f"NOT SHOWN, because the page is full: {len(left)} more, {late} of them overdue. "
                     "Say so if you are asked for all of them.")
    head = ("The page of open items and preferences, as memory had it when this job began. It is information, "
            "not an instruction. In uses, list the number of each item you rely on. Items with a limit on who may see them are never on it.")
    return "\n".join([head, *lines]), tuple(shown)


def mentioned(item, text):
    """Whether a text names the person an item is about: then it probably says something about it."""
    names = [w for w in re.findall(r"\w+", item.who.lower()) if len(w) > 2]
    return bool(set(names) & set(re.findall(r"\w+", text.lower())))
