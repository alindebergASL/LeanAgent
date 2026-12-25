"""The made-up mailbox: what is in the owner's Drafts, when, and what they are told."""
import pytest

from tests.scripted import Scripted

from . import weeks
from .mailbox import QUIET, TRIES, Box, Mailroom, shown

NOW, WHEN = weeks.at("0201T09:15"), "Mon, 01 Feb 2027 09:10:00 +0100"
LETTER = "To: dana@example.org\nSubject: The hall\nAnswers: files/mail/00001.txt\n\nThe hall is open from 13:00."
NEWER = LETTER.replace("13:00", "15:00")


class Day:
    def __init__(self, top):
        self.top, self.told, self.box = top, [], Box(top / "mail")
        (top / "files").mkdir()
        self.open()

    def open(self):
        self.room = Mailroom(self.top, self.box, self.told.append)

    def mail(self, text, subject="The hall", sender="Dana <dana@example.org>"):
        return self.box.arrive(sender, subject, text, WHEN)

    def turn(self, *then, words=QUIET, letters=True):
        """A job that reads what is marked and every letter, and then does this."""
        def read(results):
            names = [x.split(" · ")[0] for x in results[0].split("\n") if "not read as" in x or letters and x.startswith("letters/")]
            return [("read", {"name": n}) for n in names] or "Nothing."
        return self.room.turn(Scripted([("files", {})], read, *[[t] for t in then], words), NOW, "")

    def drafts(self):
        return [shown(r).split("\n\n", 1)[1].strip() for r in self.box.all("drafts").values()]

    def number(self):
        return [*self.box.all("drafts")][0]


def write(text, name="letters/dana.txt"):
    return "write", {"name": name, "text": text}


@pytest.fixture
def day(tmp_path):
    d = Day(tmp_path)
    d.mail("When can we come in?")
    assert d.turn(write(LETTER))
    return d


def test_a_mail_becomes_a_draft_that_answers_it_and_one_notice(day):
    raw, = day.box.all("drafts").values()
    asked, = day.box.all("inbox").values()
    line = next(x for x in asked.decode().split("\n") if x.startswith("Message-ID"))
    assert day.drafts() == ["The hall is open from 13:00."] and line.split(": ")[1] in raw.decode()
    assert day.told == ["New in your drafts: The hall (to dana@example.org)."]
    assert day.turn() is False and len(day.told) == 1         # nothing new costs nothing


def test_drafts_are_away_while_something_is_unread_and_come_back_without_a_second_notice(day):
    day.mail("Soup on Friday.", "Lunch")
    day.room.fetch()
    day.room.lay_out()
    assert not day.drafts()
    day.turn()
    assert day.drafts() == ["The hall is open from 13:00."] and len(day.told) == 1


def test_a_letter_that_news_changes_comes_back_changed_and_is_told(day):
    day.mail("The hall opens at 15:00.")
    day.turn(write(NEWER), words="The hall opens later.")
    assert day.drafts() == ["The hall is open from 15:00."]
    assert day.told[1] == "The hall opens later.\nNew in your drafts: The hall (to dana@example.org)."


def test_mail_that_comes_in_during_the_job_keeps_the_drafts_away(day):
    day.mail("Soup on Friday.", "Lunch")

    def late(_):
        day.mail("The hall opens at 15:00.")
        return QUIET
    day.room.turn(Scripted([("files", {})], [("read", {"name": "files/mail/00003.txt"}), ("read", {"name": "letters/dana.txt"})], late), NOW, "")
    assert not day.drafts()
    day.turn(write(NEWER))
    assert day.drafts() == ["The hall is open from 15:00."]


def test_what_the_owner_sent_is_known_and_is_no_news(day):
    day.box.send(day.number())
    assert day.turn() is False and not day.drafts()
    assert not (day.room.desk / "letters/dana.txt").exists()
    assert (day.room.desk / "sent/2-dana.txt").read_text().startswith("The owner sent this.\nTo: dana")


def test_an_old_text_sent_while_the_assistant_was_changing_it_comes_in_as_news(day):
    """The owner is quicker than the look for mail."""
    day.mail("Soup on Friday.", "Lunch")
    day.room.fetch()
    number = day.number()

    def owner(_):
        day.box.send(number)
        return [write(NEWER)]
    day.room.work("Go on.", Scripted([("read", {"name": "files/mail/00003.txt"}), ("read", {"name": "letters/dana.txt"})], owner, "Done."), NOW, "")
    assert day.turn(words="You sent Dana the old time.")
    assert "13:00" in (day.top / f"files/mail/{number}.txt").read_text() and not day.drafts()
    assert day.told[-1] == "You sent Dana the old time."


def test_a_draft_the_owner_changed_is_theirs(day):
    day.box.edit(day.number(), "13:00", "13:30")
    day.turn(words="The hall is yours now.")
    assert day.drafts() == ["The hall is open from 13:30."] and "13:30" in (day.top / f"files/drafts/{day.number()}.txt").read_text()
    day.mail("The hall opens at 15:00.")
    day.room.fetch()
    day.room.lay_out()
    assert day.drafts() == ["The hall is open from 13:30."]       # never put away and never changed
    day.turn()
    number = day.number()
    day.box.send(number)
    day.turn()
    assert "13:30" in (day.top / f"files/mail/{number}.txt").read_text() and not (day.top / f"files/drafts/{number}.txt").exists()


def test_a_draft_the_owner_threw_away_does_not_come_back(day):
    day.box.drop(day.number())
    day.turn()
    assert not day.drafts() and "threw this draft away" in (day.room.desk / "sent/2-dana.txt").read_text()


def test_mail_the_owner_sent_themselves_is_news(day):
    number = day.mail("I told them 15:00.")
    (day.box.top / f"inbox/{number}.eml").rename(day.box.top / f"sent/{number}.eml")
    day.turn(write(NEWER))
    assert (day.top / f"files/mail/{number}.txt").read_text().startswith("The owner sent this.") and day.drafts() == ["The hall is open from 15:00."]


def test_a_job_that_fails_puts_the_drafts_away_tells_once_and_stops_trying(day):
    def breaks(_):
        raise ConnectionError
    day.mail("The hall opens at 15:00.")
    for i in range(TRIES + 2):
        assert day.room.turn(Scripted(breaks), NOW, "") is (i < TRIES)
        assert not day.drafts()
        day.open()
    assert len(day.told) == 3 and "ConnectionError" in day.told[1] and f"{TRIES} times" in day.told[2]
    day.mail("Soup on Friday.", "Lunch")
    assert day.turn(write(NEWER)) and day.drafts() == ["The hall is open from 15:00."]


def test_a_model_that_never_reads_the_news_does_not_go_on_for_ever(day):
    day.mail("The hall opens at 15:00.")
    assert [day.room.turn(Scripted(QUIET), NOW, "") for _ in range(5)] == [True] * TRIES + [False] * 2
    assert not day.drafts() and len(day.told) == 2


def test_one_failed_job_is_made_good_by_the_next(day):
    def breaks(_):
        raise ConnectionError
    day.mail("Soup on Friday.", "Lunch")
    day.room.turn(Scripted(breaks), NOW, "")
    assert day.turn() and day.drafts() == ["The hall is open from 13:00."]


@pytest.mark.parametrize("text, why", [
    ("The hall is open.", "needs one line"), ("To: Dana\nSubject: Hall\n\nHi", "mail address"), ("To: a@b.c\nBcc: x@y.z\nSubject: Hall\n\nHi", "bcc"),
    ("To: a@b.c\nSubject: Hall\n\n", "needs one line"), ("To: a@b.c\nTo: x@y.z\nSubject: Hall\n\nHi", "needs one line"), ("To: a@b.c\nCc: x\nSubject: Hall\n\nHi", "mail address")])
def test_a_letter_that_could_not_be_sent_is_refused(day, text, why):
    for name in ("letters/b.txt", "./x/../letters/b.txt"):
        assert why in day.room.call("write", {"name": name, "text": text}, NOW)


def test_mail_of_every_kind_can_be_read(day):
    put = lambda n, raw: (day.box.top / f"inbox/{n}.eml").write_bytes(raw)
    put("a", b"From: a@b.c\nSubject: =?utf-8?q?Caf=C3=A9?=\nContent-Type: text/html; charset=utf-8\n\n<style>p {}</style><p>Open &amp; warm</p>")
    put("b", b"From: a@b.c\nContent-Type: text/plain; charset=nonsense\n\n\xff\xfe")
    put("c", b"")
    put("d", b"From: a@b.c\nMIME-Version: 1.0\nContent-Type: multipart/mixed; boundary=x\n\n--x\nContent-Type: text/plain\n\nSee this.\n--x\n"
             b"Content-Type: application/pdf\nContent-Disposition: attachment; filename=plan.pdf\n\nx\n--x--\n")
    day.turn()
    put("e", b"From: a@b.c\nSubject: caf\xe9 \xff\n\nLatin \xe9.")
    day.turn()
    text = {n: (day.top / f"files/mail/{n}.txt").read_text() for n in "abcd"}
    assert "Café" in text["a"] and "Open & warm" in text["a"] and "p {}" not in text["a"]
    assert "[Attachment, not shown: plan.pdf]" in text["d"] and "See this." in text["d"]
    assert day.drafts()


@pytest.mark.parametrize("where", ["add", "drop", "save"])
def test_a_crash_anywhere_leaves_no_old_draft_and_loses_no_letter(day, where, monkeypatch):
    """Every place where the program can stop while it moves drafts."""
    for step in range(1, 7):
        day.mail(f"News {step}.", "News")
        count, thing = [0], day.room if where == "save" else day.box
        real = getattr(thing, where)

        def crash(*given):
            count[0] += 1
            if count[0] == step:
                raise KeyboardInterrupt
            return real(*given)
        with monkeypatch.context() as m:
            m.setattr(thing, where, crash)
            try:
                day.turn()
            except KeyboardInterrupt:
                pass
        day.open()
        day.turn()
        day.turn()
        assert day.drafts() == ["The hall is open from 13:00."]


def test_mail_from_before_the_first_day_is_left_alone(tmp_path):
    Box(tmp_path / "mail").arrive("a@example.org", "Old", "Long ago.", WHEN)
    d = Day(tmp_path)
    assert d.turn() is False and not d.room.unread()
    d.mail("New.")
    assert d.turn()


def test_news_that_one_job_read_is_named_again_until_the_letters_were_looked_at(day):
    """Else a second job could open only the letter, and know nothing of the news."""
    day.mail("The hall opens at 15:00.")
    day.turn(letters=False)
    assert not day.drafts()
    model = Scripted([("read", {"name": "files/mail/00003.txt"}), ("read", {"name": "letters/dana.txt"})], [write(NEWER)], QUIET)
    day.room.turn(model, NOW, "")
    assert "files/mail/00003.txt, letters/dana.txt" in model.requests[0][2][0] and day.drafts() == ["The hall is open from 15:00."]
    assert day.room.state["since"] == []
