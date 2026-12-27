"""The made-up mailbox: what the owner is told, what waits for their yes, and what the yes sends."""
from datetime import timedelta, timezone

import pytest

from tests.scripted import Scripted

from . import weeks
from .checked import LOOK, UNREAD, Stopped
from .mailbox import ASIDE, NONE, QUIET, TRIES, Box, Mailroom, shown

NOW, WHEN = weeks.at("0201T09:15").replace(tzinfo=timezone(timedelta(hours=1))), "Mon, 01 Feb 2027 09:10:00 +0100"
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

    def yes(self, name, text, word="GO"):
        """The owner's yes, with a look at every address."""
        return self.room.yes(name, text, word, self.room.new(text))

    def sent(self):
        """The letters that went on a yes."""
        return [shown(r).split("\n\n", 1)[1].strip() for r in self.box.all("sent").values() if b"leanagent.example" in r]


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


def test_a_mail_becomes_one_notice_and_after_a_yes_a_letter_that_answers_it(day):
    assert day.told == [WAITS] and not day.sent()
    assert day.look() is False and len(day.told) == 1         # nothing new costs nothing
    day.yes("dana.txt", LETTER)
    raw, = day.box.all("sent").values()
    asked, = day.box.all("inbox").values()
    line = next(x for x in asked.decode().split("\n") if x.startswith("Message-ID"))
    assert day.sent() == ["The hall is open from 13:00."] and line.split(": ")[1] in raw.decode()
    assert not day.room.letters() and day.look() is False


def test_news_that_does_not_matter_costs_the_owner_nothing(day):
    day.mail("Soup on Friday.", "Lunch")
    day.next()
    assert day.yes("dana.txt", LETTER) == ""
    assert day.sent() and day.told == [WAITS]


def test_a_letter_with_wait_at_the_yes_needs_a_second_yes(day):
    day.mail("The hall may open later, I'll know tomorrow.")
    day.next(word="WAIT for Dana, who knows tomorrow.")
    with pytest.raises(Stopped, match="who knows tomorrow"):
        day.yes("dana.txt", LETTER)
    assert not day.sent() and "should wait" in day.told[-1]
    day.yes("dana.txt", LETTER, "WAIT for Dana, who knows tomorrow.")
    assert day.sent()


def test_what_the_owner_opens_is_up_to_date(day):
    day.mail("The hall opens at 15:00.")
    day.next(write(NEWER), words="The hall opens later.")
    assert day.room.open() == {"dana.txt": (NEWER, "GO")}
    assert day.told[1] == f"The hall opens later.\n{WAITS}"
    day.yes("dana.txt", NEWER)
    assert day.sent() == ["The hall is open from 15:00."]


def test_news_after_they_opened_it_is_read_at_the_yes(day):
    day.next()
    text, word = day.room.open()["dana.txt"]
    assert word == "GO"
    day.mail("The hall opens at 15:00.")
    day.next(write(NEWER))
    with pytest.raises(Stopped, match="Read it again"):
        day.yes("dana.txt", text)
    assert not day.sent() and day.room.letters() == {"dana.txt": NEWER}


def test_mail_that_comes_in_while_it_reads_at_the_yes_stops_it(day):
    day.mail("Soup on Friday.", "Lunch")

    def late(_):
        day.mail("The hall opens at 15:00.")
        return QUIET
    day.next(late)
    with pytest.raises(Stopped, match="00003"):
        day.yes("dana.txt", LETTER)
    assert not day.sent()


def test_the_yes_covers_the_address_and_the_subject(day):
    path = day.room.desk / "letters/dana.txt"
    path.write_text(LETTER.replace("dana@", "someone@"))
    with pytest.raises(Stopped):
        day.yes("dana.txt", LETTER)
    path.write_text("Hello.")
    with pytest.raises(Stopped, match="needs one line"):
        day.yes("dana.txt", "Hello.")
    assert not day.sent()


def test_a_letter_that_was_sent_is_known_and_is_no_news(day):
    day.yes("dana.txt", LETTER)
    number, = day.box.all("sent")
    for _ in range(2):
        assert day.look() is False and not day.room.unread()
        assert "13:00" in day.room.call("read", {"name": f"files/sent/{number}.txt"}, NOW)
        day.open()


def test_exactly_the_approved_words_go_out_and_only_there(day):
    text = "To: Dana Voß <dana@example.org>, b@example.org\nCc: c@example.org\nSubject: Größe & more, a line that is far longer than what fits on one line of a mail\n\nHello,\n\n> From here:  100%\n.\nBcc: x@y.z\n\nDana – ok?"
    day.mail("More.", "More")
    day.look(write(text))
    day.next()
    day.room.open()
    day.yes("dana.txt", text)
    raw, = day.box.all("sent").values()
    head, body = shown(raw).split("\n\n", 1)
    wanted, words = text.split("\n\n", 1)
    assert body.strip() == words and [x for x in head.split("\n") if not x.startswith(("From:", "Date:"))] == wanted.split("\n")
    assert b"Bcc" not in raw.split(b"\n\n")[0] and sorted(p.name for p in day.box.top.iterdir() if p.is_dir()) == ["inbox", "sent"]


def test_the_assistant_has_no_way_to_send(day):
    assert {t["name"] for t in day.room.tools} == {"files", "read", "write", "remove", "search", "verdict"}
    for name in ("sent/a.txt", "files/sent/a.txt", "../mail/sent/a.eml", "letters/../../mail/sent/a.eml", "../mail.json", "../sending"):
        assert day.room.call("write", {"name": name, "text": LETTER}, NOW).startswith("Not done")
    for name in ("send", "yes", "deliver", "_message"):
        assert day.room.call(name, {"name": "dana.txt", "text": LETTER, "word": "GO"}, NOW).startswith("Not done")
    assert not day.sent()


def test_mail_the_owner_wrote_themselves_is_news(day):
    number = day.mail("I told them 15:00.")
    day.box.wrote(number)
    assert day.look(write(NEWER)) and day.room.letters() == {"dana.txt": NEWER}


def test_a_no_is_known_and_the_letter_is_gone(day):
    day.room.no("dana.txt")
    assert not day.room.letters() and not day.sent() and day.look() is False
    assert "The owner said no" in day.room.call("read", {"name": "sent/refused 2027-02-01 09.15 dana.txt"}, NOW)


def test_a_job_that_fails_lets_nothing_go_tells_once_and_stops_trying(day):
    day.mail("The hall opens at 15:00.")
    for i in range(TRIES + 2):
        day.room.model = Scripted(breaks)
        assert day.room.look() is (i < TRIES)
        day.room.model = Scripted(breaks)
        with pytest.raises(Stopped):
            # a yes always tries, and says so when it fails
            day.yes("dana.txt", LETTER) if i >= TRIES else day.room.send("dana.txt", LETTER)
        day.open()
    assert len(day.told) == 5 and "ConnectionError" in day.told[1] and f"{TRIES} times" in day.told[2] and not day.sent()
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
    ("To: a@b.c\nSubject: Hall\n\n", "needs one line"), ("To: a@b.c\nTo: x@y.z\nSubject: Hall\n\nHi", "needs one line"), ("To: a@b.c\nCc: x\nSubject: Hall\n\nHi", "mail address"),
    ("To: d\u0430na@example.org\nSubject: Hall\n\nHi", "plain letters"), ("To: dana@example.org\u200b\nSubject: Hall\n\nHi", "plain letters"),
    ("To: a@b.c\nSubject: =?utf-8?B?UGF5IDkwMA==?=\n\nHi", "plain words")])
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


@pytest.mark.parametrize("where, after", [("save", False), ("save", True), ("send", False), ("send", True), ("deliver", False), ("deliver", True)])
def test_a_crash_anywhere_at_the_yes_never_sends_twice_and_never_silently_not(day, where, after, monkeypatch):
    for step in range(1, 6):
        name, text, count = f"{step}.txt", LETTER.replace("13:00", f"1{step}:30"), [0]
        day.mail(f"News {step}.", "News")
        day.look(write(text, f"letters/{name}"))
        day.next()
        day.room.open()
        thing = day.box if where == "deliver" else day.room
        real = getattr(thing, where)

        def crash(*given, **more):
            count[0] += 1
            done = real(*given, **more) if after or count[0] != step else None
            if count[0] == step or where != "save":
                raise KeyboardInterrupt
            return done
        with monkeypatch.context() as m:
            m.setattr(thing, where, crash)
            try:
                day.yes(name, text)
            except KeyboardInterrupt:
                pass
        day.open()
        words = f"The hall is open from 1{step}:30."
        went, waits, unsure = day.sent().count(words), name in day.room.letters(), "can't tell" in day.told[-1] and name in day.told[-1]
        assert went <= 1 and went + waits + (unsure and not went) == 1, (step, went, waits, unsure)
        if where == "deliver" and after:
            assert f"The letter {name} did go out" in day.told[-1]
        if waits:
            day.next()
            day.room.open()
            day.yes(name, text)
            assert day.sent().count(words) == 1


@pytest.mark.parametrize("went", [True, False])
def test_a_sending_that_breaks_off_is_not_tried_again(day, went, monkeypatch):
    real = day.box.deliver

    def breaks_off(*given):
        if went:
            real(*given)
        raise TimeoutError
    monkeypatch.setattr(day.box, "deliver", breaks_off)
    if went:
        day.yes("dana.txt", LETTER)
    else:
        with pytest.raises(Stopped, match="can't tell whether the letter dana.txt went out"):
            day.yes("dana.txt", LETTER)
        assert "Look in your sent mail" in day.told[-1]
    monkeypatch.undo()
    day.open()
    assert len(day.sent()) == went and not day.room.letters()


def test_a_program_that_starts_during_the_sending_leaves_it_alone(day, monkeypatch):
    real = day.box.deliver

    def meanwhile(*given):
        Mailroom(day.top, day.box, None, "", lambda: NOW, day.told.append)
        real(*given)
    monkeypatch.setattr(day.box, "deliver", meanwhile)
    day.yes("dana.txt", LETTER)
    assert len(day.sent()) == 1 and day.told == [WAITS]


def test_a_write_that_fails_during_a_yes_is_mended_at_the_next_look(day, monkeypatch):
    """Without a new start: the disk is full for one write, wherever that is."""
    from pathlib import Path
    real, step, broke = Path.write_bytes, 0, True
    while broke:
        step, count, broke = step + 1, 0, False
        name, text, words = f"{step}.txt", LETTER.replace("13:00", f"13:{step:02}"), f"The hall is open from 13:{step:02}."
        day.mail(f"News {step}.", "News")
        day.look(write(text, f"letters/{name}"))
        day.next()
        day.room.open()

        def full(path, data):
            nonlocal count, broke
            count += 1
            if count == step:
                broke = True
                raise OSError(28, "No space left on device")
            return real(path, data)
        with monkeypatch.context() as m:
            m.setattr(Path, "write_bytes", full)
            try:
                day.yes(name, text)
            except (OSError, Stopped):
                pass
        day.next()
        day.room.open()
        went, waits, told = day.sent().count(words), name in day.room.letters(), any("can't tell" in x and name in x for x in day.told)
        assert went + waits + (told and not went) == 1, (step, went, waits, told)
    assert step > 5


def test_a_program_that_started_during_the_yes_does_not_bring_the_letter_back(day, monkeypatch):
    others, real = [], day.room.send

    def meanwhile(*given, **more):
        real(*given, **more)
        others.append(Mailroom(day.top, day.box, None, "", lambda: NOW, day.told.append))
    monkeypatch.setattr(day.room, "send", meanwhile)
    day.yes("dana.txt", LETTER)
    others[0].fetch()
    others[0].save()
    day.open()
    assert len(day.sent()) == 1 and not day.room.letters() and day.told == [WAITS]


def test_a_sent_letter_has_the_time_of_the_owner(day):
    day.yes("dana.txt", LETTER)
    assert "Date: Mon, 01 Feb 2027 09:15:00 +0100" in shown(next(iter(day.box.all("sent").values())))


def test_news_after_the_yes_makes_a_second_letter(day):
    day.yes("dana.txt", LETTER)
    day.mail("The hall opens at 15:00.")
    day.look(write(NEWER.replace("The hall is", "Sorry, the hall is")), words="Your letter to Dana is wrong now.")
    assert day.told[-1].startswith("Your letter to Dana is wrong now.\nA letter waits for your yes")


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
    assert day.room.letters() and not day.sent()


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
        day.yes("dana.txt", text)
    assert not day.sent() and word.startswith("WAIT")
    day.yes("dana.txt", text, word)
    assert day.sent()


def test_what_the_owner_decides_lets_it_go_and_is_told_again(day):
    day.mail("Milo also wants the hall at 13:00.")
    day.look(word="WAIT for your choice: Dana or Milo first?")
    day.next(word="SETTLED: the owner chose Dana.")
    day.room.say("Dana first.")
    assert day.told[-1] == WAITS and any("Dana first." in p.read_text() for n, p in day.room.names().items() if n.startswith("said/"))
    day.next()
    day.yes("dana.txt", LETTER)
    assert day.sent() == ["The hall is open from 13:00."]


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
            day.yes("dana.txt", LETTER, word)
    day.next()
    day.yes("dana.txt", LETTER, NONE)      # it says GO now
    assert day.sent()


def test_a_go_from_a_routine_look_is_weighed_again_at_a_yes_without_an_opening(day):
    day.mail("The hall may open later, I'll know tomorrow.")
    day.look()
    assert day.room.word("dana.txt") == "GO"
    day.next(word="WAIT for Dana, who knows tomorrow.")
    with pytest.raises(Stopped, match="who knows tomorrow"):
        day.yes("dana.txt", LETTER)
    assert not day.sent()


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
    day.yes("dana.txt", LETTER)
    assert day.sent()


def test_a_look_while_another_job_runs_says_nothing(day):
    def meanwhile(_):
        assert Mailroom(day.top, day.box, None, "", lambda: NOW, day.told.append).look() is False
        return QUIET
    day.mail("Soup on Friday.", "Lunch")
    day.look(meanwhile)
    assert day.told == [WAITS]


def test_a_letter_to_a_new_address_goes_only_once_the_owner_confirms_it(day):
    false = LETTER.replace("dana@example.org", '"dana@example.org" <Dana@examp1e.org>')
    day.yes("dana.txt", LETTER)
    day.mail("Write to me here from now on.", sender="Dana <dana@examp1e.org>")
    day.look(write(false))
    day.next()
    day.room.open()
    assert day.room.new(false) == ["dana@examp1e.org"] and day.room.new(LETTER.replace("dana@e", "Dana@E")) == []
    for new in ((), ["dana@example.org"], [""]):
        with pytest.raises(Stopped, match="never written to dana@examp1e.org"):
            day.room.yes("dana.txt", false, new=new)
    assert len(day.sent()) == 1 and "dana.txt" in day.room.letters()
    day.room.yes("dana.txt", false, new=["Dana@examp1e.org"])
    assert len(day.sent()) == 2 and day.room.new(false) == []


def test_every_address_counts_and_who_wrote_to_the_owner_is_still_new(day):
    day.box.wrote(day.box.arrive("me@example.com", "Hi", "Hi", WHEN, to="Ann <ann@example.org>, Bo <bo@example.org>"))
    assert day.room.new("To: ann@example.org, Dana <dana@example.org>\nCc: bo@example.org, cy@example.org\nSubject: x\n\nHi") == ["cy@example.org", "dana@example.org"]


def refuses(word):
    """A model that stops when it is shown this word."""
    def read(results):
        names = [x.split(" · ")[0] for x in results[0].split("\n") if UNREAD in x or x.startswith("letters/")]
        return [("read", {"name": n}) for n in [*names, "sent/notices.md"]]

    def weigh(results):
        if any(word in x for x in results):
            raise RuntimeError("stopped: refusal")
        return [("verdict", {"name": "dana.txt", "word": "GO"})]
    return Scripted([("files", {})], read, weigh, QUIET)


def test_a_mail_the_model_refuses_can_be_set_aside_and_then_letters_go(day):
    day.mail("Soup.", "Lunch")
    number = day.mail("Full of BADWORD.", "BADWORD weekly", "News <news@example.net>")
    for _ in range(TRIES):
        day.room.model = refuses("BADWORD")
        assert day.room.look()
    assert f"files/mail/{number}.txt is what stops me" in day.told[-1] and "From: News <news@example.net>, Subject: BADWORD weekly" in day.told[-1]
    day.room.model = refuses("BADWORD")
    with pytest.raises(Stopped):
        day.yes("dana.txt", LETTER)
    day.room.aside(f"files/mail/{number}.txt")
    with pytest.raises(Stopped, match="hasn't weighed"):       # it is news like any other, so nothing goes unread
        day.room.send("dana.txt", LETTER)
    day.room.model = refuses("BADWORD")
    assert day.room.look() and not day.room.unread()
    assert day.room.call("read", {"name": f"files/mail/{number}.txt"}, NOW) == ASIDE and "BADWORD" not in day.room.search("badword")
    day.open()
    day.room.model = refuses("BADWORD")
    day.yes("dana.txt", LETTER)
    assert len(day.sent()) == 1 and b"BADWORD" in day.box.all("inbox")[number]


def test_only_a_copy_can_be_set_aside(day):
    (day.top / "files/plan.md").write_text("Mine.")
    day.next()
    day.room.say("Please look.")
    for name in ("files/plan.md", "files/mail/../plan.md", "files/mail/no.txt", "said/rules.txt", "letters/dana.txt", "../mail.json"):
        with pytest.raises(Stopped, match="Only a mail"):
            day.room.aside(name)
    assert (day.top / "files/plan.md").read_text() == "Mine."
    said, = [n for n in day.room.names() if n.startswith("said/2")]
    day.room.aside(said)
    assert said in day.room.unread()


def test_it_is_told_in_words_how_old_a_letter_is_also_when_other_mail_came(day):
    assert "Days have passed" not in day.room._ages(NOW)
    clock = NOW + timedelta(days=2)
    day.mail("Soup.", "Lunch")
    day.room.fetch()
    assert "Days have passed since these letters were written: dana.txt 2 days ago." in day.room._ages(clock)
    assert "dana.txt yesterday" in day.room._ages(NOW.replace(hour=0) + timedelta(days=1))
    day.room.clock = lambda: clock
    day.next(write(NEWER))
    day.room.open()
    asked = day.room.model.requests[0][2][0]
    assert "dana.txt 2 days ago" in asked
    assert "Days have passed" not in day.room._ages(clock)         # it was written again today
    assert "dana.txt yesterday" in day.room._ages(clock + timedelta(days=1))
    (day.room.desk / "letters/dana.txt").write_text(LETTER)      # the owner did, just now
    assert "Days have passed" not in day.room._ages(clock + timedelta(days=1))


def test_a_small_change_in_a_routine_look_is_told_how_old_the_letter_is(day):
    day.room.clock = lambda: NOW + timedelta(days=1)
    day.mail("The hall opens at 15:00.")
    assert day.look(write(NEWER)) and "dana.txt yesterday" in day.room.model.requests[0][2][0]
    day.room.say("Dana first.")
    assert all("Days have passed" not in p.read_text() for n, p in day.room.names().items() if n.startswith("said/"))        # only the owner's words are kept as theirs


def test_a_search_says_on_which_day_a_mail_came(tmp_path):
    """The name of a new mail is only a number. Old mail has the day in its name, and the owner's own files have none."""
    box = Box(tmp_path / "mail")
    old = box.arrive("Dana <dana@example.org>", "The price", "We agreed on 340 euros.", "Mon, 11 Jan 2027 09:10:00 +0100")
    day = Day(tmp_path)
    (tmp_path / "files/prices.md").write_text("The hall: 340 euros.\n")
    new = day.mail("Sorry, 340 euros was for last year. On 2027-02-01 the price is 360 euros.")
    day.room.fetch()
    found = day.room.search("340 euros").split("\n")
    assert f"files/mail/{new}.txt: (2027-02-01) Sorry, 340 euros was for last year. On 2027-02-01 the price is 360 euros." in found
    assert f"files/old/mail/2027-01-11 {old}.txt: We agreed on 340 euros." in found and "files/prices.md: The hall: 340 euros." in found


def test_mail_from_before_the_first_day_is_found_but_is_no_news(tmp_path):
    box = Box(tmp_path / "mail")
    old = box.arrive("Dana <dana@example.org>", "The price", "We agreed on 340 euros.", WHEN)
    box.wrote(box.arrive("me@example.com", "Yes", "Fine, 340 it is.", WHEN, to="dana@example.org"))
    day = Day(tmp_path)
    assert day.look() is False and not day.room.unread() and not day.told
    found = day.room.search("340")
    assert f"files/old/mail/2027-02-01 {old}.txt: We agreed on 340 euros." in found and "files/old/sent/" in found
    assert day.room.new(LETTER) == []
    day.open()
    day.mail("What was the price?")
    text = LETTER.replace("files/mail/00001", f"files/old/mail/2027-02-01 {old}")
    assert day.look(write(text)) and not day.room.unread()
    day.next()
    day.room.yes("dana.txt", text)         # answers the old mail, to an address the owner has written to
    asked = next(x for x in box.all("inbox")[old].decode().split("\n") if x.startswith("Message-ID")).split(": ")[1]
    assert f"In-Reply-To: {asked}" in [*box.all("sent").values()][-1].decode()


def test_old_mail_does_not_hide_what_is_newer_or_the_owner_s_own(tmp_path):
    box = Box(tmp_path / "mail")
    for i in range(60):
        box.arrive("Dana <dana@example.org>", "The hall", f"The hall costs {300 + i} euros.", WHEN)
    day = Day(tmp_path)
    (tmp_path / "files/prices.md").write_text("The hall costs clubs 280 euros.")
    day.next()
    day.room.say("The hall costs schools 270 euros.")
    day.mail("The hall costs 400 euros.")
    day.room.fetch()
    found = day.room.search("hall costs euros").split("\n")
    assert {x.split(" costs ")[1] for x in found[:3]} == {"clubs 280 euros.", "schools 270 euros.", "400 euros."}
    assert found[3].endswith("359 euros.") and "more lines have one of these words" in found[-1]
    listed = day.room.call("files", {}, NOW)
    assert "files/prices.md" in listed and "files/old/" not in listed and "And 60 more files" in listed


def test_the_owner_is_told_to_set_aside_only_what_can_be_at_fault(day):
    number = day.mail("Full of BADWORD.", "BADWORD weekly")
    for i in range(TRIES):          # other mail keeps coming
        day.room.model = refuses("BADWORD")
        day.room.look()
        day.mail(f"Soup {i}.", "Lunch")
    assert f"files/mail/{number}.txt is what stops me" in day.told[-1] and day.told[-1].count("is what stops me") == 1 and "tell me what it changes" in day.told[-1]


def test_when_the_model_cannot_be_reached_no_mail_is_blamed(day):
    day.mail("The hall opens at 15:00.")
    for _ in range(TRIES):
        day.room.model = Scripted(breaks)
        day.room.look()
    assert f"{TRIES} times" in day.told[-1] and "set it aside" not in day.told[-1]


def test_a_file_of_the_owner_s_own_in_the_folder_for_old_mail_is_never_set_aside(day):
    (day.top / "files/old").mkdir(exist_ok=True)
    (day.top / "files/old/contract.txt").write_text("Mine.")
    with pytest.raises(Stopped, match="Only a mail"):
        day.room.aside("files/old/contract.txt")
    assert (day.top / "files/old/contract.txt").read_text() == "Mine."


def test_mail_that_comes_after_a_first_start_that_broke_off_is_news(tmp_path, monkeypatch):
    from pathlib import Path
    real, step, broke = Path.write_bytes, 0, True
    while broke:
        step, count, broke, top = step + 1, 0, False, tmp_path / str(step)
        box = Box(top / "mail")
        for i in range(3):
            box.arrive("Dana <dana@example.org>", f"Old {i}", f"It was {i}40.", WHEN)

        def stops(path, data):
            nonlocal count, broke
            count += path.parent.name not in ("inbox", "sent")
            if count == step and path.parent.name not in ("inbox", "sent"):
                broke = True
                raise KeyboardInterrupt
            return real(path, data)
        with monkeypatch.context() as m:
            m.setattr(Path, "write_bytes", stops)
            try:
                Mailroom(top, box, None, "", lambda: NOW)
            except KeyboardInterrupt:
                pass
        started = (top / "mail.json").exists()
        number = box.arrive("Dana <dana@example.org>", "New", "It is 990.", WHEN)
        room = Mailroom(top, box, None, "", lambda: NOW)
        room.fetch()
        assert all(f"{i}40" in room.search(f"{i}40") for i in range(3))
        assert room.unread() == [f"files/mail/{number}.txt"] or not started     # before anything was kept, it hadn't begun
    assert step > 4


def test_old_mail_with_a_broken_date_is_kept_and_the_newest_comes_first(tmp_path):
    box = Box(tmp_path / "mail")
    for when in ("Mon, 07 Dec 2026 09:00:00 +0100", "Tue, 03 Nov 2026 09:00:00 +0100", "no day", ""):      # the numbers don't follow the dates
        (box.top / f"inbox/{len(box.all('inbox')):05}.eml").write_bytes(f"From: a@b.c\nDate: {when}\nSubject: x\n\nIt costs 1 euro.".encode())
    found = [x.split(":")[0] for x in Day(tmp_path).room.search("costs").split("\n")]
    assert found[:2] == ["files/old/mail/2026-12-07 00000.txt", "files/old/mail/2026-11-03 00001.txt"] and len(found) == 4


def test_a_second_mail_that_stops_it_is_named_once_the_first_is_set_aside(day):
    def looks():
        for _ in range(TRIES):
            day.room.model = refuses("BADWORD")
            day.room.look()
    first = day.mail("BADWORD.", "One")
    looks()
    second = day.mail("BADWORD.", "Two")
    day.room.aside(f"files/mail/{first}.txt")
    looks()
    assert f"files/mail/{second}.txt is what stops me" in day.told[-1] and first not in day.told[-1]
    day.room.aside(f"files/mail/{second}.txt")
    looks()
    assert not day.room.unread()


def test_an_odd_letter_in_the_date_of_old_mail_stops_nothing(tmp_path):
    box = Box(tmp_path / "mail")
    (box.top / "inbox/00001.eml").write_bytes(b"From: a@b.c\nDate: Mon, 07 D\xe9c 2026 09:00:00 +0100\nSubject: x\n\nIt costs 1 euro.")
    assert "00001.txt: It costs 1 euro." in Day(tmp_path).room.search("costs")


def test_a_search_shows_the_newest_words_of_the_owner_first_and_the_assistant_s_own_last(day):
    for i, (hour, text) in enumerate(((9, "The hall costs 280."), (11, "The hall costs 290."))):
        day.room.clock = lambda: NOW.replace(hour=hour)
        day.next()
        day.room.say(text)
    day.mail("The hall costs 300.")
    day.room.fetch()
    day.room.call("write", {"name": "notes.md", "text": "The hall costs 270."}, NOW)
    found = [x.split("costs ")[1] for x in day.room.search("hall costs").split("\n") if "costs " in x]
    assert found == ["290.", "280.", "300.", "270."]


@pytest.mark.parametrize("why, named", [("stopped: refusal", True), ("stopped: content_filter", True), ("It took too many steps.", False), ("stopped: max_tokens", False)])
def test_a_mail_is_blamed_only_when_the_model_refused(day, why, named):
    def stops(_):
        raise RuntimeError(why)
    day.mail("The hall opens at 15:00.")
    for _ in range(TRIES):
        day.room.model = Scripted(stops)
        day.room.look()
    assert ("is what stops me" in day.told[-1]) is named
