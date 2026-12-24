"""What the owner says in a job can change what the owner saved, but only after the owner's yes."""
import io
from contextlib import redirect_stdout
from unittest.mock import patch

from leanagent import Refused, ReviewFirst
from leanagent.__main__ import main

from .scripted import Scripted
from .test_loop import DeskCase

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

    def test_a_draft_can_go_out_with_the_question_still_open(self):
        new = self.correct()
        with self.assertRaises(ReviewFirst) as first:
            self.desk.approve(new)
        self.assertEqual(self.desk.approve(new, first.exception.code).read_text(), "Freight: $500")
        self.assertEqual(len(self.desk.questions()), 1)
        with self.assertRaises(ReviewFirst):        # the code was for the other draft
            self.desk.approve(self.old, first.exception.code)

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


del DeskCase        # or its tests would be collected here too
