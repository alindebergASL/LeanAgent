"""Which sentences does a letter rest on? Code looks up each date, time, amount and address of a letter in the owner's files, and copies the sentence
that has it. No model takes part, so nothing here can be made up. But it finds a figure, not a truth: an old sentence matches an old letter."""
import re
from collections import Counter
from email.utils import parsedate
from functools import lru_cache

MONTHS = "january february march april may june july august september october november december".split()
_MONTH = "|".join(f"{m[:3]}(?:{m[3:]})?" for m in MONTHS).replace("sep(?:tember)?", "sept?(?:ember)?")
KINDS = [     # what is looked for, the most exact first. Each gives a key that is the same however it is written
    ("mail", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", lambda m: m[0].lower()),
    ("date", r"\b(\d{4})-(\d\d)-(\d\d)\b", lambda m: (int(m[3]), int(m[2]))),
    ("date", rf"\b(\d{{1,2}})(?:st|nd|rd|th|\.)?(?: of)? ({_MONTH})\b", lambda m: (int(m[1]), _month(m[2]))),
    ("date", rf"\b({_MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?\b(?!:)", lambda m: (int(m[2]), _month(m[1]))),
    ("phone", r"(?<![\d.,])\+?\d[\d /()-]{6,}\d\b", lambda m: re.sub(r"\D", "", m[0])),
    ("time", r"\b(\d{1,2})[:.](\d\d) ?(am|pm)?\b(?! ?(?:m|cm|km|kg|euros?|pounds?)\b)", lambda m: (_hour(m[1], m[3]), int(m[2]))),
    ("time", r"\b(\d{1,2}) ?(am|pm)\b", lambda m: (_hour(m[1], m[2]), 0)),
    ("day", r"\b(\d{1,2})(?:st|nd|rd|th)\b", lambda m: int(m[1])),
    ("money", r"[€$£] ?(\d+(?:[.,]\d+)*)|(\d+(?:[.,]\d+)*) ?(?:€|\$|£|euros?\b|eur\b|dollars?\b|pounds?\b)", lambda m: _number(m[1] or m[2])),
    ("number", r"\d+(?:[.,]\d+)*", lambda m: _number(m[0])),
]


PLAIN = set("""about after again also although another any are because been before best both but call can come could dear does each else end ends for from has have
hello him his how into its just kind know last let like may more most must need new next not now off one only other our out over per please regards same see send
should since some still such sure than thank thanks that the their them then there these they this those time today tomorrow two until very was were what when where which who will
with would write yes yesterday yet you your monday tuesday wednesday thursday friday saturday sunday""".split()) | set(MONTHS)


def _words(text):
    """The words that say what a sentence is about."""
    return set(re.findall(r"[^\W\d_]{3,}", text.lower())) - PLAIN


def _month(word):
    return [m[:3] for m in MONTHS].index(word[:3].lower()) + 1


def _number(text):
    text = re.sub(r"[.,](?=\d{3}\b)", "", text).replace(",", ".")
    return float(text) if text.count(".") < 2 else text


def _hour(hour, half):
    return int(hour) % 12 + 12 * (half.lower() == "pm") if half else int(hour)


def figures(text):
    """Each date, time, amount and address in a text: its key, and how it is written there."""
    found = []
    for kind, pattern, key in KINDS:
        def take(m, kind=kind, key=key):
            found.append(((kind, key(m)), m[0].strip()))
            return " " * len(m[0])
        text = re.sub(pattern, take, text, flags=re.I)
    return dict(found)


def sentences(text):
    return [s for line in text.split("\n") for s in re.split(r"(?<=[.!?]) +(?=[A-Z\"“])", " ".join(line.split())) if re.search(r"\w", s)]


def source(name, text):
    """Who says it and when, for the owner, and the text without the head of the mail."""
    head, _, rest = text.partition("\n\n")
    said = dict(re.findall(r"^(From|Date|Subject): (.+)$", head, re.M))
    if "From" not in said:
        return name.partition("/")[2], text
    return ", ".join([re.sub(r" ?<.*>", "", said["From"]).strip('" ') or said["From"], _day(said.get("Date", ""))]).strip(", "), rest


def _day(date):
    when = parsedate(date) if re.search(r"\d\d:\d\d", date) else None
    return f"{when[2]} {MONTHS[when[1] - 1].title()}, {when[3]:02}:{when[4]:02}" if when else date


@lru_cache(5000)
def _lines(name, text):
    """Each sentence of a file: where from, who says it, the sentence, its figures and its words. Of the head of a mail only the addresses and the date count."""
    who, rest = source(name, text)
    top = text.partition("\n\n")[0]
    return [(name, who, s, figures(s), _words(s)) for s in sentences(rest)] + [
        (name, who, x, {k: v for k, v in figures(x).items() if k[0] in ("mail", "date")}, _words(top.partition("\n")[0]))
        for x in re.findall(r"^(?:From|To|Cc|Date): .*$", top, re.M) if rest is not text]


def grounds(letter, files):
    """`files`: name -> text, of the owner's own, the oldest first. Gives the sentences that the letter's figures come from, and the figures that no
    sentence has. A sentence counts only if it is about the same thing, see `about`."""
    head, _, body = letter.partition("\n\n")
    said, lines = dict(re.findall(r"^(\w+): (.*)$", head, re.M)), [x for name, text in files.items() for x in _lines(name, text)]
    all_of_it = figures(said.get("Subject", "") + "\n" + body)
    common, near, found, missing = Counter(w for *_, words in lines for w in words), _words(said.get("Subject", "") + "\n" + body), {}, []
    for part in ([said["To"]] if "To" in said else []) + sentences(body):
        words, wanted = _words(part), figures(part)
        for key, written in wanted.items():
            def fit(i):
                name, _, _, has, its = lines[i]
                return (sum(1 / common[w] for w in words & its) + sum(1 / common[w] for w in near & its) / 4 + sum(_in(k, has) for k in wanted)
                        + (name == said.get("Answers")), i)

            def about(i):
                """The same thing: a word or a second figure in common, or a second figure in the sentence before or after."""
                beside = [x[3] for x in lines[max(i - 1, 0):i + 2] if x[0] == lines[i][0]]
                return key[0] in ("mail", "phone") or lines[i][4] & near or any(k != key and _in(k, has) for has in beside for k in all_of_it)
            hits = [i for i, x in enumerate(lines) if _in(key, x[3]) and about(i)]
            if hits:
                found.setdefault(max(hits, key=fit), []).append(written)
            elif written not in missing:
                missing.append(written)
    return [{"file": lines[i][0], "who": lines[i][1], "words": lines[i][2], "for": sorted(set(w), key=w.index)} for i, w in found.items()], missing


def _in(key, has):
    """"The 11th" is that day of any month, both ways round."""
    kind, value = key
    return key in has or kind in ("day", "date") and any((k, kind) in (("day", "date"), ("date", "day")) and (v[0] if k == "date" else v) == (value[0] if kind == "date" else value) for k, v in has)
