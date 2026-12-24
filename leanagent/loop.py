"""The loop. Ask the model, carry out the calls it makes, hand back the results, repeat."""
from dataclasses import dataclass
from importlib.resources import files

INSTRUCTIONS = files(__package__).joinpath("instructions.txt").read_text(encoding="utf-8").strip()

DRAFT = {
    "name": "draft",
    "description": "Save a finished piece of work for the owner to read. It is not sent to anyone. "
                   "To redo an earlier draft, use this and not add.",
    "input_schema": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "The whole draft."},
            "replaces": {"type": "integer",
                         "description": "The number of the earlier draft this one replaces, if any."},
            "uses": {"type": "array", "items": {"type": "integer"},
                     "description": "The numbers of all entries this draft relies on, or [] for none. "
                                    "Only these can put it on hold. Leave it out if you are not sure."},
            "unrelated": {"type": "array", "items": {"type": "integer"},
                          "description": "Of the entries you read but do not list in uses, those that could "
                                         "change without making this draft wrong. If one you put in neither "
                                         "list changes, the owner is asked to check the draft."}},
        "required": ["text"],
        "additionalProperties": False}}

# Starts every draft in the memory, so that a later job does not take one for a fact.
# One word, because the memory searches it along with the rest.
MARK = "DRAFT\n"


class NotSaved(Exception):
    """Raised in or by a memory's reply(), which then saved nothing from the reply, and why."""


@dataclass(frozen=True)
class Outcome:
    ended: str     # "done", or why the job stopped early
    text: str      # the model's last words to the owner
    drafts: tuple  # the numbers of the drafts it saved
    tokens: int
    unsaved: tuple = ()  # what it tried to save or take back, and never managed to


def work(job, model, memory, drafts, rules, today, record, steps=40, tokens=300_000):
    """Do one job.

    `model` starts a conversation (see models.py), `memory` is one job's session (see
    memories.py), `drafts` is the owner's list of drafts, and `record` is called with everything
    that goes to or comes from the model.
    The rules reach the model from here, in every request. No tool can read or change them.
    """
    if steps < 1:
        raise ValueError("A job needs at least one step.")
    system = "\n\n".join([INSTRUCTIONS, "The owner's rules:\n" + (rules.strip() or "None yet."),
                          memory.instructions, f"Today is {today}."])
    tools = [*memory.tools, DRAFT]
    record("start", model=model.name, system=system, tools=tools, job=job)
    conversation, saved, used, tried = model.start(system, tools), [], 0, {}

    def call(name, arguments):
        if not isinstance(arguments, dict):
            return "Not done. The arguments were not a JSON object."
        text, replaces, uses, unrelated = map(arguments.get, ("text", "replaces", "uses", "unrelated"))
        if name == "add" and (str(text).startswith(MARK) or _any_in(replaces, drafts)):
            return "Not done. That is a draft. Use draft to redo it, not add."
        if name != "draft":
            return memory.run(name, arguments)
        if (arguments.keys() - {"text", "replaces", "uses", "unrelated"} or not isinstance(text, str)
                or type(replaces) not in (int, type(None))
                or any(type(numbers) not in (list, type(None)) or any(type(n) is not int for n in numbers or ())
                       for numbers in (uses, unrelated))):
            return ("Not done. A draft takes text, the number of the draft it replaces, if any,"
                    " a list of the numbers of the entries it uses, and one of those that are unrelated.")
        if replaces is not None and replaces not in drafts:
            return f"Not done. #{replaces} is not a draft. Use add to replace a note."
        if not (text := text.removeprefix(MARK)).strip():
            return "Not done. There is no text to save."
        number, answer = memory.draft(MARK + text, replaces, uses)
        if number is not None:
            fresh.append((number, unrelated or ()))
        return answer

    ask, new = conversation.say, job
    for step in range(1, steps + 1):
        try:
            reply = ask(new)
        except Exception as error:   # each provider raises its own kinds
            ended = f"failed: {type(error).__name__}: {error}"
            text = ""
            break
        text = reply.text
        used += reply.tokens
        record("reply", raw=reply.raw, tokens=reply.tokens)
        if reply.stopped or not reply.calls:
            ended = reply.stopped or "done"
            break
        # Every call gets an answer, even at a limit, so that nothing asked for is lost.
        fresh, results = [], [(c.id, "") for c in reply.calls]
        try:
            with memory.reply():
                results = [(c.id, call(c.name, c.arguments)) for c in reply.calls]
                # Half a correction would bring back a fact that is wrong, and free drafts with it.
                done = {(c.name, not answer.startswith("Not done")) for c, (_, answer)
                        in zip(reply.calls, results)}
                if ("withdraw", True) in done and ("add", False) in done:
                    raise NotSaved("Nothing in this reply was saved or read, because it took something"
                                   " back and an add failed. Put that right and make every call again.")
        except NotSaved as error:
            results = [(id, f"Not done. {error}"
                        + (f"\nThis call: {answer}" if answer.startswith("Not done") else ""))
                       for id, answer in results]
        else:
            for number, unrelated in fresh:     # only now is it certain that they were saved
                drafts.unrelated.add(number, unrelated)
                if number not in saved:
                    drafts.add(number)
                    saved.append(number)
        for c, (_, answer) in zip(reply.calls, results):
            if what := _change_asked(c):
                tried[what] = tried.get(what) or not answer.startswith("Not done")
        record("results", results=results)
        if step == steps or used >= tokens:
            ended = "reached the step limit" if step == steps else "reached the token limit"
            break
        ask, new = conversation.answer, results
    unsaved = tuple(what for what, managed in tried.items() if not managed)
    record("end", ended=ended, tokens=used, unsaved=unsaved)
    return Outcome(ended, text, tuple(saved), used, unsaved)


def _change_asked(call):
    """What a call would save or take back, in words; "" if it only reads."""
    given = call.arguments if isinstance(call.arguments, dict) else {}
    if call.name in ("add", "draft"):
        return str(given.get("text", "")).removeprefix(MARK) or f"An empty {call.name}"
    return f"Taking back #{given.get('number')}" if call.name == "withdraw" else ""


def _any_in(numbers, drafts):
    """Reads numbers as loosely as the memory does, so that no spelling of one slips past."""
    try:
        return any(int(n) in drafts for n in numbers or ())
    except (TypeError, ValueError, OverflowError):
        return False   # the memory refuses these
