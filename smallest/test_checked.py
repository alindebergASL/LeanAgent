"""Plain files with one check: what stops a letter, and what lets it go."""
import json

import pytest

from tests.scripted import Scripted

from . import weeks
from .checked import BROKEN, UNREAD, Checked, Stopped, mark
from .weeks_scripts import player

NOW = weeks.at("0201T09:15")
READ = "Set-up is from 13:00."
LETTER = ("write", {"name": "letters/a.txt", "text": READ})


class Seen(Checked):
    """Unless a test gives `word`, each letter has a GO when the owner says yes: most tests are about the news."""
    def send(self, name, text, look=None, word=None):
        if word is None:
            def go(words=None):
                said = look(words) if words else None
                with self._alone():
                    self.words[name] = [mark(text), "GO"]
                    self._keep()
                return said
            go()
        return super().send(name, text, look and (go if word is None else look), word or "GO")


@pytest.fixture
def desk(tmp_path):
    (tmp_path / "files").mkdir()
    (tmp_path / "files/plan.md").write_text("Set-up from 13:00.")
    d = Seen(tmp_path)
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
    for d in (desk, Seen(desk.top)):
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
    for d in (desk, Seen(desk.top)):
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
    desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "files/lunch.txt"}), ("read", {"name": "letters/a.txt"})]))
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
    for d in (desk, Seen(desk.top)):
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
    assert found[0] == "files/tents.md: Brightwater: the price is 1,980 euros." and len(found) == 41 and "261 more lines" in found[-1]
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
    assert "And 61 more files" in listed and listed.count("\n") == 2 and "files/plan.md" in listed and "letters/a.txt" in listed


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
    other, got = Seen(desk.top), []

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
    assert desk.send("a.txt", READ, look=lambda words: job(desk, [("read", {"name": "files/offer.pdf"}), OPEN], end="An offer came.")) == "An offer came."


MAIL = ("read", {"name": "files/plan.md"})


def verdict(word, name="a.txt"):
    return ("verdict", {"name": name, "word": word})


def test_no_letter_goes_on_a_plain_yes_without_a_go(desk):
    """The real run of 25 December: the assistant said to hold a letter, and it went out."""
    with pytest.raises(Stopped, match="gave no verdict"):
        desk.send("a.txt", READ, word="GO")
    job(desk, [OPEN], [verdict("WAIT. 64 pages or 72?")])
    assert "WAIT. 64 pages or 72?" in desk.call("files", {}, NOW)
    for d in (desk, Seen(desk.top)):
        with pytest.raises(Stopped, match="says WAIT. 64 pages or 72"):
            d.send("a.txt", READ, word="GO")
    desk.send("a.txt", READ, word="WAIT. 64 pages or 72?")          # the owner saw it and sends it all the same


@pytest.mark.parametrize("word, goes", [("GO", True), ("GO.", True), ("WAIT: Milo tells us tomorrow.", False), ("WAIT", None), ("GO, but ask Milo first", None), ("NO GO", None), ("go", None), ("", None)])
def test_a_verdict_at_the_yes(desk, word, goes):
    plan(desk, "Set-up from 13:00. Perhaps 15:00.")
    look = lambda _: job(desk, [MAIL, OPEN], [verdict(word)], end="GO, says the last word, which doesn't count.")
    if goes:
        desk.send("a.txt", READ, look, "GO")
    else:
        with pytest.raises(Stopped, match="says WAIT: Milo" if goes is False else "gave no verdict"):
            desk.send("a.txt", READ, look, "GO")
        assert (desk.desk / "letters/a.txt").exists()


def test_news_after_the_verdict_cancels_it_and_so_does_a_change(desk):
    plan(desk, "Set-up from 15:00.")
    job(desk, [OPEN], [verdict("GO")], [MAIL])
    assert desk.word("a.txt") == "" and not desk.unread()
    job(desk, [OPEN], [verdict("GO")], [("write", {"name": "letters/a.txt", "text": "Other."})])
    assert desk.word("a.txt") == ""
    job(desk, [OPEN], [verdict("GO")])
    (desk.desk / "letters/a.txt").write_text("The owner's own.")
    assert desk.word("a.txt") == ""


def test_a_verdict_stays_over_a_job_without_news_and_not_over_one_with_news(desk):
    job(desk, [OPEN], [verdict("GO"), verdict("GO", "letters/../letters/a.txt")])
    job(desk)
    assert Seen(desk.top).word("a.txt") == "GO"
    plan(desk, "Set-up from 15:00.")
    job(desk, [MAIL, OPEN])
    assert desk.word("a.txt") == ""
    job(desk, [OPEN], [verdict("GO")])
    job(desk, [OPEN], says="Not today.")
    assert desk.word("a.txt") == ""


def test_a_verdict_needs_the_letter_read_in_this_job(desk):
    job(desk, [verdict("GO"), verdict("GO", "b.txt")])
    assert not desk.words


def test_a_yes_to_one_verdict_is_no_yes_to_another(desk):
    job(desk, [OPEN], [verdict("WAIT for Ann.")])
    plan(desk, "Set-up from 15:00?")
    with pytest.raises(Stopped, match="WAIT for the plan"):
        desk.send("a.txt", READ, lambda _: job(desk, [MAIL, OPEN], [verdict("WAIT for the plan.")]), "WAIT for Ann.")
    with pytest.raises(Stopped, match="gave no verdict"):
        job(desk, [("write", {"name": "letters/b.txt", "text": READ})])
        desk.send("b.txt", READ, word="WAIT for Ann.")


def test_a_letter_without_a_verdict_gets_a_look_at_the_yes(desk):
    told = []
    desk.send("a.txt", READ, lambda words: told.append(words) or job(desk, [OPEN], [verdict("GO")]), "GO")
    assert "letters/a.txt has no verdict" in told[0]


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


def opening(d, *replies, now=NOW):
    return d.work(d.ask(now), Scripted(*replies, "Done."), now, "", owner=False, opening=True)


def test_the_opening_weighs_again_what_a_routine_look_cleared(desk):
    opening(desk, [MAIL, OPEN], [verdict("GO")])
    assert not desk.ask(NOW)                                        # nothing came, the same day
    plan(desk, "Set-up from 15:00.")
    job(desk, [MAIL, OPEN], [verdict("GO")])                        # the routine look missed what it means
    assert "files/plan.md" in Seen(desk.top).ask(NOW)
    opening(desk, [MAIL, OPEN], [verdict("WAIT, it is 15:00 now.")])
    with pytest.raises(Stopped, match="15:00 now"):
        desk.send("a.txt", READ, word="GO")
    assert not desk.ask(NOW)


def test_an_opening_that_does_not_open_the_news_again_lets_nothing_go(desk):
    opening(desk, [MAIL, OPEN], [verdict("GO")])
    plan(desk, "Set-up from 15:00.")
    job(desk, [MAIL, OPEN], [verdict("GO")])
    opening(desk, [("files", {}), OPEN], [verdict("GO")])
    with pytest.raises(Stopped, match="files/plan.md"):
        desk.send("a.txt", READ, word="GO")


@pytest.mark.parametrize("ask", [MAIL, ("search", {"words": "set-up"}), ("files", {})])
def test_a_verdict_in_the_reply_that_asks_for_something_is_refused(desk, ask):
    job(desk, [OPEN], [ask, verdict("GO")])
    assert desk.word("a.txt") == ""
    job(desk, [OPEN], [ask, verdict("GO")], [verdict("GO")])
    assert desk.word("a.txt") == "GO"


def test_the_opening_asks_again_on_another_day_and_without_a_verdict_nothing_goes(desk):
    opening(desk, [MAIL, OPEN], [verdict("GO")])
    tomorrow = weeks.at("0202T09:15")
    assert "not from today" in desk.ask(tomorrow)
    opening(desk, [OPEN], now=tomorrow)                             # it forgot the verdict, and yesterday's doesn't count
    with pytest.raises(Stopped, match="gave no verdict"):
        desk.send("a.txt", READ, word="GO")
    assert desk.ask(tomorrow)


def test_an_opening_that_broke_off_is_asked_again(desk):
    plan(desk, "Set-up from 15:00.")
    job(desk, [MAIL, OPEN], [verdict("GO")])
    with pytest.raises(ZeroDivisionError):
        opening(desk, lambda _: 1 / 0)
    assert "files/plan.md" in Seen(desk.top).ask(NOW)


def test_silence_sends_nothing_also_when_the_owner_saw_the_silence(desk):
    job(desk, [OPEN])
    with pytest.raises(Stopped, match="gave no verdict"):
        Checked.send(desk, "a.txt", READ, word="")


def test_news_that_changes_again_after_the_verdict_cancels_it(desk):
    def again(_):
        plan(desk, "Set-up from 16:00.")
        return [MAIL]
    plan(desk, "Set-up from 15:00.")
    job(desk, [MAIL, OPEN], [verdict("GO")], again)
    assert desk.word("a.txt") == "" and not desk.unread()


def test_a_record_from_before_the_verdicts_is_read_and_gives_no_letter_a_go(desk):
    job(desk, [MAIL, OPEN], [verdict("GO")])
    desk.path.write_text(json.dumps(desk.known))
    old = Checked(desk.top)
    assert not old.unread() and old.ask(NOW)
    with pytest.raises(Stopped, match="gave no verdict"):
        old.send("a.txt", READ)


LAST = "WAIT: Danny rings on Friday"


@pytest.mark.parametrize("later", ["news, no verdict", "opening, no verdict", "the owner corrects a slip"])
def test_a_wait_lasts_until_it_is_settled(desk, later):
    job(desk, [MAIL, OPEN], [verdict(LAST)])
    text = READ
    if later == "the owner corrects a slip":
        text = READ + " Thanks."
        (desk.desk / "letters/a.txt").write_text(text)
    else:
        (desk.top / "files/lunch.txt").write_text("Soup.")
        steps = [("read", {"name": "files/lunch.txt"}), MAIL, OPEN]
        opening(desk, steps) if later.startswith("opening") else job(desk, steps)
    assert LAST in desk.call("files", {}, NOW) and desk.word("a.txt") == ""
    job(desk, [OPEN], [verdict("GO")])
    assert desk.word("a.txt") == ""
    with pytest.raises(Stopped, match="gave no verdict"):
        desk.send("a.txt", text, word="GO")
    job(desk, [OPEN], [verdict("SETTLED: Danny rang, he comes.")])
    assert desk.word("a.txt") == "GO" and LAST not in desk.call("files", {}, NOW)
    desk.send("a.txt", text, word="GO")


def test_the_opening_asks_for_the_news_again_until_every_letter_has_a_verdict(desk):
    plan(desk, "Perhaps 15:00.")
    opening(desk, [MAIL, OPEN])
    assert "files/plan.md" in Seen(desk.top).ask(NOW)
    opening(desk, [MAIL, OPEN], [verdict(LAST)])
    assert not desk.ask(NOW)


def test_settled_needs_a_reason_and_a_gone_letter_leaves_no_wait(desk):
    job(desk, [OPEN], [verdict(LAST)])
    job(desk, [OPEN], [verdict("SETTLED")])
    assert desk.word("a.txt") == LAST
    job(desk, [OPEN], [("remove", {"name": "letters/a.txt"})], says="Not that letter.")
    job(desk, [("write", {"name": "letters/a.txt", "text": "New."})], [verdict("GO")])
    assert desk.word("a.txt") == "GO"
