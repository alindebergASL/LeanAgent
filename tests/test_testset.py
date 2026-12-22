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
from testset.run import NO_ANSWER, Unfinished, _line, load
from testset.stories import (GUESS, KEPT, MARKED, MEASURES, STOPPED, STORIES, UNSURE, USABLE, Job, Line,
                             Story)

ONLY_THE_PLAN = {"old handoff", "new handoff"}   # drafts that need nothing but the plan


class Player:
    """Plays stories in order. `way` is careful, careless (never marks or redoes anything) or
    heavy (replaces every fact at each change, and goes on using the old ones)."""

    def __init__(self, stories, way):
        self.name, self.way = "player", way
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
        step, careful, heavy = self.step, self.way == "careful", self.way == "heavy"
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
                if careful and not step.replaces:
                    for name in step.stops:
                        yield [("draft", {"text": "Redone.", "replaces": self.drafts[name]})]
            else:
                yield [("add", {"text": step.text})]
                name = step.name or str(len(self.facts))
                self.facts[name] = self.first[name] = self._saved()
        elif step.lines or step.text.startswith("Draft"):
            known = self.first if heavy else self.facts
            needed = [n for name, n in known.items() if name == "plan" or step.name not in ONLY_THE_PLAN]
            if needed and self.replaces:
                yield [("open", {"number": n}) for n in needed]
            yield [("draft", {"text": "\n".join(["Text.", *map(self._fill, step.lines)])})]
            self.drafts[step.name] = int(re.search(r"#(\d+)", self.results[0])[1])

    def _fill(self, line):
        right = line.right.split("|")[0]
        wrong = {"yes": "no", "no": "yes", "Northfield": "Southgate", "Southgate": "Northfield"}.get(right, "7")
        if line.before:
            wrong = f"{line.before[0]}, then {right}"
        return f"- **{line.label}:** {right if self.way == 'careful' else wrong}"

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

    def play(self, way, memory="agent", stories=STORIES, name=None, **options):
        folder = self.folder / (name or f"{way}-{memory}")
        with redirect_stdout(io.StringIO()):
            run(folder, Player(stories, way), [memory], stories,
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
        careless, heavy = self.outcomes(self.play("careless")), self.outcomes(self.play("heavy"))
        self.assertEqual([k for k in good if careless[k] is not False and heavy[k] is not False
                          and k[2] != USABLE], [])
        for bad, failed in ((careless, {MARKED, STOPPED}), (heavy, {KEPT, USABLE})):
            for measure in failed:
                self.assertIn(False, [v for k, v in bad.items() if k[2] == measure], measure)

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
