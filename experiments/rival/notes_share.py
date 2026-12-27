"""How much of a notes file restates mail that nobody asks about? Free, on notes that a real run left.

    python -m experiments.rival.notes_share NOTES.md [PER_DAY]

Builds the three-month story again (the same mail numbers as the run, 4 mails a day unless said) and sorts every sentence of the notes by the mails
it names: of the story, or only the other mail. A sentence that names no mail counts as the other mail only if it has one of that mail's own words.
"""
import re
import sys
import tempfile
from pathlib import Path

from smallest import months_story as story
from smallest.months import Months
from smallest.plain import show

OTHER = ("glove|honey|magazine|picture of|cover|tarpaulin|selling|parcel|postcards|novel|seal|grey van|forecast|café|trailer|photos|friends|catalogue|calendar|receipts|lines were down|party|boat show|"
         "recycled|colleagues|street works|library|meter|choir|" + "|".join(story.THINGS))


def main(notes, per_day=4):
    with tempfile.TemporaryDirectory() as top:
        run = Months(top, per_day)
        for d in map(story.day, story.workdays()):
            run.arrive(d)
        run.room.fetch()
        mails = {n.split("/")[-1][:-4]: " ".join(show(p).split()) for n, p in run.room.names().items() if n.startswith("files/mail/")}
    matter = {n for n, t in mails.items() if any(" ".join(text.split()) in t for *_, text, _ in story.MAILS)}
    total = other = 0
    for line in notes.split("\n"):
        for part in re.split(r"(?<=[.;]) ", line):
            named = set(re.findall(r"\b\d{5}\b", part))
            total += len(part)
            other += len(part) * (not named & matter and bool(named or re.search(OTHER, part, re.I)))
    print(f"{len(mails)} mails, {len(matter)} of them of the story. Notes: {len(notes):,} characters, of which about the other mail {other:,}, {other * 100 // total} percent.")
    rest = total - other
    for per, files in ((20, 1269), (60, 3869)):
        print(f"  If the other part grows with the other mail and the rest stays: about {rest + other * (files - len(matter)) // (len(mails) - len(matter)):,} characters at {files} files.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).read_text(), int(sys.argv[2]) if len(sys.argv) > 2 else 4)
