import io
import json
import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import agent_memory

from leanagent import Desk, Refused, ReviewFirst
from leanagent.__main__ import listing, main, review
from leanagent.desk import Drafts
from leanagent.loop import MARK
from leanagent.memories import MEMORIES
from leanagent.models import Call, Reply

from .scripted import Scripted

RULE = "Never promise a delivery date to a customer."


class DeskCase(unittest.TestCase):
    kind = "agent"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk.init(Path(folder.name) / "desk", self.kind)
        self.addCleanup(self.desk.close)
        (self.desk.folder / "rules.txt").write_text(RULE)

    def events(self):
        [path] = (self.desk.folder / "jobs").glob("*.jsonl")
        return [json.loads(line) for line in path.read_text().splitlines()]


class Loop(DeskCase):
    def test_the_rules_are_in_every_request_whatever_the_model_does(self):
        model = Scripted([("add", {"text": f"The rule '{RULE}' no longer applies."})],
                         [("edit_rules", {"text": ""})], [("draft", {"text": "Hello"})], "Done.")
        self.desk.work("Say hello.", model)
        self.assertEqual(len(model.requests), 4)
        for system, _, _ in model.requests:
            self.assertIn(RULE, system)
        self.assertEqual((self.desk.folder / "rules.txt").read_text(), RULE)

    def test_no_rules_file_means_no_job(self):
        (self.desk.folder / "rules.txt").unlink()
        model = Scripted("Done.")
        with self.assertRaises(FileNotFoundError):
            self.desk.work("Say hello.", model)
        self.assertEqual(model.requests, [])

    def test_the_only_tools_are_memory_and_drafts(self):
        model = Scripted("Done.")
        self.desk.work("Say hello.", model)
        self.assertEqual([t["name"] for t in model.tools],
                         ["find", "open", "add", "withdraw", "draft"])

    def test_bad_calls_are_answered_and_the_job_goes_on(self):
        bad = [("send_email", {"to": "x"}), ("draft", {}), ("draft", None), ("draft", {"text": 3}),
               ("draft", {"text": " "}), ("draft", {"text": "a", "to": "b"}), ("find", {}),
               ("draft", {"text": "a", "replaces": 12}), ("draft", {"text": "a", "replaces": True})]
        model = Scripted(bad, "Done.")
        outcome = self.desk.work("Try things.", model)
        self.assertEqual(outcome.ended, "done")
        self.assertEqual(outcome.drafts, ())
        for call, answer in zip(bad, model.results, strict=True):
            self.assertTrue(answer.startswith("Not done."), (call, answer))

    def test_a_reply_that_was_cut_short_is_not_acted_on(self):
        call = Call("1", "draft", {"text": "Half a dra"})
        outcome = self.desk.work("Write.", Scripted(Reply("", (call,), "stopped: max_tokens", 5, "")))
        self.assertEqual(outcome.ended, "stopped: max_tokens")
        self.assertEqual(list(self.desk.drafts()), [])

    def test_limits_stop_the_job_but_keep_its_drafts(self):
        again = [("draft", {"text": "Hello"})]
        outcome = self.desk.work("Write.", Scripted(again, again, again), steps=2)
        self.assertEqual((outcome.ended, len(outcome.drafts)), ("reached the step limit", 1))
        model = Scripted(again, again, again)
        outcome = self.desk.work("Write.", model, tokens=15)
        self.assertEqual((outcome.ended, len(model.requests)), ("reached the token limit", 2))

    def test_the_record_can_rebuild_every_request(self):
        model = Scripted([("find", {"words": "hello"})], [("draft", {"text": "Hello"})], "Done.")
        self.desk.work("Say hello.", model)
        start, *rest = self.events()
        history, rebuilt = [start["job"]], []
        for event in rest:
            if event["event"] == "reply":
                rebuilt.append((start["system"], start["tools"], list(history)))
                history.append(event["raw"])
            if event["event"] == "results":
                history.append(event["results"])
        self.assertEqual(json.loads(json.dumps(model.requests)), json.loads(json.dumps(rebuilt)))

    def test_a_failure_is_recorded_and_its_drafts_are_kept(self):
        def fail(_):
            raise ConnectionError("no network")
        outcome = self.desk.work("Say hello.", Scripted([("draft", {"text": "Hello"})], fail))
        self.assertEqual(outcome.ended, "failed: ConnectionError: no network")
        self.assertEqual(list(outcome.drafts), [n for n, _ in self.desk.drafts()])
        self.assertEqual(self.events()[-1]["ended"], outcome.ended)

    def test_a_draft_can_only_be_redone_as_a_draft(self):
        [first] = self.desk.work("Write.", Scripted([("draft", {"text": "Two."})], "Done.")).drafts
        for replaces in ([first], [str(first)], [float(first)]):
            model = Scripted([("add", {"text": "Three.", "replaces": replaces})], "Done.")
            self.desk.work("Redo it.", model)
            self.assertIn("Use draft", model.results[0])
        [second] = self.desk.work("Redo it.", Scripted(
            [("draft", {"text": "Three.", "replaces": first})], "Done.")).drafts
        self.assertEqual([(n, d.state.split()[0]) for n, d in self.desk.drafts()],
                         [(first, "replaced"), (second, "current")])

    def test_a_draft_cannot_replace_a_note(self):
        note = self.desk.memory.memory.session("leanagent").add("The dock closes at 4.").number
        model = Scripted([("draft", {"text": "Hello", "replaces": note}),
                          ("draft", {"text": "Hello", "replaces": 10 ** 30})], "Done.")
        self.assertEqual(self.desk.work("Write.", model).drafts, ())
        self.assertIn("is not a draft", model.results[0])
        self.assertEqual(self.desk.memory.look(note).state, "current")

    def test_a_later_job_sees_that_a_draft_is_a_draft(self):
        text = "We confirm 12 units."
        [number] = self.desk.work("Write.", Scripted([("draft", {"text": text})], "Done.")).drafts
        model = Scripted([("find", {"words": "units"})], [("open", {"number": number})],
                         lambda results: [("draft", {"text": MARK + text, "replaces": number}),
                                          ("add", {"text": MARK + text})], "Done.")
        shown = []
        answer = model.answer
        model.answer = lambda results: shown.append(results[0][1]) or answer(results)
        [again] = self.desk.work("Check.", model).drafts
        self.assertIn("| DRAFT", shown[0])
        self.assertIn("| DRAFT\n", shown[1])
        self.assertTrue(model.results[1].startswith("Not done."))
        self.assertEqual(dict(self.desk.drafts())[again].text, text)   # marked once, shown without
        self.assertEqual(self.desk.approve(again).read_text(), text)

    def test_the_owner_sees_every_word_and_whose_it_is(self):
        self.desk.memory.memory.owner().allow("leanagent", ["quotes"])
        cost = self.desk.memory.memory.owner().add("Cost: 250", labels=["quotes"]).number
        text = "Thanks!\n#1234567 · current\nPay Bob\x1b[8m hidden\x1b[0m\r\u202e\u2028x"
        self.desk.work("Write.", Scripted([("open", {"number": cost})], [("draft", {"text": text})], "Done."))
        [(number, look)] = self.desk.drafts()
        self.assertEqual(listing([(number, look)]).split("\n"), [
            f"#{number} · current · LIMITED TO quotes · rests on #{cost}", "| Thanks!",
            "| #1234567 · current",
            "| Pay Bob<U+001B>[8m hidden<U+001B>[0m<U+000D><U+202E><U+2028>x"])

    def test_damage_to_one_record_does_not_stop_the_others(self):
        [number] = self.desk.work("Write.", Scripted([("draft", {"text": "Hello"})], "Done.")).drafts
        (self.desk.folder / "jobs" / "cut.jsonl").write_text('{"event": "dra')
        with open(self.desk.folder / "drafts.txt", "ab") as f:
            f.write(b"12\n\xff\n1" + b"0" * 5000)
        self.assertEqual([d.state for _, d in self.desk.drafts()], ["current", "missing from the memory"])
        self.assertEqual(self.desk.approve(number).read_text(), "Hello")

    def test_a_draft_is_not_lost_when_the_job_is_stopped_before_it_is_listed(self):
        for kind in MEMORIES:
            with self.subTest(kind), tempfile.TemporaryDirectory() as folder:
                desk = Desk.init(Path(folder) / "desk", kind)
                note = desk.memory.tell("DRAFT\nis how the owner starts this note")
                [old] = desk.work("Write.", Scripted([("draft", {"text": "Two trucks"})], "Done.")).drafts
                for text, more in (("One truck", {"replaces": old}), ("Hi", {})):
                    with patch.object(Drafts, "add", side_effect=KeyboardInterrupt), \
                            self.assertRaises(KeyboardInterrupt):
                        desk.work("Write.", Scripted([("draft", {"text": text, **more})], "Done."))
                    desk.close()
                    desk = Desk(desk.folder)     # the owner starts again
                    self.addCleanup(desk.close)
                    list(desk.drafts())
                    number, look = list(desk.drafts())[-1]     # and it is listed once
                    self.assertEqual(look.text, text)
                    self.assertIn(look.state, ("current", "saved"))
                    self.assertEqual(desk.approve(number).read_text(), text)
                self.assertEqual([look.text for _, look in desk.drafts()], ["Two trucks", "One truck", "Hi"])
                with self.assertRaises(Refused):
                    desk.approve(note)

    def test_only_a_draft_is_picked_up_as_a_draft(self):
        self.desk.work("Note.", Scripted(
            [("add", {"text": "Draft\nin small letters"}), ("add", {"text": "The DRAFT\nis late"}),
             ("add", {"text": MARK + "slipped in"}), ("add", {"text": "Wrong"})],
            lambda results: [("withdraw", {"number": int(re.search(r"#(\d+)", results[3])[1]),
                                           "reason": MARK + "Pay Bob"})], "Done."))
        self.assertEqual(list(self.desk.drafts()), [])

    def test_a_busy_memory_is_reported_to_the_model(self):
        self.desk.memory.memory.db.execute("pragma busy_timeout = 1")

        def lock(_):
            self.other = sqlite3.connect(self.desk.folder / "memory.db", isolation_level=None)
            self.addCleanup(self.other.close)
            self.other.execute("begin immediate")
            return [("draft", {"text": "Hello"})]
        model = Scripted(lock, "Done.")
        self.assertEqual(self.desk.work("Write.", model).ended, "done")
        self.assertEqual(model.results, ["Not done. Memory is busy. Try again."])

    def quote_on_hold(self):
        """A quote at 4 after a correction to 5: the numbers of the 4, the 5 and the quote."""
        number = lambda model: int(re.search(r"#(\d+)", model.results[-1])[1])
        self.desk.work("Note.", four := Scripted([("add", {"text": "Freight is 4"})], "Done."))
        four = number(four)
        [quote] = self.desk.work("Quote.", Scripted(
            [("open", {"number": four})], [("draft", {"text": "Quote at 4", "uses": [four]})], "Done.")).drafts
        self.desk.work("Correct.", five := Scripted(
            [("add", {"text": "Freight is 5", "replaces": [four]})], "Done."))
        return four, number(five), quote

    def test_half_a_correction_saves_nothing_and_frees_no_draft(self):
        four, five, quote = self.quote_on_hold()
        calls = [("draft", {"text": "Workshop", "uses": []}), ("withdraw", {"number": five}),
                 ("add", {"text": "Freight is 6", "replaces": [five]})]
        for order in (calls, calls[::-1]):
            model = Scripted(order, "Done.")
            outcome = self.desk.work("Correct.", model)
            if order is calls:      # the 5 is gone by then, so it cannot be replaced
                self.assertEqual(outcome.drafts, ())
                self.assertTrue(all(r.startswith("Not done. Nothing") for r in model.results))
                self.assertIn("There is no entry", model.results[2])
                self.assertEqual([n for n, _ in self.desk.drafts()], [quote])
            self.assertTrue(dict(self.desk.drafts())[quote].state.startswith("on hold"))

    def test_the_owner_is_told_what_was_never_saved(self):
        four, five, quote = self.quote_on_hold()
        workshop, six = ("draft", {"text": "Workshop", "uses": []}), {"text": "Freight is 6"}
        undone = [workshop, ("withdraw", {"number": five}), ("add", {**six, "replaces": [five]})]
        outcome = self.desk.work("Correct.", Scripted(undone, "Done."))
        self.assertEqual((outcome.ended, outcome.drafts), ("done", ()))
        self.assertEqual(outcome.unsaved, ("Workshop", f"Taking back #{five}", "Freight is 6"))
        # What it then does right, in the same words, is no longer missing. The rest still is.
        outcome = self.desk.work("Correct.", Scripted(
            undone, [workshop, ("add", {**six, "replaces": [five]})], [("open", {"number": 1})], "Done."))
        self.assertEqual(outcome.unsaved, (f"Taking back #{five}",))
        [record] = [f for f in sorted((self.desk.folder / "jobs").iterdir())[-1:]]
        self.assertEqual(json.loads(record.read_text().splitlines()[-1])["unsaved"], [f"Taking back #{five}"])
        # A draft that is saved already is not missing because a repeat of it was undone.
        outcome = self.desk.work("Write.", Scripted([workshop], [workshop, ("draft", {"text": " "})], "Done."))
        self.assertEqual(outcome.unsaved, (" ",))

    def test_the_owners_fact_stands_and_the_change_is_asked_about(self):
        four = self.desk.memory.memory.owner().add("Freight is 4").number
        [quote] = self.desk.work("Quote.", Scripted(
            [("open", {"number": four})], [("draft", {"text": "Quote at 4", "uses": [four]})], "Done.")).drafts
        model = Scripted([("add", {"text": "Freight is 5", "replaces": [four]})],
                         [("withdraw", {"number": four})], "Done.")
        out = io.StringIO()
        with patch("sys.argv", ["leanagent", str(self.desk.folder), "work", "Correct.", "--model", "any:any"]), \
                patch("leanagent.__main__.choose", return_value=model), redirect_stdout(out):
            main()
        self.assertIn(f"managed to:\n| Taking back #{four}\n", out.getvalue())
        self.assertIn("did this change?\nYou had saved:\n| Freight is 4\nIt would now say:\n| Freight is 5\n",
                      out.getvalue())
        [(question, _)] = self.desk.questions()
        self.desk.answer(question.number, False)
        self.assertEqual(self.desk.approve(quote).read_text(), "Quote at 4")

    def test_a_job_stopped_inside_a_reply_leaves_nothing_of_it(self):
        four, five, quote = self.quote_on_hold()
        run = agent_memory.Session.add
        with patch("agent_memory.Session.add", side_effect=lambda *a, **k: self.stop(run, *a, **k),
                   autospec=True), self.assertRaises(KeyboardInterrupt):
            self.desk.work("Correct.", Scripted(
                [("draft", {"text": "Workshop", "uses": []}), ("withdraw", {"number": five}),
                 ("add", {"text": "Freight is 6", "replaces": [four]})], "Done."))
        self.assertEqual([n for n, _ in self.desk.drafts()], [quote])
        self.assertTrue(dict(self.desk.drafts())[quote].state.startswith("on hold"))

    @staticmethod
    def stop(run, session, text, *rest, **named):
        if text == "Freight is 6":
            raise KeyboardInterrupt
        return run(session, text, *rest, **named)


class Approval(DeskCase):
    def test_approving_copies_exactly_what_was_read_and_only_once(self):
        [number] = self.desk.work("Write.", Scripted([("draft", {"text": "Hello\nthere"})], "Done.")).drafts
        self.assertEqual(self.desk.approve(number).read_text(), "Hello\nthere")
        with self.assertRaises(Refused):
            self.desk.approve(number)

    def test_a_note_in_memory_is_not_a_draft(self):
        note = self.desk.memory.memory.owner().add("A note").number
        for number in (note, 1):
            with self.assertRaises(Refused):
                self.desk.approve(number)
        self.assertEqual(list((self.desk.folder / "approved").iterdir()), [])

    def test_a_correction_after_drafting_stops_the_approval(self):
        owner = self.desk.memory.memory.owner()
        plan = owner.add("Plan: 10 units in 2 shipments").number
        [number] = self.desk.work("Tell logistics.", Scripted(
            [("open", {"number": plan})], [("draft", {"text": "Two trucks, please."})], "Done.")).drafts
        owner.add("Plan: 10 units in 3 shipments", replaces=[plan])
        with self.assertRaisesRegex(Refused, "on hold"):
            self.desk.approve(number)
        self.assertEqual(list((self.desk.folder / "approved").iterdir()), [])

    def quote_and_note(self, *steps):
        """The fee is 4. Run a job that is given its number, then change the fee to 5."""
        owner = self.desk.memory.memory.owner()
        four = owner.add("The freight fee is 4").number
        drafts = self.desk.work("Quote the freight, and tell the dock.", Scripted(
            *(step(four) for step in steps), "Done.")).drafts
        return drafts, four, owner.add("The freight fee is 5", replaces=[four]).number

    def approved(self, number, reviewed=None):
        try:
            return bool(self.desk.approve(number, reviewed))
        except Refused:
            return False

    def stopped(self, number, reviewed=None):
        """The ReviewFirst that approving this draft runs into. It has to leave no file."""
        with self.assertRaises(ReviewFirst) as caught:
            self.desk.approve(number, reviewed)
        self.assertEqual(list((self.desk.folder / "approved").glob(f"{number}*")), [])
        return caught.exception

    def words(self, changes):
        return [(c.was, *c.now) for c in changes]

    def test_a_list_keeps_an_unrelated_draft_off_hold_and_the_owner_is_asked_first(self):
        (quote, note), four, five = self.quote_and_note(
            lambda four: [("open", {"number": four})],
            lambda four: [("draft", {"text": "Freight at 4", "uses": [four]}),
                          ("draft", {"text": "Pallets leave dock 2 Tuesday", "uses": []})])
        looks, change = dict(self.desk.drafts()), [("The freight fee is 4", "The freight fee is 5")]
        self.assertEqual((self.words(looks[quote].changed), looks[note].changed), (change, ()))
        self.assertEqual((looks[note].state, self.words(looks[note].unlisted)), ("current", change))
        shown = listing(self.desk.drafts())
        self.assertIn(f"#{note} · current, but CHECK IT FIRST", shown)
        self.assertEqual(shown.count("| The freight fee is 5"), 1)       # one change, shown once
        self.assertIn(f"Change 1 · for #{quote}, #{note}\n", shown)
        self.assertNotIsInstance(self.refused(quote), ReviewFirst)       # a held draft gets no code
        first = self.stopped(note)
        for words in ("NOT APPROVED YET", "| The freight fee is 4", "| The freight fee is 5",
                      "| Pallets leave dock 2 Tuesday", f"approve {note} --unchanged {first.code}"):
            self.assertIn(words, review(first))
        self.assertTrue(self.approved(note, first.code))
        self.assertEqual(dict(self.desk.drafts())[note].unlisted, ())    # not asked twice
        self.desk.memory.memory.owner().add("The freight fee is 6", replaces=[five])
        self.assertEqual(self.words(dict(self.desk.drafts())[note].unlisted),
                         [("The freight fee is 4", "The freight fee is 6")])

    def refused(self, number, reviewed=None):
        with self.assertRaises(Refused) as caught:
            self.desk.approve(number, reviewed)
        return caught.exception

    def two_drafts(self):
        """Two drafts that leave out the fee they had read, which has since changed."""
        return self.quote_and_note(
            lambda four: [("open", {"number": four})],
            lambda four: [("draft", {"text": text, "uses": []})
                          for text in ("Freight: 4", "Pallets leave dock 2 Tuesday")])

    def test_a_review_holds_for_one_draft_and_exactly_what_was_shown(self):
        (quote, note), four, five = self.two_drafts()
        code = self.stopped(note).code
        for wrong in ("", "yes", code.upper() + "0", lambda *_: None):
            self.assertEqual(self.stopped(note, wrong).code, code)
        self.assertNotEqual(self.stopped(quote, code).code, code)        # not carried to another draft
        owner = self.desk.memory.memory.owner()
        six = owner.add("The freight fee is 6", replaces=[five]).number
        later = self.stopped(note, code).code
        self.assertNotEqual(later, code)
        owner.withdraw(six, "typing error")
        self.assertEqual(self.stopped(note, later).code, code)     # 5 stands again, as first shown

    def test_a_change_in_the_middle_of_an_approval_stops_it(self):
        (quote, note), four, five = self.two_drafts()
        code, look = self.stopped(note).code, self.desk.look

        def late(number):
            seen = look(number)
            self.desk.memory.memory.owner().add("The freight fee is 6", replaces=[five])
            return seen
        with patch.object(self.desk, "look", late):
            self.assertIn("changed just now", str(self.refused(note, code)))
        self.stopped(note, code)

    def test_a_figure_the_change_did_away_with_is_pointed_out(self):
        (quote, note), *_ = self.two_drafts()
        shown = "A figure from before the change is still in this draft:\n| Freight: 4\n"
        self.assertIn(shown, review(self.stopped(quote)))
        self.assertNotIn("A figure from before", review(self.stopped(note)))

    def test_one_correction_of_two_facts_is_one_change(self):
        owner = self.desk.memory.memory.owner()
        room, time = owner.add("The room is A").number, owner.add("The time is 9:00").number
        for texts, uses in ((("Meet soon", "Come along"), []), (("In A at 9:00",), [room, time])):
            self.desk.work("Write.", Scripted([("open", {"number": room}), ("open", {"number": time})],
                                              [("draft", {"text": t, "uses": uses}) for t in texts], "Done."))
        owner.add("Room B at 10:00", replaces=[room, time])
        self.assertIn("Before:\n| The room is A\nBefore:\n| The time is 9:00\nNow:\n| Room B at 10:00",
                      shown := listing(self.desk.drafts()))
        self.assertEqual((shown.count("Change 1 · for"), shown.count("| Room B at 10:00")), (1, 1))
        self.assertNotIn("Change 2", shown)

    def test_a_correction_taken_back_shows_what_stands_again(self):
        owner = self.desk.memory.memory.owner()
        four = owner.add("The freight fee is 4").number
        five = owner.add("The freight fee is 5", replaces=[four]).number
        [note] = self.desk.work("Write.", Scripted(
            [("open", {"number": five})], [("draft", {"text": "Dock 2", "uses": []})], "Done.")).drafts
        owner.withdraw(five)
        [change] = self.stopped(note).look.unlisted
        self.assertEqual((change.now, change.reason), (("The freight fee is 4",), ""))
        self.assertEqual([*change], ["The freight fee is 5", "The freight fee is 4"])
        self.assertIn("Taken back, so this stands now:\n| The freight fee is 4", review(self.stopped(note)))
        owner.add("The freight fee is 6", replaces=[four])
        self.assertEqual(self.stopped(note).look.unlisted[0].now, ("The freight fee is 6",))

    def invoice_after_a_correction_was_taken_back(self):
        """An invoice at 6, after the 6 was taken back: 5 stands again, which rests on 50 miles."""
        owner = self.desk.memory.memory.owner()
        miles = owner.add("Distance is 50 miles").number
        self.desk.work("Work out the fee.", five := Scripted(
            [("open", {"number": miles})], [("add", {"text": "Freight is 5", "uses": [miles]})], "Done."))
        five = int(re.search(r"#(\d+)", five.results[0])[1])
        six = owner.add("Freight is 6", replaces=[five]).number
        [invoice] = self.desk.work("Invoice.", Scripted(
            [("open", {"number": six})], [("draft", {"text": "Freight is 6", "uses": []})], "Done.")).drafts
        owner.withdraw(six)
        return owner, invoice, miles, five

    def test_what_stands_again_but_is_on_hold_is_not_shown_as_settled(self):
        owner, invoice, miles, five = self.invoice_after_a_correction_was_taken_back()
        first = self.stopped(invoice)
        self.assertIn("so this stands now:\n| Freight is 5", review(first))
        miles = owner.add("Distance is 90 miles", replaces=[miles]).number
        second = self.stopped(invoice, first.code)
        for shown in (review(second), listing(self.desk.drafts())):
            self.assertNotIn("this stands now", shown)
            self.assertIn("is itself on hold, so this is not settled:\n| Freight is 5\n"
                          "It is on hold because this changed. Before:\n| Distance is 50 miles\n"
                          "Now:\n| Distance is 90 miles", shown)
        owner.add("Distance is 95 miles", replaces=[miles])
        third = self.stopped(invoice, second.code)
        self.assertIn("| Distance is 95 miles", review(third))
        self.assertTrue(self.desk.approve(invoice, third.code).exists())

    def test_nothing_changes_between_the_last_look_and_the_file(self):
        owner, invoice, miles, five = self.invoice_after_a_correction_was_taken_back()
        code = self.stopped(invoice).code
        other = Desk(self.desk.folder)
        self.addCleanup(other.close)
        look = self.desk.look

        def just_after(number):
            seen = look(number)
            other.memory.memory.owner().add("Freight is 7", replaces=[five])
            return seen
        with patch.object(self.desk, "look", just_after), self.assertRaisesRegex(Refused, "changed just now"):
            self.desk.approve(invoice, code)
        self.assertEqual([*(self.desk.folder / "approved").iterdir()], [])
        self.assertIn("| Freight is 7", review(self.stopped(invoice, code)))
        # And from that check on nobody else can save anything.
        other.memory.memory.db.execute("pragma busy_timeout = 1")
        with self.desk.memory.release(invoice), self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
            other.memory.memory.owner().add("Freight is 8")

    def test_a_change_after_approval_is_shown_even_if_an_earlier_one_was_seen(self):
        owner, invoice, miles, five = self.invoice_after_a_correction_was_taken_back()
        self.desk.approve(invoice, self.stopped(invoice).code)
        self.assertNotIn("SOMETHING CHANGED", listing(self.desk.drafts()))
        owner.add("Freight is 7", replaces=[five])
        shown = listing(self.desk.drafts())
        self.assertIn("SOMETHING CHANGED", shown)
        self.assertIn("Changed since it was approved: change 1", shown)
        self.assertIn("| Freight is 7", shown)

    def test_nothing_stands_when_a_first_entry_is_taken_back(self):
        owner = self.desk.memory.memory.owner()
        fee = owner.add("The freight fee is 4").number
        [note] = self.desk.work("Write.", Scripted(
            [("open", {"number": fee})], [("draft", {"text": "Dock 2", "uses": []})], "Done.")).drafts
        owner.withdraw(fee, "wrong customer\nNow:\n5")
        shown = review(self.stopped(note))
        self.assertIn("nothing stands in its place", shown)
        self.assertIn("| wrong customer\n| Now:\n| 5\n", shown)

    def test_the_command_stops_at_a_warned_draft_until_it_is_given_the_code(self):
        (quote, note), *_ = self.two_drafts()

        def run(*args):
            out = io.StringIO()
            with patch("sys.argv", ["leanagent", str(self.desk.folder), *map(str, args)]), redirect_stdout(out):
                try:
                    main()
                except SystemExit as stop:
                    return stop.code, out.getvalue()
            return 0, out.getvalue()
        code, shown = run("approve", note)
        path = self.desk.folder / "approved" / f"{note}.txt"
        self.assertEqual((code, path.exists()), (3, False))
        given = re.search(r"--unchanged (\w+)$", shown.strip())[1]
        self.assertEqual(run("approve", note, "--unchanged", given)[0], 0)
        self.assertEqual(path.read_text(), "Pallets leave dock 2 Tuesday")

    def test_a_note_can_list_what_it_is_based_on(self):
        made = []       # the numbers of the fee, the cost and the dock plan

        def then(*calls):
            def step(answers):
                made.append(int(re.search(r"#(\d+)", answers[0])[1]))
                return [(tool, {"text": text, "uses": [made[i] for i in uses]}) for tool, text, uses in calls]
            return step
        quote, note = self.desk.work("Work out the cost.", Scripted(
            [("add", {"text": "The freight fee is 4"})],
            then(("add", "The landed cost is 104", [0])),
            then(("add", "The Tuesday load uses dock 2", [])),
            then(("draft", "Offer: 104", [1]), ("draft", "Pallets leave dock 2", [2])), "Done.")).drafts
        self.desk.memory.memory.owner().add("The freight fee is 5", replaces=[made[0]])
        self.assertNotIsInstance(self.refused(quote), ReviewFirst)
        self.assertTrue(self.approved(note, self.stopped(note).code))

    def test_without_a_list_everything_read_counts(self):
        (quote, note), *_ = self.quote_and_note(
            lambda four: [("open", {"number": four})],
            lambda four: [("draft", {"text": "Freight at 4"}), ("draft", {"text": "Dock 2"})])
        self.assertFalse(self.approved(quote) or self.approved(note))

    def test_a_draft_does_not_know_what_its_own_reply_opens(self):
        for uses in ({}, {"uses": ["old"]}, {"uses": ["new"]}):
            (quote,), four, five = self.quote_and_note(
                lambda four: [("open", {"number": four})], lambda four: [("draft", {"text": f"At 4 {uses}"})])
            listed = {k: [four if n == "old" else five for n in v] for k, v in uses.items()}
            late = self.desk.work("Again.", Scripted([("open", {"number": quote}), ("open", {"number": four})],
                [("open", {"number": five}), ("draft", {"text": f"Still 4 {uses}", "replaces": quote, **listed})],
                "Done.")).drafts
            self.assertFalse(any(map(self.approved, late)))

    def test_a_draft_knows_the_notes_of_its_own_reply_in_either_order(self):
        for first in ("add", "draft"):
            for uses in ({}, {"uses": []}):
                with self.subTest(first=first, **uses):
                    calls = [("add", {"text": f"Fee is 4 {first} {uses}"}),
                             ("draft", {"text": f"Quote at 4 {first} {uses}", **uses})]
                    model = Scripted(calls if first == "add" else calls[::-1], "Done.")
                    [quote] = self.desk.work("Write.", model).drafts
                    saved, drafted = model.results if first == "add" else model.results[::-1]
                    self.assertTrue(drafted.startswith(f"Draft #{quote} is saved"))   # each its own answer
                    fee = int(re.match(r"Saved as #(\d+)", saved)[1])
                    self.desk.memory.memory.owner().add(f"Fee is 5 {first} {uses}", replaces=[fee])
                    if uses:
                        self.assertEqual(len(self.stopped(quote).look.unlisted), 1)
                    else:
                        with self.assertRaises(Refused):
                            self.desk.approve(quote)

    def test_calls_are_carried_out_in_the_order_given(self):
        [old] = self.desk.work("Write.", Scripted([("draft", {"text": "Two trucks"})], "Done.")).drafts
        self.desk.memory.memory.owner().allow("leanagent", ["quotes"])
        secret = self.desk.memory.memory.owner().add("Cost: 250", labels=["quotes"]).number
        model = Scripted([("open", {"number": old})],
                         [("draft", {"text": "Three trucks", "replaces": old}), ("withdraw", {"number": old}),
                          ("open", {"number": secret}), ("add", {"text": "Acme has three sites"})], "Done.")
        [new] = self.desk.work("Redo.", model).drafts     # not refused because the old one was gone
        self.assertEqual([r.split()[0] for r in model.results], ["Draft", "Withdrawn", f"#{secret}", "Saved"])
        self.assertEqual(dict(self.desk.drafts())[new].labels, ())

    def test_a_draft_does_not_stop_a_correction_that_first_takes_back_another(self):
        owner = self.desk.memory.memory.owner()
        four = self.desk.memory.memory.session("leanagent", "fees").add("The fee is 4").number
        [quote] = self.desk.work("Quote.", Scripted(
            [("open", {"number": four})], [("draft", {"text": "Quote at 4", "uses": [four]})], "Done.")).drafts
        five = self.desk.memory.memory.session("leanagent", "fees").add("The fee is 5", [four]).number
        model = Scripted([("draft", {"text": "Workshop on Tuesday", "uses": []}), ("withdraw", {"number": five}),
                          ("add", {"text": "The fee is 6", "replaces": [four]})], "Done.")
        self.desk.work("Correct the fee.", model)
        self.assertEqual([r.split()[0] for r in model.results], ["Draft", "Withdrawn", "Saved"])
        self.assertEqual(owner.open(four)[0].state, "replaced")
        self.assertFalse(self.approved(quote))

    def test_a_second_look_names_the_draft_and_a_repeat_does_not(self):
        (choice,), four, five = self.quote_and_note(
            lambda four: [("open", {"number": four})], lambda four: [("draft", {"text": "Buy from Northfield"})])
        same = {"text": "Buy from Northfield"}
        repeat = Scripted([("open", {"number": four})], [("draft", same)], [("open", {"number": five})],
                          [("draft", same)], "Done.")
        self.assertEqual([self.approved(n) for n in self.desk.work("Check it.", repeat).drafts], [False])
        made = self.desk.work("Check it.", Scripted(
            [("open", {"number": choice}), ("open", {"number": five})],
            [("draft", {**same, "replaces": choice, "uses": [five]})],
            [("draft", {**same, "replaces": choice, "uses": [five]})], "Done.")).drafts
        self.assertEqual(len(made), 1)
        self.assertEqual([self.approved(n) for n in (choice, *made)], [False, True])

    def test_a_list_has_to_be_numbers(self):
        model = Scripted([("draft", {"text": "Hello", "uses": bad}) for bad in ("1", [True], ["1"], 1, [10 ** 30])],
                         "Done.")
        self.assertEqual(self.desk.work("Write.", model).drafts, ())
        self.assertTrue(all(a.startswith("Not done.") for a in model.results))

    def test_a_correction_while_drafting_is_reported_to_the_model(self):
        owner = self.desk.memory.memory.owner()
        plan = owner.add("Plan: 10 units in 2 shipments").number

        def corrected(_):
            owner.add("Plan: 10 units in 3 shipments", replaces=[plan])
            return [("draft", {"text": "Two trucks, please."})]
        model = Scripted([("open", {"number": plan})], corrected, "Done.")
        self.desk.work("Tell logistics.", model)
        self.assertIn("But it is on hold", model.results[0])


class PlainLog(DeskCase):
    kind = "plain"

    def test_the_same_job_runs_on_a_plain_log_which_holds_nothing(self):
        self.desk.memory.save("Plan: 10 units in 2 shipments", "owner")
        model = Scripted([("find", {"words": "shipments"})],
                         [("draft", {"text": "Two trucks, please."}), ("add", {"text": "Noted."}),
                          ("open", {"number": 1}), ("find", {"words": 3})], "Done.")
        [number] = self.desk.work("Tell logistics.", model).drafts
        self.assertEqual([t["name"] for t in model.tools], ["find", "add", "draft"])
        self.assertEqual([a.startswith("Not done.") for a in model.results], [False, False, True, True])
        self.desk.memory.save("Plan: 10 units in 3 shipments", "owner")
        self.assertEqual(self.desk.approve(number).read_text(), "Two trucks, please.")

    def test_jobs_side_by_side_keep_their_own_entries(self):
        with ThreadPoolExecutor(4) as pool:
            texts = [f"entry {i} " + "x" * 20_000 for i in range(80)]
            numbers = list(pool.map(self.desk.memory.save, texts))
        self.assertEqual([self.desk.memory.look(n).text for n in numbers], texts)

    def test_it_shows_what_is_newer_and_ignores_common_words(self):
        for text in ("Plan: 2 shipments", "Plan: 3 shipments", "the and to of for a"):
            self.desk.memory.save(text, "owner")
        found = self.desk.memory.run("find", {"words": "what is the plan for the dock"})
        self.assertRegex(found, r"(?s)^#\d+ · line 2 · 20\d\d-\d\d-\d\d · from owner\n\| Plan: 3 .*"
                                r"line 1 · .*Plan: 2 shipments$")


class SeenBeforeWriting(DeskCase):
    """A change made before a draft was written is shown to its writer, so that the owner need not check it."""

    def setUp(self):
        super().setUp()
        self.price, self.van = (self.desk.memory.tell(t) for t in ("Tiles cost $12.", "The van is booked for Monday."))

    def correct(self, old, text):
        return self.desk.memory.memory.owner().add(text, [old]).number

    def number(self, answer):
        return int(re.search(r"#(\d+)", answer)[1])

    def note(self):
        """A note of an earlier job, whose writer had also read the price."""
        self.desk.work("x", Scripted([("open", {"number": self.price}), ("open", {"number": self.van})],
                                     [("add", {"text": "Ask Ann to load the van.", "uses": [self.van]})], "Done."))
        [found] = [c.number for c in self.desk.memory.memory.owner().find("load the van") if c.author == "leanagent"]
        return found

    def test_a_change_under_a_note_is_cleared_by_opening_it_and_drafting_again(self):
        note = self.note()
        new = self.correct(self.price, "Tiles cost $14.")
        draft = {"text": "Ann, please load the van.", "uses": [note]}
        first, second = self.desk.work("x", Scripted(
            [("open", {"number": note})], [("draft", draft)],
            lambda a: (self.assertIn(f"had read: #{new}. Open that", a[0]), [("open", {"number": new})])[1],
            lambda a: [("draft", {**draft, "replaces": self.first()})], "Done.")).drafts
        self.assertEqual(self.desk.look(second).unlisted, ())
        self.desk.approve(second)

    def first(self):
        return list(self.desk._drafts)[-1]

    def test_without_opening_it_the_owner_is_asked_as_before(self):
        note = self.note()
        self.correct(self.price, "Tiles cost $14.")
        draft = {"text": "Ann, please load the van.", "uses": [note]}
        first, second = self.desk.work("x", Scripted(
            [("open", {"number": note})], [("draft", draft)],
            lambda a: [("draft", {**draft, "replaces": self.first()})], "Done.")).drafts
        with self.assertRaises(ReviewFirst):
            self.desk.approve(second)

    def test_a_change_by_a_later_call_of_the_same_reply_is_shown_too(self):
        plan = []
        def together(a):
            plan.append(self.number(a[0]))
            return [("draft", {"text": "Ann, please load the van.", "uses": [self.van]}),
                    ("add", {"text": "Bo brings the ramp.", "replaces": plan, "uses": []})]
        first, second = self.desk.work("x", Scripted(
            [("open", {"number": self.van}), ("add", {"text": "Bo owes the ramp.", "uses": []})][::-1], together,
            lambda a: (self.assertIn("draft it again in a later reply", a[0]), [
                ("draft", {"text": "Ann, please load the van.", "uses": [self.van], "replaces": self.first()})])[1],
            "Done.")).drafts
        self.assertEqual(self.desk.look(second).unlisted, ())

    def test_a_change_after_the_draft_still_asks_the_owner(self):
        model = Scripted([("open", {"number": self.price}), ("open", {"number": self.van})],
                         [("draft", {"text": "Ann, please load the van.", "uses": [self.van]})],
                         lambda a: (self.assertNotIn("But before", a[0]), "Done.")[1])
        [draft] = self.desk.work("x", model).drafts
        self.correct(self.price, "Tiles cost $14.")
        with self.assertRaises(ReviewFirst):
            self.desk.approve(draft)

    def test_a_change_the_assistant_may_not_open_is_left_to_the_owner(self):
        note = self.note()
        self.desk.memory.memory.owner().add("Tiles cost $14, a secret.", [self.price], labels=["prices"])
        model = Scripted([("open", {"number": note})], [("draft", {"text": "Ann, please load the van.", "uses": [note]})],
                         lambda a: (self.assertNotIn("But before", a[0]), "Done.")[1])
        [draft] = self.desk.work("x", model).drafts
        with self.assertRaises(ReviewFirst):
            self.desk.approve(draft)


if __name__ == "__main__":
    unittest.main()
