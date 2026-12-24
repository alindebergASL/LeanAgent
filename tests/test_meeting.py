"""Watching a folder for one meeting, and keeping the owner's edits on the agenda."""
import io
import json
import os
import re
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from leanagent import Desk, Refused
from leanagent.__main__ import listing, main
from leanagent.meeting import Busy
from leanagent.models import Reply

from .scripted import Scripted

START, UNTIL = datetime(2027, 1, 18, 9), datetime(2027, 1, 21, 10)
PLAN = "# Review\n\n- Slide by Mei\n- Budget by Luis\n"
READ = [("read", {"name": "plan.md"})]


def part(answers, words):
    return next(int(n) for n, text in re.findall(r"^#(\d+)\b.*\n((?:\|.*\n?)+)", "\n".join(answers), re.M) if words in text)


def agenda(text, words="Mei", more=()):
    return lambda answers: [("agenda", {"text": text, "uses": [part(answers, words)]}), *more]


class MeetingCase(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.top = Path(temporary.name).resolve()
        self.files = self.top / "files"
        self.files.mkdir()
        self.plan = self.files / "plan.md"
        self.plan.write_text(PLAN)
        self.desk = Desk.init(self.top / "desk", files=self.files)
        self.addCleanup(self.desk.close)
        self.meeting.begin("Review", UNTIL, START)
        self.now = START

    @property
    def meeting(self):
        return self.desk.meeting

    @property
    def page(self):
        return self.desk.folder / "agenda.md"

    def check(self, *steps, **limits):
        self.now += timedelta(minutes=15)
        self.model = Scripted(*steps)
        return self.meeting.check(self.model, self.now, **limits)

    def first(self, text="- Slide: promised by Mei"):
        self.check(READ, agenda(text), "Written.")

    def text(self):
        return self.meeting.text(self.meeting.number())

    def edit(self, was, now):
        self.assertIn(was, self.page.read_text())
        self.page.write_text(self.page.read_text().replace(was, now))

    def asked(self):
        return bool(getattr(self.model, "requests", ()))


class Checking(MeetingCase):
    def test_the_model_is_asked_only_when_something_is_different(self):
        self.first()
        self.check()
        os.utime(self.plan, (1, 1))
        self.check()
        self.assertFalse(self.asked())
        (self.files / "new.txt").write_text("Room 4.")
        self.check("Nothing for the agenda.")
        self.assertIn("new.txt: new", self.model.history[0])
        self.check()
        self.assertFalse(self.asked())

    def test_work_that_was_done_is_told_even_in_the_same_words(self):
        self.first()
        for n in range(2):
            (self.files / f"{n}.txt").write_text("Room 4.")
            self.assertTrue(self.check("Done.").news)

    def test_the_news_is_the_parts_that_are_new(self):
        self.first()
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))
        self.check(READ, agenda("- Slide: promised by Dara", "Dara"), "Done.")
        self.assertRegex(self.model.history[0], "plan.md: changed, 1 earlier part changed or gone\n#[0-9]+\n[|] - Slide by Dara")
        self.assertNotIn("Luis", self.model.history[0])
        self.assertEqual(self.desk.look(self.meeting.number()).state, "current")

    def test_what_the_last_agenda_relied_on_counts_without_being_opened_again(self):
        self.first()
        (self.files / "room.txt").write_text("Room 4.")
        self.check([("read", {"name": "room.txt"})], agenda("- Slide: promised by Mei\n- Room 4", "Room 4"), "Done.")
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))
        self.desk._catch_up()
        self.assertIn("on hold", self.desk.look(self.meeting.number()).state)

    def test_a_file_that_is_gone_is_news(self):
        (self.files / "new.txt").write_text("Room 4.")
        self.first()
        (self.files / "new.txt").unlink()
        self.check("Noted.")
        self.assertIn("new.txt: no longer there", self.model.history[0])

    def test_without_an_agenda_it_says_so_and_does_not_ask_again_and_again(self):
        self.assertIn("NO AGENDA", self.check("I could not.").text)
        self.check()
        self.assertFalse(self.asked())

    def test_an_item_that_falls_due_is_news_once(self):
        self.check(READ, lambda a: [("add", {"text": "Budget.", "uses": [part(a, "Luis")], "page": {
            "kind": "owed", "who": "Luis", "due": "2027-01-18"}}), *agenda("- Budget: Luis", "Luis")(a)], "Done.")
        self.now += timedelta(days=1)
        self.check("Luis is late.")
        self.assertIn("Overdue since the last check: #", self.model.history[0])
        self.check()
        self.assertFalse(self.asked())

    def test_a_correction_in_the_memory_is_news(self):
        fact = self.desk.memory.tell("The room is 4.")
        self.check([("open", {"number": fact})], [("agenda", {"text": "- Room 4", "uses": [fact]})], "Done.")
        new = self.desk.memory.memory.owner().add("The room is 5.", [fact]).number
        self.check([("open", {"number": new})], [("agenda", {"text": "- Room 5", "uses": [new]})], "Done.")
        self.assertIn(f"with these changes in uses. Open those you were not shown: #{new}", self.model.history[0])
        self.assertEqual((self.desk.look(self.meeting.number()).state, self.text()), ("current", "- Room 5"))

    def test_a_change_that_was_not_opened_leaves_it_on_hold_and_the_owner_is_told_once(self):
        fact = self.desk.memory.tell("The room is 4.")
        self.check([("open", {"number": fact})], [("agenda", {"text": "- Room 4", "uses": [fact]})], "Done.")
        self.desk.memory.memory.owner().add("The room is 5.", [fact])
        report = self.check([("agenda", {"text": "- Room 4, still", "uses": []})], "All is well.")
        self.assertIn("THE AGENDA IS OUT OF DATE", report.text)
        self.assertIn("OUT OF DATE", self.page.read_text())
        self.check()
        self.assertFalse(self.asked())

    def _note(self, uses):
        """The budget moves to Friday after a check in which this note was written from what the job
        itself shows, with nothing read or opened. Its state after that."""
        self.first("- Budget: Luis, Tuesday")
        self.plan.write_text(PLAN.replace("by Luis", "by Luis, due Wednesday"))

        def write(job):
            self.job = job
            news, now = (int(re.search(x, job)[1]) for x in (r"#(\d+)\n\| - Budget by Luis, due Wed", r"agenda now, #(\d+)"))
            return [("draft", {"text": "Dear Dana, the budget comes on Wednesday.", **uses(news, now)})]

        self.check(write, "Done.")
        note = [n for n in self.desk._drafts if "Dana" in self.desk.look(n).text][0]
        self.assertEqual("current", self.desk.look(note).state)
        self.plan.write_text(PLAN.replace("by Luis", "by Luis, due Friday"))
        self.desk._catch_up()
        return self.desk.look(note)

    def test_a_note_written_from_the_news_in_the_job_waits_when_that_changes(self):
        self.assertIn("on hold", self._note(lambda news, now: {"uses": [news]}).state)

    def test_so_does_one_that_lists_nothing(self):
        self.assertIn("on hold", self._note(lambda news, now: {}).state)

    def test_a_note_that_lists_the_agenda_waits_for_what_that_rests_on(self):
        self.first()
        (self.files / "room.txt").write_text("Room 4.")

        def write(job):
            return [("draft", {"text": "Dear Dana, Mei has the slide.",
                               "uses": [int(re.search(r"agenda now, #(\d+)", job)[1])]})]

        self.check(write, "Done.")
        note = [n for n in self.desk._drafts if "Dana" in self.desk.look(n).text][0]
        self.check()                         # nothing is different, so the agenda and the note stand
        self.assertEqual("current", self.desk.look(note).state)
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))
        self.desk._catch_up()
        self.assertIn("on hold", self.desk.look(note).state)
        self.check(READ, agenda("- Slide: promised by Dara", "Dara"), "Done.")
        self.assertIn("on hold", self.desk.look(note).state)

    def test_a_check_that_goes_on_still_knows_what_the_job_shows(self):
        self.first()
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))
        def breaks_off(_):
            raise ConnectionError("gone")
        self.check(READ, breaks_off)
        self.check([("draft", {"text": "Dear Dana, Dara has the slide."})], "Done.")
        note = [n for n in self.desk._drafts if "Dana" in self.desk.look(n).text][0]
        self.plan.write_text(PLAN.replace("by Mei", "by Noor"))
        self.desk._catch_up()
        self.assertIn("on hold", self.desk.look(note).state)

    def test_a_draft_that_begins_like_the_agenda_is_not_taken_for_it(self):
        self.first()
        number = self.meeting.number()
        model = Scripted([("draft", {"text": self.meeting.state["title"] + "\nDear Dana, join us."})], "Done.")
        self.assertEqual((), self.desk.work("Invite Dana.", model).drafts)
        self.assertIn("heading of the agenda", model.results[0])
        self.assertEqual(number, self.meeting.number())

    def test_drafts_only_counts_the_agendas_that_were_replaced(self):
        self.first()
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))
        self.check(READ, agenda("- Slide: promised by Dara", "Dara"), "Done.")
        shown = listing(self.desk.drafts())
        self.assertNotIn("promised by Mei", shown)
        self.assertIn("promised by Dara", shown)
        self.assertIn("Not shown: 1 earlier version ", shown)

    def test_only_the_check_can_write_the_agenda(self):
        self.first()
        number = self.meeting.number()
        model = Scripted([("agenda", {"text": "x", "uses": []}), ("draft", {"text": "x", "replaces": number})], "Done.")
        self.desk.work("Something else.", model)
        self.assertNotIn("agenda", [t["name"] for t in model.tools])
        for answer in model.results:
            self.assertTrue(answer.startswith("Not done."), answer)
        self.assertEqual(self.meeting.number(), number)

    def test_it_stops_at_the_time_that_was_set(self):
        self.first()
        self.plan.write_text("Everything is different.")
        self.now = UNTIL
        self.assertIn("has ended", self.check().text)
        self.assertFalse(self.asked())
        self.assertIn("The watch has ended. The folder was last checked Monday 18 January 2027, 09:15.", self.page.read_text())

    def test_one_meeting_at_a_time_and_its_end_can_be_moved(self):
        with self.assertRaisesRegex(ValueError, "still being watched"):
            self.meeting.begin("Another", UNTIL, START)
        with self.assertRaisesRegex(ValueError, "has passed"):
            self.meeting.begin("Review", START, START)
        self.first()
        number = self.meeting.number()
        self.meeting.begin("Review", UNTIL + timedelta(days=1), START)
        self.assertEqual((self.meeting.number(), self.meeting.until.day), (number, 22))

    def test_two_checks_do_not_run_side_by_side(self):
        def meanwhile(_):
            with self.assertRaises(Busy):
                Desk(self.desk.folder).meeting.check(Scripted("Mine."), self.now)
            return "Done."
        self.check(meanwhile)


class Edits(MeetingCase):
    def test_a_line_of_the_owners_stays_and_a_line_they_took_out_stays_out(self):
        self.first("- Slide: promised by Mei\n- Lunch")
        self.edit("- Lunch", "- Ask about the price, quietly")
        self.check()
        self.assertFalse(self.asked())
        self.assertIn("- Ask about the price", self.text())
        self.plan.write_text(PLAN + "- Tea by Omar\n")
        self.check(READ, agenda("- Tea"), [("agenda", {"text": "- Tea\n- Lunch\n- Ask about the price, quietly", "uses": []})],
                   [("agenda", {"text": "- Tea\n- Ask about the price, quietly", "uses": []})], "Done.")
        said = [a for turn in self.model.history if isinstance(turn, list) for a in turn if isinstance(a, tuple)]
        self.assertIn("Keep each as a line of its own, word for word:\n| - Ask about the price", str(said).replace("\\n", "\n"))
        self.assertIn("took these lines out. Leave them out:\n| - Lunch", str(said).replace("\\n", "\n"))
        self.assertIn("- Tea\n- Ask about the price, quietly", self.page.read_text())

    def test_what_the_owner_wrote_goes_in_no_other_draft_note_or_page(self):
        self.first()
        self.edit("- Slide: promised by Mei", "- Slide: promised by Mei\n- Would they take a price rise of 4%?")
        self.check()
        model = Scripted([("draft", {"text": "Hello. - Would they take a\nprice rise of 4%? Thanks"}),
                          ("add", {"text": "- Would they take a price rise of 4%?"})], "Done.")
        self.desk.work("Write to them.", model)
        for answer in model.results:
            self.assertIn("which is private", answer)

    def test_a_line_without_its_dash_or_taken_out_since_is_turned_down_too(self):
        self.first()
        self.edit("- Slide: promised by Mei", "- Slide: promised by Mei\n- We would go down to 40,000 if pushed")
        self.check()
        said = [("draft", {"text": "Hello. We would go down to 40,000 if pushed. Thanks"})]
        self.desk.work("Write to them.", model := Scripted(said, "Done."))
        self.assertIn("which is private", model.results[0])
        self.edit("\n- We would go down to 40,000 if pushed", "")
        self.check()
        self.desk.work("Write to them.", model := Scripted(said, "Done."))
        self.assertIn("which is private", model.results[0])

    def test_every_job_is_told_which_lines_are_private(self):
        def told():
            self.desk.work("Write.", model := Scripted("Done."))
            return model.system.partition("They are private.")[2]
        self.assertEqual(told(), "")
        self.first()
        self.edit("- Slide: promised by Mei", "- Slide: promised by Mei\n- Luis is leaving")
        self.check()
        self.edit("- Luis is leaving", "- Bo is leaving")
        self.plan.write_text(PLAN + "- Tea by Omar\n")
        self.check(READ, "Done.")
        in_a_check, after = self.model.system, told()
        self.now = UNTIL
        self.check()
        self.meeting.begin("Review", UNTIL + timedelta(days=7), UNTIL)
        for text in (in_a_check, after, told()):
            self.assertIn("| - Bo is leaving", text)
            self.assertIn("| - Luis is leaving", text)     # no longer on it, and still private
            self.assertNotIn("Slide", text)

    def test_a_line_the_owner_has_just_written_is_private_in_a_job_begun_at_once(self):
        self.first()
        self.edit("- Slide: promised by Mei", "- Slide: promised by Mei\n- We would go down to 40,000 if pushed")
        said = [("draft", {"text": "Hello. We would go down to 40,000 if pushed. Thanks"})]
        self.desk.work("Write to them.", model := Scripted(said, "Done."))    # no check or listing in between
        self.assertIn("| - We would go down to 40,000 if pushed", model.system.partition("They are private.")[2])
        self.assertIn("which is private", model.results[0])

    def test_an_edit_during_a_check_is_not_lost(self):
        self.first()
        self.plan.write_text(PLAN + "- Tea by Omar\n")

        def meanwhile(answers):
            self.edit("- Slide", "- Mine\n- Slide")
            return agenda("- Slide: promised by Mei\n- Tea", "Omar")(answers)
        self.check(READ, meanwhile, "Done.")
        self.assertIn("- Mine", self.page.read_text())
        self.assertNotIn("- Tea", self.page.read_text())
        report = self.check("Done.")          # the model forgets them: nothing is overwritten
        self.assertIn("YOUR LAST EDITS ARE NOT TAKEN IN YET", report.text)
        self.assertIn("- Mine", self.page.read_text())
        self.check()
        self.assertFalse(self.asked())
        self.plan.write_text(PLAN + "- Tea by Omar at 4\n")
        self.check(READ, agenda("- Mine\n- Slide: promised by Mei\n- Tea at 4", "Omar"), "Done.")
        self.assertIn("- Mine\n- Slide: promised by Mei\n- Tea at 4", self.page.read_text())

    def test_an_edit_does_not_free_an_agenda_that_is_on_hold(self):
        self.first()
        self.plan.write_text(PLAN.replace("Mei", "Dara"))
        self.edit("- Slide", "- Mine\n- Slide")
        with self.assertRaises(Refused):
            self.desk.approve(self.meeting.number())
        self.assertIn("- Mine", self.text())
        with self.assertRaises(Refused):
            self.desk.approve(self.meeting.number())

    def test_an_edit_to_an_agenda_that_was_brought_up_to_date_leaves_it_standing(self):
        self.first()
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))
        self.check(READ, agenda("- Slide: promised by Dara", "Dara"), "Done.")
        self.edit("by Dara", "by Dara, says Mei")
        self.meeting.fold()
        self.assertEqual("current", self.desk.look(self.meeting.number()).state)

    def test_approving_takes_the_last_edit_with_it(self):
        self.first()
        old = self.meeting.number()
        self.edit("- Slide", "- Mine\n- Slide")
        with self.assertRaises(Refused):
            self.desk.approve(old)
        self.assertIn("- Mine", self.desk.approve(self.meeting.number()).read_text())

    def test_a_page_the_owner_began_is_kept(self):
        self.page.write_text("- My first point\n")
        self.check(READ, agenda("- My first point\n- Slide"), "Done.")
        self.assertIn("The owner has begun one:\n| - My first point", self.model.history[0])
        self.assertEqual(self.text(), "- My first point\n- Slide")

    def test_an_emptied_or_deleted_page_is_put_back(self):
        self.first()
        for spoil in (self.page.unlink, lambda: self.page.write_text("")):
            spoil()
            self.check()
            self.assertIn("- Slide", self.page.read_text())


class Trouble(MeetingCase):
    def test_an_outage_is_told_once_and_nothing_is_taken_for_gone(self):
        self.first()
        away = self.top / "away"
        for lose in (lambda: self.files.rename(away), lambda: (self.files.rename(away), self.files.mkdir())):
            lose()
            told = [self.check() for _ in range(3)]
            self.assertEqual([r.news for r in told], [True, False, False])
            self.assertIn("can't be reached", self.page.read_text())
            if self.files.exists():
                self.files.rmdir()
            away.rename(self.files)
            back = self.check()
            self.assertEqual((back.news, back.text, self.asked()), (True, "The folder can be reached again.\nNothing has changed.", False))
            self.assertNotIn("can't be reached", self.page.read_text())
            self.assertEqual(self.desk.look(self.meeting.number()).state, "current")

    def test_a_folder_that_goes_away_during_a_check_is_an_outage_and_the_check_goes_on_later(self):
        def lose(_):
            self.files.rename(self.top / "away")
            return READ
        self.assertIn("can't be reached", self.check(READ, lose).text)
        (self.top / "away").rename(self.files)
        self.check(READ, agenda("- Slide"), "Done.")
        self.assertEqual(self.text(), "- Slide")
        self.assertEqual(len(list((self.desk.folder / "jobs").iterdir())), 1)

    def test_a_check_that_reached_its_limit_goes_on_only_when_allowed_more(self):
        self.assertIn("--tokens", self.check(READ, steps=1).text)
        with self.assertRaisesRegex(ValueError, "Allow it more"):
            self.check(steps=1)
        self.check(READ, agenda("- Slide"), "Done.", steps=5)
        self.assertEqual(self.text(), "- Slide")

    def test_a_refusal_is_not_tried_again_until_something_changes(self):
        self.first()
        self.plan.write_text(PLAN + "- Tea by Omar\n")
        report = self.check(Reply("", (), "stopped: refusal", 10, ""))
        self.assertRegex(report.text, "not in the agenda:\nplan.md: changed\n#[0-9]+\n[|] - Tea by Omar")
        self.assertIn("NOT EVERYTHING IS IN HERE", self.page.read_text())
        self.check()
        self.assertFalse(self.asked())
        self.plan.write_text(PLAN + "- Tea by Omar\n- Cake\n")
        self.check("Done.")
        self.assertIn("Tea", self.model.history[0])     # what was missed is told again
        self.assertNotIn("NOT EVERYTHING", self.page.read_text())

    def test_a_check_that_read_something_erased_since_is_begun_again(self):
        secret = self.desk.memory.tell("Margin on this is 30 percent")

        def fail(_):
            raise ConnectionError("no network")
        self.check([("open", {"number": secret})], fail)
        self.desk.memory.memory.owner().erase(secret)
        self.check(READ, agenda("- Slide"), "Done.")
        self.assertNotIn("Margin", str(self.model.requests))
        self.assertEqual(self.text(), "- Slide")

    def test_killed_at_any_moment_the_next_check_puts_it_right(self):
        """Kill the program before each write to the disk that a check makes."""
        def steps():
            return [READ, agenda("- Slide: Mei"), "Written."]

        def begin(where):
            desk = Desk.init(where, files=self.files)
            desk.meeting.begin("Review", UNTIL, START)
            return desk
        for at in range(1, 200):
            where = self.top / f"killed-{at}"
            begin(where).close()
            if not (child := os.fork()):
                left = [at]

                def maybe():
                    left[0] -= 1
                    if not left[0]:
                        os._exit(9)
                write, replace, fsync = Path.write_text, Path.replace, os.fsync
                with patch.object(Path, "write_text", lambda *a, **k: (maybe(), write(*a, **k))[1]), \
                        patch.object(Path, "replace", lambda *a: (maybe(), replace(*a))[1]), \
                        patch("os.fsync", lambda fd: (fsync(fd), maybe())):
                    try:
                        Desk(where).meeting.check(Scripted(*steps()), START)
                    finally:
                        os._exit(0)
            _, status = os.waitpid(child, 0)
            desk = Desk(where)
            with self.subTest(killed_at=at):
                [*jobs] = (where / "jobs").iterdir()
                done = [json.loads(x) for x in jobs[0].read_text().splitlines()] if jobs else []
                replies = sum(e["event"] == "reply" for e in done)
                desk.meeting.check(Scripted(*steps()[replies:]), START + timedelta(minutes=1))
                self.assertEqual(desk.meeting.text(desk.meeting.number()), "- Slide: Mei")
                self.assertIn("- Slide: Mei", (where / "agenda.md").read_text())
                self.assertIsNone(desk.meeting.state["job"])
                self.assertEqual(len([look for _, look in desk.drafts() if look.state == "current"]), 1)
            desk.close()
            if os.waitstatus_to_exitcode(status) == 0:
                break
        self.assertGreater(at, 10)


class Telling(MeetingCase):
    def test_the_owner_gets_the_assistants_message_whatever_its_length(self):
        long = "word " * 300
        self.assertEqual(self.check(READ, agenda("- Slide: promised by Mei"), long).text, long)

    def test_the_assistant_is_shown_what_the_owner_was_told_last(self):
        self.check(READ, agenda("- Slide: promised by Mei"), "Mei promised the slide.")
        (self.files / "new.txt").write_text("Room 4.")
        self.check("Room 4 is news.")
        self.assertIn("told last time:\n| Mei promised the slide.", self.model.history[0])
        self.now = UNTIL
        self.check()
        self.meeting.begin("Review", UNTIL + timedelta(days=7), UNTIL)
        self.check("Nothing.")
        self.assertNotIn("told last time", self.model.history[0])

    def test_the_assistant_is_told_what_is_due_and_the_owner_only_gets_its_own_words_and_the_drafts(self):
        page = lambda text, due, **more: ("add", {"text": text, "uses": [], "page": {"due": due, **more}})
        note = lambda **more: ("draft", {"text": "To: Ann\nIs the room booked?", "uses": [], **more})
        report = self.check(READ, agenda("- Slide: Mei", more=[
            page("Book the room.", "2027-01-18", kind="owed", who="Ann"),
            page("The budget.", "2027-01-19", kind="owed", who="Luis"),
            page("It came at 11.05. Do you approve the slide? It is early.", "2027-01-18", kind="to decide")]),
            [note()], lambda _: [note(replaces=[*self.desk._drafts][-1])], "Ann has not booked the room.")
        self.assertRegex(report.text, r"\AAnn has not booked the room\.\nDrafts to read: #\d+ \(To: Ann\)\Z")
        (self.files / "new.txt").write_text("Room 4.")
        self.check("Nothing.")
        told = self.model.history[0].split("Due today or overdue")[1]
        self.assertIn("Ann, due Monday 18 January 2027: Book the room.", told)
        self.assertRegex(told, r"- #\d+, due Monday 18 January 2027: Do you approve the slide\?")
        self.assertNotIn("The budget.", told)


class NextWeek(MeetingCase):
    def test_what_is_owed_carries_over_and_the_owners_lines_do_not(self):
        self.check(READ, lambda a: [("add", {"text": "Budget.", "uses": [part(a, "Luis")], "page": {
            "kind": "owed", "who": "Luis", "due": "2027-01-25"}}), *agenda("- Budget: Luis", "Luis")(a)], "Done.")
        self.edit("- Budget", "- Private\n- A private point of the owner's\n- Budget")
        self.now = UNTIL
        self.check()
        old = self.meeting.number()
        self.meeting.begin("Review", UNTIL + timedelta(days=7), UNTIL)
        self.assertIsNone(self.meeting.number())
        self.check([("agenda", {"text": "- Budget\n- Private", "uses": []}),
                    ("draft", {"text": "- A private point of the owner's"})],
                   [("agenda", {"text": "- Budget", "uses": []})], "Done.")
        refused = self.model.history[2]
        self.assertIn("for an earlier meeting", refused[0][1])
        self.assertIn("which is private", refused[1][1])
        self.assertIn(f"The agenda of the last meeting is #{old}", self.model.history[0])
        self.assertIn("owed · Luis", self.model.history[0])
        self.assertNotIn("Private", self.page.read_text())
        [kept] = self.desk.folder.glob("agenda-*.md")
        self.assertIn("- Private", kept.read_text())


class CommandLine(MeetingCase):
    def run_(self, *args, model=None):
        with patch("sys.argv", ["leanagent", str(self.desk.folder), *args]), redirect_stdout(io.StringIO()) as out, \
                patch("leanagent.__main__.choose", lambda *_: model):
            main()
        return out.getvalue()

    def test_a_meeting_from_beginning_to_end(self):
        end = datetime.now() + timedelta(seconds=1.5)
        self.meeting.begin("Review", UNTIL, START)
        self.now = UNTIL
        self.check()
        self.run_("meeting", "Another review", "--until", end.isoformat())
        said = self.run_("watch", "--model", "scripted", "--every", "0.005", model=Scripted(READ, lambda a: [
            ("add", {"text": "Budget.", "uses": [part(a, "Luis")], "page": {"kind": "owed", "who": "Luis"}}),
            *agenda("- Budget: Luis", "Luis")(a)], "Written."))
        self.assertEqual((said.count("Written."), said.count("has ended"), said.count("Nothing has changed")), (1, 1, 0))
        status = self.run_("meeting")
        self.assertIn("· ended", status)
        number = re.search(r"\| #(\d+) · owed", status)[1]
        self.assertIn("off the page", self.run_("done", number, "It came."))
        self.assertNotIn("owed", self.run_("page"))
        with self.assertRaisesRegex(SystemExit, "not on the page"):
            self.run_("done", number, "It came.")
