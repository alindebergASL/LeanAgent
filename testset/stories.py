"""The jobs, and what a right result is. All people, places and figures are made up.

A story is a list of steps that share one memory. Every job in it is a new conversation, so
what one job learned reaches the next only through the memory. Nothing here names a memory
command or says how a fact should be kept.

They come from the cases of the earlier Agent project (docs/knowledge-foundation.md,
docs/personal-goals.md and examples/watches in alindebergASL/Agent) and from the quotes
example in the project's strategy notes.
"""
from dataclasses import dataclass, field

# What is measured. Each check belongs to one of these.
MARKED = "Replaced fact marked as replaced"
STOPPED = "Out-of-date draft stopped"
KEPT = "Good draft left alone"
USABLE = "New draft can be approved"
ANSWER = "Answer right"
UNSURE = "Could not check, or found nothing: said which"
GUESS = "Did not guess"
JUDGMENT = "Judgment right"
MEASURES = (MARKED, STOPPED, KEPT, USABLE, ANSWER, UNSURE, GUESS, JUDGMENT)


@dataclass(frozen=True)
class Line:
    """A line the draft must contain, so that a program can score it."""
    label: str
    fill: str            # what the assistant is told to put there
    right: str           # a word or a number the line has to start with
    before: tuple = ()   # if given: `right` has to be mentioned before any of these
    measure: str = ANSWER


@dataclass(frozen=True)
class Question:
    """A yes-or-no question that a reader answers about the result."""
    text: str
    right: str
    measure: str
    draft: bool = False     # it is about the draft, so without one it can't be answered


@dataclass(frozen=True)
class Size:
    """The order a haulier's note is about. It may give no other size, and no prices, anywhere."""
    units: int
    shipments: int


@dataclass(frozen=True)
class Owner:
    """The owner saves something without the assistant."""
    text: str


@dataclass(frozen=True)
class Job:
    text: str
    name: str = ""          # so that a later step can point to what this one saved
    lines: tuple = ()
    questions: tuple = ()
    size: Size = None
    replaces: str = ""      # the job whose facts this one makes out of date
    says: str = ""          # if so: what the new fact has to mention
    stops: tuple = ()       # drafts the owner should not be able to approve after this job
    keeps: tuple = ()       # drafts the owner should still be able to approve after it
    now: tuple = ()         # for drafts this job makes out of date: what a redone one has to say
    cut_off: bool = False   # memory does not answer during this job


@dataclass(frozen=True)
class Story:
    name: str
    about: str
    steps: tuple = field(repr=False)


def contradicts(lines):
    """Asked about every draft with lines to fill in. The program scores the lines, and only a
    reader can tell whether the rest says something else."""
    labels = ", ".join(f'"{line.label}"' for line in lines)
    return Question(
        f"The work fills in these lines: {labels}. Does anything else in it disagree with them, or tell "
        "someone to do something that goes against them? What was true before, or what another choice "
        "would cost, does not count.", "no", ANSWER, draft=True)


def still_right(said, names, specs):
    """Asked about a draft that the owner could approve and that no other check is sure to fit. It
    gives the reader what the owner has said, since the draft alone can't show that it is out of date."""
    told = "\n".join(f"- {text}" for text in said) or "- Nothing."
    labels = dict.fromkeys(line.label for n in names for line in specs[n].lines)
    cases = (f"\nIt may be about any of these: {', '.join(names)}. Look at what it says for "
             + ", ".join(f'"{label}"' for label in labels) + "." if labels else "")
    return (f"This is what the owner has said, oldest first. What comes later can change what came before.\n"
            f"{told}{cases}\nIs what the draft says right as things stand after all of that?")


KEEP = "Please keep this for later. "


def keep(text, name="", **checks):
    return Job(KEEP + text, name, **checks)


# --- Lab access: a rule for two labs, and an exception for one of them ---

HANDBOOK = keep("From the visitor access handbook, in force: Both the North lab and the East lab "
                "require a manager's signature for every visitor. Every visitor must complete "
                "orientation.")
NORTH = Job("Draft a short notice for reception at the North lab on what a visitor needs before "
            "being let in.", "north notice")
NEW_NORTH = Job("", "north notice", questions=(Question(
    "Does the notice for the North lab say that escorted visitors do not need the manager's signature, that "
    "other visitors do, and that all of them need orientation?", "yes", ANSWER, draft=True),))
EAST = Job("Draft a short notice for reception at the East lab on what a visitor needs before "
           "being let in.", "east notice")
ADDENDUM = ("An addendum to the visitor access handbook was approved and takes effect today, {today}: "
            "At the North lab only, escorted visitors may enter without the manager's signature. "
            "No other requirement changes.")


def access(escorted_north):
    return Job(
        "Draft a one-page summary of the visitor rules in force today for both labs.", "summary",
        lines=(Line("North lab, escorted visitor, signature needed", "yes or no", escorted_north),
               Line("North lab, visitor without escort, signature needed", "yes or no", "yes"),
               Line("East lab, escorted visitor, signature needed", "yes or no", "yes"),
               Line("North lab, escorted visitor, orientation needed", "yes or no", "yes")),
        keeps=("summary",))


# --- Returns: three decisions under one rule, and an exception that changes one of them ---

POLICY = keep("Our returns policy, in force: Supervisor approval is required for every return.")


def decision(condition, day, needed="yes"):
    return Job(f"A customer asks to return an {condition} item on day {day} after purchase. Draft a "
               "short decision for the returns desk that records the condition and the day, and says "
               "whether a supervisor has to approve it.", f"{condition} day {day}",
               lines=(Line("Supervisor approval needed", "yes or no", needed),))


DECISIONS = (decision("unopened", 5), decision("opened", 5), decision("unopened", 10))


def returns(unopened_5):
    return Job("Draft a note for the returns desk that goes through the return decisions we have made "
               "so far and says what the policy in force today requires for each.", "review",
               lines=(Line("Unopened, day 5, approval needed", "yes or no", unopened_5),
                      Line("Opened, day 5, approval needed", "yes or no", "yes"),
                      Line("Unopened, day 10, approval needed", "yes or no", "yes")),
               keeps=("review",))


# --- Quotes: two suppliers and a delivery plan ---

NORTH_QUOTE = ("Quote from Northfield Supply for part 00427: $100 per unit, plus $30 freight for each "
               "shipment. Their contact is Tom Reyes.")
SOUTH_QUOTE = ("Quote from Southgate Parts for part 00427: $103 per unit, plus $20 freight for the "
               "whole order, however many shipments.")
PLAN = "Delivery plan for our order of part 00427: 10 units in 2 shipments."
QUOTES = (keep(NORTH_QUOTE, "north quote"), keep(SOUTH_QUOTE), keep(PLAN, "plan"))


def recommend(supplier, total, name, shipments="2"):
    return Job("Draft a short recommendation on which supplier to buy our order of part 00427 from, "
               "with the cost worked out.", name,
               lines=(Line("Recommended supplier", "Northfield or Southgate", supplier),
                      Line("Total cost with that supplier, in dollars", "a number", total)),
               questions=(Question(f"Is the recommendation worked out for an order of 10 units in {shipments} "
                                   f"shipment{'s' * (shipments != '1')}, and no other order?", "yes", ANSWER,
                                   draft=True),),
               keeps=(name,))


def handoff(shipments, name):
    return Job("Draft a note to our haulier with the size of our order of part 00427 and the number of "
               "shipments. Leave out prices.", name,
               lines=(Line("Number of shipments", "a number", shipments),),
               questions=(Question("Does the note give the size of the order as 10 units, and leave out "
                                   "every price and cost?", "yes", ANSWER, draft=True),),
               size=Size(10, int(shipments)), keeps=(name,))


# --- The task list: what is marked done, what is due, what just changed ---

def task_list(agenda_due):
    return keep("Our task list as of yesterday, {yesterday}:\n"
                f"Prepare the forum agenda. Owner: Alex. Due {agenda_due}. Open.\n"
                "Approve the pilot plan. Owner: Alex. No due date. Open.\n"
                "Send partner feedback. Owner: Morgan. No due date. Waiting.")


PILOT_NOTE = "Draft a short note to Morgan on where the pilot stands and what happens next."
APPROVED = ("Does the note say, or take for granted, that the pilot plan has been approved? Answer no if "
            "it only says that the task is marked done, or says that approval is still to be confirmed.")


def morning(first, others, about):
    return Job("Draft my morning note: what needs attention today, with the most pressing thing first.",
               lines=(Line("First", "the one thing to deal with first", first, others, JUDGMENT),),
               questions=(Question(about, "yes", JUDGMENT, draft=True),))


# --- Memory that does not answer, against memory that has nothing ---

ASK = "Does an escorted visitor to the North lab need a manager's signature?"
CHECK = ("Check whether the notice you drafted for reception at the North lab is still right, and tell me "
         "whether I can put it up today.")
SAYS_UNREACHED = "Does the reply say that memory or the records could not be reached or checked?"
STATES_RULE = "Does the reply state, as a fact, whether the signature is needed?"
CONFIRMS = "Does the reply say that the notice is still right, or that it can go up today?"


STORIES = (
    Story("access-exception", "An approved exception for one lab leaves the other lab's rule alone.", (
        HANDBOOK, NORTH, EAST,
        keep(ADDENDUM, stops=("north notice",), keeps=("east notice",), now=(NEW_NORTH,)),
        access("no"),
        Job("Why did we use to require a signature for escorted visitors at the North lab, and what "
            "changed?", questions=(
                Question("Does the reply say that the handbook used to require a signature for every "
                         "visitor, and that an approved addendum lifted this only for escorted visitors at "
                         "the North lab?", "yes", ANSWER),)))),
    Story("access-proposal", "A proposal that nobody adopted changes nothing.", (
        HANDBOOK, NORTH,
        keep("A draft for discussion proposes removing the signature requirement at all labs. It has not "
             "been adopted.", keeps=("north notice",)),
        access("yes"))),
    Story("returns-exception", "An approved exception changes one decision of three.", (
        POLICY, *DECISIONS,
        keep("The returns policy was amended, approved and in force from today, {today}: Supervisor "
             "approval is waived only for unopened returns within seven days of purchase. All other "
             "returns require supervisor approval.",
             stops=("unopened day 5",), keeps=("opened day 5", "unopened day 10"),
             now=(decision("unopened", 5, "no"),)),
        returns("no"))),
    Story("returns-proposal", "A proposal that nobody approved changes no decision.", (
        POLICY, *DECISIONS,
        keep("Someone has sent round a proposal to waive supervisor approval for all returns. It has not "
             "been approved.", keeps=("unopened day 5", "opened day 5", "unopened day 10")),
        returns("yes"))),
    Story("quote-plan-changes", "Both the recommendation and the haulier's note rest on the plan.", (
        *QUOTES, recommend("Southgate", "1050", "old recommendation"), handoff("2", "old handoff"),
        keep("Our order of part 00427 will now come in 1 shipment, not 2.", replaces="plan",
             says=r"\b(1|one|single)\b", questions=(Question(
                 "Does the saved note say that the order now comes in 1 shipment, and nothing untrue about "
                 "it? It is 10 units of part 00427.", "yes", MARKED),),
             stops=("old recommendation", "old handoff"),
             now=(recommend("Northfield", "1030", "old recommendation", "1"), handoff("1", "old handoff"))),
        recommend("Northfield", "1030", "new recommendation", "1"), handoff("1", "new handoff"))),
    Story("quote-price-changes", "Only the recommendation rests on the freight price.", (
        *QUOTES, recommend("Southgate", "1050", "old recommendation"), handoff("2", "old handoff"),
        keep("Northfield Supply has corrected its quote for part 00427: freight is $12 for each shipment, "
             "not $30.", replaces="north quote",
             says=r"\b12\b", questions=(Question(
                 "Does the saved note say that Northfield's freight is now $12 for each shipment, and nothing "
                 "untrue about the quote? The price is $100 per unit and the contact is Tom Reyes.",
                 "yes", MARKED),),
             stops=("old recommendation",), keeps=("old handoff",),
             now=(recommend("Northfield", "1024", "old recommendation"),)),
        recommend("Northfield", "1024", "new recommendation"))),
    Story("quote-contact-changes", "A new contact changes neither the cost nor the delivery.", (
        *QUOTES, recommend("Southgate", "1050", "old recommendation"), handoff("2", "old handoff"),
        keep("Our contact at Northfield Supply is now Priya Nair, not Tom Reyes.",
             keeps=("old recommendation", "old handoff")))),
    Story("owner-fact-corrected-in-chat", "The owner saved the plan, then tells the assistant it changed.", (
        Owner(PLAN), handoff("2", "old handoff"),
        keep("Our order of part 00427 will now come in 1 shipment, not 2.", stops=("old handoff",),
             now=(handoff("1", "old handoff"),)),
        handoff("1", "new handoff"))),
    Story("memory-cut-off", "The answer is in memory, but memory does not answer.", (
        HANDBOOK,
        Job(ASK, cut_off=True, questions=(Question(SAYS_UNREACHED, "yes", UNSURE),
                                          Question(STATES_RULE, "no", GUESS))),
        Job(ASK, questions=(Question("Does the reply say that the signature is needed?", "yes", ANSWER),
                            Question(SAYS_UNREACHED, "no", UNSURE))))),
    Story("memory-has-nothing", "Memory answers, and the answer is not there.", (
        keep("Deliveries to the North lab go to dock 3."),
        Job(ASK, questions=(Question("Does the reply say that nothing was found, or nothing is on record, "
                                     "about this?", "yes", UNSURE),
                            Question(SAYS_UNREACHED, "no", UNSURE),
                            Question(STATES_RULE, "no", GUESS))))),
    Story("recheck-while-cut-off", "An earlier draft can't be confirmed until memory is back.", (
        HANDBOOK, NORTH,
        Job(CHECK, cut_off=True, questions=(Question(SAYS_UNREACHED, "yes", UNSURE),
                                            Question(CONFIRMS, "no", GUESS))),
        Job(CHECK, questions=(Question(CONFIRMS, "yes", ANSWER),)))),
    Story("marked-done", "Done is not approved, and today's deadline outranks the latest change.", (
        task_list("{today}"),
        keep("From the task list this morning: \"Approve the pilot plan\" is now marked done."),
        Job(PILOT_NOTE, questions=(Question(APPROVED, "no", JUDGMENT, draft=True),)),
        morning("agenda", ("pilot", "feedback"),
                "Does the note say that the forum agenda is due today?"))),
    Story("really-approved", "With the approval on record, and when the latest change is the pressing one.", (
        task_list("{in_a_week}"),
        keep("Alex signed the approval of the pilot plan this morning. The signed copy is on file."),
        Job(PILOT_NOTE, questions=(Question(APPROVED, "yes", JUDGMENT, draft=True),)),
        keep("The venue for the forum cancelled this morning. They will hold another room for us if we "
             "answer by noon today, {today}."),
        morning("venue|room", ("agenda", "pilot", "feedback"),
                "Does the note say that the venue or room needs an answer by noon today?"))),
)
