"""The story of the three months has to be fair, and the test has to tell good notes from bad ones."""
import random
import re
from datetime import datetime

import pytest

from tests.scripted import Scripted

from . import months, months_story as story
from .checked import Checked
from .plain import LONG


def test_every_day_of_the_week_fits_its_date():
    texts = [(d, t) for d, _, _, t, _ in story.MAILS] + [(d, t) for d, t, _ in story.SAYS]
    for d, text in texts:
        assert datetime.strptime("2027" + d, "%Y%m%d").weekday() < 5
        for name, n, month in re.findall(r"(\w+day) (?:the )?(\d+)(?:th)? ?(February|March|April|May)?", text):
            assert f"{datetime.strptime(f'{n} {month or 'April'} 2027', '%d %B %Y'):%A}" == name, text


def test_every_fact_has_a_question_and_a_mail_with_the_answer():
    assert {k.lstrip("+") for *_, sets in story.MAILS + story.SAYS for k in sets} == {*story.FACTS}
    for key in story.FACTS:
        for _, pattern, needs_more, text in story.history(key):
            assert re.search(pattern, months.plain_words(pattern)), (key, pattern)
            if not needs_more and key not in ("marigold.price", "hare.who", "dunlin.owner"):       # these say it as "I", or that nothing is agreed
                assert re.search(pattern, text), (key, text)


def test_the_other_mail_says_nothing_about_what_is_asked():
    """So nobody can take it for an answer. In an earlier test of large memories the made-up entries contradicted the real ones."""
    topics = r"\b(lift\w*|colou?r|paint\w*|price|advance|bill|key|policy|varnish|crane|mast|berth|engine|deck|telephone|wood|rudder|winch|motor|slipway|primer|rent|shed is|papers|owner|pump|sail|carpentry|guesthouse|ladder|coffee|soup|saw|baby|knots|swans)\b"
    for per_day in (4, 58):
        for *_, text in story.filler(per_day):
            assert not re.search(topics, text, re.I), text


@pytest.mark.parametrize("how, right", [("careful", range(63, 64)), ("forgets", range(45, 63))])
def test_the_exam_tells_good_notes_from_bad(tmp_path, how, right):
    rng = random.Random(1)
    for which in months.PARTS:
        months.play(tmp_path, which, lambda said: months.player(how, rng, said=said))
    months.play(tmp_path, "notes", lambda *_: months.examinee(tmp_path, "notes"))
    found = months.judge((tmp_path / "notes/answers.txt").read_text())
    assert sum(v == "right" for v in found.values()) in right


def test_it_counts_notes_that_say_where_they_come_from():
    lines = "- Tern: lift 6 April (Nina Pike, 18 March, mail/00123.txt)\n- Juno: lift 9 April\n- Osprey: berth 17, 2027-04-08"
    assert months.sourced({"notes.md": lines}, "0430") == {"with the day it came": 2, "with the mail's name": 1, "of": 3}


def job(desk, *steps):
    return desk.work("Go on.", Scripted(*steps), datetime(2027, 4, 30, 9), "", owner=False)


def test_a_page_too_long_to_read_at_once_is_not_written_over(tmp_path):
    (tmp_path / "files").mkdir()
    desk, text = Checked(tmp_path), "".join(f"{n:05} is what somebody told us.\n" for n in range(2_000))
    (tmp_path / "desk/notes.md").write_text(text)
    assert len(text) > LONG
    said = job(desk, [("read", {"name": "notes.md"})], lambda seen: [("write", {"name": "notes.md", "text": seen[0][:LONG] + "\nMore.\n"})], lambda told: told[0])
    assert said.startswith("Not done.") and (tmp_path / "desk/notes.md").read_text() == text


def test_known_gap_a_letter_written_from_an_old_note_goes_out(tmp_path):
    """The assistant read the news in one job and left its notes as they were. In a later job it writes a letter from them. Nothing is unread, so nothing stops it."""
    (tmp_path / "files").mkdir()
    desk = Checked(tmp_path)
    job(desk, [("write", {"name": "notes.md", "text": "The crane is 380 euros a day."})], "Done.")
    (tmp_path / "files/crane.txt").write_text("The crane is 420 euros a day from now on.")
    job(desk, [("read", {"name": "files/crane.txt"})], "Done.")
    letter = "The crane costs 380 euros."
    job(desk, [("read", {"name": "notes.md"})], [("write", {"name": "letters/a.txt", "text": letter})], [("verdict", {"name": "a.txt", "word": "GO"})], "Done.")
    desk.send("a.txt", letter)
    assert [*(tmp_path / "desk/sent").iterdir()]
