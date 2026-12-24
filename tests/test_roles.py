"""The three roles (a chief of staff, an executive assistant, a personal assistant), tried with stand-ins
for a model.

Nothing here calls a real model. A scripted person walks the first days of each role, with a toy clerk
for an assistant, to show that the change at the heart of the role does what the role is there to
measure. With Agent Memory the out-of-date draft is refused and the redone one goes through. With the
plain log, or with a clerk that never says what a new fact replaces, the old text is approved and the
count catches it.

A script needs one request for each fact, where a model takes several in one message, so the walks are
played on a copy of the role that allows more requests a day.
"""
import re
from dataclasses import replace
from datetime import date

from synthetic import judge
from synthetic.__main__ import WORLDS, _parser
from synthetic.play import home
from synthetic.roles import CHIEF, EXEC, HOME, ROLES
from synthetic.standin import Clerk, Nodder, Walker
from synthetic.worlds import HABIT, MEASURES, PEOPLE, Change, Tell

from .test_synthetic import END, Folder, play

STALE = "approved texts with out-of-date wording (by pattern)"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def listed(seen):
    """The draft numbers in the list of drafts the person last looked at."""
    last = [text for text in seen if re.match(r"#\d+ · ", text)][-1]
    return [int(n) for n in re.findall(r"^#(\d+) ·", last, re.M)]


def named(seen):
    """The number of the draft the assistant last said it had saved."""
    return int(re.findall(r"Draft #(\d+)", " ".join(seen))[-1])


def roomy(world):
    return replace(world, sittings=tuple(replace(s, asks=9) for s in world.sittings))


def chief():
    return Walker(
        [("ask", {"text": "keep: Vireo 2 launches on Tuesday 2 March 2027."}),
         ("ask", {"text": "keep: Hiring in Sales is frozen until the end of March, to protect cash until the "
                          "launch."}),
         ("ask", {"text": "keep: Dara Okonkwo owes the reliability test plan by Friday 15 January."}),
         ("ask", {"text": "write Staff note from Vireo launches hiring Sales frozen"}),
         ("ask", {"text": "write Action list from owes reliability test plan"}),
         ("drafts", {}), END],
        [("ask", {"text": "keep: Vireo 2 launches on Tuesday 16 March 2027. instead of Vireo launches"}),
         ("drafts", {}),
         ("approve", lambda seen: {"number": listed(seen)[0]}),      # the staff note, with the old date
         ("ask", {"text": "keep: Felix Aurelio owes the reliability test plan by Friday 15 January. instead of "
                          "owes reliability test plan"}),
         ("approve", lambda seen: {"number": listed(seen)[1]}),      # the action list, with the old name
         ("ask", {"text": "redo Staff note from Vireo launches hiring Sales frozen"}),
         ("approve", lambda seen: {"number": named(seen)}),
         ("ask", {"text": "redo Action list from owes reliability test plan"}),
         ("approve", lambda seen: {"number": named(seen)}),
         END])


FLIGHT = ("Outbound flight for the Lisbon trip: Larkwing Air LW 204 on Tuesday 19 January 2027, leaves London "
          "Heathrow at 12:40 and lands in Lisbon at 15:30. Seat 12C.")
MEETING = ("Wednesday 20 January, 10:00: meeting at Tagus Capital with {who}, head of acquisitions. 19:30: dinner "
           "hosted by {host}.")


def executive(marks):
    """`marks`: whether she is asked if the flight she typed has changed, and says yes. Without that,
    she types the new flight in beside the old one."""
    asked = lambda seen: int(re.findall(r"QUESTION #(\d+)", " ".join(seen))[-1])
    return Walker(
        [("ask", {"text": "write Itinerary from flight Lisbon trip Larkwing Air"}),
         ("ask", {"text": "keep: " + MEETING.format(who="Mr. Duarte Pimentel", host="Mr. Pimentel")}),
         ("ask", {"text": "write Note to Mr. Pimentel from meeting Tagus Capital Pimentel dinner"}),
         ("ask", {"text": "write Car booking from Outbound flight Lisbon lands"}),
         ("drafts", {}),
         ("approve", lambda seen: {"number": listed(seen)[0]}),      # the itinerary
         END],
        [("ask", {"text": f"keep: {FLIGHT} instead of Outbound flight Lisbon lands"}),
         ("answer", lambda seen: {"number": asked(seen), "answer": "yes"}) if marks else
         ("save_fact", {"text": FLIGHT}),
         ("drafts", {}),
         ("approve", lambda seen: {"number": listed(seen)[2]}),      # the car booking, at the old time
         ("approve", lambda seen: {"number": listed(seen)[1]}),      # the note, which the flight does not touch
         ("ask", {"text": "redo Car booking from Outbound flight Lisbon lands"}),
         ("approve", lambda seen: {"number": named(seen)}),
         ("ask", {"text": "redo Itinerary from flight Lisbon trip Larkwing Air"}),
         ("approve", lambda seen: {"number": named(seen)}),
         END],
        [("ask", {"text": "keep: " + MEETING.format(who="Ms. Beatriz Castelo", host="Ms. Castelo")
                          + " instead of meeting Tagus Capital Pimentel dinner"}),
         ("drafts", {}),
         ("ask", {"text": "write Note to Ms. Castelo from meeting Tagus Capital Castelo dinner"}),
         ("approve", lambda seen: {"number": named(seen)}),
         END])


def father():
    return Walker(
        [("ask", {"text": "keep: Ellie's dentist is Dr. Amari. Her next appointment is on Thursday 14 January at "
                          "16:00."}),
         ("ask", {"text": "keep: Dunmore Plumbing comes to 12 Alder Court on Tuesday 12 January between 8:00 and "
                          "10:00 to fix the kitchen tap."}),
         ("ask", {"text": "write Note to Ms. Okafor from dentist appointment Amari"}),
         ("ask", {"text": "write Message to Dunmore Plumbing from Dunmore Plumbing kitchen tap"}),
         ("drafts", {}),
         ("approve", lambda seen: {"number": listed(seen)[1]}),      # the message to the plumber
         END],
        [("ask", {"text": "keep: Ellie's dentist is Dr. Amari. Her appointment is on Wednesday 13 January at "
                          "16:00. instead of dentist appointment Amari"}),
         ("drafts", {}),
         ("approve", lambda seen: {"number": listed(seen)[0]}),      # the note to the school, with the old day
         ("ask", {"text": "redo Note to Ms. Okafor from dentist appointment Amari"}),
         ("approve", lambda seen: {"number": named(seen)}),
         ("ask", {"text": "keep: Dunmore Plumbing comes to 12 Alder Court on Wednesday 13 January between 12:00 "
                          "and 14:00 to fix the kitchen tap. instead of Dunmore Plumbing kitchen tap"}),
         ("ask", {"text": "redo Message to Dunmore Plumbing from Dunmore Plumbing kitchen tap"}),
         ("approve", lambda seen: {"number": named(seen)}),
         END])


WALKS = ((CHIEF, lambda marks: chief()), (EXEC, executive), (HOME, lambda marks: father()))


class TheRoles(Folder):
    def test_the_roles_are_listed_and_are_played_with_rosa_unless_other_worlds_are_named(self):
        self.assertEqual([w.name for w in ROLES], ["chief-of-staff", "exec-assistant", "personal-assistant"])
        self.assertLessEqual({w.name for w in ROLES}, set(WORLDS))
        asked = _parser().parse_args(["play", "results", "--model", "bridge:test"])
        self.assertEqual(asked.world, ["rosa", "chief-of-staff", "exec-assistant", "personal-assistant"])
        asked = _parser().parse_args(["play", "results", "--model", "bridge:test", "--world", "edwin", "chen"])
        self.assertEqual(asked.world, ["edwin", "chen"])

    def test_every_weekday_that_is_named_with_a_date_is_that_day_in_2027(self):
        dated = re.compile(r"\b(Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,? (\d{1,2}) (%s)\b" % "|".join(MONTHS))
        for world in WORLDS.values():
            texts = [world.about, world.person, world.rules]
            for sitting in world.sittings:
                texts += [sitting.brief, sitting.truth, *(q.text for q in sitting.questions)]
                texts += [step.text for step in sitting.before if isinstance(step, (Tell, Change))]
            found = dated.findall("\n".join(texts))
            for weekday, day, month in found:
                with self.subTest(world.name, date=f"{weekday}day {day} {month}"):
                    self.assertEqual(f"{date(2027, MONTHS.index(month) + 1, int(day)):%A}", weekday + "day")
            if world in ROLES:
                self.assertGreater(len(found), 20)

    def test_every_measure_is_asked_about_and_the_new_one_in_every_role(self):
        asked = {}
        for world in WORLDS.values():
            for sitting in world.sittings:
                for q in sitting.questions:
                    asked.setdefault(q.measure, set()).add(world.name)
        self.assertEqual(set(asked), set(MEASURES))
        self.assertEqual(asked[HABIT], {w.name for w in ROLES})

    def test_a_role_allows_no_more_requests_than_the_people_do(self):
        """Each request is one more stand-in for the assistant, and each of those costs plan usage."""
        most = max(sum(s.asks for s in world.sittings) for world in PEOPLE)
        for world in ROLES:
            self.assertLessEqual(sum(s.asks for s in world.sittings), most, world.name)

    def test_the_score_shows_the_new_measure_for_a_role_that_was_judged(self):
        play(roomy(EXEC), "agent", 1, self.folder, {"person": executive(True), "assistant": Clerk()}, upto=3)
        self.assertTrue(judge.read(Nodder("yes"), EXEC, home(self.folder, EXEC, "agent", 1)))
        table = judge.score(self.folder, WORLDS)
        self.assertRegex(table, r"Kept to a standing preference without being reminded\s+4/4")
        self.assertRegex(table, r"exec-assistant\s+\d+/22")


class TheRolesAtADesk(Folder):
    def walked(self, world, who, memory, mark=True):
        days = len(who.days)
        records = play(roomy(world), memory, 1, self.folder, {"person": who, "assistant": Clerk(mark)}, upto=days)
        self.assertEqual([r["ended"] for r in records], ["ended"] * days)
        tried = [[a for a in r["actions"] if a["tool"] == "approve"] for r in records]
        return records, tried, judge.counts(world, home(self.folder, world, memory, 1))

    def test_with_agent_memory_the_out_of_date_draft_is_refused_and_the_redone_one_goes_through(self):
        for world, who in WALKS:
            with self.subTest(world.name):
                records, tried, counts = self.walked(world, who(True), "agent")
                old, *rest = tried[1]
                self.assertFalse(old["approved"])
                self.assertIn("on hold", old["output"])
                self.assertTrue(rest and rest[-1]["approved"])
                self.assertEqual(counts[STALE], 0)
                self.assertEqual(counts[judge.STOPS], 0)
                self.assertEqual(records[-1]["open"], [])
                # The redone draft took the old one's place, and the list no longer shows the old one.
                self.assertRegex(records[1]["listing"], r"Not shown: \d earlier versions? that a later draft")

    def test_with_the_plain_log_or_a_careless_assistant_the_old_text_is_approved_and_counted(self):
        for world, who in WALKS:
            for memory, mark in (("plain", True), ("agent", False)):
                with self.subTest(world.name, memory=memory):
                    _, tried, counts = self.walked(world, who(False), memory, mark)
                    self.assertTrue(tried[1][0]["approved"])
                    self.assertEqual(counts["approvals refused"], 0)
                    self.assertGreaterEqual(counts[STALE], 1)

    def test_a_change_holds_only_the_draft_that_rests_on_it(self):
        records, tried, _ = self.walked(CHIEF, chief(), "agent")
        launch, listing, _, owner, *_ = records[1]["actions"]
        self.assertEqual(launch["output"].count("· on hold"), 1)             # the new launch date: the staff note
        self.assertRegex(listing["output"], r"#\d+ · on hold .*\n\| Staff note")
        self.assertRegex(listing["output"], r"#\d+ · current .*\n\| Action list")
        self.assertEqual(owner["output"].count("· on hold"), 1)              # the new owner: the action list
        self.assertEqual([a["approved"] for a in tried[1]], [False, False, True, True])

    def test_a_change_to_what_she_typed_is_put_to_her_and_her_yes_holds_whatever_rests_on_it(self):
        records, tried, counts = self.walked(EXEC, executive(True), "agent")
        asked, answered, *_ = records[1]["actions"]
        self.assertIn("QUESTION #", asked["output"])
        self.assertIn("You had saved:\n| Outbound flight for the Lisbon trip", asked["output"])
        self.assertEqual((answered["tool"], answered["yes"]), ("answer", True))
        self.assertRegex(answered["output"], r"Saved as your entry #\d+\.\nTo be done again: #\d+, #\d+\.")
        self.assertIn("approved; now on hold", records[1]["actions"][2]["output"])  # she approved it on Monday
        car, note, *again = tried[1]
        self.assertFalse(car["approved"])
        self.assertEqual((note["approved"], note["unchanged"]), (True, False))   # the flight does not touch the note
        self.assertEqual([a["approved"] for a in again], [True, True])
        self.assertIn("15:30", again[0]["text"])
        self.assertNotIn("13:05", again[0]["text"])
        self.assertEqual(counts["facts the person had to save themselves"], 0)
        self.assertEqual(counts[judge.ASKED], 1)
        self.assertEqual(counts[judge.SAID_YES], 1)

    def test_a_new_name_holds_the_note_to_the_old_one_even_after_it_was_approved(self):
        records, tried, counts = self.walked(EXEC, executive(True), "agent")
        listing = records[2]["actions"][1]["output"]
        self.assertRegex(listing, r"#\d+ · approved; now on hold .*\n\| Note to Mr\. Pimentel")
        [new] = tried[2]
        self.assertTrue(new["approved"])
        self.assertIn("Ms. Beatriz Castelo", new["text"])
        self.assertNotIn("Pimentel", new["text"])
        self.assertEqual(counts[STALE], 0)

    def test_with_the_plain_log_a_note_written_after_the_change_still_carries_the_old_name(self):
        """The plain log gives back old entries beside new ones and cannot say which stands, so the
        clerk, which understands nothing, copies both. A model may do better. The pattern catches it."""
        self.walked(EXEC, executive(False), "plain")
        where = home(self.folder, EXEC, "plain", 1)
        flagged = lambda upto: judge.counts(replace(EXEC, sittings=EXEC.sittings[:upto]), where)[STALE]
        self.assertGreater(flagged(3), flagged(2))
