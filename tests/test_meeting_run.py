"""The run of the made-up week, rehearsed through the bridge without a model."""
import io
import json
import threading
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from experiments.meeting_run import EVENTS, Bridge, Run, score
from experiments.meeting_stand_in import Assistant
from synthetic import bridge
from synthetic.understudy import stand_in


class Rehearsal(TestCase):
    def play(self, folder, careless=False, seats=20):
        """Play on in this folder with this many seats filled. (whether it got to the end, the record)"""
        run, board = Run(folder), bridge.Switchboard(folder)
        server = board.serve()

        def fill():
            for n in range(seats):
                if stand_in(board.client, "assistant", f"s{n}", Assistant(careless)) != "done":
                    return
        seat = threading.Thread(target=fill)
        seat.start()
        try:
            with redirect_stdout(io.StringIO()):
                done = run.play(Bridge(board, "assistant", "rehearsal"))
        finally:
            board.stop(linger=0)
            seat.join()
            server.server_close()
            board.log.close()
            run.desk.close()
        return done, run.record()

    def test_a_careful_week_passes_every_check_and_a_careless_one_does_not(self):
        with TemporaryDirectory() as top, patch.object(bridge, "LINGER", 1):
            top = Path(top)
            done, record = self.play(top / "a")
            self.assertTrue(done)
            self.assertEqual([what for what, held in score(record) if not held], [])
            self.assertEqual((len(record), sum(e["jobs"] for e in record)), (len(EVENTS), 10))
            asked = [json.loads(x) for x in (top / "a" / "bridge.jsonl").read_text().splitlines()]
            [again] = [e["message"] for e in asked if e["event"] == "ask" and "THE CONVERSATION SO FAR" in e["message"]]
            self.assertIn("I am taking the slide back", again)      # whoever goes on is told what was read
            done, record = self.play(top / "b", careless=True)
            self.assertTrue(done)
            self.assertGreater(sum(not held for _, held in score(record)), 10)

    def test_a_seat_that_nobody_fills_stops_the_run_and_it_goes_on_from_there(self):
        with TemporaryDirectory() as top, patch.object(bridge, "LINGER", 1), patch.object(bridge, "UNTAKEN", 2):
            done, record = self.play(Path(top) / "a", seats=3)
            self.assertFalse(done)
            self.assertEqual(len(record), 5)
            done, record = self.play(Path(top) / "a")
            self.assertTrue(done)
            self.assertEqual([what for what, held in score(record) if not held], [])

    def test_who_is_asked_for_shorter_words_still_has_the_conversation(self):
        asked = []

        class Board:
            client = "model"
            open = lambda self, *_: f"t{len(asked) + 1}"

            def ask(self, ticket, message):
                asked.append((ticket, message))
                return {"say": "Long.", "calls": []}
        fresh = Bridge(Board(), "assistant", "x").start("The rules.", [])
        fresh.say("The job.")
        fresh.say("Shorter.")
        self.assertEqual((asked[1], len(asked)), (("t1", "Shorter."), 2))
        resumed = Bridge(Board(), "assistant", "x").start("The rules.", [])
        resumed.recall("The job.", {"say": "Long.", "calls": []})
        resumed.say("Shorter.")
        self.assertRegex(asked[2][1], r"(?s)The rules\..*The job\..*YOUR REPLY\n.*Long\..*Shorter\.$")
