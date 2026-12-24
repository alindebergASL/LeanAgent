"""What the owner says in a job can change what the owner saved, but only after the owner's yes."""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from leanagent import Refused, ReviewFirst
from leanagent.__main__ import asking, main

try:
    from leanagent.code import Code
    CODE = Code()
except ImportError:
    CODE = None

from .scripted import Scripted
from .test_loop import DeskCase
from .test_meeting import PLAN, READ, MeetingCase, part

TOLD = "Freight to Denver is $5 now. Redo the Acme quote."


class Questions(DeskCase):
    def setUp(self):
        super().setUp()
        self.four = self.desk.memory.tell("Freight to Denver is $4 a unit.")
        self.old = self.job("Quote Acme 100 units.", [("draft", {"text": "Freight: $400", "uses": [self.four]})])

    def job(self, told, *steps):
        done = self.desk.work(told, Scripted([("open", {"number": self.four})], *steps, "Done."))
        return done.drafts[0] if done.drafts else None

    def correct(self, text="Freight to Denver is $5 a unit.", told=TOLD, draft="Freight: $500"):
        number = lambda results: int(results[0].split("#")[1].split(",")[0])
        return self.job(told, [("add", {"text": text, "replaces": [self.four]})],
                        lambda results: [("draft", {"text": draft, "uses": [number(results)]})])

    def command(self, *args):
        with patch("sys.argv", ["leanagent", str(self.desk.folder), *map(str, args)]), \
                redirect_stdout(io.StringIO()) as out:
            try:
                main()
            except SystemExit as stop:
                return stop.code, out.getvalue()
        return 0, out.getvalue()

    def test_approving_either_quote_shows_the_question_first(self):
        new = self.correct()
        for number in (self.old, new):
            with self.assertRaises(ReviewFirst):
                self.desk.approve(number)
        [(q, told)] = self.desk.questions()
        self.assertEqual(told, TOLD)
        self.desk.answer(q.number, True)
        self.desk.approve(new)
        with self.assertRaises(Refused):
            self.desk.approve(self.old)

    def test_a_draft_that_only_read_the_entry_is_not_asked_about(self):
        note = self.job("Tell the dock.", [("draft", {"text": "Pallets leave dock 2 Tuesday", "uses": []})])
        self.correct()
        self.assertEqual(self.desk.look(note).asked, ())
        self.desk.approve(note)

    def test_a_draft_can_go_out_with_the_question_still_open(self):
        new = self.correct()
        with self.assertRaises(ReviewFirst) as first:
            self.desk.approve(new)
        self.assertEqual(self.desk.approve(new, first.exception.code).read_text(), "Freight: $500")
        self.assertEqual(len(self.desk.questions()), 1)
        with self.assertRaises(ReviewFirst):        # the code was for the other draft
            self.desk.approve(self.old, first.exception.code)

    def test_the_newest_question_about_an_entry_is_answered_first(self):
        """A yes closes the others. If that were the newest, the owner's latest word would be lost."""
        five, six = self.correct(), self.correct("Freight to Denver is $6 a unit.", draft="Freight: $600")
        older, newer = [q.number for q, _ in self.desk.questions()]
        with self.assertRaisesRegex(Refused, f"#{newer} is a newer question"):
            self.desk.answer(older, True)
        self.desk.answer(newer, True)
        self.assertEqual([], self.desk.questions())
        self.desk.approve(six)
        with self.assertRaises(Refused):
            self.desk.approve(five)

    def test_after_a_no_to_the_newest_the_older_question_can_be_answered(self):
        self.correct(), self.correct("Freight to Denver is $6 a unit.")
        older, newer = [q.number for q, _ in self.desk.questions()]
        self.desk.answer(newer, False)
        self.assertTrue(self.desk.answer(older, True))

    def test_a_new_question_makes_a_new_code(self):
        self.correct()
        with self.assertRaises(ReviewFirst) as first:
            self.desk.approve(self.old)
        self.correct("Freight to Denver is $6 a unit.")
        with self.assertRaises(ReviewFirst):
            self.desk.approve(self.old, first.exception.code)

    def test_no_puts_everything_back(self):
        new = self.correct(told="Dana guesses freight will be $5 some day. Quote Acme.")
        [(q, _)] = self.desk.questions()
        self.desk.answer(q.number, False)
        self.desk.approve(self.old)
        with self.assertRaises(Refused):
            self.desk.approve(new)

    def test_the_owner_sees_both_wordings_their_own_words_and_a_figure_they_never_wrote(self):
        self.correct("Freight to Denver is $50 a unit.")
        code, out = self.command("approve", self.old)
        self.assertEqual(code, 3)
        for part in ("| Freight to Denver is $4 a unit.", "| Freight to Denver is $50 a unit.",
                     f"| {TOLD}", "CHECK: you did not write 50."):
            self.assertIn(part, out)

    def test_answering_from_the_command_line(self):
        new = self.correct()
        [(q, _)] = self.desk.questions()
        code, out = self.command("answer", q.number, "yes")
        self.assertEqual(code, 0)
        self.assertIn(f"To be done again: #{self.old}.", out)
        self.assertEqual(self.command("approve", new)[0], 0)

    def test_a_question_that_comes_up_after_the_look_still_stops_the_approval(self):
        look = self.desk.look(self.old)
        self.correct()
        with self.assertRaises(Refused), patch.object(self.desk, "look", return_value=look):
            self.desk.approve(self.old)
        self.assertFalse(list((self.desk.folder / "approved").iterdir()))

    def test_an_unrelated_draft_is_not_stopped(self):
        dock = self.desk.memory.tell("Dock 2 is open.")
        done = self.desk.work("Tell the driver.", Scripted([("draft", {"text": "Dock 2", "uses": [dock]})], "Done."))
        self.correct()
        self.desk.approve(done.drafts[0])

    def test_your_own_words_for_an_open_item_stay_on_the_page(self):
        item = self.desk.memory.tell("PAGE · owed · Luis Ferreira · by 2027-01-20\nThe budget.")
        self.desk.work("Luis has until the 25th.", Scripted([("open", {"number": item})], [("add", {
            "text": "The budget.", "replaces": [item],
            "page": {"kind": "owed", "who": "Luis Ferreira", "due": "2027-01-25"}})], "Done."))
        self.assertEqual([item], [i.number for i in self.desk.memory.items()])      # until the owner says yes
        [(q, _)] = self.desk.questions()
        self.desk.answer(q.number, True, "The budget, in euros.")
        [now] = self.desk.memory.items()
        self.assertEqual(("The budget, in euros.", "2027-01-25"), (now.text, now.due.isoformat()))


@unittest.skipUnless(CODE, "pydantic-monty is not installed")
class FromAProgram(DeskCase):
    def test_a_program_can_not_open_a_question(self):
        """A yes counts as known to whoever read the question. Nobody knows whether a program showed it."""
        four = self.desk.memory.tell("The freight fee is 4")
        self.desk.work("It is 5.", Scripted([("add", {"text": "The freight fee is 5", "replaces": [four]})], "Done."))
        [(q, _)] = self.desk.questions()
        model = Scripted([("open", {"number": four})], [("code", {"program": f"entry({q.number})\nprint('checked')"})],
                         [("draft", {"text": "Freight: 4"})], "Done.")
        with Code() as code:
            [draft] = self.desk.work("Quote.", model, code=code).drafts
        self.desk.answer(q.number, True)
        self.assertIn("on hold", self.desk.look(draft).state)


class InAMeeting(MeetingCase):
    def setUp(self):
        super().setUp()
        self.fact = self.desk.memory.tell("The slide is Mei's.")
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))

        def ask(answers):
            self.dara = part(answers, "Dara")
            return [("add", {"text": "The slide is Dara's.", "replaces": [self.fact], "uses": [self.dara]})]

        def write(answers):
            q = int(answers[0].split("#")[1].split(",")[0])
            return [("agenda", {"text": "- Slide: Dara", "uses": [self.dara, q]})]

        self.report = self.check([*READ, ("open", {"number": self.fact})], ask, write, "Dara has the slide.").text
        [(self.question, self.told)] = self.desk.questions()

    def test_the_message_after_a_check_has_the_question(self):
        self.assertIn(f"#{self.question.number}, would replace #{self.fact}:\n| The slide is Dara's.", self.report)
        self.check()
        self.assertFalse(self.asked())       # an open question is no reason to ask the model again

    def test_the_job_of_a_check_is_not_shown_as_the_owners_words(self):
        shown = asking(self.desk.questions())
        self.assertIn("You did not say this.", shown)
        self.assertNotIn("Keep the agenda current", shown)

    def test_yes_leaves_the_agenda_standing_and_no_has_it_done_again(self):
        for yes, state in ((True, "current"), (False, "on hold")):
            with self.subTest(yes):
                if not yes:
                    self.setUp()
                self.desk.answer(self.question.number, yes)
                self.assertIn(state, self.desk.look(self.meeting.number()).state)

    def test_an_edit_after_a_yes_leaves_the_agenda_standing(self):
        self.desk.answer(self.question.number, True)
        self.edit("- Slide: Dara", "- Slide: Dara\n- Ask about lunch in the garden")
        self.meeting.fold()
        self.assertEqual("current", self.desk.look(self.meeting.number()).state)


del DeskCase        # or its tests would be collected here too
