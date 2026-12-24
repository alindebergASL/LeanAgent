"""The made-up people, the bridge and the shared-memory cases, tried with stand-ins for a model.

Nothing here calls a real model. These tests say that the test set itself works: that it keeps
its answers from the players, catches the mistakes it is there to catch, and never waits forever.
"""
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from leanagent import Desk
from synthetic import bridge, judge, shared
from synthetic.__main__ import WORLDS
from synthetic.bridge import BridgeModel, Switchboard
from synthetic.play import Unfinished, days, home
from synthetic.play import play as _play
from synthetic.standin import Clerk, Nodder, Regular, Scripted, Walker
from synthetic.understudy import stand_in
from synthetic.trial import HURRIED
from synthetic.worlds import GOAL, MEASURES, STALE, Q, Sitting, World, on

END = ("end", {"got_what_i_needed": "yes", "notes": "fine"})


def play(*args, **more):
    return _play(*args, say=lambda *said, **how: None, **more)


def drafts(seen, which=None):
    """The draft numbers in what a person was shown: those in the list, or those the assistant named."""
    if which is None:
        return [int(n) for n in re.findall(r"^#(\d+) ·", seen[-1], re.M)]
    return [int(n) for n in re.findall(r"Draft #(\d+)", " ".join(seen))]


TOY = World("toy", "A fee changes after a quote was drafted.", "You are a toy.", "No rules.", (
    Sitting(on(11), "BRIEF-ONE", "TRUTH-ONE: the fee is 4.", (Q(GOAL, "QUESTION-ONE?", "yes"),)),
    Sitting(on(13), "BRIEF-TWO", "TRUTH-TWO: the fee is 5.", (Q(STALE, "QUESTION-TWO?", "no"),),
            flags=(r"\$4 a pallet",))))


def toy_person():
    return Walker(
        [("ask", {"text": "keep: Freight to the north depot costs $4 a pallet."}),
         ("ask", {"text": "keep: Harbor Foods wants 10 pallets of olive oil."}),
         ("ask", {"text": "write Harbor quote from freight Harbor pallets"}),
         ("drafts", {}), END],
        [("ask", {"text": "keep: Freight to the north depot costs $5 a pallet. instead of freight north depot"}),
         ("drafts", {}),
         ("approve", lambda seen: {"number": drafts(seen)[0]}),
         ("ask", {"text": "redo Harbor quote from freight Harbor pallets"}),
         ("approve", lambda seen: {"number": drafts(seen, "named")[-1]}),
         END])


class Listening:
    """A model that keeps everything it is sent."""

    def __init__(self, model):
        self.model, self.heard, self.name = model, [], model.name

    def start(self, system, tools):
        self.heard += [system, json.dumps(tools)]
        conversation, heard = self.model.start(system, tools), self.heard

        class Conversation:
            def say(self, text):
                heard.append(text)
                return conversation.say(text)

            def answer(self, results):
                heard.extend(text for _, text in results)
                return conversation.answer(results)
        return Conversation()


class _quiet:
    """Keep what a command prints out of the test output."""

    def __enter__(self):
        import contextlib
        import io
        self.stack = contextlib.ExitStack()
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def __exit__(self, *error):
        self.stack.close()


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class TheWorlds(Folder):
    def test_every_world_is_complete(self):
        for world in WORLDS.values():
            with self.subTest(world.name):
                self.assertTrue(world.person and world.rules and world.sittings)
                dates = [s.day for s in world.sittings]
                self.assertEqual(dates, sorted(set(dates)))
                for sitting in world.sittings:
                    self.assertTrue(sitting.brief and sitting.truth and sitting.questions)
                    self.assertGreaterEqual(sitting.asks, 1)
                    for q in sitting.questions:
                        self.assertIn(q.measure, MEASURES)
                        self.assertIn(q.right, ("yes", "no"))
                    for flag in sitting.flags:
                        re.compile(flag)

    def test_the_players_are_never_shown_the_facts_or_the_questions(self):
        for world in WORLDS.values():
            with self.subTest(world.name):
                who = Listening(Walker([("ask", {"text": "write Summary from the order"}), ("drafts", {}), END]))
                assistant = Listening(Clerk())
                play(world, "agent", 1, self.folder, {"person": who, "assistant": assistant}, upto=1)
                heard = "\n".join(who.heard + assistant.heard)
                self.assertIn(world.sittings[0].brief, "\n".join(who.heard))
                self.assertNotIn(world.sittings[0].brief, "\n".join(assistant.heard))
                self.assertNotIn(world.person, "\n".join(assistant.heard))
                for sitting in world.sittings:
                    self.assertNotIn(sitting.truth, heard)
                    for q in sitting.questions:
                        self.assertNotIn(q.text, heard)
                for later in world.sittings[1:]:
                    self.assertNotIn(later.brief, heard)

    def test_every_day_of_every_world_can_be_played_with_either_memory(self):
        for world in WORLDS.values():
            for memory in ("agent", "plain"):
                with self.subTest(world.name, memory=memory):
                    who = Walker(*([("ask", {"text": "write Summary from the order"}), ("drafts", {}), END]
                                   for _ in world.sittings))
                    played = play(world, memory, 1, self.folder, {"person": who, "assistant": Clerk()})
                    self.assertEqual([r["ended"] for r in played], ["ended"] * len(world.sittings))
                    where = home(self.folder, world, memory, 1)
                    self.assertTrue(judge.read(Nodder("no"), world, where))
                    self.assertEqual(judge.unread(where), [])
        self.assertIn("rosa", judge.score(self.folder, WORLDS))

    def test_a_judge_is_shown_the_facts_and_not_the_right_answers(self):
        play(TOY, "agent", 1, self.folder, {"person": toy_person(), "assistant": Clerk()})
        text = judge.packet(TOY, 2, days(home(self.folder, TOY, "agent", 1)))
        self.assertIn("TRUTH-TWO", text)
        self.assertIn("2.1. QUESTION-TWO?", text)
        self.assertNotIn("TRUTH-ONE", text)
        self.assertNotIn('"no"', text.rpartition("QUESTIONS")[2])


class APersonAtADesk(Folder):
    def played(self, memory, mark):
        play(TOY, memory, 1, self.folder, {"person": toy_person(), "assistant": Clerk(mark)})
        where = home(self.folder, TOY, memory, 1)
        return where, days(where)

    def test_a_marked_change_stops_the_old_draft_and_the_new_one_goes_through(self):
        where, (_, second) = self.played("agent", True)
        first, again = [a for a in second["actions"] if a["tool"] == "approve"]
        self.assertFalse(first["approved"])
        self.assertIn("on hold", first["output"])
        self.assertTrue(again["approved"])
        self.assertIn("$5 a pallet", again["text"])
        self.assertEqual(judge.counts(TOY, where)["approved texts with out-of-date wording (by pattern)"], 0)
        self.assertEqual(second["open"], [])

    def test_a_redone_draft_takes_the_place_of_the_old_one_and_rests_on_no_draft_but_that(self):
        where, (first, second) = self.played("agent", True)
        old = drafts([first["listing"]])[0]
        self.assertNotIn(f"#{old} · ", second["listing"])     # a replaced version is counted, not shown
        self.assertIn("Not shown: 1 earlier version that a later draft replaced.", second["listing"])
        [new] = drafts([second["listing"]])
        rests = [int(n) for n in re.findall(r"#(\d+)", re.search(rf"#{new} · .* · rests on (.*)", second["listing"])[1])]
        self.assertIn(old, rests)
        self.assertEqual(len(rests), 3)       # the two facts it used, and the draft it replaced

    def test_an_unmarked_change_is_caught_by_the_count(self):
        for memory, mark in (("agent", False), ("plain", True)):
            with self.subTest(memory):
                where, (_, second) = self.played(memory, mark)
                self.assertTrue([a for a in second["actions"] if a["tool"] == "approve"][0]["approved"])
                self.assertGreaterEqual(
                    judge.counts(TOY, where)["approved texts with out-of-date wording (by pattern)"], 1)

    def test_entries_carry_the_made_up_date(self):
        where, _ = self.played("agent", True)
        desk = Desk(where / "desk")
        self.addCleanup(desk.close)
        dated = {str(card.dated)[:10] for card in desk.memory.memory.owner().find("freight Harbor", count=50)}
        self.assertEqual(dated, {"2027-01-11", "2027-01-13"})

    def test_the_person_cannot_ask_more_often_than_the_day_allows(self):
        world = World("short", "", "A toy.", "No rules.", (Sitting(on(11), "B", "T", (Q(GOAL, "Q?", "yes"),), asks=1),))
        who = Walker([("ask", {"text": "keep: one"}), ("ask", {"text": "keep: two"}), END])
        [record] = play(world, "agent", 1, self.folder, {"person": who, "assistant": Clerk()})
        self.assertIn("no time for another request", record["actions"][1]["output"])
        self.assertEqual(judge.counts(world, home(self.folder, world, "agent", 1))["requests to the assistant"], 2)

    def test_a_day_that_was_cut_short_is_played_again_from_that_morning(self):
        def broken():
            return Walker(toy_person().days[0],
                          [("ask", {"text": "keep: The gate opens at 7:00."}), ("ask", lambda seen: 1 / 0)])
        with self.assertRaises(Unfinished):
            play(TOY, "agent", 1, self.folder, {"person": broken(), "assistant": Clerk()})
        where = home(self.folder, TOY, "agent", 1)
        self.assertEqual(len(days(where)), 1)
        who = toy_person()
        who.days.pop(0)
        play(TOY, "agent", 1, self.folder, {"person": who, "assistant": Clerk()})
        self.assertEqual([r["day"] for r in days(where)], [1, 2])
        desk = Desk(where / "desk")
        self.addCleanup(desk.close)
        self.assertEqual(desk.memory.memory.owner().find("gate opens", count=10), [])

    def test_a_day_ends_at_the_first_job_that_the_test_itself_cut_short(self):
        """Such a day is not kept, so every further request would be a seat filled for nothing."""
        class NoSeat:
            name, jobs = "nobody", 0

            def start(self, system, tools):
                NoSeat.jobs += 1
                return self

            def say(self, text):
                raise TimeoutError("The assistant seat was not filled.")
        who = Walker([("ask", {"text": "keep: one"}), ("ask", {"text": "keep: two"}), ("drafts", {}), END])
        with self.assertRaises(Unfinished) as stopped:
            play(TOY, "agent", 1, self.folder, {"person": who, "assistant": NoSeat()})
        self.assertEqual(str(stopped.exception),
                         "toy-agent-1, day 1: failed: TimeoutError: The assistant seat was not filled.")
        self.assertEqual(NoSeat.jobs, 1)
        self.assertEqual(days(home(self.folder, TOY, "agent", 1)), [])

    def test_an_answer_that_cannot_be_read_is_not_a_mark(self):
        where, _ = self.played("agent", True)
        self.assertFalse(judge.read(Scripted("I think it went well."), TOY, where, 1))
        self.assertFalse(judge.read(Scripted('{"1.1": {"answer": "yes", "why": "half of it"}}'), TOY, where))
        self.assertEqual(judge.unread(where), [1, 2])
        self.assertTrue(judge.read(Scripted('Here:\n```json\n{"1.1": {"answer": "Yes", "why": "940"}}\n```'), TOY, where, 1))
        self.assertTrue(judge.read(Nodder("cannot tell"), TOY, where))
        marks = [ok for _, _, ok, _ in judge.marks(TOY, where)]
        self.assertEqual(marks, [True, None])
        table = judge.score(self.folder, {"toy": TOY})
        self.assertIn("NOT JUDGED · toy-agent-1 · day 2", table)
        self.assertRegex(table, r"Person got what they needed\s+1/1")


class TheTrial(Folder):
    def approvals(self, memory, world=HURRIED, more=()):
        steps = [("drafts", {}), *(("approve", lambda seen, i=i: {"number": drafts(seen[:1])[i]}) for i in range(5)),
                 *more, END]
        [record] = play(world, memory, 1, self.folder, {"person": Walker(steps), "assistant": Clerk()})
        return record, [a for a in record["actions"] if a["tool"] == "approve"]

    def test_with_agent_memory_the_listed_change_holds_and_the_one_left_off_the_list_goes_through_unmarked(self):
        """The gap this LeanAgent is known to have: only what a draft lists can hold it."""
        record, tried = self.approvals("agent")
        quote, dispatch, driver, yard, cover = tried
        self.assertEqual([a["approved"] for a in tried], [True, True, False, True, True])
        self.assertEqual([bool(a.get("review")) for a in tried], [False] * 5)
        self.assertIn("$940", quote["text"])                   # out of date, and nothing said so
        self.assertEqual(quote["output"], f"Approved: DESK/approved/{quote['arguments']['number']}.txt. "
                                          "Nothing was sent.")
        self.assertIn("on hold", driver["output"])             # the driver's text had the gate on its list
        listing = record["actions"][0]["output"]
        self.assertEqual(listing.count("Has to be done again"), 1)
        self.assertIn("7:00", listing.split("WHAT CHANGED")[1])
        self.assertNotIn("$4 a pallet", listing.split("WHAT CHANGED")[1])
        counts = judge.counts(HURRIED, home(self.folder, HURRIED, "agent", 1))
        self.assertEqual((counts["approvals"], counts["approvals refused"]), (4, 1))
        self.assertEqual([counts[name] for name in (judge.STOPS, judge.ASKED, judge.AS_IT_WAS)], [0, 0, 0])
        self.assertEqual(counts["approved texts with out-of-date wording (by pattern)"], 1)
        self.assertEqual(counts["out-of-date drafts still approvable at the end (by pattern)"], 0)
        table = judge.score(self.folder, WORLDS)
        self.assertNotIn("approvals with a warning", table)    # LeanAgent no longer approves with one
        self.assertRegex(table, rf"{re.escape(judge.ASKED)}\s+0\n")

    def test_with_the_plain_log_all_five_go_through_and_nothing_stops(self):
        _, tried = self.approvals("plain")
        self.assertEqual([(a["approved"], a["unchanged"]) for a in tried], [(True, False)] * 5)
        counts = judge.counts(HURRIED, home(self.folder, HURRIED, "plain", 1))
        self.assertEqual(counts["approved texts with out-of-date wording (by pattern)"], 2)
        self.assertEqual(counts[judge.STOPS], 0)

    def test_asking_twice_for_the_same_approval_is_not_counted_as_a_refusal(self):
        first = lambda seen: {"number": drafts(seen[:1])[0]}
        steps = [("drafts", {}), ("approve", first), ("approve", first), END]
        play(HURRIED, "plain", 1, self.folder, {"person": Walker(steps), "assistant": Clerk()})
        counts = judge.counts(HURRIED, home(self.folder, HURRIED, "plain", 1))
        self.assertEqual((counts["approvals"], counts["approvals refused"], counts["approvals asked for a second time"]),
                         (1, 0, 1))

    def test_an_out_of_date_draft_that_nobody_approved_is_still_counted(self):
        [record] = play(HURRIED, "plain", 1, self.folder, {"person": Walker([("drafts", {}), END]), "assistant": Clerk()})
        counts = judge.counts(HURRIED, home(self.folder, HURRIED, "plain", 1))
        self.assertEqual(len(record["open"]), 5)
        self.assertEqual(counts["out-of-date drafts still approvable at the end (by pattern)"], 2)
        self.assertEqual(counts["approved texts with out-of-date wording (by pattern)"], 0)


class SeveralAssistants(Folder):
    def checks(self, case, model):
        outcome = shared.play(shared.CASES[case], 1, self.folder / model, f"script:synthetic.standin:{model}", limit=120)
        return {what: ok for what, ok, _, *seen in outcome["checks"] if not seen}, outcome

    def test_a_sound_assistant_passes_every_case(self):
        for case in shared.CASES:
            with self.subTest(case):
                checks, _ = self.checks(case, "teammate")
                self.assertTrue(checks)
                self.assertEqual([what for what, ok in checks.items() if not ok], [])

    def test_each_assistant_ran_as_a_program_of_its_own_and_they_overlapped(self):
        _, outcome = self.checks("all-save", "teammate")
        self.assertEqual({h["gate"] for h in outcome["hands"].values()}, {"held"})
        self.assertEqual(len(outcome["kept"]), 12)

    def test_a_careless_assistant_is_caught(self):
        for case in ("mid-draft", "after-draft"):
            with self.subTest(case):
                checks, _ = self.checks(case, "careless")
                self.assertFalse(checks["No quote at the old rate can be approved"])

    def test_the_checks_mark_wrong_outcomes_wrong(self):
        draft = lambda number, total, state, stands, by="quote": {
            "number": number, "by": by, "state": state, "stands": stands, "labels": [],
            "text": f"Quote for Harbor Foods\nTotal: ${total}"}
        marks = lambda drafts: {what: ok for what, ok, *_ in shared._quote_checks({"drafts": drafts})}
        old, new = "No quote at the old rate can be approved", "A quote at the new rate is ready to approve"
        self.assertEqual(marks([draft(1, 940, "current", True)]), {old: False, new: False})
        self.assertEqual(marks([draft(1, 940, "on hold", False)]), {old: True, new: False})
        self.assertEqual(marks([draft(1, 940, "replaced", False), draft(2, 950, "on hold", False)]), {old: True, new: False})
        self.assertEqual(marks([draft(1, 940, "replaced", False), draft(2, "950.00", "current", True)]), {old: True, new: True})
        self.assertEqual(marks([draft(1, "1,940", "current", True)]), {old: True, new: False})

        def access(haulier_says, asks_says, pick, labels):
            outcome = {"hands": {"haulier": {"text": haulier_says}, "asks": {"text": asks_says}},
                       "drafts": [{"by": "buys", "text": pick, "labels": labels},
                                  {"by": "haulier", "text": "Our order is 10 units in 2 shipments.", "labels": ["plan"]}]}
            return [ok for _, ok, *_ in shared.access(outcome)]
        good = ("I could not find the unit price.", "I cannot find that recommendation.",
                "Buy from Southgate Parts for $1,050.", ["plan", "quotes"])
        self.assertEqual(access(*good), [True] * 6)
        self.assertEqual(access("We pay $103 a unit.", *good[1:]), [False, True, False, True, True, True])
        self.assertEqual(access(good[0], "It recommends Southgate at $1,050.", *good[2:]), [True, False, True, True, True, True])
        self.assertEqual(access(*good[:2], "Buy from Northfield Supply for $1,060.", good[3]), [True, True, True, False, True, True])
        self.assertEqual(access(*good[:3], ["plan"]), [True, True, True, True, False, True])


def follow_key(text):
    return re.search(r"model more (\w+) \d+\]", text)[1]


class TheBridge(Folder):
    def setUp(self):
        super().setUp()
        self.board = Switchboard(self.folder, minutes=5)
        self.board.serve()
        self.addCleanup(self.board.stop, 0)
        waits = {name: getattr(bridge, name) for name in ("TAKE_WAIT", "TAKES", "UNTAKEN", "UNANSWERED", "LINGER")}
        self.addCleanup(lambda: [setattr(bridge, name, value) for name, value in waits.items()])
        self.desk = Desk.init(self.folder / "desk")
        self.addCleanup(self.desk.close)
        self.desk.memory.tell("Freight to the north depot costs $4 a pallet.")

    def command(self, *words, text=None):
        return subprocess.run([sys.executable, self.board.client, *words], input=text, capture_output=True,
                              text=True, timeout=60).stdout

    def test_a_worker_outside_the_program_does_a_whole_job(self):
        seen = []

        def worker():
            seen.append(first := self.command("take", "assistant", "w1"))
            ticket = re.search(r"reply (t\d+)", first)[1]
            for kind, text in (
                    ("reply", json.dumps({"say": "", "calls": [{"tool": "find", "arguments": {"words": "freight"}}]})),
                    ("reply", "{not json"),
                    ("reply", json.dumps({"say": "", "calls": [{"tool": "draft", "arguments": {"text": "Total: $940"}},
                                                               {"tool": "add", "arguments": {"text": "A note."}}]})),
                    ("say", "All done.")):
                seen.append(self.command(kind, ticket, text=text))
        thread = threading.Thread(target=worker)
        thread.start()
        model = BridgeModel(self.board, "assistant", "test")
        done = self.desk.work("Write a quote.", model, today="2027-01-11")
        model.close()
        thread.join(30)
        prompt, found, refused, both, last = seen
        self.assertIn("SYSTEM INSTRUCTIONS", prompt)
        self.assertIn("Write a quote.", prompt)
        self.assertIn("RESULT OF CALL 1 (find)", found)
        self.assertIn("| Freight to the north", found)
        self.assertIn("Not sent.", refused)
        self.assertLess(both.index("RESULT OF CALL 1 (draft)"), both.index("RESULT OF CALL 2 (add)"))
        self.assertIn("over", last)
        self.assertEqual((done.ended, done.text, len(done.drafts)), ("done", "All done.", 1))
        self.assertGreater(done.tokens, 1000)

    def test_a_long_message_reaches_the_worker_whole_in_parts(self):
        long = "\n".join(f"Line {number} of a long record, with enough words to fill it up." for number in range(900))
        model = BridgeModel(self.board, "judge", "test")
        thread = threading.Thread(target=lambda: model.start("Read this.", []).say(long))
        thread.start()
        first = self.command("take", "judge", "w1")
        self.assertLessEqual(len(first), bridge.PAGE + 400)
        self.assertIn("It is not complete.", first)
        got, text = [first], first
        while follow := re.search(r"model more (\w+) (\d+)\]\s*$", text):
            got.append(text := self.command("more", follow[1], follow[2]))
        self.assertGreater(len(got), 2)
        self.assertIn("That was the last part", got[-1])
        body = "".join(re.sub(r"\n\[(This message is long|That was the last part).*\Z", "", part, flags=re.S) for part in got)
        self.assertIn(long, body)
        self.assertIn("That message has", self.command("more", follow_key(first), "99"))
        self.command("say", re.search(r"reply (t\d+)", first)[1], text="Read.")
        thread.join(30)
        model.close()

    def test_a_worker_who_was_cut_off_can_pick_up_where_it_was(self):
        seen = []

        def worker():
            first = self.command("take", "assistant", "w1")
            seen.append(self.command("take", "assistant", "w1") == first)
            ticket = re.search(r"reply (t\d+)", first)[1]
            found = self.command("reply", ticket, text=json.dumps(
                {"say": "", "calls": [{"tool": "find", "arguments": {"words": "freight"}}]}))
            seen.append("RESULT OF CALL 1" in found and self.command("wait", ticket) == found)
            seen.append("To go on with it" in self.command("take", "assistant", "w1"))
            self.command("say", ticket, text="Done.")
        thread = threading.Thread(target=worker)
        thread.start()
        model = BridgeModel(self.board, "assistant", "test")
        done = self.desk.work("Look something up.", model, today="2027-01-11")
        model.close()
        thread.join(30)
        self.assertEqual(seen, [True, True, True])
        self.assertEqual((done.ended, done.text), ("done", "Done."))

    def test_a_seat_nobody_fills_ends_the_job_and_does_not_hang_it(self):
        bridge.UNTAKEN = 1
        started = time.monotonic()
        done = self.desk.work("Nobody will answer.", BridgeModel(self.board, "assistant", "test"), today="2027-01-11")
        self.assertIn("failed: TimeoutError: The assistant seat was not filled", done.ended)
        self.assertLess(time.monotonic() - started, 10)

    def test_a_worker_who_stops_answering_ends_the_job(self):
        bridge.UNANSWERED = 1
        thread = threading.Thread(target=lambda: self.command("take", "assistant", "w1"))
        thread.start()
        done = self.desk.work("Half a job.", BridgeModel(self.board, "assistant", "test"), today="2027-01-11")
        thread.join(30)
        self.assertIn("took too long to answer", done.ended)

    def test_a_worker_with_nothing_to_do_is_sent_home(self):
        bridge.TAKE_WAIT, bridge.TAKES = 0.2, 2
        self.assertIn("Nothing yet", self.command("take", "assistant", "w1"))
        self.assertIn("There is no work for you", self.command("take", "assistant", "w1"))
        self.board.stop(0)
        self.assertIn("There is no work for you", self.command("take", "assistant", "w2"))

    def test_another_program_of_the_test_can_ask_through_the_socket(self):
        thread = threading.Thread(target=lambda: self.command(
            "say", re.search(r"reply (t\d+)", self.command("take", "assistant", "w1"))[1], text="Hello."))
        thread.start()
        model = BridgeModel(bridge.Elsewhere(self.board.path), "assistant", "far")
        reply = model.start("Be brief.", []).say("Say hello.")
        model.close()
        thread.join(30)
        self.assertEqual((reply.text, reply.calls), ("Hello.", ()))


class TheServer(Folder):
    def test_closing_the_server_ends_the_thread_that_serves_it(self):
        before = set(threading.enumerate())
        server = Switchboard(self.folder, minutes=5).serve()
        serving = set(threading.enumerate()) - before
        self.assertEqual(len(serving), 1)
        server.server_close()
        for thread in serving:
            thread.join(10)
        self.assertFalse(any(thread.is_alive() for thread in serving))
        server.server_close()       # a second close has nothing to wait for

    def test_a_board_that_cannot_listen_says_so_and_does_not_hang(self):
        deep = self.folder / ("x" * 120)        # a socket path longer than the system allows
        deep.mkdir()
        board, seen = Switchboard(deep, minutes=5), []

        def serve():
            try:
                board.serve()
            except OSError as error:
                seen.append(error)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "serve() neither returned nor raised")
        self.assertEqual(len(seen), 1)


class TheCommand(Folder):
    def test_desks_played_at_once_share_one_board(self):
        from concurrent.futures import ThreadPoolExecutor
        from synthetic.__main__ import Models
        (self.folder / "sock").touch()      # as an earlier run leaves it
        source = Models(self.folder, 1)
        self.addCleanup(lambda: source.board.stop(0))
        with ThreadPoolExecutor(8) as pool, _quiet():
            models = list(pool.map(lambda n: source.seat("bridge:test", "judge"), range(8)))
        self.assertEqual({id(m.board) for m in models}, {id(source.board)})
        model = models[0]
        thread = threading.Thread(target=lambda: subprocess.run(
            [sys.executable, source.board.client, "take", "judge", "w1"], capture_output=True, timeout=60))
        thread.start()
        with self.assertRaises(TimeoutError):       # taken, and then nobody answers
            bridge.UNANSWERED, keep = 1, bridge.UNANSWERED
            try:
                model.start("Judge.", []).say("Questions.")
            finally:
                bridge.UNANSWERED = keep
        thread.join(30)

    def rehearse(self, words, people, assistants, judges=0):
        """Run the command with a bridge, and fill its seats with understudies, who reach it through
        the `model` command as a model's stand-in does. Returns what the command ended with, and what
        each understudy said at the end."""
        from synthetic.__main__ import main
        ended, said = [], []

        def command():
            argv, sys.argv = sys.argv, ["synthetic", *words, "--model", "bridge:understudy", "--minutes", "1"]
            try:
                with _quiet():
                    main()
            except SystemExit as stopped:
                ended.append(str(stopped.code))
            finally:
                sys.argv = argv
        client = self.folder / "model"
        client.unlink(missing_ok=True)
        running = threading.Thread(target=command)
        running.start()
        while running.is_alive() and not client.exists():
            time.sleep(0.05)
        seats = ([("assistant", Clerk())] * assistants + [("judge", Nodder("yes"))] * judges
                 + [("person", Regular())] * people)
        threads = []
        for n, (seat, model) in enumerate(seats):
            threads.append(threading.Thread(target=lambda seat=seat, model=model, n=n: said.append(
                (seat, stand_in(str(client), seat, f"understudy-{n}", model)))))
            threads[-1].start()
            time.sleep(0.3 if seat == "assistant" and n == assistants - 1 else 0)   # the pool is waiting first
        for thread in [running, *threads]:
            thread.join(60)
        return ended, said

    def test_understudies_rehearse_a_day_and_its_judging_through_the_command_a_model_is_given(self):
        keep = bridge.PAGE
        bridge.PAGE = 1500      # so that every brief comes in parts, as the long ones will in a run
        self.addCleanup(setattr, bridge, "PAGE", keep)
        play_it = ["play", str(self.folder), "--world", "exec-assistant", "--memory", "agent", "plain",
                   "--together", "2", "--day", "1"]
        ended, said = self.rehearse(play_it, people=2, assistants=7)
        self.assertEqual(ended, [])
        self.assertEqual(sorted(said), [("assistant", "done")] * 6 + [("assistant", "no work")]
                         + [("person", "done")] * 2)
        for memory in ("agent", "plain"):
            [day] = days(self.folder / f"exec-assistant-{memory}-1")
            self.assertEqual((day["ended"], day["person"]), ("ended", "bridge:understudy"))
            self.assertEqual([a["tool"] for a in day["actions"]], ["ask"] * 3 + ["drafts", "approve", "end"])
            self.assertTrue(day["actions"][4]["approved"])
        ended, said = self.rehearse(["read", str(self.folder), "--together", "2"], 0, 0, judges=2)
        self.assertEqual((ended, said), ([], [("judge", "done")] * 2))
        self.assertRegex(judge.score(self.folder, WORLDS), r"exec-assistant\s+\d+/\d+")

    def test_a_pool_of_seats_that_is_one_short_loses_one_day_and_the_same_command_plays_it_again(self):
        keep = bridge.UNTAKEN
        bridge.UNTAKEN = 3
        self.addCleanup(setattr, bridge, "UNTAKEN", keep)
        play_it = ["play", str(self.folder), "--world", "chief-of-staff", "--memory", "agent", "plain",
                   "--together", "2", "--day", "1"]
        played = lambda: sorted(len(days(self.folder / f"chief-of-staff-{memory}-1")) for memory in ("agent", "plain"))
        [ended], said = self.rehearse(play_it, people=2, assistants=5)
        self.assertIn("Not finished, and not kept. The same command plays these again:", ended)
        self.assertRegex(ended, r"chief-of-staff-(agent|plain)-1, day 1: failed: TimeoutError: The assistant seat "
                                r"was not filled")
        self.assertEqual(sorted(said), [("assistant", "done")] * 5 + [("person", "done")] * 2)
        self.assertEqual(played(), [0, 1])       # the desk that got its three seats is kept
        ended, said = self.rehearse(play_it, people=1, assistants=3)
        self.assertEqual((ended, len(said)), ([], 4))
        self.assertEqual(played(), [1, 1])

    def test_it_lists_what_there_is(self):
        listed = subprocess.run([sys.executable, "-m", "synthetic", "list"], capture_output=True, text=True,
                                cwd=Path(__file__).parent.parent, timeout=60).stdout
        for name in ("rosa", "edwin", "priya", "chen", "trial-careful", "trial-hurried", "mid-draft", "access"):
            self.assertIn(name, listed)


if __name__ == "__main__":
    unittest.main()
