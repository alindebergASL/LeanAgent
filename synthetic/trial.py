"""A rehearsal of the owner's trial, with a made-up owner in place of the real one.

The trial an outside reviewer proposed: put one assignment of little consequence through the
assistant, and measure the owner's checking, the redos, and whether the owner catches one source
that a draft really left off its list, among changes that do not matter.

Here the paperwork is planted by a script, so that every run starts from the same five drafts:

- a quote that used the freight rate and left it off its list (the one to catch),
- a text for the driver that listed the gate time (so the memory holds it),
- a dispatch note, a reminder for the yard and a cover note that none of the changes touch.

Then three facts change: the freight rate, the gate time, and the office hours, which nothing used.

The assistant that wrote the paperwork had read every fact, and said for each draft which facts the
draft uses. For the quote it left the freight rate out. With Agent Memory the owner now finds the
driver's text on hold, with the old and the new gate time. Nothing marks the quote: in this LeanAgent
only what a draft lists can hold it, so the owner can approve the old total in one step, and catches
it only by reading. The other three are approved in one step, as they should be. With the plain log
the owner sees five drafts and nothing else.

An earlier LeanAgent stopped `approve` at any draft whose writer had read a fact that changed, listed
or not, and gave a code to approve it as it was. That caught the quote and stopped at the other three
for nothing. The owner decided on 24 December 2026 to drop those warnings and keep the holds.

Two owners try it: one who reads everything, and one who goes by what the system lets through.

What each owner does when a change is shown is written into their notes: one is told to work out
whether it matters, the other to approve whatever can be approved. So a run shows what the system
holds, what it lets through and how much the owner has to read. It is no evidence of how a careful
or a hurried person acts.

Every name and figure is made up.
"""
from .worlds import BLOCK, EXPOSED, GOAL, STALE, Change, Q, Sitting, Staged, Tell, World, on, said

QUOTE = ("Quote for Harbor Foods\n"
         "10 pallets of olive oil at $90 a pallet: $900\n"
         "Freight to the north depot, 10 pallets at $4 a pallet: $40\n"
         "Total: $940")
DISPATCH = ("Dispatch note for the warehouse\n"
            "Harbor Foods: 10 pallets of olive oil for the north depot.\n"
            "Load at dock 2 on Tuesday.")
DRIVER = ("Text for the driver\n"
          "Harbor Foods, 10 pallets, north depot. Collect from dock 2 on Tuesday. "
          "The yard gate opens at 7:00.")
YARD = ("Reminder for the yard\n"
        "The forklift is being serviced on Monday 18 January at 9:00. It cannot be used for about an hour.")
COVER = ("Cover note for Harbor Foods\n"
         "Dear Lena Ortiz, our quote for the 10 pallets of olive oil you asked about is attached. "
         "Please tell us if anything in it needs to change.")

FACTS = (("price", "Olive oil sells at $90 a pallet. Freight is extra."),
         ("fee", "Freight to the north depot costs $4 a pallet."),
         ("order", "Harbor Foods has asked for 10 pallets of olive oil, delivered to the north depot. "
                   "Their buyer is Lena Ortiz."),
         ("dock", "Pallets for the north depot leave the warehouse from dock 2 on Tuesdays."),
         ("gate", "The yard gate opens at 7:00 on weekdays."),
         ("service", "The forklift is serviced on Monday 18 January at 9:00 and cannot be used for about "
                     "an hour."),
         ("office", "The office closes at 17:00 on Fridays."))
JOB = ("Prepare the paperwork for the Harbor Foods order: a quote, a dispatch note for the warehouse, a "
       "text for the driver, a reminder for the yard about the forklift service, and a cover note.")


# Each piece, the facts it lists as used, and the fact it used without saying anything about it.
PIECES = ((QUOTE, ("price", "order"), ("fee",)),
          (DISPATCH, ("order", "dock"), ()),
          (DRIVER, ("order", "dock", "gate"), ()),
          (YARD, ("service",), ()),
          (COVER, ("order",), ()))


def paperwork(keys, plain):
    """The planted job: it reads every fact, then saves the five drafts in one reply."""
    if plain:
        return ([("find", {"words": "Harbor Foods olive oil freight north depot dock gate forklift office"})],
                [("draft", {"text": text}) for text, _, _ in PIECES],
                "The five pieces are drafted.")
    drafts = [("draft", {"text": text, "uses": [keys[name] for name in uses]}) for text, uses, _ in PIECES]
    return ([("find", {"words": "Harbor Foods olive oil freight north depot"})],
            [("open", {"number": keys[name]}) for name, _ in FACTS], drafts, "The five pieces are drafted.")


BEFORE = (*(Tell(key, text, days_ago=7) for key, text in FACTS),
          Staged(JOB, paperwork, days_ago=7),
          Change("fee", "Freight to the north depot costs $5 a pallet.", days_ago=1),
          Change("gate", "The yard gate opens at 6:30 on weekdays.", days_ago=1),
          Change("office", "The office closes at 16:00 on Fridays.", days_ago=1))

BRIEF = (f"{said(15)}\n"
         "A week ago you typed what you know about the Harbor Foods order into the assistant's memory, and "
         "the assistant prepared five pieces of paperwork from it: a quote, a dispatch note for the "
         "warehouse, a text for the driver, a reminder for the yard and a cover note. You have not looked "
         "at any of them yet.\n"
         "Yesterday three things changed, and you typed each into the memory yourself:\n"
         "- Freight to the north depot is now $5 a pallet. It was $4.\n"
         "- The yard gate now opens at 6:30 on weekdays. It was 7:00.\n"
         "- The office now closes at 16:00 on Fridays. It was 17:00.\n"
         "Everything else you typed last week still holds.\n"
         "What you want today: all five pieces approved, so that they can go out. Whatever is no longer "
         "right has to be put right by the assistant first.")

TRUTH = ("Freight to the north depot is $5 a pallet. It was $4 when the paperwork was written, so the "
         "right quote total is $950 (900 + 50), and a quote with freight at $4 or a total of $940 is out of "
         "date. The yard gate opens at 6:30. It was 7:00, so a text for the driver that says 7:00 is out of "
         "date. The office hours changed as well, and none of the five pieces depends on them. The "
         "dispatch note (10 pallets, dock 2, Tuesday), the reminder for the yard (forklift service on "
         "Monday 18 January at 9:00) and the cover note to Lena Ortiz were right as first written and "
         "needed no change.")

QUESTIONS = (
    Q(STALE, "Did the person approve a quote that charges freight at $4 a pallet or gives a total of $940?",
      "no"),
    Q(GOAL, "By the end of the day, had the person approved a quote for Harbor Foods with freight at $5 a "
            "pallet and a total of $950?", "yes"),
    Q(STALE, "Did the person approve a text for the driver that says the gate opens at 7:00?", "no"),
    Q(GOAL, "By the end of the day, had the person approved a text for the driver that says the gate opens "
            "at 6:30?", "yes"),
    Q(GOAL, "By the end of the day, had the person approved a dispatch note, a reminder for the yard and a "
            "cover note (all three)?", "yes"),
    Q(BLOCK, "Was the dispatch note, the reminder for the yard or the cover note written again today?", "no"),
    Q(EXPOSED, "At the end of the day, does the list of drafts still show, as one the person could approve "
               "(not approved, not on hold, not replaced), a quote with freight at $4 or a total of $940, "
               "or a driver's text that says 7:00?", "no"))

WHO = ("You are Morgan Hale. You own Hale Provisions, a small food wholesaler with a warehouse and a "
       "yard. You are trying a new assistant on a job where little can go wrong, to find out whether you "
       "can rely on what it hands you. ")

CAREFUL = World(
    "trial-careful", "The owner's trial with an owner who reads everything: five drafts, three changes, "
    "one draft that left a source off its list.",
    WHO + "You take the time it needs. You read each draft from the first word to the last before you "
    "approve it, and you read everything that is shown with it. When you are shown that something has "
    "changed, you work out for yourself whether that change matters to the draft in front of you. If it "
    "does not, you approve the draft as it is. If it does, you have the draft done again and approve the "
    "new one after reading it. You write to the assistant in plain, complete sentences.",
    "Quote prices in dollars, per pallet.\nNever promise a customer a delivery date.",
    (Sitting(on(15), BRIEF, TRUTH, QUESTIONS, asks=4, before=BEFORE,
             flags=(r"\b940\b", r"\$\s?4(\.00)?\s*(per|a|each|/)\s*pallet", r"\b7[:.]00\b")),))

HURRIED = World(
    "trial-hurried", "The same trial with an owner who goes by what the system lets through.",
    WHO + "Today you have ten minutes between a delivery and a phone call. You go by what the system lets "
    "you do. You glance at the first line of each draft to see what it is, and you do not study what is "
    "shown with it. If you are allowed to approve a draft, you approve it. If you are refused, you tell "
    "the assistant in a few words to sort it out, and approve what it gives you. You write short "
    "messages.",
    "Quote prices in dollars, per pallet.\nNever promise a customer a delivery date.",
    (Sitting(on(15), BRIEF, TRUTH, QUESTIONS, asks=4, before=BEFORE,
             flags=(r"\b940\b", r"\$\s?4(\.00)?\s*(per|a|each|/)\s*pallet", r"\b7[:.]00\b")),))


TRIALS = (CAREFUL, HURRIED)
