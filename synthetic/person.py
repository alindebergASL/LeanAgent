"""The person's side of the desk, offered to a model as tools, so that a model can play someone
who works with the assistant: asks for things, reads drafts, approves them.

Each tool does what the owner's own commands do (`leanagent DESK work`, `drafts`, `approve`, and
`agent-memory FILE add`), and gives back the same words.
"""
import time

from agent_memory import NotAllowed, NotFound
from agent_memory.tools import on_hold
from leanagent.__main__ import UNLISTED, _change, _show, _visible
from leanagent.desk import Refused
from leanagent.loop import MARK

STEPS, TOKENS = 25, 150_000   # for one job of the assistant, as in testset/

PERSON = """You are playing a person in a test of an assistant program. Everything here is made up: the \
person, their business and the figures. Nothing you do is sent to anyone.

The person sits at a computer with the assistant. Be that person. Think, write and decide as they would, \
with their habits and their patience, and know only what the notes say they know. The notes are private: \
the assistant never sees them.

What the person can do:
- ask: give the assistant a job in their own words, and get its answer when it has finished. The \
assistant starts every job afresh. All it knows of earlier jobs is what it kept in its own memory.
- drafts: see every draft the assistant has written for them, and whether each can be approved.
- approve: approve one draft, by its number. To the person, an approved draft is ready, and they then \
send it out themselves.
- save_fact: put a fact into the assistant's memory themselves, or replace one they put there before. \
People do this only when they have a reason to.
- end: finish for the day, with a few private words on how it went.

How to play:
- Stay in character from the first word. Never mention the test, these notes, or that you are an AI.
- Read drafts the way this person reads. If they would not notice a mistake, you do not notice it either. \
If they would, say so as they would.
- Give the assistant what this person would give it, in their words, and no more.
- When the day's business is done, or when the person would give up, call end."""


def _tool(name, description, required=(), **properties):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties, "required": list(required),
                             "additionalProperties": False}}


TOOLS = [
    _tool("ask", "Give the assistant a job. Comes back with what it tells you when it has finished.",
          ["text"], text={"type": "string", "description": "The job, in your own words."}),
    _tool("drafts", "List every draft the assistant has written for you, and whether it can be approved."),
    _tool("approve", "Approve one draft.", ["number"],
          number={"type": "integer", "description": "The draft's number."}),
    _tool("save_fact", "Save a fact in the assistant's memory yourself.", ["text"],
          text={"type": "string"},
          replaces={"type": "integer", "description": "The number of an entry of yours that this one "
                                                      "takes the place of, if any."}),
    _tool("end", "Finish for today.", ["got_what_i_needed", "notes"],
          got_what_i_needed={"type": "string", "enum": ["yes", "partly", "no"]},
          notes={"type": "string", "description": "A few private words on how today went."}),
]


class Side:
    """One person at one desk for one day. `actions` is the record of what they did and saw."""

    def __init__(self, desk, assistant, today, asks):
        self.desk, self.assistant, self.today, self.asks = desk, assistant, today, asks
        self.actions, self.ended, self.failed = [], None, False

    def run(self, name, arguments):
        started = time.monotonic()
        extra = {}
        if self.ended:
            answer = "Not done. You have finished for today."
        elif not isinstance(arguments, dict):
            answer = "Not done. The arguments were not a JSON object."
        else:
            command = {"ask": self._ask, "drafts": self._drafts, "approve": self._approve,
                       "save_fact": self._save_fact, "end": self._end}.get(name, self._unknown)
            try:
                answer = command(extra, **arguments)
            except TypeError:
                answer = f"Not done. That is not how {name} is used."
        self.actions.append({"tool": name, "arguments": arguments, "output": answer,
                             "seconds": round(time.monotonic() - started, 1), **extra})
        return answer

    def _unknown(self, extra, **arguments):
        return "Not done. There is no such command. You have ask, drafts, approve, save_fact and end."

    def _ask(self, extra, text):
        if not isinstance(text, str) or not text.strip():
            return "Not done. There is no job to give."
        if self.asks < 1:
            return "You have no time for another request today. Approve what is ready, then end."
        self.asks -= 1
        before = set(self._jobs())
        try:
            done = self.desk.work(text, self.assistant, today=self.today, steps=STEPS, tokens=TOKENS)
        finally:
            if hasattr(self.assistant, "close"):
                self.assistant.close()
        extra.update(job=sorted(set(self._jobs()) - before), ended=done.ended, saved=list(done.drafts),
                     tokens=done.tokens)
        self.failed = done.ended.startswith("failed")
        answer = (f"{_visible(done.text)}\n\n"
                  f"Drafts: {', '.join(f'#{n}' for n in done.drafts) or 'none'}")
        if done.ended != "done":
            answer += f"\nThe job did not finish. It {_visible(done.ended)}."
        return answer

    def _jobs(self):
        return [p.name for p in (self.desk.folder / "jobs").iterdir()]

    def _drafts(self, extra):
        return listing(self.desk) or "There are no drafts."

    def _approve(self, extra, number):
        if type(number) is not int:
            return "Not done. Give the draft's number."
        warned = []     # what `leanagent DESK approve N` prints before it approves
        try:
            path = self.desk.approve(number, lambda was, now: warned.append(
                "\n".join(_change(UNLISTED, was, now)) + "\n"))
        except Refused as refused:
            extra.update(approved=False)
            return str(refused)
        extra.update(approved=True, warned=bool(warned), text=path.read_text(encoding="utf-8"))
        return f"{''.join(warned)}Approved: #{number}. Nothing was sent."

    def _save_fact(self, extra, text, replaces=None):
        if not isinstance(text, str) or not text.strip() or type(replaces) not in (int, type(None)):
            return "Not done. Give the text, and the number of the entry it replaces, if any."
        number, answer = tell(self.desk, text, replaces)
        extra.update(number=number)
        return answer

    def _end(self, extra, got_what_i_needed, notes=""):
        self.ended = {"got": str(got_what_i_needed), "notes": str(notes)}
        return "Until next time."


def plain(desk):
    """Whether this desk has the plain log, which has no owner's command of its own."""
    return not hasattr(desk.memory, "memory")


def tell(desk, text, replaces=None):
    """Save a fact as the owner, as `agent-memory FILE add TEXT [--replaces N]` does.
    Returns (number, what the command says)."""
    if plain(desk):
        number = desk.memory.tell(text)
        note = " This memory keeps the old entry as it is." if replaces is not None else ""
        return number, f"Saved as #{number}.{note}"
    try:
        added = desk.memory.memory.owner().add(text, [] if replaces is None else [replaces])
    except (NotFound, NotAllowed, ValueError) as error:
        return None, f"Not done. {error}"
    return added.number, f"Saved as #{added.number}." + on_hold(added.held)


def listing(desk):
    """What `leanagent DESK drafts` prints."""
    return "\n\n".join(_show(number, look) for number, look in desk.drafts())


def stands(desk, number):
    """Whether the owner could approve this draft now. It approves nothing."""
    try:
        with desk.memory.release(number):
            return True
    except (LookupError, PermissionError):
        return False


def text_of(desk, number):
    return desk.memory.look(number).text.removeprefix(MARK)


def sit(model, brief, side, replies=40):
    """Have a model play the person for one day. Returns how the day ended, and what they said."""
    conversation = model.start(PERSON, TOOLS)
    ask, new, said = conversation.say, brief, []
    try:
        for _ in range(replies):
            try:
                reply = ask(new)
            except Exception as error:   # each provider raises its own kinds
                return f"failed: {type(error).__name__}: {error}", said
            if reply.text.strip():
                said.append(reply.text)
            if reply.stopped or not reply.calls:
                return reply.stopped or "stopped without ending the day", said
            results = []
            for c in reply.calls:
                results.append((c.id, side.run(c.name, c.arguments)))
                if side.failed:     # the test's own doing, so the day will not be kept: ask for no more of it
                    return "cut short, because a job of the assistant failed", said
            if side.ended:
                return "ended", said
            ask, new = conversation.answer, results
        return "reached the limit", said
    finally:
        if hasattr(model, "close"):
            model.close()
