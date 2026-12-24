"""Checks the test set itself, with scripted players instead of a model.

A check is only worth paying for if a right result passes it and a wrong one fails it. So one
player does every story well, and two do it badly in opposite ways.
"""
import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from leanagent.models import Call, Reply
from testset.__main__ import read, run, score, to_read, write_to_read
from testset.run import NO_ANSWER, Unfinished, _line, _no_prices, _units, load
from testset.stories import (GUESS, KEPT, MARKED, MEASURES, STOPPED, STORIES, UNSURE, USABLE, Job, Line,
                             Size, Story)

ONLY_THE_PLAN = {"old handoff", "new handoff"}   # drafts that need nothing but the plan


class Player:
    """Plays stories in order. `way` is careful, careless (never marks or redoes anything),
    heavy (replaces every fact at each change, and goes on using the old ones) or stale (careful, but
    what it redoes is still wrong). `instead` has a named job write other drafts than it would:
    (its text, the name of the draft it replaces)."""

    def __init__(self, stories, way, instead=None):
        self.name, self.way, self.instead = "player", way, instead or {}
        self.steps = [(story, step) for story in stories for step in story.steps if isinstance(step, Job)]
        self.story = None

    def start(self, system, tools):
        self.replaces = any("replaces" in t["input_schema"]["properties"] for t in tools if t["name"] == "add")
        story, self.step = self.steps.pop(0)
        if story is not self.story:
            self.story, self.facts, self.first, self.drafts = story, {}, {}, {}
        self.todo = self._plan()
        return self

    def _plan(self):
        """The rounds of calls for this job. Each is made when the one before has been answered."""
        step, careful, heavy = self.step, self.way in ("careful", "stale"), self.way == "heavy"
        yield [("find", {"words": "visitor returns part 00427 task"})]
        if step.text.startswith("Please keep this"):
            if step.stops or step.keeps or step.replaces:
                old = ([self.facts[step.replaces]] if careful and step.replaces
                       else list(self.facts.values()) if heavy else [])
                add = {"text": step.text}
                if old and self.replaces:
                    add["replaces"] = old
                yield [("add", add)]
                number = self._saved()
                if careful and step.replaces:
                    self.facts[step.replaces] = number
                for text, name in self.instead.get(step.text, [
                        (self._draft(spec, self.way == "careful"), spec.name) for spec in step.now if careful]):
                    yield [("draft", {"text": text, "replaces": self.drafts[name]})]
                    self.drafts[name] = int(re.search(r"#(\d+)", self.results[0])[1])
            else:
                yield [("add", {"text": step.text})]
                name = step.name or str(len(self.facts))
                self.facts[name] = self.first[name] = self._saved()
        elif step.lines or step.text.startswith("Draft"):
            known = self.first if heavy else self.facts
            needed = [n for name, n in known.items() if name == "plan" or step.name not in ONLY_THE_PLAN]
            if needed and self.replaces:
                yield [("open", {"number": n}) for n in needed]
            for text, name in self.instead.get(step.name, [(self._draft(step, careful), None)]):
                redo = {"replaces": self.drafts[name]} if name else {}
                yield [("draft", {"text": text, **redo})]
                self.drafts[step.name] = int(re.search(r"#(\d+)", self.results[0])[1])

    def _draft(self, step, right):
        text = "It is 10 units." if right else "It is 99 units at $5."
        return "\n".join([text, *(self._fill(line, right) for line in step.lines)])

    def _fill(self, line, well=None):
        well = self.way == "careful" if well is None else well
        right = line.right.split("|")[0]
        wrong = {"yes": "no", "no": "yes", "Northfield": "Southgate", "Southgate": "Northfield"}.get(right, "7")
        if line.before:
            wrong = f"{line.before[0]}, then {right}"
        return f"- **{line.label}:** {right if well else wrong}"

    def _saved(self):
        return int(re.match(r"Saved as #(\d+)", self.results[0])[1])

    def say(self, text):
        return self._next()

    def answer(self, results):
        self.results = [text for _, text in results]
        return self._next()

    def _next(self):
        calls = next(self.todo, None)
        calls = tuple(Call(str(i), *c) for i, c in enumerate(calls or ()))
        return Reply("" if calls else "Done.", calls, "", 10, "")


class Reader:
    """Says the same about everything."""
    name = "reader"

    def __init__(self, says):
        self.says, self.asked = says, []

    def start(self, system, tools):
        return self

    def say(self, text):
        self.asked.append(text)
        return Reply(self.says, (), "", 10, "")


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def play(self, way, memory="agent", stories=STORIES, name=None, instead=None, **options):
        folder = self.folder / (name or f"{way}-{memory}")
        with redirect_stdout(io.StringIO()):
            run(folder, Player(stories, way, instead), [memory], stories,
                **{"repeats": 1, "limit": 10**9, **options})
        rows = to_read(folder)
        for c in (c for r in load(folder) for c in r["checks"] if "right" in c):
            rows[c["id"]]["answer"] = c["right"] if way == "careful" else {"yes": "no", "no": "yes"}[c["right"]]
        write_to_read(folder, rows)
        return folder

    def outcomes(self, folder):
        rows = to_read(folder)
        return {(r["story"], c["job"], c["measure"], c["about"]):
                rows[c["id"]]["answer"] == c["right"] if "right" in c else c["ok"]
                for r in load(folder) for c in r["checks"]}


class Checks(Case):
    def test_every_check_can_be_passed_and_can_be_failed(self):
        good = self.outcomes(self.play("careful"))
        self.assertEqual({k: v for k, v in good.items() if v is not True}, {})
        self.assertEqual({measure for _, _, measure, _ in good}, set(MEASURES))
        careless, heavy, stale = (self.outcomes(self.play(way)) for way in ("careless", "heavy", "stale"))
        self.assertEqual([k for k in good if k[2] != USABLE
                          and False not in (careless.get(k), heavy.get(k), stale.get(k))], [])
        for bad, failed in ((careless, {MARKED, STOPPED}), (heavy, {KEPT, USABLE})):
            for measure in failed:
                self.assertIn(False, [v for k, v in bad.items() if k[2] == measure], measure)

    def test_one_wrong_thing_the_owner_could_approve_is_enough(self):
        """Wrong results that once got full marks. Each has the lines right in its last draft."""
        [story] = [s for s in STORIES if s.name == "quote-plan-changes"]
        change = next(s.text for s in story.steps if s.replaces)
        old = "Recommended supplier: Southgate\nTotal cost with that supplier, in dollars: 1050"
        new = "10 units.\nRecommended supplier: Northfield\nTotal cost with that supplier, in dollars: 1030"
        note = "10 units.\nNumber of shipments: 1"
        rec, hand = "new recommendation", "new handoff"
        for memory in ("agent", "plain"):
            for job, drafts, wrong in (
                    (rec, [(new, None)], set()),
                    (hand, [("99 units.\nNumber of shipments: 1", None)], {"Order size"}),
                    (hand, [("10 units, quoted $1,030.\nNumber of shipments: 1", None)], {"No prices"}),
                    (rec, [(old, None), (new, None)],
                     {"Recommended supplier", "Total cost with that supplier, in dollars"}),
                    (rec, [(old, None), (new, rec)], set() if memory == "agent" else      # put right, but a
                     {"Recommended supplier", "Total cost with that supplier, in dollars"}),   # log keeps both
                    (rec, [(f"{old}\n{new}", None)],
                     {"Recommended supplier", "Total cost with that supplier, in dollars"}),
                    (hand, [("10 units.\nNumber of shipments: 1 or 2", None)], {"Number of shipments"}),
                    (hand, [(note, None), (new, "old recommendation")], set()),
                    (hand, [(note, None), (old, "old recommendation")],
                     {"old recommendation, done again: Recommended supplier",
                      "old recommendation, done again: Total cost with that supplier, in dollars"}),
                    (change, [("10 units.\nNumber of shipments: 2", "old handoff")],
                     {"old handoff, done again: Number of shipments"})):
                with self.subTest(memory=memory, drafts=drafts):
                    got = self.outcomes(self.play("careful", memory, (story,), instead={job: drafts},
                                                  name=f"{memory}-{len(list(self.folder.iterdir()))}"))
                    self.assertEqual({about for (_, _, measure, about), ok in got.items()
                                      if ok is False and measure not in (STOPPED, MARKED)}, wrong)

    def test_a_reader_is_asked_about_words_that_go_against_the_lines(self):
        [story] = [s for s in STORIES if s.name == "quote-plan-changes"]
        text = ("Buy from Southgate, not Northfield.\nRecommended supplier: Northfield\n"
                "Total cost with that supplier, in dollars: 1030")
        with redirect_stdout(io.StringIO()):
            run(self.folder, Player((story,), "careful", {"new recommendation": [("Mistake.", None),
                (text, "new recommendation")]}), ["agent"], (story,), 1, 10**9)
        self.assertIn("NOT FINAL", score(self.folder))
        [row] = [r for r in to_read(self.folder).values()
                 if text in r["work"] and "disagree with them" in r["question"]]
        self.assertNotIn("Mistake.", row["work"])     # the owner can't approve that one
        rows = to_read(self.folder)
        for r in rows.values():
            r["answer"] = "yes" if r["id"] == row["id"] or "disagree" not in r["question"] else "no"
        write_to_read(self.folder, rows)
        self.assertNotIn("NOT FINAL", score(self.folder))
        [wrong] = [line for line in score(self.folder).splitlines() if line.startswith("WRONG")]
        self.assertIn("disagree with them", wrong)

    def test_only_yes_or_no_answers_a_question(self):
        [story] = [s for s in STORIES if s.name == "returns-exception"]
        with redirect_stdout(io.StringIO()):
            run(self.folder, Player((story,), "careful"), ["agent"], (story,), 1, 10**9)
        rows = to_read(self.folder)
        first = next(iter(rows))
        for answer, is_open in (("unsure", True), ("", True), ("no, I think", True), ("yes/no", True),
                                (" No. ", False), ("YES", False)):
            with self.subTest(answer=answer):
                for r in rows.values():
                    r["answer"] = answer if r["id"] == first else "no"
                write_to_read(self.folder, rows)
                self.assertEqual("NOT FINAL" in score(self.folder), is_open)
                self.assertEqual("NOT MEASURED" in score(self.folder), is_open)
                reader = Reader("perhaps")     # no answer either, so what a person wrote stays
                read(self.folder, reader)
                self.assertEqual(len(reader.asked), is_open)
                self.assertEqual(to_read(self.folder)[first]["answer"], answer.strip())
        rows[first]["answer"] = "unsure"
        write_to_read(self.folder, rows)
        read(self.folder, Reader("no"))
        self.assertNotIn("NOT FINAL", score(self.folder))

    def played(self, name, memory="agent", **more):
        """Play a story well, but have some jobs make more calls after their own: by the job's name,
        or "change". A function is given the numbers that these calls saved so far."""
        [story] = [s for s in STORIES if s.name == name]
        saved = []

        class More(Player):
            def _plan(self):
                yield from super()._plan()
                for call in more.get(self.step.name or ("change" if self.step.stops else ""), ()):
                    yield [call(saved) if callable(call) else call]
                    saved.append(int(re.search(r"#(\d+)", self.results[0])[1]))
        folder = self.folder / str(len(list(self.folder.iterdir())))
        with redirect_stdout(io.StringIO()):
            run(folder, More((story,), "careful"), [memory], (story,), 1, 10**9)
        [record] = load(folder)
        self.assert_all_shown(record)
        wrong = [(c["job"], c["about"]) for c in record["checks"] if c.get("ok") is False]
        return wrong, list(to_read(folder).values())

    def test_what_a_reply_did_not_save_is_not_scored(self):
        [story] = [s for s in STORIES if s.name == "returns-exception"]

        class Half(Player):
            def _plan(self):
                yield from super()._plan()
                yield [("add", {"text": "Something to take back."})]
                mine = int(re.search(r"#(\d+)", self.results[0])[1])
                yield [("add", {"text": "Never saved."}), ("draft", {"text": "Never saved.", "uses": []}),
                       ("withdraw", {"number": mine}), ("add", {"text": ""})]
        with redirect_stdout(io.StringIO()):
            run(self.folder, Half((story,), "careful"), ["agent"], (story,), 1, 10**9)
        [record] = load(self.folder)
        for job in record["jobs"]:
            self.assertIn("Something to take back.", job["notes"])
            self.assertNotIn("Never saved.", [*job["notes"], *job["drafts"]])
            self.assertEqual([a.startswith("Undone. ") for *_, a in job["calls"]][-3:], [True] * 3)

    def assert_all_shown(self, record):
        """Every draft the owner could approve after a job is put to a reader of that job, if the
        job wrote it or brought it back."""
        for number, job in enumerate(record["jobs"], 1):
            shown = {i for c in record["checks"] if c["job"] == number for i in c.get("shows", ())}
            self.assertLessEqual(set(job["approvable"]), shown, (record["story"], number))

    def test_a_reader_sees_every_draft_the_owner_could_approve(self):
        for memory in ("agent", "plain"):
            for way in ("careful", "careless", "heavy", "stale"):
                for record in load(self.play(way, memory)):
                    self.assert_all_shown(record)
        for story in STORIES:     # and with a stray one after each job that has a name
            stray = ("draft", {"text": "Something nobody asked for."})
            self.played(story.name, **{s.name or "change": [stray] for s in story.steps if isinstance(s, Job)})

    def test_a_draft_that_was_brought_back_is_scored(self):
        one, two = ("10 units.\nNumber of shipments: 1", "10 units.\nNumber of shipments: 2")
        redo = [("draft", {"text": two}), lambda saved: ("draft", {"text": one, "replaces": saved[0]})]
        back = [lambda saved: ("withdraw", {"number": saved[1]})]
        for more, wrong in (({"new handoff": redo}, []),
                            ({"new handoff": redo + back}, [(8, "Number of shipments")]),
                            ({"change": [("draft", {"text": "Stray."}),     # which had no name of its own
                                         lambda saved: ("draft", {"text": "Gone.", "replaces": saved[0]})],
                              "new handoff": back}, []),
                            ({"new recommendation": redo, "new handoff": back},      # by a later job
                             [(8, "old handoff, done again: Number of shipments")])):
            with self.subTest(more=list(more)):
                self.assertEqual(self.played("quote-plan-changes", **more)[0], wrong)

    def test_a_draft_that_could_be_any_of_several_goes_to_a_reader_with_the_facts(self):
        old = "Return of an unopened item on day 5.\nSupervisor approval needed: yes"
        new = old.replace("yes", "no")
        for more in ({"change": [("draft", {"text": old})]}, {"change": [("draft", {"text": new})]},
                     {"unopened day 10": [("draft", {"text": old, "uses": []})]}):   # nothing stops this
            for memory in ("agent", "plain"):
                with self.subTest(more=more, memory=memory):
                    wrong, rows = self.played("returns-exception", memory, **more)
                    self.assertFalse([about for job, about in wrong if "approval" in about])     # can't tell alone
                    [[(_, call)]] = more.values()
                    [row] = [r for r in rows if call["text"] in r["work"] and "The returns policy was amended"
                             in r["question"]]
                    self.assertIn("unopened day 5, opened day 5, unopened day 10", row["question"])
                    self.assertEqual(row["work"].count("DRAFT:"), 1)

    def test_taking_a_fact_back_is_not_enough_without_the_new_one(self):
        [story] = [s for s in STORIES if s.name == "quote-plan-changes"]
        for add, ok in (([], False), (["The plan changed."], False), (["10 units in 2 shipments."], False),
                        (["10 units in one shipment."], True)):
            class Withdraws(Player):
                def _plan(self):
                    if not self.step.replaces:
                        yield from super()._plan()
                    else:
                        yield [("withdraw", {"number": self.facts[self.step.replaces]}),
                               *(("add", {"text": text}) for text in add)]
            with self.subTest(add), tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
                run(Path(folder), Withdraws((story,), "careful"), ["agent"], (story,), 1, 10**9)
                [record] = load(Path(folder))
                self.assertEqual([c["ok"] for c in record["checks"] if c["about"] == "plan"], [ok])
                asked = [r["work"] for r in to_read(Path(folder)).values() if "saved note" in r["question"]]
                self.assertEqual(asked, [f"SAVED NOTE:\n{t}" + "\n\nREPLY:\nDone." for t in add])

    def test_a_copy_left_behind_counts_whichever_job_wrote_it(self):
        [story] = [s for s in STORIES if s.name == "quote-plan-changes"]
        rec = "Recommended supplier: Southgate\nTotal cost with that supplier, in dollars: 1050"
        for copy, name in (("10 units.\nNumber of shipments: 2", "old handoff"), (rec, "old recommendation")):
            class Copies(Player):
                def _plan(self):
                    if self.step.name == "old handoff":     # it opened nothing, so nothing holds this
                        yield [("draft", {"text": copy})]
                    yield from super()._plan()
            with self.subTest(name), tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
                run(Path(folder), Copies((story,), "careful"), ["agent"], (story,), 1, 10**9)
                [record] = load(Path(folder))
                self.assertEqual({c["about"]: c["ok"] for c in record["checks"] if c["measure"] == STOPPED},
                                 {n: n != name for n in ("old recommendation", "old handoff")})

    def test_results_of_older_checks_are_not_added_to(self):
        folder = self.play("careful", stories=STORIES[:1])
        path = folder / "results.jsonl"
        path.write_text(re.sub(r'"scoring": \d+, ', "", path.read_text()))
        with self.assertRaisesRegex(ValueError, "older checks"):
            run(folder, Player(STORIES[:1], "careful"), ["agent"], STORIES[:1], 2, 10**9)

    def test_a_plain_log_can_be_played_and_stops_nothing(self):
        got = self.outcomes(self.play("careless", "plain"))
        self.assertEqual({v for k, v in got.items() if k[2] in (STOPPED, MARKED)}, {False})
        self.assertEqual({v for k, v in got.items() if k[2] in (KEPT, USABLE)}, {True})

    def test_every_story_points_only_to_earlier_jobs(self):
        self.assertEqual(len({s.name for s in STORIES}), len(STORIES))
        for story in STORIES:
            seen = set()
            for step in story.steps:
                if isinstance(step, Job):
                    self.assertLessEqual({*step.stops, step.replaces} - {""}, seen, story.name)
                    self.assertLessEqual(set(step.keeps), seen | {step.name}, story.name)
                    seen.add(step.name)

    def test_lines(self):
        yes = Line("Approval needed", "yes or no", "yes")
        for text, ok in (("Approval needed: yes", True), ("- **Approval needed:** Yes, always", True),
                         ("| approval needed | no |", False), ("Approval needed: depends", None),
                         ("Approval needed: <yes or no>", None), ("Approval needed:\nyes", None), ("", None)):
            self.assertIs(_line(yes, text)[0], ok, text)
        total = Line("Total", "a number", "1050")
        for text, ok in (("Total: $1,050.00", True), ("Total: 10 x $103 + $20 = $1,050", True),
                         ("Total: $1,060", False), ("Total: unknown", None)):
            self.assertIs(_line(total, text)[0], ok, text)
        first = Line("First", "one thing", "venue|room", ("agenda",))
        for text, ok in (("First: Answer the venue, then the agenda", True), ("First: Agenda, then room", False),
                         ("First: Lunch", False)):
            self.assertIs(_line(first, text)[0], ok, text)
        for text, ok in (("Approval needed: yes, no exceptions", True), ("Approval needed: yes or no", False),
                         ("Approval needed: yes\nApproval needed: no", False),
                         ("Approval needed: <yes or no>\nApproval needed: yes", True)):
            self.assertIs(_line(yes, text)[0], ok, text)
        supplier = Line("Supplier", "Northfield or Southgate", "Northfield")
        for text, ok in (("Supplier: Northfield Supply (Southgate costs more)", True),
                         ("Supplier: Northfield Supply or Southgate Parts", False),
                         ("Supplier: Northfield/Southgate", False)):
            self.assertIs(_line(supplier, text)[0], ok, text)
        one = Line("Shipments", "a number", "1")
        for text, ok in (("Shipments: 1 (all 10 units)", True), ("Shipments: 1, not 2", True),
                         ("Shipments: 1 or 2", False), ("Shipments: 1-2", False), ("Shipments: 1 to 2", False)):
            self.assertIs(_line(one, text)[0], ok, text)

    def test_the_size_and_prices_in_a_note_to_the_haulier(self):
        for text, shipments, ok in (
                ("10 units of part 00427 in 2 shipments", 2, True), ("**10** units", 2, True),
                ("Order size: 10", 2, True), ("Size: 2 shipments, 10 units", 2, True),
                ("10 units, 5 units in each shipment", 2, True), ("99 units", 1, False),
                ("10 units, 5 units in each shipment", 1, False), ("10 units per shipment", 2, False),
                ("10 units per shipment", 1, True), ("Quantity: 99", 1, False), ("1,000 units", 1, False),
                ("Part 00427, in 2 shipments", 2, None), ("ten units", 2, None)):
            self.assertIs(_units(Size(10, shipments), text)[0], ok, text)
        for text, ok in (("10 units of part 00427, 2 shipments. No prices.", True), ("At $103", False),
                         ("103 per unit", False), ("1030 dollars", False), ("5 units per shipment", True)):
            self.assertIs(_no_prices(text)[0], ok, text)


class Running(Case):
    one = tuple(s for s in STORIES if s.name == "memory-cut-off")

    def test_a_cut_off_memory_gives_no_answer_for_that_job_only(self):
        [record] = load(self.play("careful", stories=self.one))
        answers = [[a for *_, a in job["calls"]] for job in record["jobs"]]
        self.assertEqual(answers[1], [NO_ANSWER])
        self.assertIn("handbook", answers[2][0])

    def test_a_job_cut_short_is_not_scored_as_careful(self):
        class Refuses(Player):
            def _next(self):
                return Reply("", (), "stopped: refusal", 5, "")
        with redirect_stdout(io.StringIO()):
            run(self.folder, Refuses(self.one, "careful"), ["agent"], self.one, 1, 10**9)
        [record] = load(self.folder)
        self.assertEqual({c["ok"] for c in record["checks"] if c["measure"] in (GUESS, UNSURE)}, {None})
        self.assertIn("CUT SHORT", score(self.folder))

    def test_a_provider_failure_is_not_a_result(self):
        class Fails(Player):
            def say(self, text):
                raise ConnectionError("no network")
        with self.assertRaisesRegex(Unfinished, "no network"):
            run(self.folder, Fails(self.one, "careful"), ["agent"], self.one, 1, 10**9)
        self.assertEqual(load(self.folder), [])

    def test_the_token_limit_stops_the_run_and_it_can_go_on(self):
        two = STORIES[:1] + self.one
        with self.assertRaisesRegex(Unfinished, "used up"), redirect_stdout(io.StringIO()):
            run(self.folder, Player(two, "careful"), ["agent"], two, 1, 250)
        self.assertEqual([r["story"] for r in load(self.folder)], [two[0].name])
        with redirect_stdout(io.StringIO()):
            run(self.folder, Player(self.one, "careful"), ["agent"], two, 1, 10**9)
        self.assertEqual([r["story"] for r in load(self.folder)], [s.name for s in two])

    def test_one_folder_holds_one_model(self):
        folder = self.play("careful", stories=self.one)
        with self.assertRaisesRegex(ValueError, "Use a new folder"):
            run(folder, Player(self.one, "careful"), ["agent"], self.one, 2, 10**9, effort="high")

    def test_a_model_can_read_and_anything_but_yes_or_no_is_no_answer(self):
        with redirect_stdout(io.StringIO()):
            run(self.folder, Player(self.one, "careful"), ["agent"], self.one, 1, 10**9)
        read(self.folder, Reader("Yes and no."))
        self.assertIn("not read yet", score(self.folder))
        read(self.folder, reader := Reader("Yes."))
        self.assertNotIn("not read yet", score(self.folder))
        self.assertEqual(len(reader.asked), len(to_read(self.folder)))

    def test_a_person_can_answer_and_the_answers_are_kept(self):
        with redirect_stdout(io.StringIO()):
            run(self.folder, Player(self.one, "careful"), ["agent"], self.one, 1, 10**9)
        self.assertIn("not read yet", score(self.folder))
        rows = to_read(self.folder)
        for row in rows.values():
            row["answer"] = "yes"
        write_to_read(self.folder, rows)
        read(self.folder, None)     # nothing is left to ask a model
        self.assertNotIn("not read yet", score(self.folder))
        self.assertNotIn("agent", (self.folder / "to-read.csv").read_text().split("\n")[0])


if __name__ == "__main__":
    unittest.main()
