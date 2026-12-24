"""Made-up deliveries, and a scripted stand-in for the model. It reads the real memory and saves
real drafts, but it knows only the three drafts below and cannot think."""
import re

from leanagent import Desk
from leanagent.models import Call, Reply

from ..screen import Screen

RULES = "Never promise a delivery date."
ORDER = "Harbor Bakery order: 6 pallets of flour, to the back door on Mill Lane."
PRICE = "Delivery price for Harbor Bakery: $45 a pallet."
HOURS = "Harbor Bakery takes deliveries from 6:00 to 10:00."
DAY = "Ellis Hardware moved its weekly delivery to Thursday."


def money(text):
    return float(re.search(r"\$\s*([\d,]+(?:\.\d+)?)", text)[1].replace(",", ""))


def pallets(text):
    return int(re.search(r"(\d+)\s+pallet", text)[1])


def shown(amount):
    return f"${amount:,.0f}" if amount == int(amount) else f"${amount:,.2f}"


def own_words(opened):
    """An entry as `open` shows it, without its heading and the entries around it."""
    lines = opened.split("\n\nAround it:")[0].split("\n")
    return "\n".join(line[2:] for line in lines if line.startswith("| "))


def quote(order, price, short):
    n, each = pallets(order), money(price)
    if short:
        return f"{n} pallets of flour, delivered: {shown(n * each)} ({shown(each)} a pallet). OK to go ahead?"
    return (f"Hello,\n\nDelivery of your {n} pallets of flour comes to {shown(n * each)}, at "
            f"{shown(each)} a pallet. Shall we go ahead?\n\nKind regards")


def driver(order, hours, short):
    first, last = re.findall(r"\d{1,2}:\d\d", hours)[:2]
    if short:
        return f"Bakery drop: {pallets(order)} pallets, back door, Mill Lane, {first} to {last}."
    return (f"Harbor Bakery: {pallets(order)} pallets of flour, to the back door on Mill Lane.\n"
            f"Get there between {first} and {last}.")


def confirm(day, short):
    [name] = re.findall(r"\b\w+day\b", day)[:1]
    if short:
        return f"Your weekly delivery is now on {name}."
    return f"Hello,\n\nWe have moved your weekly delivery to {name}, as you asked.\n\nKind regards"


# what to ask for: (words that mean it, searches for the facts, how many of them it lists, writer)
DRAFTS = {
    "quote": (r"quote|comes to \$|pallets of flour, delivered", ("Bakery order flour", "Bakery delivery price"), 2, quote),
    "note to the driver": (r"driver|Get there between|Bakery drop:", ("Bakery order flour", "Bakery takes deliveries"),
                           1, driver),
    "message to Ellis Hardware": (r"ellis|weekly delivery", ("Ellis Hardware weekly",), 1, confirm),
}
HELP = ("I am a scripted stand-in, not a real model. I can write a quote for Harbor Bakery, a note to "
        "the driver or a message to Ellis Hardware, make one shorter or longer, and look up a fact, such "
        "as the bakery's price.")


class StandIn:
    name = "scripted stand-in"

    def start(self, system, tools):
        return self

    def say(self, job):
        self.steps, self.asked = self._job(job), 0
        return self._reply(next(self.steps))

    def answer(self, results):
        return self._reply(self.steps.send([text for _, text in results]))

    def _reply(self, step):
        if isinstance(step, str):
            return Reply(step, (), "", 0, step)
        self.asked += 1
        return Reply("", tuple(Call(f"{self.asked}-{i}", *c) for i, c in enumerate(step)), "", 0,
                     [list(c) for c in step])

    def _job(self, job):
        """A real model reads the chat and decides what is meant. This only looks for a few words."""
        chat, _, new = job.rpartition("\n\nThe owner now says:\n")
        old, about, job = None, new, new
        change = re.search(r"\b(short|long)er\b", new)
        named = next((words for words, *_ in DRAFTS.values() if re.search(words, new, re.I)), None)
        if number := re.search(r"[Dd]raft #(\d+)", new):
            old = int(number[1])
        elif change:        # the last draft in the chat, or the last one of the kind that is named
            for number in reversed(re.findall(r"saved draft #(\d+)", chat)):
                [text] = yield [("open", {"number": int(number)})]
                text = own_words(text)
                if not named or re.search(named, text, re.I):
                    old = int(number)
                    break
        short = None
        if old:
            [about] = yield [("open", {"number": old})]
            about = own_words(about)
            short = change[1] == "short" if change else not re.search("Hello,|Get there", about)
        name = next((n for n, (words, *_) in DRAFTS.items() if re.search(words, about, re.I)), None)
        if name and (old or re.search(r"\b(write|draft|quote|note|message|send|tell|ask)\b", job, re.I)):
            yield from self._write(name, old, short)
        else:
            yield from self._look_up(job)

    def _find(self, *searches):
        """The words and number of the best current fact for each search, once it is opened."""
        found = yield [("find", {"words": words}) for words in searches]
        numbers = [next((int(n) for n, text in re.findall(
            r"^#(\d+) · .* · from \w+ · current\n\| (.*)", cards, re.M) if text != "DRAFT"
            and not text.startswith("DRAFT ")), None) for cards in found]
        if None in numbers:
            return []
        opened = yield [("open", {"number": n}) for n in numbers]
        return [(n, own_words(text))
                for n, text in zip(numbers, opened)]

    def _write(self, name, old, short):
        _, searches, listed, writer = DRAFTS[name]
        facts = yield from self._find(*searches)
        try:
            text = writer(*(text for _, text in facts), short)
        except (TypeError, ValueError):     # a fact is missing, or corrected to words it can't use
            yield (f"I could not write the {name}. A fact I need is missing, or says something a "
                   "scripted stand-in can't read. I saved nothing.")
            return
        draft = {"text": text, "uses": [n for n, _ in facts][:listed]}
        [answer] = yield [("draft", {**draft, "replaces": old} if old else draft)]
        yield (f"The {name} is {'done again' if old else 'ready'} for you to read. Nothing was sent."
               if answer.startswith("Draft") else answer)

    def _look_up(self, job):
        facts = (yield from self._find(job)) if re.search(r"\w", job) else []
        yield f"This is what I have saved:\n{facts[0][1]}" if facts else f"I found nothing on that. {HELP}"


def start(folder, background=True):
    """A desk with three drafts, and one fact that changed after they were written."""
    with_rules = Desk.init(folder)
    (with_rules.folder / "rules.txt").write_text(RULES)
    owner = with_rules.memory.memory.owner()
    _, _, hours, _ = [owner.add(text).number for text in (ORDER, PRICE, HOURS, DAY)]
    with_rules.close()
    screen = Screen(folder, StandIn, background=False)
    screen.say("Tell Ellis Hardware their delivery day has moved.")
    screen.say("Write a note to the driver about the Harbor Bakery drop.")
    screen.say("Write a quote for Harbor Bakery.")
    screen.correct(hours, "Harbor Bakery takes deliveries from 7:00 to 9:00.")
    screen.background = background
    return screen
