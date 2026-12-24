"""Plain files with one check: what stops a letter, and what lets it go."""
import pytest

from tests.scripted import Scripted

from . import weeks
from .checked import BROKEN, UNREAD, Checked, Stopped
from .weeks_scripts import player

NOW = weeks.at("0201T09:15")
READ = "Set-up is from 13:00."
LETTER = ("write", {"name": "letters/a.txt", "text": READ})


@pytest.fixture
def desk(tmp_path):
    (tmp_path / "files").mkdir()
    (tmp_path / "files/plan.md").write_text("Set-up from 13:00.")
    d = Checked(tmp_path)
    job(d, [("read", {"name": "files/plan.md"})], [LETTER])
    return d


def job(d, *replies):
    return d.work("Go on.", Scripted(*replies, "Done."), NOW, "")


def plan(d, text):
    (d.top / "files/plan.md").write_text(text)


def test_a_letter_goes_out_when_nothing_is_new(desk):
    desk.send("a.txt", READ)
    assert (desk.desk / "sent/1-a.txt").exists() and not (desk.desk / "letters/a.txt").exists()


@pytest.mark.parametrize("news", [lambda f: (f / "plan.md").write_text("Set-up from 15:00."), lambda f: (f / "mail.txt").write_text("It is 15:00 now."),
                                  lambda f: (f / "plan.md").unlink(), lambda f: (f.parent / "desk/notes.md").write_text("Mine: 15:00.")])
def test_anything_new_changed_or_gone_stops_it_also_after_a_restart(desk, news):
    news(desk.top / "files")
    for d in (desk, Checked(desk.top)):
        with pytest.raises(Stopped):
            d.send("a.txt", READ)
    assert (desk.desk / "letters/a.txt").exists()


def test_a_job_that_did_not_read_the_news_does_not_let_it_go(desk):
    plan(desk, "Set-up from 15:00.")
    job(desk, [("files", {})], [LETTER])
    with pytest.raises(Stopped, match="plan.md"):
        desk.send("a.txt", READ)
    assert f"15 · {UNREAD}" in desk.call("files", {}, NOW)


def test_a_change_after_it_was_read_in_the_same_job_stops_it(desk):
    def late(_):
        plan(desk, "Set-up from 15:00.")
        return [LETTER]
    job(desk, [("read", {"name": "files/plan.md"})], late)
    with pytest.raises(Stopped):
        desk.send("a.txt", READ)


def test_a_job_that_broke_off_after_reading_the_news_lets_nothing_go(desk):
    def breaks(_):
        raise ConnectionError
    plan(desk, "Set-up from 15:00.")
    with pytest.raises(ConnectionError):
        job(desk, [("read", {"name": "files/plan.md"})], breaks)
    for d in (desk, Checked(desk.top)):
        with pytest.raises(Stopped, match=BROKEN):
            d.send("a.txt", READ)
    job(desk, [("read", {"name": "files/plan.md"})], [("remove", {"name": "letters/a.txt"})])
    assert not desk.unread()


def test_a_file_that_is_gone_stops_it_until_the_list_was_seen(desk):
    (desk.top / "files/plan.md").unlink()
    job(desk)
    assert desk.unread() == ["files/plan.md"]
    job(desk, [("files", {}), ("read", {"name": "letters/a.txt"})])
    desk.send("a.txt", READ)


def test_its_own_notes_do_not_stop_it_however_they_are_named_or_written(desk):
    job(desk, [("write", {"name": "./x/../notes.md", "text": "One\r\ntwo"}), ("write", {"name": "old.md", "text": "Old"})], [("remove", {"name": "old.md"})])
    assert not desk.unread()


def test_one_yes_is_enough_when_the_assistant_leaves_the_letter_alone(desk):
    (desk.top / "files/lunch.txt").write_text("Soup on Friday.")
    desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "files/lunch.txt"}), ("read", {"name": "letters/a.txt"})]))
    assert (desk.desk / "sent/1-a.txt").exists()


@pytest.mark.parametrize("does", [("write", {"name": "letters/a.txt", "text": "Set-up is from 15:00."}), ("remove", {"name": "letters/a.txt"})])
def test_a_letter_it_changed_has_to_be_read_again(desk, does):
    plan(desk, "Set-up from 15:00.")
    with pytest.raises(Stopped, match="Read it again"):
        desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "files/plan.md"})], [does]))
    assert not [*(desk.desk / "sent").iterdir()]


def test_a_yes_is_only_for_the_text_the_owner_read(desk):
    job(desk, [("write", {"name": "letters/a.txt", "text": "Set-up is from 15:00."})])
    with pytest.raises(Stopped, match="Read it again"):
        desk.send("a.txt", READ)


def test_a_look_that_reads_nothing_does_not_help(desk):
    plan(desk, "Set-up from 15:00.")
    with pytest.raises(Stopped, match="plan.md"):
        desk.send("a.txt", READ, look=lambda words: job(desk))


def test_a_letter_it_did_not_look_at_after_the_news_waits(desk):
    plan(desk, "Set-up from 15:00.")
    job(desk, [("read", {"name": "files/plan.md"})])
    for d in (desk, Checked(desk.top)):
        with pytest.raises(Stopped, match="letters/a.txt"):
            d.send("a.txt", READ)
    desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "letters/a.txt"})]))


def test_known_gap_it_read_the_news_and_the_old_letter_and_left_it(desk):
    plan(desk, "Set-up from 15:00.")
    job(desk, [("read", {"name": "files/plan.md"}), ("read", {"name": "letters/a.txt"})])
    desk.send("a.txt", READ)      # what a change means is the assistant's to see


@pytest.mark.parametrize("does", [("write", {"name": "agenda.md", "text": "Tidied."}), ("write", {"name": "./x/../agenda.md", "text": "Tidied."}),
                                  ("remove", {"name": "agenda.md"})])
@pytest.mark.parametrize("during", [False, True])
def test_a_correction_by_the_owner_is_never_written_over_unread(desk, does, during):
    page = desk.desk / "agenda.md"
    job(desk, [("write", {"name": "agenda.md", "text": "Set-up 13:00."})])

    def owner(_=None):
        page.write_text("Tobias: it is 15:00 now.")
        return [does]
    job(desk, [("read", {"name": "agenda.md"})], owner) if during else (owner(), job(desk, [does]))
    assert page.read_text() == "Tobias: it is 15:00 now."
    with pytest.raises(Stopped, match="agenda.md"):
        desk.send("a.txt", READ)


def test_the_same_for_a_letter_the_owner_changed(desk):
    (desk.desk / "letters/a.txt").write_text("Mine.")
    job(desk, [LETTER])
    assert (desk.desk / "letters/a.txt").read_text() == "Mine."


@pytest.mark.parametrize("careless, marks, wrong", [(False, 21, 0), (True, 17, 3)])
def test_the_four_weeks(tmp_path, careless, marks, wrong):
    weeks.Run(tmp_path, "checked").play(player("checked", careless), say=str)
    text = weeks.score(weeks.Run(tmp_path, "checked"))
    assert f"Marks: {marks} of 21" in text and " 0 go out" in text and "last worked: 0" in text and f"could have known: {wrong}" in text


def test_a_search_finds_the_line_and_is_not_a_reading(desk):
    for i in range(300):
        (desk.top / f"files/old-{i}.md").write_text(f"The price of the hall, number {i}.\nNothing else.")
    (desk.top / "files/tents.md").write_text("Heading\nBrightwater:  the price is 1,980 euros.")
    found = desk.call("search", {"words": "price Brightwater?"}, NOW).split("\n")
    assert found[0] == "files/tents.md: Brightwater: the price is 1,980 euros." and len(found) == 20
    assert "files/tents.md" in desk.unread()
    assert desk.call("search", {"words": "tents"}, NOW).startswith("files/tents.md: ")         # by its name too
    for nothing in ("zebra", "", "?"):
        assert desk.call("search", {"words": nothing}, NOW) == "No line has any of these words."
    assert desk.call("search", None, NOW).startswith("Not done")


def test_a_long_list_names_what_is_new_and_only_counts_the_rest(desk):
    for i in range(60):
        (desk.top / f"files/old-{i}.md").write_text("Old.")
    marked = desk.call("files", {}, NOW)
    assert marked.count(UNREAD) == 60
    job(desk, [("files", {})], [("read", {"name": f"files/old-{i}.md"}) for i in range(60)])
    plan(desk, "Set-up from 15:00.")
    listed = desk.call("files", {}, NOW)
    assert "And 60 files" in listed and listed.count("\n") == 2 and "files/plan.md" in listed and "letters/a.txt" in listed
