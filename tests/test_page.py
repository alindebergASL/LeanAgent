import re

from leanagent import Refused, page

from .scripted import Scripted
from .test_loop import DeskCase


class Page(DeskCase):
    def do(self, *replies, today="2027-01-21"):
        self.model = Scripted(*replies, "Done.")
        return self.desk.work("A job.", self.model, today=today)

    def owe(self, who="Luis Ferreira", due="2027-01-20", text="The revised budget."):
        self.do([("add", {"text": text, "uses": [], "page": {"kind": "owed", "who": who, "due": due}})])
        return next(i.number for i in self.desk.memory.items() if i.who == who)

    def sent(self):
        return self.model.history[0]

    def test_a_job_starts_with_what_is_open_and_overdue(self):
        self.owe()
        self.do()
        self.assertIn("Luis Ferreira · due Wednesday 20 January 2027, OVERDUE by 1 day · The revised", self.sent())
        self.assertNotIn("Luis", self.model.system)

    def test_an_empty_page_adds_nothing(self):
        self.do()
        self.assertEqual(self.sent(), "A job.")

    def test_a_finished_item_leaves_and_a_moved_one_stays(self):
        budget, plan = self.owe(), self.owe("Felix Aurelio", text="The test plan.")
        self.do([("add", {"text": "Done on 14 January.", "replaces": [plan], "page": {"kind": "off"}}),
                 ("add", {"text": "The revised budget.", "replaces": [budget], "uses": [],
                          "page": {"kind": "owed", "who": "Luis Ferreira", "due": "2027-01-27"}})])
        [item] = self.desk.memory.items()
        self.assertEqual((item.who, str(item.due)), ("Luis Ferreira", "2027-01-27"))

    def test_an_item_cannot_drop_off_by_an_oversight(self):
        budget = self.owe()
        self.do([("add", {"text": "The budget, revised.", "replaces": [budget]})])
        self.assertIn("Not done", self.model.results[0])
        self.assertEqual(len(self.desk.memory.items()), 1)

    def test_a_heading_that_could_not_be_read_back_is_refused(self):
        for place in ({"kind": "owed"}, {"kind": "owed", "who": "Luis", "due": "Friday"}, {"kind": "x"},
                      {"kind": "owed", "who": "A · B"}, {"kind": "owed", "who": 3}, {}, "owed",
                      {"kind": "owed", "who": "Luis", "when": "2027-01-20"}):
            self.do([("add", {"text": "The budget.", "page": place})])
            self.assertIn("Not done", self.model.results[0], place)
        self.assertEqual(self.desk.memory.items(), [])

    def test_a_limited_entry_never_reaches_it_and_limits_nothing(self):
        owner = self.desk.memory.memory.owner()
        owner.allow("leanagent", ["leadership"])
        owner.add("PAGE · to decide · Naomi\nThe Halden talks.", labels=["leadership"])
        [draft] = self.do([("draft", {"text": "Good morning."})]).drafts
        self.assertNotIn("Halden", str(self.model.requests))
        self.assertEqual(self.desk.look(draft).labels, ())

    def test_a_draft_written_from_the_page_is_held_when_its_item_changes(self):
        for uses in ({}, None):
            budget = self.owe()
            self.owe("Felix Aurelio", text="The test plan.")
            [draft] = self.do([("draft", {"text": "Your budget was due on 20 January, Luis.",
                                          **({"uses": [budget]} if uses is None else uses)})]).drafts
            self.do([("add", {"text": "The budget.", "replaces": [budget], "page": {"kind": "off"}})])
            with self.assertRaises(Refused):
                self.desk.approve(draft)

    def test_a_draft_stands_when_another_item_changes(self):
        budget = self.owe()
        plan = self.owe("Felix Aurelio", text="The test plan.")
        [draft] = self.do([("draft", {"text": "Your budget was due on 20 January, Luis.", "uses": [budget]})]).drafts
        self.do([("add", {"text": "Done.", "replaces": [plan], "page": {"kind": "off"}})])
        self.desk.approve(draft)

    def test_a_draft_without_a_list_rests_on_the_whole_page_and_one_with_an_empty_list_on_none(self):
        for uses, waits in (({}, True), ({"uses": []}, False)):
            budget = self.owe()
            [draft] = self.do([("draft", {"text": "The revised budget is due on 20 January.", **uses})]).drafts
            self.do([("add", {"text": "The budget.", "replaces": [budget], "page": {"kind": "off"}})])
            self.assertEqual(self.desk.look(draft).state.startswith("on hold"), waits)

    def test_an_empty_list_leaves_a_later_note_alone(self):
        budget, notes = self.owe(), []
        def then(answers):
            notes.append(int(re.search(r"#(\d+)", answers[0])[1]))
            return [("draft", {"text": "Use dock 2.", "uses": notes})]
        [_, draft] = self.do([("draft", {"text": "Good morning.", "uses": []})],
                             [("add", {"text": "Dock 2 is open late."})], then).drafts
        self.do([("add", {"text": "The budget.", "replaces": [budget], "page": {"kind": "off"}})])
        self.assertEqual(self.desk.look(draft).state, "current")

    def test_the_known_gap_a_draft_that_lists_something_else_only_goes_out_stale(self):
        budget, dock = self.owe(), self.desk.memory.tell("Dock 2 is open.")
        [draft] = self.do([("open", {"number": dock})], [("draft", {
            "text": "Dock 2. The revised budget is due on 20 January.", "uses": [dock]})]).drafts
        self.do([("add", {"text": "The budget.", "replaces": [budget], "page": {"kind": "off"}})])
        self.desk.approve(draft)

    def test_an_item_withdrawn_during_the_job_stops_what_was_written_from_it(self):
        budget = self.owe()

        def meanwhile(_):
            self.desk.memory.memory.owner().withdraw(budget)
            return [("draft", {"text": "Luis, your budget is late."})]
        self.assertEqual(self.do(meanwhile).drafts, ())
        self.assertIn("has been withdrawn since", self.model.results[0])

    def test_a_full_page_says_what_it_left_out(self):
        self.owe("Felix Aurelio")
        self.owe()
        text, shown = page.render(self.desk.memory.items(), "2027-01-21", most=120)
        self.assertEqual(len(shown), 1)
        self.assertIn("1 more, 1 of them overdue", text)

    def test_a_job_that_goes_on_is_sent_the_page_it_began_with_and_still_rests_on_it(self):
        budget = self.owe()

        def fail(_):
            raise ConnectionError("no network")
        self.desk.work("A job.", Scripted([("find", {"words": "budget"})], fail), today="2027-01-21")
        self.do([("add", {"text": "The budget came.", "replaces": [budget], "page": {"kind": "off"}})])
        [(name, job, _)] = self.desk.unfinished()
        self.assertEqual(job, "A job.")
        model = Scripted([("draft", {"text": "Luis, your budget is late."})], "Done.")
        [draft] = self.desk.resume(name, model, today="2027-01-22").drafts
        self.assertIn("OVERDUE by 1 day", model.history[0])
        with self.assertRaises(Refused):
            self.desk.approve(draft)

    def test_a_job_whose_page_has_been_erased_since_cannot_go_on(self):
        budget = self.owe()

        def fail(_):
            raise ConnectionError("no network")
        self.desk.work("A job.", Scripted(fail), today="2027-01-21")
        self.desk.memory.memory.owner().erase(budget)
        [(name, *_)] = self.desk.unfinished()
        model = Scripted("Done.")
        with self.assertRaisesRegex(PermissionError, "cannot go on"):
            self.desk.resume(name, model)
        self.assertEqual(model.requests, [])
