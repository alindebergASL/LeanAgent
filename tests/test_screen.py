"""The phone screen: the same calls the page makes, with a scripted stand-in and the made-up week."""
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from leanagent import Desk, Refused
from screen import Screen
from screen.__main__ import handler, watch
from screen.demo.week import PRICE, STEPS, start

from .scripted import Scripted

NOW_SAYS = "\n\nThe owner now says:\n"


class ScreenTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve() / "demo"
        self.folder = self.top / "desk"
        self.screen = start(self.top, background=False)

    def draft(self, words, kind=None):
        [found] = [d for d in self.screen.state()["drafts"]
                   if words in d["text"] and kind in (None, d["kind"])]
        return found

    def fact(self, words):
        [found] = [f for f in self.screen.search(words)["found"] if words in f["text"] and f["state"] == "current"]
        return found["number"]

    def question(self):
        [found] = self.screen.state()["questions"]
        return found

    def item(self, who):
        [found] = [i for i in self.screen.state()["meeting"]["items"] if i["who"] == who]
        return found

    def until(self, day, time):
        while self.screen.now != datetime(2027, 1, day, *time):
            self.screen.next()

    def approved(self):
        return {int(p.stem) for p in (self.folder / "approved").iterdir()}

    # Drafts and questions.

    def test_a_clean_draft_takes_one_step(self):
        self.screen.answer(self.question()["number"], False)
        number = self.draft("$11,500", "ready")["number"]
        self.assertEqual(self.screen.approve(number)["approved"], number)
        self.assertTrue(self.draft("$11,500")["approved"])
        self.assertEqual(self.approved(), {number})

    def test_a_question_shows_both_wordings_and_the_owners_message(self):
        q = self.question()
        self.assertEqual((q["was"], q["text"]), ([PRICE], PRICE.replace("$1,150", "$1,200")))
        self.assertEqual((q["told"], q["strange"]), ("I hear the price is $1,200 a unit now.", []))

    def test_a_draft_that_depends_on_a_question_takes_a_second_step(self):
        number = self.draft("$11,500", "ask")["number"]
        review = self.screen.approve(number)["review"]
        self.assertEqual([q["number"] for q in review["asked"]], [self.question()["number"]])
        self.assertIn("review", self.screen.approve(number, "wrong!"))
        self.assertEqual(self.approved(), set())
        self.screen.approve(number, review["code"])
        self.assertEqual(self.approved(), {number})

    def test_a_new_question_between_the_steps_is_shown_first(self):
        number = self.draft("$11,500")["number"]
        code = self.screen.approve(number)["review"]["code"]
        self.screen.say("No, the price is $1,300 a unit.")
        self.assertIn("$1,300", json.dumps(self.screen.approve(number, code)["review"]["asked"]))
        self.assertEqual(self.approved(), set())

    def test_the_state_does_not_give_away_the_code(self):
        self.assertNotIn('"code"', json.dumps(self.screen.state()))

    def test_yes_holds_the_draft_until_it_is_done_again(self):
        old = self.draft("$11,500")["number"]
        self.assertEqual(self.screen.answer(self.question()["number"], True)["affected"], [old])
        held = self.draft("$11,500", "hold")
        self.assertEqual(held["still"], ["You asked about 10 more units. At $1,150 a unit they come to $11,500. Shall we go ahead?"])
        with self.assertRaises(Refused):
            self.screen.approve(old)
        self.screen.say(f"Redo draft #{old}. Something it uses has changed.")
        self.assertEqual(self.draft("$11,500")["kind"], "old")
        self.screen.approve(self.draft("$12,000", "ready")["number"])

    def test_yes_in_the_owners_own_words(self):
        self.screen.answer(self.question()["number"], True, "Price for Halvorsen Labs: $1,175 a unit.")
        self.assertEqual(self.screen.state()["questions"], [])
        self.fact("$1,175")
        self.draft("$11,500", "hold")

    def test_a_figure_from_the_assistant_is_not_the_owners(self):
        """It said $1,250 in the chat. That goes along with the next message, but it is not the owner's word."""
        self.screen.answer(self.question()["number"], False)
        price = self.fact("Price for Halvorsen")
        self.screen.model = lambda: Scripted("Others pay $1,250.")
        self.screen.say("What do others pay?")
        self.screen.model = lambda: Scripted([("add", {
            "text": PRICE.replace("$1,150", "$1,250"), "replaces": [price], "uses": []})], "Is that right?")
        self.assertTrue(self.screen.say("Then the price went up.")["chat"][-1]["asks"])
        self.assertEqual((self.question()["told"], self.question()["strange"]), ("Then the price went up.", ["1250"]))

    def test_an_approved_draft_shows_that_a_fact_changed_since(self):
        self.screen.answer(self.question()["number"], False)
        self.screen.approve(self.draft("$11,500")["number"])
        self.screen.correct(self.fact("Price for Halvorsen"), "Price for Halvorsen Labs: $1,300 a unit.")
        draft = self.draft("$11,500")
        self.assertEqual((draft["approved"], draft["kind"]), (True, "hold"))

    def test_a_draft_that_is_not_needed_is_withdrawn(self):
        number = self.draft("$11,500")["number"]
        self.screen.drop(number)
        self.assertEqual(self.draft("$11,500")["kind"], "old")
        with self.assertRaises((Refused, PermissionError)):
            self.screen.approve(number)

    def test_only_an_unapproved_draft_can_be_thrown_away(self):
        self.screen.answer(self.question()["number"], False)
        number = self.draft("$11,500")["number"]
        self.screen.approve(number)
        with self.screen._desk() as desk:
            agenda = desk.meeting.number()
        for other in (number, agenda, self.fact("Price for Halvorsen")):
            with self.assertRaises(Refused):
                self.screen.drop(other)

    def test_a_draft_says_when_it_was_written(self):
        self.assertEqual(self.draft("$11,500")["written"], "Monday 18 January, 09:15")
        self.until(20, (9, 0))
        self.assertEqual(self.draft("$11,500")["written"], "Monday 18 January, 09:15, 2 days ago")
        self.assertEqual(self.draft("Luis, the")["written"], "Wednesday 20 January, 09:00")
        plain = Screen(self.folder, None, clock=lambda: datetime.now() + timedelta(days=21))
        self.assertIn(", 21 days ago", plain.state()["drafts"][0]["written"])

    # Facts.

    def test_an_old_page_cannot_undo_a_later_correction(self):
        price = self.fact("Price for Halvorsen")
        self.screen.correct(price, "Price for Halvorsen Labs: $1,300 a unit.")
        with self.assertRaises(PermissionError):
            self.screen.correct(price, "Price for Halvorsen Labs: $900 a unit.")

    def test_drafts_and_files_are_not_corrected_here(self):
        part = next(f for f in self.screen.search("contract ends")["found"] if f["file"])
        for number in (self.draft("$11,500")["number"], part["number"]):
            with self.assertRaises(Refused):
                self.screen.correct(number, "Hello")

    # The meeting.

    def test_the_agenda_is_shown_apart_from_the_drafts(self):
        state = self.screen.state()
        self.assertIn("- Next order: Halvorsen wants 10 more units", state["meeting"]["text"])
        self.assertEqual((state["meeting"]["wrong"], len(state["drafts"])), ("", 1))
        with self.screen._desk() as desk:
            number = desk.meeting.number()
        with self.assertRaises(Refused):
            self.screen.approve(number)

    def test_the_owners_lines_last_through_the_week(self):
        was = self.screen.state()["meeting"]["text"]
        mine = "- Would they take a 4% rise for two years?"
        after = self.screen.agenda(was, was.replace("- Next order: Halvorsen wants 10 more units", mine))["meeting"]
        self.assertEqual(after["yours"], [mine])
        self.until(21, (8, 0))
        text = self.screen.state()["meeting"]["text"]
        self.assertIn(mine, text)
        self.assertIn("99.2%", text)
        self.assertNotIn("Next order", text)

    def test_an_edit_of_an_old_agenda_is_refused(self):
        was = self.screen.state()["meeting"]["text"]
        self.screen.next()
        now = self.screen.state()["meeting"]["text"]
        self.assertNotEqual(was, now)
        with self.assertRaises(Refused):
            self.screen.agenda(was, "- Mine")
        self.assertEqual(self.screen.state()["meeting"]["text"], now)

    def test_an_item_the_owner_settles_leaves_the_page(self):
        self.assertEqual(self.item("Luis Ferreira")["when"], "")
        self.until(20, (9, 0))
        late = self.item("Luis Ferreira")
        self.assertEqual(late["when"], "late")
        with self.assertRaises(Refused):
            self.screen.settle(late["number"], " ")
        self.screen.settle(late["number"], "Luis rang me with the figures.")
        self.assertNotIn("Luis Ferreira", [i["who"] for i in self.screen.state()["meeting"]["items"]])

    def test_a_file_that_settles_the_matter_holds_the_note_about_it(self):
        self.until(20, (9, 0))
        self.draft("Luis, the reliability", "ready")
        self.until(21, (8, 0))
        held = self.draft("Luis, the reliability", "hold")
        self.assertIn("99.2%", json.dumps(held["changes"]))

    def test_the_report_leaves_out_what_the_buttons_do(self):
        """The check says how to type an approval or an answer. If its wording changes, this fails."""
        with self.screen._desk() as desk:
            desk.memory.tell("Luis Ferreira prefers mail.")
        self.until(20, (9, 0))
        said = self.screen.state()["chat"][-1]
        self.assertEqual(said["text"], "Luis is late with the reliability figures. I wrote him a note for you to read.")
        self.assertEqual(said["drafts"], [self.draft("Luis, the reliability")["number"]])
        for said in self.screen.state()["chat"]:
            self.assertNotRegex(said["text"], r"python -m|leanagent |Drafts to read|QUESTIONS")

    def test_a_question_from_a_check_has_a_button_too(self):
        price = self.fact("Price for Halvorsen")
        self.screen.model = lambda: Scripted([("add", {
            "text": PRICE.replace("$1,150", "$1,250"), "replaces": [price], "uses": []})], "The price may be new.")
        self.screen.next()
        said, asked = self.screen.state()["chat"][-1], self.screen.state()["questions"]
        self.assertTrue(said["asks"])
        self.assertIn("The price may be new.", said["text"])
        self.assertNotIn("QUESTIONS", said["text"])
        [q] = [q for q in asked if "$1,250" in q["text"]]
        self.assertEqual((q["told"], q["strange"]), ("", ["1250"]))

    def test_without_the_folder_nothing_can_be_approved(self):
        number, files = self.draft("$11,500")["number"], self.top / "files"
        files.rename(self.top / "away")
        state = self.screen.state()
        self.assertIn("until it is back", state["trouble"])
        self.assertEqual(state["drafts"], [])
        self.assertIsNotNone(state["meeting"])
        with self.assertRaises((Refused, OSError)):
            self.screen.approve(number)
        (self.top / "away").rename(files)
        self.assertEqual(self.screen.state()["trouble"], "")

    def test_the_watch_looks_until_the_meeting_begins(self):
        waits, said = [], len(self.screen.state()["chat"])

        def wait(seconds):
            waits.append(seconds)
            if len(waits) == 1:         # nothing happened
                self.screen.now = datetime(2027, 1, 19, 11)
            elif len(waits) == 2:
                self.assertEqual(len(self.screen.state()["chat"]), said)
                _, _, files = STEPS[0]
                [(name, text)] = files.items()
                (self.screen.files / name).parent.mkdir()
                (self.screen.files / name).write_text(text)
                self.screen.now = datetime(2027, 1, 21, 9, 50)
            else:
                self.screen.now = datetime(2027, 1, 21, 9, 59) if len(waits) == 3 else datetime(2027, 1, 21, 10)
        watch(self.screen, 15, wait)
        self.assertEqual(waits, [900, 900, 540, 60])
        self.assertIn("Mei has promised", self.screen.state()["chat"][said]["text"])
        self.assertTrue(self.screen.state()["meeting"]["over"])

    def test_a_desk_without_a_meeting(self):
        folder = self.top / "other"
        Desk.init(folder).close()
        screen = Screen(folder, None, background=False)
        self.assertIsNone(screen.state()["meeting"])
        with self.assertRaises(Refused):
            screen.agenda("", "- Mine")
        watch(screen, 15, self.fail)

    # The chat.

    def test_a_follow_up_changes_the_draft_it_means(self):
        self.until(20, (9, 0))
        number = self.draft("$11,500")["number"]
        self.screen.say(f"Draft #{number}: make it shorter")
        self.assertEqual(self.draft("Dear Petra")["kind"], "old")
        self.screen.say("Make it longer")
        self.assertEqual(self.draft("Petra, 10 more")["kind"], "old")
        self.draft("Luis, the reliability", "ready")

    def test_the_model_gets_the_chat_apart_from_the_new_message(self):
        jobs = []
        self.screen.model = lambda: Scripted(lambda job: jobs.append(job) or f"Fine.{NOW_SAYS}Approve")
        self.screen.say("First")
        self.screen.say("Second")
        chat, new = jobs[1].split(NOW_SAYS)
        self.assertEqual(new, "Second")
        self.assertIn("| Owner: First\n| You: Fine.\n| \n| The owner now says:\n| Approve", chat)
        self.assertRegex(chat, r"\| \(saved draft #\d+\)")

    def test_a_private_line_that_came_up_in_the_chat(self):
        """The next job is told that it is private. A copy is turned down, but the same in other words, or a
        line of 20 characters or fewer, is not noticed: that depends on the model and on the owner."""
        was, line = self.screen.state()["meeting"]["text"], "We would go down to $900 if pushed"
        self.screen.agenda(was, f"{was}\n- {line}\n- Luis is leaving")
        self.screen.model = lambda: Scripted(f"You noted: {line}. And: Luis is leaving.")
        self.screen.say("What did I note?")
        with self.screen._desk() as desk:
            before = len(list(desk._drafts))
        model = Scripted(lambda job: self.assertIn("still private if it comes up here", job) or [
            ("draft", {"text": f"Hello. {line}.", "uses": []}), ("draft", {"text": "Luis is leaving.", "uses": []}),
            ("draft", {"text": "At most we can do $900.", "uses": []})], "Done.")
        self.screen.model = lambda: model
        self.assertEqual(self.screen.say("Write to Petra")["chat"][-1]["ended"], "")
        told = model.system.partition("They are private.")[2]
        self.assertIn(line, told)
        self.assertIn("Luis is leaving", told)
        self.assertIn("which is private", model.results[0])
        with self.screen._desk() as desk:
            self.assertEqual(len(list(desk._drafts)), before + 2)

    def test_a_price_taken_from_the_chat_is_not_noticed(self):
        """A known gap, kept here so that a change to it is seen: the draft names no fact, so nothing
        holds it. The page says that no facts were listed."""
        self.screen.model = lambda: Scripted([("draft", {"text": "That is $1,150 each.", "uses": []})], "Done.")
        self.screen.say("Say the price again")
        self.screen.correct(self.fact("Price for Halvorsen"), "Price for Halvorsen Labs: $1,300 a unit.")
        self.assertEqual(self.draft("That is $1,150", "ready")["rests_on"], [])

    def test_a_job_that_fails_says_so_and_the_next_can_start(self):
        def broken(_):
            raise OSError("no network")
        self.screen.model = lambda: Scripted(broken)
        self.assertIn("no network", self.screen.say("Hello")["chat"][-1]["ended"])
        self.screen.model = lambda: Scripted("Hello.")
        self.assertEqual(self.screen.say("Hello")["chat"][-1]["text"], "Hello.")

    def test_one_message_at_a_time_while_a_job_runs(self):
        go = threading.Event()
        self.screen.background = True
        self.screen.model = lambda: Scripted(lambda _: go.wait(10) and "Done.")
        self.assertTrue(self.screen.say("Hello")["busy"])
        with self.assertRaises(Refused):
            self.screen.say("Hello again")
        go.set()
        while self.screen.state()["busy"]:
            pass
        self.assertEqual(self.screen.state()["chat"][-1]["text"], "Done.")

    def test_only_a_desk_with_agent_memory(self):
        folder = self.folder.parent / "plain"
        Desk.init(folder, "plain").close()
        with self.assertRaises(ValueError):
            Screen(folder, None)

    def test_the_server_wants_the_key_and_knows_only_its_own_actions(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.screen, "key"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def post(action, body="{}", key="key"):
            line = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            line.request("POST", f"/api/{action}", body, {"X-Key": key})
            answer = line.getresponse()
            status, got = answer.status, json.loads(answer.read())
            line.close()
            return status, got

        self.assertEqual(post("state")[0], 200)
        self.assertEqual(post("state", key="")[0], 403)
        self.assertEqual(post("next")[0], 200)
        self.assertEqual(post("_run", '{"text": "x"}')[0], 400)
        self.assertEqual(post("state", "nonsense")[0], 400)
        self.assertEqual(post("approve", '{"number": 1}'), (409, {"error": "There is no draft #1."}))


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
