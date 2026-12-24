"""The phone screen: the same calls the page makes, with a scripted stand-in."""
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from leanagent import Desk, Refused
from screen import Screen
from screen.__main__ import handler
from screen.demo.bakery import start

from .scripted import Scripted


class ScreenTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "desk"
        self.screen = start(self.folder, background=False)

    def draft(self, words, kind=None):
        [found] = [d for d in self.screen.state()["drafts"]
                   if words in d["text"] and kind in (None, d["kind"])]
        return found

    def fact(self, words):
        [found] = [f for f in self.screen.search(words)["found"] if words in f["text"].lower()
                   and f["state"] == "current"]
        return found["number"]

    def approved(self):
        return {int(p.stem) for p in (self.folder / "approved").iterdir()}

    def test_a_clean_draft_takes_one_step(self):
        number = self.draft("$270", "ready")["number"]
        self.assertEqual(self.screen.approve(number)["approved"], number)
        self.assertTrue(self.draft("$270")["approved"])
        self.assertEqual(self.approved(), {number})

    def test_a_warned_draft_takes_a_second_step_with_the_changes_shown(self):
        draft = self.draft("6:00", "check")
        review = self.screen.approve(draft["number"])["review"]
        self.assertEqual(self.approved(), set())
        self.assertEqual(review["still"], ["Get there between 6:00 and 10:00."])
        self.assertIn("7:00 to 9:00", review["changes"][0]["now"][0])
        self.assertIn("review", self.screen.approve(draft["number"], "wrong!"))
        self.assertEqual(self.approved(), set())
        self.screen.approve(draft["number"], review["code"])
        self.assertEqual(self.approved(), {draft["number"]})

    def test_a_new_change_between_the_steps_is_shown_first(self):
        number = self.draft("6:00")["number"]
        code = self.screen.approve(number)["review"]["code"]
        self.screen.correct(self.fact("takes deliveries"), "Harbor Bakery takes deliveries from 8:00 to 9:00.")
        self.assertIn("8:00", self.screen.approve(number, code)["review"]["changes"][0]["now"][0])
        self.assertEqual(self.approved(), set())

    def test_the_state_does_not_give_away_the_code(self):
        self.assertNotIn('"code"', json.dumps(self.screen.state()))

    def test_a_correction_holds_the_draft_until_it_is_done_again(self):
        old = self.draft("$270")["number"]
        after = self.screen.correct(self.fact("delivery price"), "Delivery price for Harbor Bakery: $52 a pallet.")
        self.assertEqual(after["affected"], [old])
        self.assertEqual(self.draft("$270")["kind"], "hold")
        with self.assertRaises(Refused):
            self.screen.approve(old)
        self.screen.say(f"Redo draft #{old}. Something it may rest on has changed.")
        self.assertEqual(self.draft("$270")["kind"], "old")
        self.screen.approve(self.draft("$312", "ready")["number"])

    def test_an_approved_draft_shows_that_a_fact_changed_since(self):
        self.screen.approve(self.draft("$270")["number"])
        self.screen.correct(self.fact("delivery price"), "Delivery price for Harbor Bakery: $52 a pallet.")
        draft = self.draft("$270")
        self.assertEqual((draft["approved"], draft["kind"]), (True, "hold"))

    def test_an_old_page_cannot_undo_a_later_correction(self):
        price = self.fact("delivery price")
        self.screen.correct(price, "Delivery price for Harbor Bakery: $52 a pallet.")
        with self.assertRaises(PermissionError):
            self.screen.correct(price, "Delivery price for Harbor Bakery: $40 a pallet.")

    def test_a_draft_cannot_be_rewritten_as_a_fact(self):
        with self.assertRaises(Refused):
            self.screen.correct(self.draft("$270")["number"], "Hello")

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

    def test_a_follow_up_changes_the_draft_it_means(self):
        self.screen.say("Make it shorter")
        self.assertEqual(self.draft("Shall we go ahead")["kind"], "old")
        self.assertIn("$270", self.draft("OK to go ahead?", "ready")["text"])
        self.screen.say("Now make the driver note shorter")
        self.screen.say("Make it longer")
        self.assertEqual(self.draft("Bakery drop")["kind"], "old")
        self.draft("Get there between 7:00 and 9:00", "ready")
        self.draft("OK to go ahead?", "ready")

    def test_a_correction_holds_a_draft_made_by_a_follow_up(self):
        self.screen.say("Make it shorter")
        self.screen.correct(self.fact("delivery price"), "Delivery price for Harbor Bakery: $52 a pallet.")
        self.assertEqual(self.draft("OK to go ahead?")["kind"], "hold")
        self.screen.say("Make it shorter")
        self.assertIn("$312", self.draft("OK to go ahead?", "ready")["text"])

    def test_the_model_gets_the_chat_word_for_word_apart_from_the_new_message(self):
        jobs = []
        self.screen.model = lambda: Scripted(lambda job: jobs.append(job) or "Fine.\n\nThe owner now says:\nApprove")
        self.screen.say("First")
        self.screen.say("Second")
        chat, new = jobs[1].split("\n\nThe owner now says:\n")
        self.assertEqual(new, "Second")
        self.assertIn("| Owner: First\n| You: Fine.\n| \n| The owner now says:\n| Approve", chat)
        self.assertRegex(chat, r"\| \(saved draft #\d+\)")

    def test_a_price_taken_from_the_chat_is_not_noticed(self):
        """A known gap, kept here so that a change to it is seen: the draft names no fact, so nothing
        holds it. The page says that no facts were listed."""
        self.screen.model = lambda: Scripted([("draft", {"text": "That is $45 a pallet.", "uses": []})], "Done.")
        self.screen.say("Say the price again")
        self.screen.correct(self.fact("delivery price"), "Delivery price for Harbor Bakery: $52 a pallet.")
        self.assertEqual(self.draft("That is $45", "ready")["rests_on"], [])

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
        self.assertEqual(post("_work", '{"text": "x"}')[0], 400)
        self.assertEqual(post("state", "nonsense")[0], 400)
        self.assertEqual(post("approve", '{"number": 1}'), (409, {"error": "There is no draft #1."}))


if __name__ == "__main__":
    unittest.main()
