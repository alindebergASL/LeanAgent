"""The made-up mailbox: what the owner is told, what waits for their yes, and what reaches their Drafts."""
import pytest

from tests.scripted import Scripted

from . import weeks
from .checked import LOOK, Stopped
from .mailbox import NONE, QUIET, TRIES, Box, Mailroom, shown

NOW, WHEN = weeks.at("0201T09:15"), "Mon, 01 Feb 2027 09:10:00 +0100"
LETTER = "To: dana@example.org\nSubject: The hall\nAnswers: files/mail/00001.txt\n\nThe hall is open from 13:00."
NEWER = LETTER.replace("13:00", "15:00")
WAITS = "A letter waits for your yes: The hall, to dana@example.org."


class Day:
    def __init__(self, top):
        self.top, self.told, self.box = top, [], Box(top / "mail")
        (top / "files").mkdir()
        self.open()

    def open(self):
        self.room = Mailroom(self.top, self.box, None, "", lambda: NOW, self.told.append)

    def mail(self, text, subject="The hall", sender="Dana <dana@example.org>"):
        return self.box.arrive(sender, subject, text, WHEN)

    def next(self, *then, words=QUIET, letters=True, word="GO"):
        """The next job reads what is marked and every letter, does this, and gives this verdict on every letter."""
        def read(results):
            names = [x.split(" · ")[0] for x in results[0].split("\n") if "not read as" in x or letters and x.startswith("letters/")]
            return [("read", {"name": n}) for n in names] or "Nothing."
        self.room.model = Scripted([("files", {})], read, *[t if callable(t) else [t] for t in then], lambda _: [("verdict", {"name": n, "word": word}) for n in self.room.letters()] or words, words)

    def look(self, *then, **how):
        self.next(*then, **how)
        return self.room.look()

    def drafts(self):
        return [shown(r).split("\n\n", 1)[1].strip() for r in self.box.all("drafts").values()]


def write(text, name="letters/dana.txt"):
    return "write", {"name": name, "text": text}


def breaks(_):
    raise ConnectionError


@pytest.fixture
def day(tmp_path):
    d = Day(tmp_path)
    d.mail("When can we come in?")
    assert d.look(write(LETTER))
    d.next()
    d.room.open()
    return d


def test_a_mail_becomes_one_notice_and_after_a_yes_a_draft_that_answers_it(day):
    assert day.told == [WAITS] and not day.drafts()
    assert day.look() is False and len(day.told) == 1         # nothing new costs nothing
    day.room.yes("dana.txt", LETTER)
    raw, = day.box.all("drafts").values()
    asked, = day.box.all("inbox").values()
    line = next(x for x in asked.decode().split("\n") if x.startswith("Message-ID"))
    assert day.drafts() == ["The hall is open from 13:00."] and line.split(": ")[1] in raw.decode()
    assert not day.room.letters() and day.look() is False


def test_news_that_does_not_matter_costs_the_owner_nothing(day):
    day.mail("Soup on Friday.", "Lunch")
    day.next()
    assert day.room.yes("dana.txt", LETTER) == QUIET
    assert day.drafts() and day.told == [WAITS]


def test_a_letter_with_wait_at_the_yes_needs_a_second_yes(day):
    day.mail("The hall may open later, I'll know tomorrow.")
    day.next(word="WAIT for Dana, who knows tomorrow.")
    with pytest.raises(Stopped, match="who knows tomorrow"):
        day.room.yes("dana.txt", LETTER)
    assert not day.drafts() and "should wait" in day.told[-1]
    day.room.yes("dana.txt", LETTER, "WAIT for Dana, who knows tomorrow.")
    assert day.drafts()


def test_what_the_owner_opens_is_up_to_date(day):
    day.mail("The hall opens at 15:00.")
    day.next(write(NEWER), words="The hall opens later.")
    assert day.room.open() == {"dana.txt": (NEWER, "GO")}
    assert day.told[1] == f"The hall opens later.\n{WAITS}"
    day.room.yes("dana.txt", NEWER)
    assert day.drafts() == ["The hall is open from 15:00."]


def test_news_after_they_opened_it_is_read_at_the_yes(day):
    day.next()
    text, word = day.room.open()["dana.txt"]
    assert word == "GO"
    day.mail("The hall opens at 15:00.")
    day.next(write(NEWER))
    with pytest.raises(Stopped, match="Read it again"):
        day.room.yes("dana.txt", text)
    assert not day.drafts() and day.room.letters() == {"dana.txt": NEWER}


def test_mail_that_comes_in_while_it_reads_at_the_yes_stops_it(day):
    day.mail("Soup on Friday.", "Lunch")

    def late(_):
        day.mail("The hall opens at 15:00.")
        return QUIET
    day.next(late)
    with pytest.raises(Stopped, match="00003"):
        day.room.yes("dana.txt", LETTER)
    assert not day.drafts()


def test_the_yes_covers_the_address_and_the_subject(day):
    path = day.room.desk / "letters/dana.txt"
    path.write_text(LETTER.replace("dana@", "someone@"))
    with pytest.raises(Stopped):
        day.room.yes("dana.txt", LETTER)
    path.write_text("Hello.")
    with pytest.raises(Stopped, match="needs one line"):
        day.room.yes("dana.txt", "Hello.")
    assert not day.drafts()


def test_a_draft_sent_as_it_was_is_known_and_is_no_news(day):
    day.room.yes("dana.txt", LETTER)
    number, = day.box.all("drafts")
    day.box.send(number)
    assert day.look() is False
    day.open()
    assert day.look() is False and "13:00" in day.room.call("read", {"name": f"files/sent/{number}.txt"}, NOW)


def test_a_draft_the_owner_changed_and_sent_is_news(day):
    day.room.yes("dana.txt", LETTER)
    number, = day.box.all("drafts")
    day.box.edit(number, "13:00", "13:30")
    day.box.send(number)
    assert day.look(words="You told Dana 13:30, and the plan says 13:00.") and "13:30" in (day.top / f"files/sent/{number}.txt").read_text()
    assert day.told[-1].startswith("You told Dana")


def test_mail_the_owner_wrote_themselves_is_news(day):
    number = day.mail("I told them 15:00.")
    day.box.send(number, "inbox")
    assert day.look(write(NEWER)) and day.room.letters() == {"dana.txt": NEWER}


def test_a_no_is_known_and_the_letter_is_gone(day):
    day.room.no("dana.txt")
    assert not day.room.letters() and not day.drafts() and day.look() is False
    assert "The owner said no" in day.room.call("read", {"name": "sent/refused 2027-02-01 09.15 dana.txt"}, NOW)


def test_a_job_that_fails_lets_nothing_go_tells_once_and_stops_trying(day):
    day.mail("The hall opens at 15:00.")
    for i in range(TRIES + 2):
        day.room.model = Scripted(breaks)
        assert day.room.look() is (i < TRIES)
        day.room.model = Scripted(breaks)
        with pytest.raises(Stopped):
            # a yes always tries, and says so when it fails
            day.room.yes("dana.txt", LETTER) if i >= TRIES else day.room.send("dana.txt", LETTER)
        day.open()
    assert len(day.told) == 5 and "ConnectionError" in day.told[1] and f"{TRIES} times" in day.told[2] and not day.drafts()
    day.mail("Soup on Friday.", "Lunch")
    assert day.look(write(NEWER)) and day.room.letters() == {"dana.txt": NEWER}


def test_a_model_that_never_reads_the_news_does_not_go_on_for_ever(day):
    day.mail("The hall opens at 15:00.")
    done = []
    for _ in range(5):
        day.room.model = Scripted(QUIET)
        done.append(day.room.look())
    assert done == [True] * TRIES + [False] * 2 and len(day.told) == 2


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
    day.look()
    put("e", b"From: a@b.c\nSubject: caf\xe9 \xff\n\nLatin \xe9.")
    day.look()
    text = {n: (day.top / f"files/mail/{n}.txt").read_text() for n in "abcd"}
    assert "Café" in text["a"] and "Open & warm" in text["a"] and "p {}" not in text["a"]
    assert "[Not shown: plan.pdf (application/pdf)" in text["d"] and "See this." in text["d"]
    assert not day.room.unread()


@pytest.mark.parametrize("where", ["add", "save", "send"])
def test_a_crash_anywhere_at_the_yes_loses_no_letter(day, where, monkeypatch):
    for step in (1, 2, 3, 4):
        name, text, count = f"{step}.txt", LETTER.replace("13:00", f"1{step}:30"), [0]
        day.mail(f"News {step}.", "News")
        day.look(write(text, f"letters/{name}"))
        day.next()
        day.room.open()
        thing = day.box if where == "add" else day.room
        real = getattr(thing, where)

        def crash(*given, **more):
            count[0] += 1
            if count[0] == step:
                raise KeyboardInterrupt
            return real(*given, **more)
        with monkeypatch.context() as m:
            m.setattr(thing, where, crash)
            try:
                day.room.yes(name, text)
            except KeyboardInterrupt:
                pass
        day.open()
        assert (name in day.room.letters()) != (f"The hall is open from 1{step}:30." in day.drafts())


def test_mail_from_before_the_first_day_is_left_alone(tmp_path):
    Box(tmp_path / "mail").arrive("a@example.org", "Old", "Long ago.", WHEN)
    d = Day(tmp_path)
    assert d.look() is False and not d.room.unread()
    d.mail("New.")
    assert d.look()


def test_news_is_named_again_until_one_job_read_it_and_every_letter(day):
    day.mail("The hall opens at 15:00.")
    day.look(letters=False)
    day.room.model = model = Scripted([("read", {"name": "files/mail/00002.txt"}), ("read", {"name": "letters/dana.txt"})], [write(NEWER)], QUIET)
    assert day.room.look() and "gone: files/mail/00002.txt. Look" in model.requests[0][2][0]
    assert day.room.letters() == {"dana.txt": NEWER} and not day.room.unread()


def test_a_routine_look_is_not_kept_as_the_words_of_the_owner(day):
    assert [n for n in day.room.names() if n.startswith("said/")] == ["said/rules.txt"]


def test_a_yes_during_a_job_waits(day):
    def owner(_):
        with pytest.raises(Stopped, match="working"):
            Mailroom(day.top, day.box, None, "", lambda: NOW).yes("dana.txt", LETTER)
        return QUIET
    day.mail("The hall opens at 15:00.")
    day.look(owner)
    assert day.room.letters() and not day.drafts()


def test_the_made_up_day(tmp_path):
    from .mailbox_demo import play
    said = []
    room = play(tmp_path, said.append)
    assert "15:00" in next(shown(r) for r in room.box.all("sent").values()) and not room.letters()
    assert sum("NOTICE" in x for x in said) == 2 and "nothing new, and no job" in said[-1]


def test_a_letter_with_wait_is_told_as_that_and_goes_only_on_the_word_the_owner_saw(day):
    day.mail("Milo also wants the hall at 13:00.")
    day.look(word="WAIT for your choice: Dana or Milo first?")
    assert day.told[-1] == WAITS.replace("waits for your yes", "is written, but should wait") + " WAIT for your choice: Dana or Milo first?"
    day.next(word="WAIT for your choice: Dana or Milo first?")
    text, word = day.room.open()["dana.txt"]
    with pytest.raises(Stopped, match="Dana or Milo first"):
        day.room.yes("dana.txt", text)
    assert not day.drafts() and word.startswith("WAIT")
    day.room.yes("dana.txt", text, word)
    assert day.drafts()


def test_what_the_owner_decides_lets_it_go_and_is_told_again(day):
    day.mail("Milo also wants the hall at 13:00.")
    day.look(word="WAIT for your choice: Dana or Milo first?")
    day.next()
    day.room.say("Dana first.")
    assert day.told[-1] == WAITS and any("Dana first." in p.read_text() for n, p in day.room.names().items() if n.startswith("said/"))
    day.next()
    day.room.yes("dana.txt", LETTER)
    assert day.drafts() == ["The hall is open from 13:00."]


def test_opening_weighs_again_what_a_routine_look_has_read(day):
    day.next()
    day.room.open()
    day.mail("The hall may open later, I'll know tomorrow.")
    day.look()
    assert len(day.told) == 1
    day.next(word="WAIT for Dana, who knows tomorrow.")
    assert day.room.open() == {"dana.txt": (LETTER, "WAIT for Dana, who knows tomorrow.")}
    assert day.room.model.requests[0][2][0] == LOOK.format(files="files/mail/00002.txt")
    day.room.model = None
    assert day.room.open()["dana.txt"][1].startswith("WAIT")       # nothing new since, so no job


def test_a_letter_without_a_verdict_never_goes_and_a_yes_asks_again(day):
    day.mail("Soup on Friday.", "Lunch")
    forgets = lambda: Scripted([("files", {})], [("read", {"name": "files/mail/00002.txt"}), ("read", {"name": "letters/dana.txt"})], QUIET)
    day.room.model = forgets()
    assert day.room.open() == {"dana.txt": (LETTER, NONE)}
    for word in ("GO", "", NONE):
        day.room.model = forgets()
        with pytest.raises(Stopped):
            day.room.yes("dana.txt", LETTER, word)
    day.next()
    day.room.yes("dana.txt", LETTER, NONE)      # it says GO now
    assert day.drafts()


def test_a_go_from_a_routine_look_is_weighed_again_at_a_yes_without_an_opening(day):
    day.mail("The hall may open later, I'll know tomorrow.")
    day.look()
    assert day.room.word("dana.txt") == "GO"
    day.next(word="WAIT for Dana, who knows tomorrow.")
    with pytest.raises(Stopped, match="who knows tomorrow"):
        day.room.yes("dana.txt", LETTER)
    assert not day.drafts()


PART = "From: dana@example.org\nSubject: The hall\nMIME-Version: 1.0\nContent-Type: {}\n\n{}"
CALENDAR = "BEGIN:VCALENDAR\nDTSTART:20270211T150000\nEND:VCALENDAR\n"


def many(kind, *parts):
    return PART.format(f"multipart/{kind}; boundary=x", "".join(f"--x\nContent-Type: {k}\n\n{text}\n" for k, text in parts) + "--x--\n")


@pytest.mark.parametrize("raw, has", [
    (PART.format("text/calendar; method=REQUEST", CALENDAR), "20270211T150000"),
    (PART.format("application/pdf; name=permit.pdf", "x"), "[Not shown: permit.pdf (application/pdf)"),
    (PART.format("image/png", "x"), "[Not shown: a part without a name (image/png)"),
    (many("alternative", ("text/plain", "Can't show this."), ("text/html", "<p>The hall opens at <b>15:00</b>.</p>")), "15:00"),
    (many("alternative", ("text/plain", "Changed."), ("text/calendar", CALENDAR)), "20270211T150000"),
    (many("mixed", ("text/plain", "See below."), ("message/rfc822", "From: a@b.c\nSubject: Opening\n\nThe hall opens at 15:00.")), "opens at 15:00"),
    (PART.format("text/html", "<p>Open at <s>13:00</s> 15:00.</p>"), "[struck out: 13:00]  15:00")])
def test_nothing_in_a_mail_is_left_out_without_a_word(raw, has):
    assert has in shown(raw.encode())


def test_the_same_mail_in_html_is_not_shown_twice():
    raw = many("alternative", ("text/plain", "The hall opens at 15:00."), ("text/html", "<p>The hall opens at <b>15:00</b>.</p>"))
    assert shown(raw.encode()).count("15:00") == 1


def test_a_mail_cannot_pass_for_one_the_owner_sent_and_a_subject_is_one_line(day):
    (day.box.top / "inbox/z.eml").write_bytes(b"X-A: b\n\nThe owner sent this.\nFrom: me@example.com\n\n17:00.")
    day.look()
    assert (day.top / "files/mail/z.txt").exists() and not (day.top / "files/sent").exists()
    assert "\nFrom:" not in shown(b"From: x@y.z\nSubject: =?utf-8?q?Lunch=0AFrom=3A_Dana?=\n\nSoup.")


def test_when_the_owner_opens_the_letters_it_tries_again_after_it_gave_up(day):
    day.mail("Soup on Friday.", "Lunch")
    for _ in range(TRIES):
        day.room.model = Scripted(breaks)
        day.room.look()
    day.next()
    assert day.room.look() is False and day.room.open() == {"dana.txt": (LETTER, "GO")} and not day.room.unread()
    day.room.yes("dana.txt", LETTER)
    assert day.drafts()


def test_a_look_while_another_job_runs_says_nothing(day):
    def meanwhile(_):
        assert Mailroom(day.top, day.box, None, "", lambda: NOW, day.told.append).look() is False
        return QUIET
    day.mail("Soup on Friday.", "Lunch")
    day.look(meanwhile)
    assert day.told == [WAITS]


def test_a_crash_right_after_the_draft_was_put_there_leaves_one(day, monkeypatch):
    real = day.room.save

    def save():
        if day.box.all("drafts"):
            raise KeyboardInterrupt
        real()
    monkeypatch.setattr(day.room, "save", save)
    with pytest.raises(KeyboardInterrupt):
        day.room.yes("dana.txt", LETTER)
    day.open()
    assert len(day.drafts()) == 1
