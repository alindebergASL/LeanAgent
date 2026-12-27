"""What the screen must hold: what is due can't get lost or made up, the sentences under a letter are really there, and the owner's words stay."""
import random
from email import message_from_bytes, policy

import pytest

from tests.scripted import Scripted

from .checked import Stopped
from .grounds import grounds
from .screen import OWNERS
from .screen_demo import STEPS, Day, due

NEW, OLD = ["jon@halden.example.org"], {"00001", "00002", "00003"}
LIST = due("2027-01-29", "Ilse", "Sends the list", 4, "I'll send you the list of the food stalls by Friday.")


@pytest.fixture
def day(tmp_path):
    return Day(tmp_path / "days")


def tries(day, *calls):
    """One job that makes these calls, after it has read everything. Gives the answers."""
    desk, got = day.desk, []
    steps = [("files", {})], [("read", {"name": n}) for n in desk.names()], [*calls], lambda answers: got.extend(answers) or "Done."
    desk.work("Do it.", Scripted(*steps), desk.clock(), desk.rules, owner=False)
    return got


def texts(day, folder="letters/"):
    return {n[len(folder):]: p.read_text() for n, p in day.desk.names().items() if n.startswith(folder)}


def rewrite(day, name, body):
    page = {x["name"]: x for x in day.desk.view()["letters"]}[name]
    day.desk.edit(name, page["text"], page["to"], page["subject"], body)


# What is due

def test_the_list_is_sorted_and_says_what_is_late_without_a_model(day):
    page = day.desk.view()
    assert [(r["name"], r["late"]) for r in page["due"]] == [("due/stall-list.txt", True), ("due/van.txt", False), ("due/insurance.txt", False), ("due/permit.txt", False), ("due/tents.txt", False)]
    day.desk.model = None
    for r in range(2):
        day.time = day.time.replace(day=2, hour=12, minute=r)
        assert [r["name"] for r in day.desk.view()["due"] if r["late"]] == ["due/stall-list.txt", "due/van.txt", "due/insurance.txt"][:2 + r]


@pytest.mark.parametrize("text, why", [
    (LIST.replace("by Friday", "by Monday"), "isn't in"), (LIST.replace("00004", "00099"), "no mail"), (LIST.replace("files/mail/00004.txt", "due/tents.txt"), "no mail"),
    (LIST.replace("2027-01-29", "Friday"), "Write the day"), ("Ilse sends the list on Friday.", "needs the lines"), (LIST.replace("I'll send you the list of the food stalls by Friday.", "you"), "isn't in"),
    (LIST + "Closed: files/mail/00005.txt\n\"the list is here\"\n", "isn't in"), (LIST + "Closed: files/mail/00005.txt\n", "isn't in"), (LIST + "Closed: You\n", "no mail")])
def test_a_line_whose_sentence_is_not_there_is_refused(day, text, why):
    before = texts(day, "due/")
    answer, = tries(day, ("write", {"name": "due/stall-list.txt", "text": text}))
    assert answer.startswith("Not done.") and why in answer and texts(day, "due/") == before


def test_nothing_leaves_the_list_unseen(day):
    assert "how it ended" in tries(day, ("remove", {"name": "due/stall-list.txt"}))[0]
    day.next(), day.next()
    page = day.desk.view()
    assert [(r["name"], r["why"]) for r in page["closed"]] == [("due/stall-list.txt", "here is the list of the food stalls.")]
    day.time = day.time.replace(day=8)
    assert day.desk.view()["closed"]
    day.time = day.time.replace(day=9, hour=23)
    assert not day.desk.view()["closed"]


def test_a_line_the_owner_garbled_is_still_shown(day):
    (day.desk.desk / "due/tents.txt").write_text("ring Milo about the tents")
    first = day.desk.view()["due"][0]
    assert first["what"] == "ring Milo about the tents" and first["late"]
    day.desk.done("due/tents.txt")
    assert "due/tents.txt" in [r["name"] for r in day.desk.view()["closed"]]


def test_done_and_back_again(day):
    before = texts(day, "due/")
    day.desk.done("due/insurance.txt")
    assert tries(day, ("write", {"name": "due/insurance.txt", "text": before["insurance.txt"]})) == [OWNERS]
    assert "due/insurance.txt" in [r["name"] for r in day.desk.view()["closed"]]
    day.desk.reopen("due/insurance.txt")
    assert texts(day, "due/") == before and not day.desk.owners("due/insurance.txt")


def test_a_day_that_moved_says_what_it_was(day):
    for _ in STEPS[1:]:
        day.desk.view(opening=True)
        day.next()
    row = next(r for r in day.desk.view(opening=True)["due"] if r["name"] == "due/permit.txt")
    assert (row["by"], row["was"]) == ("2027-02-05", "3 February")


def test_the_story_goes_on_when_the_owner_sends_letters(day):
    """Each letter that goes takes a number in the mailbox, so the mails after it get other numbers than in a play without it."""
    for letter in day.desk.view()["letters"]:
        if letter["word"] == "GO":
            day.desk.yes(letter["name"], letter["text"], letter["word"], letter["new"])
    notices = [day.next()["notice"] for _ in STEPS[1:]]
    assert ["north gate" in notices[0], "Ilse's list" in notices[1], "permit" in notices[3]] == [True] * 3
    page = day.desk.view()
    assert [r["name"] for r in page["closed"]] == ["due/stall-list.txt"] and {r["name"]: r["by"] for r in page["due"]}["due/permit.txt"] == "2027-02-05"
    assert {x["name"]: x["new"] for x in page["letters"]}["jon-2.txt"] == []       # they have written to Jon by now


# The owner's words

def test_the_assistant_cant_change_a_letter_the_owner_wrote_in(day):
    rewrite(day, "jon.txt", "Hello Jon,\n\nfrom 13:00, and bring cake.")
    mine = texts(day)["jon.txt"]
    assert tries(day, ("write", {"name": "letters/jon.txt", "text": mine.replace("13", "15")}), ("remove", {"name": "letters/jon.txt"}), ("write", {"name": "./letters//jon.txt", "text": mine})) == [OWNERS] * 3
    day.next()
    assert texts(day)["jon.txt"] == mine and day.desk.word("jon.txt")[:4] == "WAIT"
    with pytest.raises(Stopped, match="north gate"):
        day.desk.yes("jon.txt", mine, new=NEW)
    day.desk.yes("jon.txt", mine, day.desk.word("jon.txt"), NEW)
    assert "bring cake" in day.box.all("sent").popitem()[1].decode()


def test_an_address_they_never_wrote_to_is_shown_and_needs_their_word(day):
    """Tobias has written to Ilse, Milo and Petra before, and never to Jon."""
    page = {x["name"]: x for x in day.desk.view()["letters"]}
    assert {n: x["new"] for n, x in page.items()} == {"jon.txt": NEW, "milo.txt": [], "ilse.txt": []}
    jon, ilse = page["jon.txt"], page["ilse.txt"]
    assert "error" in day.do("yes", {"name": "jon.txt", "text": jon["text"], "word": jon["word"]}) and not day.box.all("sent").keys() - OLD
    assert "ok" in day.do("yes", {"name": "ilse.txt", "text": ilse["text"], "word": ilse["word"], "new": []})
    assert "ok" in day.do("yes", {"name": "jon.txt", "text": jon["text"], "word": jon["word"], "new": jon["new"]})
    assert len(day.box.all("sent").keys() - OLD) == 2


def test_an_address_they_change_is_looked_up_again(day):
    page = {x["name"]: x for x in day.desk.view()["letters"]}["ilse.txt"]
    day.desk.edit("ilse.txt", page["text"], "ilse@stals.example.org", page["subject"], page["body"])
    page = {x["name"]: x for x in day.desk.view()["letters"]}["ilse.txt"]
    assert page["new"] == ["ilse@stals.example.org"]
    with pytest.raises(Stopped, match="never written to ilse@stals"):
        day.desk.yes("ilse.txt", page["text"], page["word"], NEW)


def test_an_address_line_that_cant_be_read_doesnt_close_the_screen(day):
    path = day.desk.desk / "letters/jon.txt"
    path.write_text(path.read_text().replace("To: jon@halden.example.org", "To: jon@halden.example.org, :"))
    page = {x["name"]: x for x in day.desk.view()["letters"]}["jon.txt"]
    assert page["new"] == ["jon@halden.example.org, :"]
    assert "error" in day.do("yes", {"name": "jon.txt", "text": page["text"], "word": page["word"], "new": page["new"]}) and not day.box.all("sent").keys() - OLD


def test_the_same_if_they_wrote_in_the_file_itself(day):
    path = day.desk.desk / "letters/jon.txt"
    path.write_text(path.read_text().replace("Hello", "Dear"))
    day.next()
    assert "Dear Jon" in path.read_text() and "13:00" in path.read_text()


def test_it_lasts_over_a_new_start_and_can_be_given_back(day, tmp_path):
    rewrite(day, "jon.txt", "Hello Jon,\n\nfrom 13:00.")
    again = type(day.desk)(day.desk.top, day.box, day.desk.model, "", lambda: day.time)
    assert again.owners("letters/jon.txt")
    day.desk.back("jon.txt", texts(day)["jon.txt"])
    day.next()
    assert "15:00" in texts(day)["jon.txt"]


def test_an_edit_of_a_letter_that_changed_meanwhile_is_refused_and_one_in_a_job_too(day):
    old = texts(day)["jon.txt"]
    day.next()
    new = texts(day)["jon.txt"]
    with pytest.raises(Stopped, match="changed while"):
        day.desk.edit("jon.txt", old, "jon@halden.example.org", "Van", "From 13:00.")
    with day.desk._alone(), pytest.raises(Stopped, match="working"):
        day.desk.edit("jon.txt", new, "jon@halden.example.org", "Van", "From 13:00.")
    assert texts(day)["jon.txt"] == new


def test_an_edit_keeps_what_the_letter_answers_and_cant_add_a_line_to_its_head(day):
    old = texts(day)["jon.txt"]
    day.desk.edit("jon.txt", old, "jon@halden.example.org", "Van\nCc: all@example.org", "From 13:00.")
    assert texts(day)["jon.txt"] == "To: jon@halden.example.org\nSubject: Van Cc: all@example.org\nAnswers: files/mail/00007.txt\n\nFrom 13:00."
    with pytest.raises(Stopped, match="mail address"):
        day.desk.edit("jon.txt", texts(day)["jon.txt"], "Jon", "Van", "From 13:00.")


@pytest.mark.parametrize("seed", range(40))
def test_whatever_the_owner_does_their_words_stay_and_only_what_they_saw_goes(tmp_path, seed):
    rng, day, theirs, said_yes = random.Random(seed), Day(tmp_path / "days"), {}, []
    for step in range(40):
        page = day.desk.view(opening=rng.random() < .3)
        for name, text in theirs.items():
            assert texts(day).get(name) == text
        does, letter = rng.choice(["next", "start", "edit", "yes", "no", "back", "done", "reopen"]), rng.choice(page["letters"]) if page["letters"] else None
        if does in ("next", "start"):
            day.do(does, {})
        elif does in ("done", "reopen"):
            rows = page["due" if does == "done" else "closed"]
            assert not rows or "ok" in day.do(does, {"name": rng.choice(rows)["name"]})
        elif letter and does == "edit":
            assert "ok" in day.do("edit", {"name": letter["name"], "old": letter["text"], "to": letter["to"], "subject": letter["subject"], "body": f"{letter['body']} Edit {step}, 13:00."})
            theirs[letter["name"]] = texts(day)[letter["name"]]
        elif letter:
            answer = day.do(does, {"name": letter["name"], **({} if does == "no" else {"text": letter["text"]}), **({"word": letter["word"], "new": (confirmed := letter["new"] if rng.random() < .7 else [])} if does == "yes" else {})})
            assert does != "yes" or "ok" not in answer or confirmed == letter["new"]
            if "ok" in answer:
                theirs.pop(letter["name"], None)
                said_yes += [letter["text"].partition("\n\n")[2].strip()] * (does == "yes")
    went = [message_from_bytes(raw, policy=policy.default).get_content().strip() for number, raw in day.box.all("sent").items() if number not in OLD]
    assert went == said_yes
    assert {r["name"] for r in day.desk.view()["due"] + day.desk.view()["closed"]} == set(day.desk.names()) & {f"due/{n}.txt" for n in ("stall-list", "van", "insurance", "permit", "tents")}


# The sentences under a letter

FILES = {"files/plan.md": "Suppliers set up on Friday 26 February from 13:00, by the north gate.\nTents: 1,980 euros.\n",
         "files/mail/1.txt": "From: Petra <petra@harbour.example>\nDate: Mon, 01 Feb 2027 09:15:00 +0100\n\nFor the Spring Market the music ends at 16:00. A tent costs 42 euros.\n"}


def look(body):
    found, missing = grounds(f"To: petra@harbour.example\nSubject: Set-up\n\n{body}", FILES)
    return {w: x["words"][:12] for x in found for w in x["for"]}, missing


def test_figures_are_found_however_they_are_written():
    assert look("Suppliers come on 26 Feb. at 1 pm.") == ({"petra@harbour.example": "From: Petra ", "26 Feb": "Suppliers se", "1 pm": "Suppliers se"}, [])
    assert look("The tents are €1980.")[0]["€1980"] == "Tents: 1,980"
    assert look("Suppliers come on the 26th.")[1] == []


def test_a_figure_about_something_else_is_no_ground():
    assert look("We brief the stewards at 16:00.")[1] == ["16:00"]
    assert look("There is a tent for 42 singers.")[1] == ["42"]
    assert look("The deposit is 595 euros.")[1] == ["595 euros"]


def test_known_gap_an_old_sentence_is_a_ground_too():
    """The plan is out of date once Bram writes that nobody can come in before 15:00. The sentence shows where 13:00 is from, not that it still holds."""
    assert look("Suppliers set up from 13:00.")[1] == []


def test_known_gap_only_figures_are_looked_up():
    assert look("Use the south gate. Petra has agreed to everything.") == ({"petra@harbour.example": "From: Petra "}, [])
