"""What a program the model writes can and can't do. Needs pydantic-monty."""
import io
import re
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from leanagent.__main__ import main

try:
    from leanagent.code import SHOWN, Code
    CODE = Code()
except ImportError:
    CODE = None

from .scripted import Scripted
from .test_loop import DeskCase


def number(answer):
    return int(re.search(r"#(\d+)", answer).group(1))


@unittest.skipUnless(CODE, "pydantic-monty is not installed")
class CodeTool(DeskCase):
    def program(self, text, *before):
        """What the model is told when it runs this, after the given steps."""
        model = Scripted(*before, [("code", {"program": text})], "Done.")
        with Code() as code:
            self.done = self.desk.work("Look.", model, code=code)
        return model.results[0]

    def test_it_is_offered_only_if_the_owner_allows_it(self):
        model = Scripted([("code", {"program": "print(1)"})], "Done.")
        self.desk.work("Look.", model)
        self.assertNotIn("code", [t["name"] for t in model.tools])
        self.assertIn("Not done", model.results[0])

    def test_it_adds_up_what_is_in_memory(self):
        for cost in (120, 80, 45):
            self.desk.memory.tell(f"Invoice from Northfield: {cost} euros")
        self.assertEqual("245\n", self.program(
            "import re\n"
            "cards = find('invoice Northfield')\n"
            "numbers = [int(n) for n in re.findall(r'^#(\\d+)', cards, re.M)]\n"
            "print(sum(int(re.search(r': (\\d+) euros', entry(n)).group(1)) for n in numbers))"))

    def test_its_find_gives_all_there_is_or_says_so(self):
        """Or a sum would be wrong without a word."""
        for i in range(25):
            self.desk.memory.tell(f"Invoice number {i}")
        count = "print(find('invoice').count('· current'), 'MORE' in find('invoice'))"
        self.assertEqual("25 False\n", self.program(count))
        with patch("leanagent.memories.MOST", 20):
            self.assertEqual("20 True\n", self.program(count))

    def test_reading_has_an_end_too(self):
        self.enterContext(patch("leanagent.code.WAIT", 0))
        self.assertIn("Reading took too long", self.program("find('x')"))

    def test_nothing_outside_memory_can_be_reached(self):
        for attempt in ("import socket", "import subprocess", "import os\nprint(os.listdir('/'))",
                        "import os\nprint(os.environ['PATH'])",
                        "from pathlib import Path\nprint(Path('/etc/passwd').read_text())",
                        "from pathlib import Path\nPath('/tmp/leanagent-was-here').write_text('x')",
                        "__import__('os').system('id')", "find.__globals__", "print(open('/etc/passwd').read())", "add('A new fact')",
                        "withdraw(1)", "draft('Hello')"):
            with self.subTest(attempt):
                self.assertIn("Not done. The program stopped", self.program(attempt))
        self.assertEqual([], list(self.desk.drafts()))

    def test_a_program_that_never_ends_or_grows_is_stopped(self):
        self.enterContext(patch("leanagent.code.SECONDS", 1))
        for attempt in ("while True: pass", "x = [0]\nwhile True: x += x",
                        "try:\n    while True: pass\nexcept BaseException: print('still here')",
                        "while True: find('x')"):
            with self.subTest(attempt):
                began = time.monotonic()
                self.assertIn("Not done. The program stopped", self.program(attempt))
                self.assertLess(time.monotonic() - began, 10)

    def test_a_program_can_not_make_the_job_wait(self):
        began = time.monotonic()
        self.program("import time\ntime.sleep(3600)")
        self.assertLess(time.monotonic() - began, 5)

    def test_what_it_prints_is_cut_short(self):
        answer = self.program(f"for i in range(100): print('x' * {SHOWN})")
        self.assertLess(len(answer), SHOWN + 100)
        self.assertIn("cut short", answer)

    def test_the_job_goes_on_after_a_program_that_fails(self):
        self.assertIn("before\nNot done. The program stopped: ", self.program("print('before')\n1 / 0"))
        self.assertEqual("done", self.done.ended)

    def test_wrong_arguments_are_answered(self):
        for wrong in ({}, {"program": 5}, {"program": "print(1)", "files": ["/etc"]}):
            model = Scripted([("code", wrong)], "Done.")
            with Code() as code:
                self.desk.work("Look.", model, code=code)
            self.assertEqual("Not done. code takes a program.", model.results[0])

    def test_it_can_not_see_what_the_assistant_may_not(self):
        secret = self.desk.memory.memory.owner().add("The margin is 31 percent", labels=["board"]).number
        answer = self.program(f"print(find('margin percent'))\nprint(entry({secret}))")
        self.assertNotIn("31", answer)

    def test_what_a_program_opened_counts_as_read(self):
        """So a draft written from its result waits when the fact changes, like any other."""
        fee = self.desk.memory.tell("The freight fee is 4")
        model = Scripted([("code", {"program": f"print(entry({fee}))"})], [("draft", {"text": "Freight: 4"})], "Done.")
        with Code() as code:
            [draft] = self.desk.work("Quote the freight.", model, code=code).drafts
        self.assertEqual("current", self.desk.look(draft).state)
        self.desk.memory.memory.owner().add("The freight fee is 5", replaces=[fee])
        self.assertIn("on hold", self.desk.look(draft).state)


@unittest.skipUnless(CODE, "pydantic-monty is not installed")
class CommandLine(DeskCase):
    def test_the_owner_turns_it_on_for_one_job(self):
        for flags, answer in (([], "Not done"), (["--code"], "2\n")):
            model = Scripted([("code", {"program": "print(1 + 1)"})], "Done.")
            with (patch("leanagent.__main__.choose", return_value=model), redirect_stdout(io.StringIO()),
                  patch("sys.argv", ["leanagent", str(self.desk.folder), "work", "Add.", "--model", "x:y", *flags])):
                main()
            self.assertIn(answer, model.results[0])


class KeepingOrder(DeskCase):
    """An overview is an ordinary note that lists the facts it gathers. Unlike a merge, it
    replaces none of them, so work that rests on the facts goes on standing."""

    def setUp(self):
        super().setUp()
        facts = ("Halvorsen: the freight fee is 4", "Halvorsen: the contact is Petra Lind")
        model = Scripted([("add", {"text": t, "uses": []}) for t in facts], self._quote, "Done.")
        [self.quote] = self.desk.work("Quote.", model).drafts

    def _quote(self, answers):
        self.fee, self.contact = map(number, answers)
        return [("draft", {"text": "Freight: 4", "uses": [self.fee]})]

    def _tidy(self, **more):
        model = Scripted([("open", {"number": self.fee}), ("open", {"number": self.contact})],
                         [("add", {"text": "Halvorsen: freight fee 4, contact Petra Lind",
                                   "uses": [self.fee, self.contact], **more})], "Done.")
        self.desk.work("Tidy up.", model)
        return number(model.results[0])

    def test_an_overview_leaves_the_work_alone_and_a_merge_does_not(self):
        self._tidy()
        self.assertEqual("current", self.desk.look(self.quote).state)
        self._tidy(replaces=[self.fee, self.contact])
        self.assertIn("on hold", self.desk.look(self.quote).state)

    def _warnings(self, together):
        """How many the owner gets about a note to Petra, once the fee has changed and the overview was redone."""
        overview = self._tidy()
        fee = self.desk.memory.memory.owner().add("Halvorsen: the freight fee is 5", [self.fee]).number
        redo = ("add", {"text": "Halvorsen: freight fee 5, contact Petra Lind",
                        "uses": [fee, self.contact], "replaces": [overview]})
        draft = ("draft", {"text": "Dear Petra Lind", "uses": [self.contact]})
        model = Scripted([("open", {"number": overview}), ("open", {"number": fee})],
                         *([[draft, redo]] if together else [[redo], [draft]]), "Done.")
        [note] = self.desk.work("Write to Petra.", model).drafts
        return len(self.desk.look(note).unlisted)

    def test_an_overview_redone_before_the_drafts_warns_nobody(self):
        self.assertEqual(0, self._warnings(together=False))

    def test_an_overview_redone_beside_a_draft_warns_the_owner(self):
        """About nothing but the assistant's own tidying. So the instructions say to redo it first."""
        self.assertEqual(1, self._warnings(together=True))

    def test_an_overview_says_itself_that_it_is_out_of_date(self):
        overview = self._tidy()
        self.desk.work("The fee is 5.", Scripted(
            [("add", {"text": "Halvorsen: the freight fee is 5", "uses": [], "replaces": [self.fee]})], "Done."))
        self.assertIn("on hold", self.desk.memory.look(overview).state)
        self.assertEqual("current", self.desk.memory.look(self.contact).state)
