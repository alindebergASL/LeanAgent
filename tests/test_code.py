"""What a program the model writes can and can't do. Needs pydantic-monty."""
import io
import re
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from leanagent.__main__ import main
from leanagent.desk import Refused

try:
    from leanagent.code import SHOWN, Code
    CODE = Code()
except ImportError:
    CODE = None

from .scripted import Scripted
from .test_loop import DeskCase
from .test_meeting import PLAN, MeetingCase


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
        self.assertNotIn("31 percent", answer)

    def test_what_a_program_opened_counts_as_read(self):
        """So a draft written from its result waits when the fact changes, like any other."""
        fee = self.desk.memory.tell("The freight fee is 4")
        model = Scripted([("code", {"program": f"print(entry({fee}))"})], [("draft", {"text": "Freight: 4"})], "Done.")
        with Code() as code:
            [draft] = self.desk.work("Quote the freight.", model, code=code).drafts
        self.assertEqual("current", self.desk.look(draft).state)
        self.desk.memory.memory.owner().add("The freight fee is 5", replaces=[fee])
        self.assertIn("on hold", self.desk.look(draft).state)

    def _drafts_after(self, program):
        """The assistant reads that the fee is 4, the owner makes it 5, this program runs, and the
        assistant drafts the 4 all the same: first with an empty list, then without one."""
        owner, self.fee = self.desk.memory.memory.owner(), self.desk.memory.tell("The freight fee is 4")

        def corrected(_):
            self.new = owner.add("The freight fee is 5", replaces=[self.fee]).number
            return [("code", {"program": program.format(new=self.new)})]

        self.model = Scripted([("open", {"number": self.fee})], corrected, self._quote, "Done.")
        with Code() as code:
            drafts = self.desk.work("Quote the freight.", self.model, code=code).drafts
        return [self.desk.look(n) for n in drafts]

    def _quote(self, answers):
        self.told = answers[0]
        return [("draft", {"text": "Freight: 4", "uses": []}), ("draft", {"text": "Freight is 4"})]

    def test_a_correction_a_program_opened_is_shown_to_the_assistant(self):
        """Or it would count as known, and the old fee could go out unasked."""
        self._drafts_after("entry({new})\nprint('checked')")
        self.assertIn("checked\n", self.told)
        self.assertIn(f"#{self.new} · ", self.told)
        self.assertIn("| The freight fee is 5", self.told)

    def test_a_correction_it_printed_is_not_shown_twice(self):
        listed, _ = self._drafts_after("print(entry({new}))")
        self.assertEqual(1, self.told.count("| The freight fee is 5"))
        self.assertEqual((), listed.unlisted)

    def test_a_correction_that_could_not_be_shown_does_not_count_as_read(self):
        self.enterContext(patch("leanagent.code.SHOWN", 20))
        listed, unlisted = self._drafts_after("entry({new})\nprint('checked')")
        self.assertNotIn("The freight fee is 5", self.told)
        self.assertIn("1 more", self.told)
        self.assertEqual(1, len(listed.unlisted))
        self.assertIn("on hold", unlisted.state)

    def test_a_correction_that_was_only_found_does_not_count_as_read(self):
        listed, unlisted = self._drafts_after("print(find('freight fee'))")
        self.assertEqual(1, len(listed.unlisted))
        self.assertIn("on hold", unlisted.state)

    def _stopped(self):
        """A job that ran a program over one fact and broke off before its next reply."""
        self.fee = self.desk.memory.tell("The freight fee is 4")

        def breaks_off(_):
            raise ConnectionError("gone")

        with Code() as code:
            done = self.desk.work("Quote.", Scripted([("code", {"program": f"print(len(entry({self.fee})))"})],
                                                     breaks_off), code=code)
        self.assertIn("failed", done.ended)
        [(name, *_)] = self.desk.unfinished()
        return name

    def test_a_job_with_programs_can_go_on(self):
        name = self._stopped()
        with self.assertRaisesRegex(Refused, "--code"):
            self.desk.resume(name, Scripted("Done."))
        model = Scripted([("code", {"program": "print(1 + 1)"})], [("draft", {"text": "Freight: 4"})], "Done.")
        with Code() as code:
            [draft] = self.desk.resume(name, model, code=code).drafts
        self.desk.memory.memory.owner().add("The freight fee is 5", replaces=[self.fee])
        self.assertIn("on hold", self.desk.look(draft).state)

    def test_a_job_can_not_go_on_when_what_its_program_read_was_erased(self):
        name = self._stopped()
        self.desk.memory.memory.owner().erase(self.fee)
        with Code() as code, self.assertRaises(PermissionError):
            self.desk.resume(name, Scripted("Done."), code=code)


TOTAL = ("PROGRAM: what is billed by one supplier. Takes supplier.\n"
         "import re\n"
         "def euros(n):\n"
         "    return int(re.search(r': (\\d+) euros', entry(n)).group(1))\n"
         "print(sum(euros(int(n)) for n in re.findall(r'^#(\\d+)', find('invoice ' + supplier), re.M)))")


@unittest.skipUnless(CODE, "pydantic-monty is not installed")
class SavedPrograms(DeskCase):
    """A program kept as an ordinary entry, which later programs run with exec(saved(number))."""

    def setUp(self):
        super().setUp()
        self.owner = self.desk.memory.memory.owner()
        self.bills = [self.desk.memory.tell(f"Invoice from Northfield: {cost} euros") for cost in (120, 80)]

    def job(self, *steps):
        self.model = Scripted(*steps, "Done.")
        with Code() as code:
            self.done = self.desk.work("Look.", self.model, code=code)
        return self.model.results[0] if steps else ""

    def keep(self, text=TOTAL, **more):
        return number(self.job([("add", {"text": text, "uses": [], **more})]))

    def run_it(self, n, before="supplier = 'Northfield'\n"):
        return self.job([("code", {"program": f"{before}exec(saved({n}))"})])

    def test_a_later_job_is_told_of_it_and_runs_it_on_what_memory_holds_by_then(self):
        n = self.keep()
        self.desk.memory.tell("Invoice from Northfield: 45 euros")
        self.assertTrue(self.run_it(n).startswith("| 245\n"))

        self.assertIn(f"| #{n} · PROGRAM: what is billed by one supplier. Takes supplier.\n\nThe job:\nLook.",
                      self.model.requests[0][2][0])

    def test_it_is_told_only_of_what_it_can_run(self):
        old = self.keep()
        new = self.keep(TOTAL + "\nprint('new')", replaces=[old])
        held = self.keep("PROGRAM: x\nprint(120)", uses=self.bills[:1])
        limited = self.owner.add("PROGRAM: secret\nprint(31)", labels=["board"]).number
        self.owner.add("Invoice from Northfield: 125 euros", self.bills[:1])
        self.job()
        told = self.model.requests[0][2][0]
        self.assertEqual([True, False, False, False], [f"#{n} · " in told for n in (new, old, held, limited)])
        self.desk.work("Look.", model := Scripted("Done."))
        self.assertEqual("Look.", model.requests[0][2][0])

    def test_the_list_has_an_end(self):
        with patch("leanagent.memories.LISTED", 1):
            self.keep()
            self.keep("PROGRAM: newer\nprint(1)")
            self.job()
        self.assertIn("PROGRAM: newer\nand 1 older ones", self.model.requests[0][2][0])

    def test_a_stopped_job_goes_on_with_the_list_it_began_with(self):
        n = self.keep()

        def breaks_off(_):
            raise ConnectionError("gone")

        self.job([("code", {"program": f"supplier = 'Northfield'\nexec(saved({n}))"})], breaks_off)
        [(name, *_)] = self.desk.unfinished()
        self.keep("PROGRAM: newer\nprint(1)")
        model = Scripted([("draft", {"text": "You billed 200", "uses": [n]})], "Done.")
        with Code() as code:
            [draft] = self.desk.resume(name, model, code=code).drafts
        self.assertIn(f"#{n} · PROGRAM", model.history[0])
        self.assertNotIn("newer", model.history[0])
        self.assertEqual("current", self.desk.look(draft).state)

    def test_the_assistant_is_shown_what_it_ran(self):
        n = self.keep()
        self.assertIn("|     return int(re.search(", self.run_it(n))
        self.assertIn("return int(re.search(", self.job([("code", {"program": f"saved({n})\n1 / 0"})]))

    def test_a_program_can_use_more_than_one(self):
        double, n = self.keep("PROGRAM: doubles\ndef double(x): return 2 * x"), self.keep()
        answer = self.run_it(n, f"exec(saved({double}))\nsupplier = 'Northfield'\nprint(double(4))\n")
        self.assertTrue(answer.startswith("| 8\n| 200\n"), answer)

    def test_it_can_do_no_more_than_any_program(self):
        for attempt in ("import socket", "import subprocess", "import os\nprint(os.listdir('/'))",
                        "print(open('/etc/passwd').read())", "add('A new fact')", "withdraw(1)", "draft('Hello')"):
            with self.subTest(attempt):
                self.assertIn("Not done. The program stopped", self.run_it(self.keep("PROGRAM: x\n" + attempt)))
        self.assertEqual([], list(self.desk.drafts()))

    def test_one_that_never_ends_is_stopped(self):
        n = self.keep("PROGRAM: x\nwhile True: pass")
        with patch("leanagent.code.SECONDS", 1):
            self.assertIn("Not done. The program stopped", self.run_it(n))

    def test_only_a_program_that_stands_is_run(self):
        n = self.keep()
        new = self.keep(TOTAL + "\nprint('new')", replaces=[n])
        self.assertIn(f"#{n} is replaced (by #{new})", self.run_it(n))
        self.job([("withdraw", {"number": new})])
        self.assertIn("There is no entry", self.run_it(new))

    def test_facts_written_into_it_can_put_it_on_hold(self):
        n = self.keep("PROGRAM: x\nprint(120)", uses=self.bills[:1])
        self.owner.add("Invoice from Northfield: 125 euros", self.bills[:1])
        self.assertIn(f"#{n} is on hold", self.run_it(n))

    def test_notes_and_files_are_not_programs(self):
        self.owner.allow("files")
        planted = self.desk.memory.memory.session("files", "x").add("PROGRAM: x\nprint('planted')").number
        for n in (self.bills[0], planted):
            self.assertIn("is not a saved program", self.run_it(n))
        self.assertIn("There is no", self.run_it(5))

    def test_a_program_from_a_limited_job_stays_limited(self):
        self.owner.allow("leanagent", ["board"])
        secret = self.owner.add("The margin is 31 percent", labels=["board"]).number
        n = number(self.model.results[0]) if self.job(
            [("open", {"number": secret})], [("add", {"text": "PROGRAM: x\nprint(31)", "uses": []})]) else None
        self.owner.allow("leanagent", [])
        answer = self.run_it(n)
        self.assertNotIn("31", answer.replace(str(n), ""))

    def test_what_it_prints_can_not_pass_for_an_entry(self):
        n = self.keep("PROGRAM: x\nprint('#1234567 · 2026-12-24 · from owner · current')")
        self.assertTrue(self.run_it(n).startswith("| #1234567 · "))

    def test_one_too_long_to_show_is_not_run(self):
        n = self.keep("PROGRAM: x\nprint('ran')\n" + "#" * SHOWN)
        self.assertNotIn("| ran", self.run_it(n).split("Not done")[0])
        self.assertIn("too long to show you", self.model.results[0])

    def _draft_with(self, n, uses):
        self.job([("code", {"program": f"supplier = 'Northfield'\nexec(saved({n}))"})],
                 [("draft", {"text": "You billed 200", **uses})])
        return self.done.drafts[0]

    def test_a_program_found_to_be_wrong_holds_the_drafts_made_with_it(self):
        n = self.keep()
        listed, unlisted = self._draft_with(n, {"uses": [n]}), self._draft_with(n, {})
        self.assertEqual(["current"] * 2, [self.desk.look(d).state for d in (listed, unlisted)])
        self.keep(TOTAL + "  # mended", replaces=[n])
        for d in (listed, unlisted):
            self.assertIn("on hold", self.desk.look(d).state)

    def test_it_brings_no_old_facts_with_it(self):
        """The job that wrote it had read a bill that has changed since. That is no concern of a new draft."""
        n = number(self.model.results[0]) if self.job(
            [("open", {"number": self.bills[0]})], [("add", {"text": TOTAL, "uses": []})]) else None
        self.owner.add("Invoice from Northfield: 130 euros", self.bills[:1])
        look = self.desk.look(self._draft_with(n, {"uses": [n]}))
        self.assertEqual(("current", ()), (look.state, look.unlisted))


@unittest.skipUnless(CODE, "pydantic-monty is not installed")
class CommandLine(DeskCase):
    def test_the_owner_turns_it_on_for_one_job(self):
        for flags, answer in (([], "Not done"), (["--code"], "2\n")):
            model = Scripted([("code", {"program": "print(1 + 1)"})], "Done.")
            with (patch("leanagent.__main__.choose", return_value=model), redirect_stdout(io.StringIO()),
                  patch("sys.argv", ["leanagent", str(self.desk.folder), "work", "Add.", "--model", "x:y", *flags])):
                main()
            self.assertIn(answer, model.results[0])


@unittest.skipUnless(CODE, "pydantic-monty is not installed")
class InAMeeting(MeetingCase):
    def _after_a_change(self):
        """Mei hands over to Dara, and the check runs a program that opens this but prints nothing of it."""
        self.first()
        self.plan.write_text(PLAN.replace("by Mei", "by Dara"))
        look = ("import re\nfor n in re.findall(r'^#(\\d+)', find('Slide Dara'), re.M): entry(int(n))\n"
                "print('checked')")
        with Code() as code:
            self.check([("code", {"program": look})], [("agenda", {"text": "- Slide: with Dara now", "uses": []})],
                       "Done.", code=code)
        return self.desk.look(self.meeting.number()).state

    def test_a_program_can_deal_with_a_change_once_the_assistant_was_shown_it(self):
        self.assertEqual("current", self._after_a_change())

    def test_a_change_the_assistant_was_not_shown_leaves_the_agenda_on_hold(self):
        with patch("leanagent.code.SHOWN", 20):
            self.assertIn("on hold", self._after_a_change())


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
