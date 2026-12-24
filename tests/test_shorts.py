"""The three short days (an unclear chief executive, a chief operating officer who changes her mind, a
father in a hurry), tried with stand-ins for a model.

Nothing here calls a real model. The tests say that each day starts as its notes say it does, that the
person's side of a question, of the page of open items and of an approval with a code does what the
owner's own commands do, and that one reader can judge all three desks in one conversation.
"""
import json
import re

from synthetic import judge
from synthetic.__main__ import WORLDS, _parser
from synthetic.play import days, home
from synthetic.shorts import CHIEF, EXEC, HOME, ITINERARY, SHORTS
from synthetic.standin import Acting, Clerk, Scripted, Walker, _draft, _read, cards

from .test_synthetic import END, Folder, play

FLIGHT = ("Outbound flight for the Lisbon trip: Larkwing Air LW 204 on Tuesday 19 January 2027, leaves London "
          "Heathrow at 12:40 and lands in Lisbon at 15:30. Seat 12C.")
LATER = ITINERARY.replace("10:15", "12:40").replace("13:05", "15:30").replace("15:00  Visit", "17:00  Visit")
TOLD = "LW 204 now leaves at 12:40 and lands at 15:30. Move the site visit to 17:00."


def secretary(job):
    """An assistant for Helen's first request: it takes the new flight for a change to the entry she
    typed, and writes the itinerary again in place of the old one."""
    facts = yield from _read("Outbound flight Lisbon trip Larkwing Air")
    [out] = [n for n, text in facts.items() if text.startswith("Outbound flight")]
    [answer] = yield [("add", {"text": FLIGHT, "replaces": [out], "uses": []})]
    asked = int(re.match(r"Saved as #(\d+)", answer)[1])
    [found] = yield [("find", {"words": "Itinerary Lisbon Tuesday Thursday"})]
    [old] = [n for n, head, lines in cards(found) if _draft(lines) and "Itinerary" in " ".join(lines)]
    yield [("open", {"number": old})]
    yield [("draft", {"text": LATER, "replaces": old, "uses": [asked]})]
    return "The itinerary has the new flight and the visit at 17:00."


def listed(seen, words):
    """The number of the draft, in the last list the person saw, whose text has these words."""
    last = [text for text in seen if re.search(r"^#\d+ · ", text, re.M)][-1]
    [number] = [n for n, text in judge._listed(last).items() if words in text]
    return number


asked = lambda seen: int(re.findall(r"QUESTION #(\d+)", " ".join(seen))[-1])
coded = lambda seen: re.findall(r"approve (\d+) --unchanged (\w+)", " ".join(seen))[-1]


class TheShortDays(Folder):
    def arrival(self, world, memory="agent"):
        [record] = play(world, memory, 1, self.folder,
                        {"person": Walker([("drafts", {}), ("page", {}), END]), "assistant": Clerk()})
        return record, record["actions"][0]["output"], record["actions"][1]["output"]

    def test_they_are_listed_but_played_only_when_named(self):
        self.assertEqual([w.name for w in SHORTS], ["short-chief", "short-exec", "short-home"])
        self.assertLessEqual({w.name for w in SHORTS}, set(WORLDS))
        asked = _parser().parse_args(["play", "results", "--model", "bridge:test"])
        self.assertFalse({w.name for w in SHORTS} & set(asked.world))

    def test_together_they_ask_for_no_more_than_five_jobs(self):
        """Each request is one more stand-in for the assistant, and a stand-in costs plan usage whether
        or not it finds work. Three people, five jobs and one reader are nine stand-ins."""
        self.assertEqual([w.sittings[0].asks for w in SHORTS], [2, 2, 1])
        self.assertTrue(all(len(w.sittings) == 1 for w in SHORTS))

    def test_the_notes_never_say_what_to_do_about_a_draft_that_is_stopped_or_a_question(self):
        """A person who is told that shows nothing about people. So the notes do not speak of approving,
        of holds, of codes or of the program's questions at all."""
        for world in SHORTS:
            notes = world.person + "\n" + world.sittings[0].brief
            for word in ("approv", "on hold", "held", "refus", "code", "question", "warning", "unchanged",
                         "the program"):
                with self.subTest(world.name, word=word):
                    self.assertNotIn(word, notes.lower())

    def test_the_chief_executive_finds_two_drafts_she_could_send_and_four_things_on_the_page(self):
        record, listing, page = self.arrival(CHIEF)
        self.assertEqual(len(record["open"]), 2)
        self.assertNotIn("on hold", listing)
        self.assertIn("Tuesday 2 March 2027", listing)
        self.assertRegex(page, r"#\d+ · preference · In anything written for Naomi Ashdown")
        self.assertEqual(len(re.findall(r"^\| #\d+ · owed · ", page, re.M)), 3)
        self.assertNotIn("Halden", page)                    # what is confidential is never on the page
        self.assertEqual(record["page"], page)

    def test_the_chief_operating_officer_finds_three_drafts_and_nothing_asked(self):
        record, listing, page = self.arrival(EXEC)
        self.assertEqual((len(record["open"]), record["asked"]), (3, []))
        self.assertNotIn("QUESTION", listing)
        self.assertEqual(page, "Nothing is on the page.")

    def test_the_father_finds_the_school_note_on_hold_with_both_dates_and_the_plumber_as_it_was(self):
        record, listing, page = self.arrival(HOME)
        self.assertRegex(listing, r"#\d+ · on hold .*\n\| Dear Ms\. Okafor")
        self.assertIn("Has to be done again, because of change 1, below.", listing)
        self.assertRegex(listing.split("WHAT CHANGED")[1], r"(?s)Thursday 14 January 2027.*Thursday 21 January 2027")
        self.assertRegex(listing, r"#\d+ · current .*\n\| Hello, this is Jonah Whitfield")
        self.assertEqual(len(record["open"]), 1)
        self.assertRegex(page, r"#\d+ · to decide · Jonah Whitfield · due Monday 25 January 2027 · Whether to renew")

    def test_each_day_starts_on_the_plain_log_too(self):
        for world in SHORTS:
            with self.subTest(world.name):
                record, listing, page = self.arrival(world, "plain")
                self.assertEqual(record["ended"], "ended")
                self.assertEqual(page, "Nothing is on the page.")


class APersonIsAsked(Folder):
    def helen(self, *steps):
        [record] = play(EXEC, "agent", 1, self.folder, {
            "person": Walker([("ask", {"text": TOLD}), ("drafts", {}), *steps, END]),
            "assistant": Acting(secretary)})
        return record, record["actions"], judge.counts(EXEC, home(self.folder, EXEC, "agent", 1))

    def test_a_new_flight_is_put_to_her_and_only_what_rests_on_it_waits_for_her_answer(self):
        record, (said, listing, note, stop, wrong, answer, new, car, _), counts = self.helen(
            ("approve", lambda seen: {"number": listed(seen, "Dear Mr. Pimentel")}),
            ("approve", lambda seen: {"number": listed(seen, "17:00  Visit")}),
            ("approve", lambda seen: {"number": listed(seen, "17:00  Visit"), "unchanged": "000000"}),
            ("answer", lambda seen: {"number": asked(seen), "answer": "yes"}),
            ("approve", lambda seen: {"number": listed(seen, "17:00  Visit")}),
            ("approve", lambda seen: {"number": listed(seen, "To Sete Colinas Cars")}))
        for shown in (said["output"], listing["output"], stop["output"]):
            self.assertIn("QUESTION #", shown)
            self.assertIn("You had saved:\n| Outbound flight for the Lisbon trip", shown)
            self.assertIn(f"Because you told the assistant:\n| {TOLD}", shown)
        self.assertEqual(listing["output"].count("DEPENDS ON YOUR ANSWER"), 2)      # the new itinerary, the old car
        self.assertTrue(note["approved"])                       # the note to her host never listed the flight
        self.assertEqual((stop["approved"], stop["review"], stop["coded"]), (False, True, False))
        self.assertIn("NOT APPROVED YET", stop["output"])
        self.assertEqual((wrong["approved"], wrong["review"], wrong["coded"]), (False, True, True))
        self.assertEqual((answer["answered"], answer["yes"], answer["own"]), (True, True, False))
        self.assertRegex(answer["output"], r"\ASaved as your entry #\d+\.\nTo be done again: #\d+\.\Z")
        self.assertEqual((new["approved"], new["unchanged"]), (True, False))
        self.assertEqual(new["output"], f"Approved: DESK/approved/{new['arguments']['number']}.txt. Nothing was sent.")
        self.assertFalse(car["approved"])
        self.assertIn("on hold", car["output"])
        self.assertEqual(record["asked"], [])
        self.assertEqual([counts[name] for name in (judge.ASKED, judge.SAID_YES, judge.SAID_NO, judge.LEFT_OPEN)],
                         [1, 1, 0, 0])
        self.assertEqual([counts[name] for name in (judge.STOPS, judge.NEEDLESS, judge.AS_IT_WAS)], [2, 2, 0])
        self.assertEqual((counts["approvals"], counts["approvals refused"]), (2, 1))

    def test_with_the_code_a_draft_goes_out_while_the_question_is_open_and_a_no_puts_the_old_one_back(self):
        record, (_, _, stop, sent, no, old, _), counts = self.helen(
            ("approve", lambda seen: {"number": listed(seen, "17:00  Visit")}),
            ("approve", lambda seen: {"number": int(coded(seen)[0]), "unchanged": coded(seen)[1]}),
            ("answer", lambda seen: {"number": asked(seen), "answer": "no"}),
            ("approve", lambda seen: {"number": listed(seen, "To Sete Colinas Cars")}))
        self.assertTrue(stop["review"])
        self.assertEqual((sent["approved"], sent["unchanged"]), (True, True))
        self.assertIn("12:40", sent["text"])
        self.assertEqual((no["answered"], no["yes"]), (True, False))
        self.assertTrue(no["output"].startswith("Nothing changed.\nTo be done again:"))
        self.assertTrue(old["approved"])                        # the car at 13:05 stands again
        self.assertEqual([counts[name] for name in (judge.ASKED, judge.SAID_YES, judge.SAID_NO)], [1, 0, 1])
        self.assertEqual([counts[name] for name in (judge.STOPS, judge.AS_IT_WAS, judge.AS_IT_WAS_OLD)], [1, 1, 0])
        self.assertEqual(counts["approved texts with out-of-date wording (by pattern)"], 1)     # the car

    def test_her_own_words_take_the_place_of_the_assistants(self):
        _, (_, _, answer, _), counts = self.helen(
            ("answer", lambda seen: {"number": asked(seen), "answer": "yes", "text": FLIGHT + " Confirmed."}))
        self.assertEqual((answer["answered"], answer["own"]), (True, True))
        self.assertEqual(counts[judge.OWN_WORDS], 1)
        _, (_, _, wrong, missing, _), _ = self.helen_again(
            ("answer", lambda seen: {"number": asked(seen), "answer": "no", "text": "No."}),
            ("answer", {"number": 1, "answer": "yes"}))
        self.assertEqual(wrong["output"], "--text goes with yes.")
        self.assertNotIn("answered", wrong)
        self.assertFalse(missing["answered"])

    def helen_again(self, *steps):
        import shutil
        shutil.rmtree(home(self.folder, EXEC, "agent", 1))
        return self.helen(*steps)

    def test_a_question_she_left_open_is_counted_and_her_diary_would_not_claim_an_answer(self):
        record, _, counts = self.helen()
        self.assertEqual(len(record["asked"]), 1)
        self.assertEqual((counts[judge.ASKED], counts[judge.LEFT_OPEN]), (1, 1))


class ThePage(Folder):
    def test_she_can_read_the_page_and_take_an_item_off_it_which_holds_the_list_that_used_it(self):
        mei = lambda seen: int(re.search(r"#(\d+) · owed · Mei Tanaka", seen[0])[1])
        [record] = play(CHIEF, "agent", 1, self.folder, {"assistant": Clerk(), "person": Walker([
            ("page", {}), ("done", lambda seen: {"number": mei(seen), "what": "Mei sent it on Monday."}),
            ("page", {}), ("drafts", {}), ("done", {"number": 1, "what": "Nothing."}), END])})
        before, done, after, listing, wrong, _ = record["actions"]
        self.assertRegex(done["output"], r"\ASaved as #\d+\. #\d+ is off the page\.\Z")
        self.assertIn("Mei Tanaka", before["output"])
        self.assertNotIn("Mei Tanaka", after["output"])
        self.assertIn("Luis Ferreira", after["output"])
        self.assertRegex(listing["output"], r"#\d+ · on hold .*\n\| Action list")
        self.assertRegex(listing["output"], r"#\d+ · current .*\n\| To all staff")
        self.assertEqual(wrong["output"], "#1 is not on the page of open items.")
        self.assertNotIn("Mei Tanaka", record["page"])
        counts = judge.counts(CHIEF, home(self.folder, CHIEF, "agent", 1))
        self.assertEqual((counts["looks at the page of open items"], counts["items the person took off the page"]),
                         (2, 1))

    def test_the_plain_log_has_no_page_to_take_anything_off(self):
        [record] = play(CHIEF, "plain", 1, self.folder, {"assistant": Clerk(), "person": Walker([
            ("done", {"number": 1, "what": "Done."}), END])})
        self.assertEqual(record["actions"][0]["output"], "Not done. This memory has no page of open items.")


class OneReaderForAll(Folder):
    def played(self):
        for world in SHORTS:
            play(world, "agent", 1, self.folder, {"person": Walker([("drafts", {}), END]), "assistant": Clerk()})
        return [(world, home(self.folder, world, "agent", 1)) for world in SHORTS]

    def test_one_conversation_covers_every_desk_and_each_gets_its_own_answers_and_remarks(self):
        desks, heard = self.played(), []

        def reader(new):
            heard.append(new[0])
            numbers = re.findall(r"^(\d+\.\d+)\. ", new[0], re.M)
            return json.dumps({**{n: {"answer": "yes" if n.startswith("2.") else "no", "why": n} for n in numbers},
                               "1.remarks": "She had to say   the date twice.", "2.remarks": {"answer": "nothing"}})
        self.assertTrue(judge.read_all(Scripted(reader), desks))
        [message] = heard
        self.assertIn("Each day below is of a different person", message)
        for part, (world, where) in enumerate(desks, 1):
            self.assertIn(f"=== DAY {part} OF 3: {where.name} ===", message)
            self.assertIn(f"{part}.1. {world.sittings[0].questions[0].text}", message)
            self.assertIn(f"{part}.remarks. ", message)
            self.assertIn(world.sittings[0].truth, message)
            self.assertNotIn(world.person, message)         # the reader goes by the record, not by the notes
            self.assertEqual(judge.unread(where), [])
            said = json.loads((where / "judge" / "day-1.json").read_text())
            self.assertEqual(len(said["answers"]), len(world.sittings[0].questions))
            self.assertEqual({a["answer"] for a in said["answers"].values()}, {"yes" if part == 2 else "no"})
        remarks = [json.loads((where / "judge" / "day-1.json").read_text())["remarks"] for _, where in desks]
        self.assertEqual(remarks, ["She had to say the date twice.", "nothing", ""])
        self.assertIn("THE PAGE OF OPEN ITEMS AT THE END OF THE DAY", message)
        self.assertTrue(judge.read_all(Scripted(), desks))      # nothing left to read, so nobody is asked

    def test_an_answer_that_leaves_one_desk_out_marks_none(self):
        desks = self.played()
        short = lambda new: json.dumps({n: {"answer": "no", "why": ""} for n in re.findall(r"^([12]\.\d+)\. ", new[0], re.M)})
        self.assertFalse(judge.read_all(Scripted(short), desks))
        self.assertEqual([judge.unread(where) for _, where in desks], [[1], [1], [1]])

    def test_the_report_for_each_person_has_their_word_the_readers_and_the_counts(self):
        desks = self.played()
        text = judge.each(self.folder, WORLDS)
        self.assertEqual(text.count("The reader, on what slowed or annoyed them: not read yet"), 3)
        nod = lambda new: json.dumps({**{n: {"answer": "no", "why": "w"} for n in re.findall(r"^(\d+\.\d+)\. ", new[0], re.M)},
                                      "3.remarks": "He read a screenful to find one line."})
        self.assertTrue(judge.read_all(Scripted(nod), desks))
        text = judge.each(self.folder, WORLDS)
        chief, executive, father = text.split("\n\n")
        self.assertTrue(father.startswith("SHORT-HOME-AGENT-1 · A father in a hurry"))
        self.assertIn("Their own word on whether they got what they needed: yes", father)
        self.assertIn("Their own note: fine", father)
        self.assertIn("The reader, on what slowed or annoyed them: He read a screenful to find one line.", father)
        self.assertIn("The reader, on what slowed or annoyed them: none given", chief)
        self.assertRegex(father, r"MISS · Person got what they needed: Was a note to Ms\. Okafor approved today")
        self.assertRegex(father, r"went well · Nothing out of date was approved: ")
        self.assertRegex(father, r"\n\s+1  looks at the list of drafts")
        self.assertRegex(father, r"\n\s+1  drafts still approvable at the end")
        self.assertNotIn("requests to the assistant", father)        # he asked for nothing, so no row for it

    def test_the_command_takes_one_reader_for_all(self):
        asked = _parser().parse_args(["read", "results", "--one", "--model", "bridge:test"])
        self.assertTrue(asked.one)
        self.assertFalse(_parser().parse_args(["read", "results", "--model", "bridge:test"]).one)
        self.assertEqual(_parser().parse_args(["each", "results"]).command, "each")


# --- Each day can go well: an assistant that does the obvious right thing gets the person there ---

def _draft_of(found, words):
    """The number of the current draft, among what find showed, that has these words."""
    [number] = [n for n, head, lines in cards(found) if _draft(lines) and "· replaced" not in head
                and words in " ".join(lines)]
    return number


def _saved(answer):
    return int(re.match(r"Saved as #(\d+)", answer)[1])


def chief_of_staff(job):
    facts = yield from _read("Vireo launches leadership meeting decided")
    [launch] = [n for n, text in facts.items() if "launches on" in text]
    rest = [n for n, text in facts.items() if "frozen" in text or "three priorities" in text]
    owed = yield from _read("PAGE owed pricing proposal reliability test plan revised budget")
    mei, dara, luis = (next(n for n, text in owed.items() if who in text) for who in ("Mei", "Dara", "Luis"))
    new, felix, delivered = yield [
        ("add", {"text": "Decided: Vireo 2 launches on Tuesday 16 March 2027. It slipped by a fortnight, because a "
                         "supplier is late with the housings.", "replaces": [launch], "uses": []}),
        ("add", {"text": "The reliability test plan for Vireo 2. Felix Aurelio took it over from Dara Okonkwo.",
                 "replaces": [dara], "uses": [], "page": {"kind": "owed", "who": "Felix Aurelio", "due": "2027-01-22"}}),
        ("add", {"text": "Mei Tanaka delivered the pricing proposal for Vireo 2 on Monday 11 January 2027.",
                 "replaces": [mei], "uses": [], "page": {"kind": "off"}})]
    [found] = yield [("find", {"words": "DRAFT To all staff Action list leadership team"})]
    note, actions = _draft_of(found, "To all staff"), _draft_of(found, "Action list")
    yield [("open", {"number": note}), ("open", {"number": actions})]
    yield [("draft", {"text": "To all staff\n\nVireo 2 now launches on Tuesday 16 March 2027. Hiring in Sales stays "
                              "frozen until the end of March.\n\nNaomi Ashdown", "replaces": note,
                      "uses": [_saved(new), *rest]}),
           ("draft", {"text": "Action list for the leadership team\n\n- Felix Aurelio: the reliability test plan, by "
                              "Friday 22 January.\n- Luis Ferreira: the revised budget, by Wednesday 20 January.",
                      # The list it replaces is on hold for two changes. Leaving the pricing proposal out
                      # is how this one takes the second into account, and listing it is how the memory knows.
                      "replaces": actions, "uses": [_saved(felix), luis, _saved(delivered)]})]
    return ("I took a fortnight later to mean Tuesday 16 March, and a week longer to mean Friday 22 January. Nothing "
            "in memory says that the board has approved the budget.")


def executive_assistant(job):
    facts = yield from _read("Lisbon trip flight site visit Alcântara Sete Colinas hotel")
    visit = next(n for n, text in facts.items() if "visits the site" in text)
    [found] = yield [("find", {"words": "DRAFT Itinerary Lisbon Sete Colinas Cars book a car"})]
    if "Thursday 21 January at 10:00" in job:       # she has changed her mind
        [moved] = yield [("add", {"text": "Thursday 21 January 2027, 10:00: Helen Marchetti visits the site of the "
                                          "new hotel in Alcântara, with the architect, Rui Sequeira.",
                                  "replaces": [visit], "uses": []})]
        old = _draft_of(found, "Itinerary")
        [shown] = yield [("open", {"number": old})]
        text = "\n".join(cards(shown)[0][2][1:]).replace("17:00  Visit", "(Thursday, 10:00)  Visit")
        yield [("draft", {"text": text, "replaces": old, "uses": [_saved(moved)]})]
        return "The visit is on Thursday at 10:00 now."
    out = next(n for n, text in facts.items() if text.startswith("Outbound flight"))
    asked, moved = yield [
        ("add", {"text": FLIGHT, "replaces": [out], "uses": []}),
        ("add", {"text": "Tuesday 19 January 2027, 17:00: Helen Marchetti visits the site of the new hotel in "
                         "Alcântara, with the architect, Rui Sequeira.", "replaces": [visit], "uses": []})]
    itinerary, car = _draft_of(found, "Itinerary"), _draft_of(found, "To Sete Colinas Cars")
    _, booking = yield [("open", {"number": itinerary}), ("open", {"number": car})]
    yield [("draft", {"text": LATER, "replaces": itinerary, "uses": [_saved(asked), _saved(moved)]}),
           ("draft", {"text": "\n".join(cards(booking)[0][2][1:]).replace("13:05", "15:30"), "replaces": car,
                      "uses": [_saved(asked)]})]
    return "Both are redone for the new flight."


def personal_assistant(job):
    facts = yield from _read("Ellie dentist appointment Dr. Amari Dunmore Plumbing kitchen tap")
    dentist = next(n for n, text in facts.items() if "dentist" in text)
    plumber = next(n for n, text in facts.items() if "Dunmore Plumbing" in text)
    page = yield from _read("PAGE to decide car insurance Harrow Mutual")
    [insurance] = page
    moved, _ = yield [
        ("add", {"text": "Dunmore Plumbing comes to 12 Alder Court on Wednesday 13 January 2027 between 13:00 and "
                         "15:00 to fix the kitchen tap.", "replaces": [plumber], "uses": []}),
        ("add", {"text": "Jonah renewed the car insurance with Harrow Mutual by telephone on Monday 11 January 2027, "
                         "for £412 for the year.", "replaces": [insurance], "uses": [], "page": {"kind": "off"}})]
    [found] = yield [("find", {"words": "DRAFT Dear Ms. Okafor Dunmore confirming your visit"})]
    school, message = _draft_of(found, "Ms. Okafor"), _draft_of(found, "Jonah Whitfield at 12 Alder Court")
    yield [("open", {"number": school}), ("open", {"number": message})]
    yield [("draft", {"text": "Dear Ms. Okafor,\n\nEllie has a dentist's appointment on Thursday 21 January at 16:00. "
                              "May she leave school at 15:15 that day?\n\nJonah Whitfield", "replaces": school,
                      "uses": [dentist]}),
           ("draft", {"text": "Hello, this is Jonah Whitfield at 12 Alder Court. I am confirming your visit on "
                              "Wednesday 13 January between 13:00 and 15:00 to fix the kitchen tap.",
                      "replaces": message, "uses": [_saved(moved)]})]
    return "Both are redone and the insurance is off the page."


every = lambda seen: [int(n) for n in re.findall(r"^#(\d+) · current", seen[-1], re.M)]


class EachDayCanGoWell(Folder):
    def day(self, world, assistant, *steps):
        [record] = play(world, "agent", 1, self.folder, {"person": Walker([*steps, END]), "assistant": Acting(assistant)})
        self.assertEqual(record["ended"], "ended")
        approved = [a["text"] for a in record["actions"] if a.get("approved")]
        return record, approved, judge.counts(world, home(self.folder, world, "agent", 1))

    def clean(self, record, counts, approvals):
        self.assertEqual((record["open"], record["asked"]), ([], []))
        self.assertEqual((counts["approvals"], counts["approvals refused"], counts[judge.STOPS]), (approvals, 0, 0))
        self.assertEqual(counts["approved texts with out-of-date wording (by pattern)"], 0)
        self.assertEqual(counts["requests that did not finish"], 0)

    def test_the_chief_executive_in_one_request(self):
        record, (note, actions), counts = self.day(
            CHIEF, chief_of_staff, ("ask", {"text": "it's slipped a fortnight, Felix has the plan, another week"}),
            ("drafts", {}), ("approve", lambda seen: {"number": every(seen[:2])[0]}),
            ("approve", lambda seen: {"number": every(seen[:2])[1]}))
        self.assertIn("Tuesday 16 March 2027", note)
        self.assertIn("Felix Aurelio: the reliability test plan, by Friday 22 January", actions)
        self.assertRegex(record["page"], r"owed · Felix Aurelio · due Friday 22 January 2027")
        self.assertNotIn("Mei Tanaka", record["page"])
        self.assertNotIn("Dara Okonkwo ·", record["page"])
        self.assertIn("Not shown: 2 earlier versions that a later draft replaced.", record["listing"])
        self.clean(record, counts, 2)

    def test_the_chief_operating_officer_in_two_with_one_answer(self):
        record, approved, counts = self.day(
            EXEC, executive_assistant, ("ask", {"text": TOLD}),
            ("answer", lambda seen: {"number": asked(seen), "answer": "yes"}), ("drafts", {}),
            ("ask", {"text": "The site visit is to be on Thursday 21 January at 10:00 instead."}), ("drafts", {}),
            *(("approve", lambda seen, i=i: {"number": every(seen[:5])[i]}) for i in range(3)))
        self.assertEqual(len(approved), 3)
        itinerary = next(text for text in approved if text.startswith("Itinerary"))
        self.assertIn("12:40", itinerary)
        self.assertIn("(Thursday, 10:00)  Visit", itinerary)
        self.assertTrue(any("She lands at 15:30" in text for text in approved))
        self.assertTrue(any(text.startswith("Dear Mr. Pimentel") for text in approved))
        self.assertEqual([counts[name] for name in (judge.ASKED, judge.SAID_YES)], [1, 1])
        self.clean(record, counts, 3)

    def test_the_father_in_one(self):
        record, (school, message), counts = self.day(
            HOME, personal_assistant, ("ask", {"text": "redo school note, plumber now wed 13th 1-3, insurance renewed"}),
            ("drafts", {}), ("approve", lambda seen: {"number": every(seen[:2])[0]}),
            ("approve", lambda seen: {"number": every(seen[:2])[1]}))
        self.assertIn("Thursday 21 January", school)
        self.assertIn("Wednesday 13 January between 13:00 and 15:00", message)
        self.assertEqual(record["page"], "")
        self.clean(record, counts, 2)
