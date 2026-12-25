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


def job(d, *replies, says=None, rules="", end="Done."):
    """A routine look, unless the owner says something."""
    return d.work(says or "Go on.", Scripted(*replies, end), NOW, rules, owner=bool(says))


OPEN = ("read", {"name": "letters/a.txt"})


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
    job(desk, [("read", {"name": "files/plan.md"}), OPEN], [("remove", {"name": "letters/a.txt"})])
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
    desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "files/lunch.txt"}), ("read", {"name": "letters/a.txt"})], end="GO"))
    assert (desk.desk / "sent/1-a.txt").exists()


@pytest.mark.parametrize("does", [("write", {"name": "letters/a.txt", "text": "Set-up is from 15:00."}), ("remove", {"name": "letters/a.txt"})])
def test_a_letter_it_changed_has_to_be_read_again(desk, does):
    plan(desk, "Set-up from 15:00.")
    with pytest.raises(Stopped, match="Read it again"):
        desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "files/plan.md"}), OPEN], [does]))
    assert not [*(desk.desk / "sent").iterdir()]


def test_a_yes_is_only_for_the_text_the_owner_read(desk):
    job(desk, [OPEN], [("write", {"name": "letters/a.txt", "text": "Set-up is from 15:00."})])
    with pytest.raises(Stopped, match="Read it again"):
        desk.send("a.txt", READ)


def test_a_look_that_reads_nothing_does_not_help(desk):
    plan(desk, "Set-up from 15:00.")
    with pytest.raises(Stopped, match="plan.md"):
        desk.send("a.txt", READ, look=lambda words: job(desk))


def test_news_counts_as_read_only_when_every_letter_was_opened_in_the_same_job(desk):
    """The next job remembers nothing, so it has to get the news again."""
    plan(desk, "Set-up from 15:00.")
    job(desk, [("read", {"name": "files/plan.md"})])
    job(desk, [OPEN])
    told = []
    for d in (desk, Checked(desk.top)):
        with pytest.raises(Stopped, match="files/plan.md"):
            d.send("a.txt", READ, look=told.append)
    assert "files/plan.md" in told[0] and f"15 · {UNREAD}" in desk.call("files", {}, NOW)
    job(desk, [("read", {"name": "files/plan.md"}), OPEN])
    desk.send("a.txt", READ)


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
    job(desk, [("files", {})], [OPEN, *(("read", {"name": f"files/old-{i}.md"}) for i in range(60))])
    plan(desk, "Set-up from 15:00.")
    listed = desk.call("files", {}, NOW)
    assert "And 61 files" in listed and listed.count("\n") == 2 and "files/plan.md" in listed and "letters/a.txt" in listed


def test_what_the_owner_says_is_news_and_kept_for_the_next_job(desk):
    job(desk, says="Set-up is from 15:00, not 13:00.")
    with pytest.raises(Stopped, match="said/2027-02-01"):
        desk.send("a.txt", READ)
    said = next(n for n in desk.unread())
    job(desk, [("read", {"name": said}), OPEN])
    assert "15:00" in desk.call("read", {"name": said}, NOW) and desk.call("write", {"name": said, "text": "No."}, NOW).startswith("Not done")
    desk.send("a.txt", READ)


def test_a_changed_rule_is_news_and_an_unchanged_one_is_not(desk):
    job(desk)
    assert not desk.unread()
    job(desk, rules="Never name a time.")
    assert desk.unread() == ["said/rules.txt"]
    job(desk, [("read", {"name": "said/rules.txt"}), OPEN], rules="Never name a time.")
    assert not desk.unread()


def test_a_job_that_broke_off_does_not_lose_what_the_owner_said(desk):
    def breaks(_):
        raise ConnectionError
    with pytest.raises(ConnectionError):
        job(desk, [OPEN], breaks, says="It is from 15:00.")
    job(desk, [OPEN])
    assert any(n.startswith("said/2027") for n in desk.unread())


def test_a_letter_the_owner_corrects_holds_the_others_but_not_itself(desk):
    job(desk, [("write", {"name": "letters/b.txt", "text": READ})])
    (desk.desk / "letters/a.txt").write_text("Set-up is from 15:00.")
    with pytest.raises(Stopped, match="letters/a.txt"):
        desk.send("b.txt", READ)
    desk.send("a.txt", "Set-up is from 15:00.")


def test_a_correction_read_in_one_job_is_not_written_over_in_the_next(desk):
    page = desk.desk / "agenda.md"
    job(desk, [("write", {"name": "agenda.md", "text": "13:00."})])
    page.write_text("Tobias: it is 15:00.")
    job(desk, [("read", {"name": "agenda.md"})])
    job(desk, [("write", {"name": "agenda.md", "text": "Tidied."})])
    assert page.read_text() == "Tobias: it is 15:00."
    job(desk, [("read", {"name": "agenda.md"})], [("write", {"name": "agenda.md", "text": "15:00, tidied."})])
    with pytest.raises(Stopped, match="agenda.md"):         # it took it in, but opened no letter
        desk.send("a.txt", READ)


def test_a_page_the_owner_removed_is_named_and_not_made_again_unseen(desk):
    job(desk, [("write", {"name": "agenda.md", "text": "13:00."})])
    (desk.desk / "agenda.md").unlink()
    job(desk, [("write", {"name": "agenda.md", "text": "13:00."})])
    assert not (desk.desk / "agenda.md").exists() and "agenda.md · gone" in desk.call("files", {}, NOW)


@pytest.mark.parametrize("name, data, shown", [("offer.pdf", b"%PDF-1.7\n\xe2\xe3", "can't read it"), ("plan.docx", b"\0\0\1Bud1\xff", "can't read it"),
                                               ("mail.eml", "Café\r\n".encode("latin-1"), "Café\n")])
def test_a_file_that_is_not_utf8_breaks_nothing(desk, name, data, shown):
    path = desk.top / "files" / name
    path.write_bytes(data)
    with pytest.raises(Stopped, match=name):
        desk.send("a.txt", READ)
    job(desk, [("files", {}), ("search", {"words": "bytes"})], [("read", {"name": f"files/{name}"}), OPEN])
    assert shown in desk.call("read", {"name": f"files/{name}"}, NOW)
    path.write_bytes(data + b"x")
    assert desk.unread() == [f"files/{name}"]


def test_one_job_or_one_yes_at_a_time(desk):
    other, got = Checked(desk.top), []

    def meanwhile(_):
        for d in (desk, other):
            for does in (lambda: d.send("a.txt", READ), lambda: job(d, [OPEN])):
                with pytest.raises(Stopped, match="working"):
                    does()
                got.append(1)
        return "Done."
    plan(desk, "Set-up from 15:00.")
    job(desk, [("read", {"name": "files/plan.md"}), OPEN], meanwhile)
    assert len(got) == 4
    other.send("a.txt", READ)           # and it knows what the other one read


def test_reading_what_was_sent_holds_nothing_and_no_copy_is_written_over(desk):
    for name in "bc":
        job(desk, [("write", {"name": f"letters/{name}.txt", "text": name})])
        desk.send(f"{name}.txt", name)
    job(desk, [("read", {"name": "sent/2-c.txt"})])
    (desk.desk / "sent/1-b.txt").unlink()
    job(desk, [("write", {"name": "letters/c.txt", "text": "again"})])
    desk.send("c.txt", "again")
    assert sorted(p.name for p in (desk.desk / "sent").iterdir()) == ["2-c.txt", "3-c.txt"]


def test_a_letter_the_owner_corrected_and_sent_still_holds_the_others(desk):
    job(desk, [("write", {"name": "letters/b.txt", "text": READ})])
    (desk.desk / "letters/a.txt").write_text("Set-up is from 15:00.")
    desk.send("a.txt", "Set-up is from 15:00.")
    both = [("read", {"name": "sent/1-a.txt"}), ("read", {"name": "letters/b.txt"})]
    for one in both:
        job(desk, [one])
        with pytest.raises(Stopped, match="sent/1-a.txt"):
            desk.send("b.txt", READ)
    assert f"sent/1-a.txt · Monday 01 February, 09:15 · {UNREAD}" in desk.call("files", {}, NOW)
    job(desk, both)
    (desk.desk / "sent/1-a.txt").unlink()        # tidied away once it was weighed
    desk.send("b.txt", READ)


def test_line_ends_of_a_web_form_hold_nothing(desk):
    for _ in range(2):
        job(desk, [OPEN], says="Hello.\r\nGo on.", rules="One.\r\nTwo.")
        assert not desk.unread()


def test_the_owner_gets_what_the_look_said(desk):
    (desk.top / "files/offer.pdf").write_bytes(b"%PDF")
    with pytest.raises(Stopped, match="Done."):
        desk.send("a.txt", READ, look=lambda words: job(desk))
    assert desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "files/offer.pdf"}), OPEN], end="GO. An offer came.")) == "GO. An offer came."


HOLD = "HOLD: 64 pages or 72? The order says 64.\n\n"


def test_words_alone_do_not_stop_a_letter_but_a_hold_line_does(desk):
    """The real run of 25 December: the assistant said to hold a letter, and it went out."""
    def look(*writes):
        return lambda words: job(desk, [("read", {"name": n}) for n in ("files/plan.md", "letters/a.txt")], *([*writes],) if writes else (), says=None)
    plan(desk, "Set-up from 13:00. Perhaps.")
    with pytest.raises(Stopped, match="changed this letter"):
        desk.send("a.txt", READ, look(("write", {"name": "letters/a.txt", "text": HOLD + READ})))
    for again in (None, look()):
        with pytest.raises(Stopped, match="holds this letter"):
            desk.send("a.txt", HOLD + READ, again)
    assert not list((desk.desk / "sent").iterdir())
    with pytest.raises(Stopped, match="isn't what you read"):
        desk.send("a.txt", READ)                                    # the owner's page from before the hold


def test_the_owner_can_take_the_hold_out_or_have_it_taken_out(desk):
    job(desk, [OPEN], [("write", {"name": "letters/a.txt", "text": HOLD + READ})])
    (desk.desk / "letters/a.txt").write_text(READ)
    desk.send("a.txt", READ)
    job(desk, [("write", {"name": "letters/b.txt", "text": HOLD + READ})])
    assert "sent/1-a.txt" in desk.unread()                          # taking the line out was a decision of the owner's
    job(desk, [("read", {"name": n}) for n in ("letters/b.txt", "sent/1-a.txt")], [("write", {"name": "letters/b.txt", "text": READ})], says="64 pages.")
    desk.send("b.txt", READ)
    assert len(list((desk.desk / "sent").iterdir())) == 2


@pytest.mark.parametrize("line, held", [("HOLD: which day?", True), ("**Hold:** which day?", True), ("**HOLD**: which day?", True), ("> hold : which day?", True),
                                        ("HOLD (Sam decides): which day?", True), ("HOLD - which day?", True), ("[HOLD] which day?", True), ("ON HOLD: which day?", True),
                                        ("Please hold the line: we call you.", False), ("Hold the date: 9 March.", False), ("We hold: nothing.", False)])
def test_what_counts_as_a_hold(desk, line, held):
    text = f"Dear Ann,\n\n{line}\n"
    job(desk, [("write", {"name": "letters/c.txt", "text": text})], [("read", {"name": n}) for n in ("letters/a.txt", "letters/c.txt")])
    if held:
        with pytest.raises(Stopped, match="holds"):
            desk.send("c.txt", text)
    else:
        desk.send("c.txt", text)


@pytest.mark.parametrize("words, goes", [("GO", True), ("**GO.** Nothing matters.", True), ("WAIT. Milo tells us tomorrow.", False), ("Hold it until you have decided.", False),
                                         ("Go ahead? I'm not sure.", False), ("GOOD, but wait.", False), ("", False)])
def test_a_yes_from_before_the_look_counts_only_if_the_assistant_says_go(desk, words, goes):
    plan(desk, "Set-up from 13:00. Perhaps 15:00.")
    look = lambda _: job(desk, [("read", {"name": "files/plan.md"}), OPEN], end=words)
    if goes:
        assert desk.send("a.txt", READ, look) == words
    else:
        with pytest.raises(Stopped, match="doesn't say that this letter can go"):
            desk.send("a.txt", READ, look)
        desk.send("a.txt", READ, look)          # now the owner has read those words, and it is theirs to decide


def test_files_a_computer_makes_are_no_news_and_no_letter(desk):
    for name in ("files/.DS_Store", "files/~$plan.docx", "files/.git/config", "desk/letters/.DS_Store", "files/Thumbs.db"):
        (desk.top / name).parent.mkdir(exist_ok=True)
        (desk.top / name).write_bytes(b"\0\1")
    assert not desk.unread() and "letters/.DS_Store" not in desk.names()
    assert desk.call("write", {"name": ".hidden.md", "text": "x"}, NOW).startswith("Not done")


def test_a_very_long_file_does_not_stop_the_job(desk):
    (desk.top / "files/export.csv").write_text("hall;1,980\n" * 100_000 + "the last line;7\n")
    shown = desk.call("read", {"name": "files/export.csv"}, NOW)
    assert len(shown) < 51_000 and "haven't read all of it" in shown
    assert "the last line;7" in desk.search("last")
    job(desk, [("read", {"name": "files/export.csv"}), OPEN])
    assert not desk.unread()


def test_a_text_no_file_can_hold_leaves_the_page_as_it_was(desk):
    job(desk, [("write", {"name": "notes.md", "text": "All we know."})])
    job(desk, [("read", {"name": "notes.md"})], [("write", {"name": "notes.md", "text": "More \ud83d."})])
    assert (desk.desk / "notes.md").read_text() == "All we know."


def test_a_record_is_written_whole_or_not_at_all(desk, monkeypatch):
    before = desk.path.read_text()
    monkeypatch.setattr("os.replace", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        job(desk)
    assert desk.path.read_text() == before
