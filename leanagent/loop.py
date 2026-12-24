"""The loop. Ask the model, carry out the calls it makes, hand back the results, repeat."""
from dataclasses import dataclass
from importlib.resources import files

from .code import TOOL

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
                                    "Only these can put it on hold. Leave it out if you are not sure."}},
        "required": ["text"],
        "additionalProperties": False}}

# Starts every draft in the memory, so that a later job does not take one for a fact.
# One word, because the memory searches it along with the rest.
MARK = "DRAFT\n"


RESUMED = ("This job was stopped partway and goes on now. Things may have changed since: before you"
           " finish, look again at the files and entries you rely on.")


class NotSaved(Exception):
    """Raised in or by a memory's reply(), which then saved nothing from the reply, and why."""


@dataclass(frozen=True)
class Outcome:
    ended: str     # "done", or why the job stopped early
    text: str      # the model's last words to the owner
    drafts: tuple  # the numbers of the drafts it saved
    tokens: int
    unsaved: tuple = ()  # what it tried to save or take back, and never managed to


def work(job, model, memory, drafts, rules, today, record, steps=40, tokens=300_000, files=None,
         past=None, page="", keeper=None, code=None, programs=()):
    """Do one job.

    `model` starts a conversation (see models.py), `memory` is one job's session (see
    memories.py), `drafts` is the owner's list of drafts, and `record` is called with everything
    that goes to or comes from the model.
    `files` is the folder it may read, if any (see files.py). `past` is what a job that stopped
    partway had done: for each reply (raw, tokens, results), with None for results that were never
    recorded, `page` is the page it began with, and `programs` the entries its programs had come
    across. The limits are for the whole job, so they count what it used before. `keeper` looks
    after the agenda of a meeting, if any (see meeting.py). `code` runs the programs it writes, if
    it may write any (see code.py).
    The rules reach the model from here, in every request. No tool can read or change them.
    """
    if steps < 1:
        raise ValueError("A job needs at least one step.")
    system = "\n\n".join([INSTRUCTIONS, "The owner's rules:\n" + (rules.strip() or "None yet."),
                          memory.instructions, *([files.INSTRUCTIONS] if files else []),
                          *(keeper.instructions if keeper else []),
                          f"Today is {today}.", *([RESUMED] if past is not None else [])])
    tools = [*memory.tools, DRAFT, *(files.TOOLS if files else []), *(keeper.tools if keeper else []),
             *([TOOL] if code else [])]
    # A job that goes on is sent the page it began with, since its past replies were about that.
    if past is not None:
        page = memory.page_again(page)
    else:
        page = "\n\n".join(filter(None, [memory.page(today), memory.programs() if code else ""]))
    record("start" if past is None else "resume", model=model.name, system=system, tools=tools, job=job,
           page=page)
    # With the job and not with the rules: a model wrote what is on it.
    job = f"{page}\n\nThe job:\n{job}" if page else job
    conversation, saved, used, tried = model.start(system, tools), [], 0, {}
    across = set(programs)     # the entries its programs came across

    def call(name, arguments):
        if not isinstance(arguments, dict):
            return "Not done. The arguments were not a JSON object."
        if keeper and name in ("add", "draft", "agenda"):
            try:
                name, arguments = keeper.before(name, arguments)
            except ValueError as error:
                return f"Not done. {error}"
        text, replaces, uses = map(arguments.get, ("text", "replaces", "uses"))
        if name == "add" and (str(text).startswith(MARK) or _any_in(replaces, drafts)):
            return "Not done. That is a draft. Use draft to redo it, not add."
        if files and name == "add" and files.owns(replaces):
            return ("Not done. That is one of the owner's files, and only the owner can change it."
                    " Save what you want to say about it without replaces.")
        if files and name in ("files", "read"):
            return files.run(name, arguments, lambda n: memory.run("open", {"number": n}))
        if code and name == "code":
            answer, found = code.run(arguments, memory)
            across.update(found)
            return answer
        if name != "draft":
            return memory.run(name, arguments)
        if (arguments.keys() - {"text", "replaces", "uses"} or not isinstance(text, str)
                or type(replaces) not in (int, type(None)) or type(uses) not in (list, type(None))
                or any(type(n) is not int for n in uses or ())):
            return ("Not done. A draft takes text, the number of the draft it replaces, if any,"
                    " and a list of the numbers of the entries it uses.")
        if replaces is not None and replaces not in drafts:
            return f"Not done. #{replaces} is not a draft. Use add to replace a note."
        if not (text := text.removeprefix(MARK)).strip():
            return "Not done. There is no text to save."
        number, answer = memory.draft(MARK + text, replaces, uses)
        if number is not None:
            fresh.append(number)
        return answer

    ask, new, pending, seen, step = conversation.say, job, None, [], 0
    for raw, spent, results in past or ():
        reply = conversation.recall(new, raw)
        used += spent
        if results is None:     # its calls may or may not have been carried out
            pending = reply
            break
        _note(tried, reply.calls, results)
        seen += [(c.name, answer) for c, (_, answer) in zip(reply.calls, results, strict=True)]
        ask, new, step = conversation.answer, results, step + 1
    if past:
        memory.remember(seen, across)
    if not pending and (step >= steps or used >= tokens):
        raise ValueError(f"The job has already used {step} steps and {used:,} tokens. Allow it more.")
    for step in range(step + 1, max(steps, step + 1) + 1):
        if pending:             # doing these calls again saves nothing twice within one job
            reply, pending = pending, None
        else:
            try:
                reply = ask(new)
            except Exception as error:   # each provider raises its own kinds
                ended = f"failed: {type(error).__name__}: {error}"
                text = ""
                break
            used += reply.tokens
            record("reply", raw=reply.raw, tokens=reply.tokens)
        text = reply.text
        if reply.stopped or not reply.calls:
            ended = reply.stopped or "done"
            break
        # Every call gets an answer, even at a limit, so that nothing asked for is lost.
        fresh, notes, results = [], {}, [(c.id, "") for c in reply.calls]
        try:
            memory.rely([(c.name, c.arguments) for c in reply.calls])
            with memory.reply():
                if files:
                    files.refresh()
                for at, c in enumerate(reply.calls):
                    before = len(fresh)
                    results[at] = (c.id, call(c.name, c.arguments))
                    if c.name == "draft" and len(fresh) > before:
                        notes[fresh[-1]] = at
                for number, at in notes.items():    # only now, since a later call can change more
                    results[at] = (results[at][0], results[at][1] + memory.missed(number))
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
            for number in dict.fromkeys(fresh):     # only now is it certain that they were saved
                if number not in saved:
                    drafts.add(number)
                    saved.append(number)
        _note(tried, reply.calls, results)
        record("results", results=results, **({"programs": sorted(across)} if across else {}))
        if step >= steps or used >= tokens:
            ended = "reached the step limit" if step >= steps else "reached the token limit"
            break
        ask, new = conversation.answer, results
    unsaved = tuple(what for what, managed in tried.items() if not managed)
    record("end", ended=ended, tokens=used, unsaved=unsaved)
    return Outcome(ended, text, tuple(saved), used, unsaved)


def _note(tried, calls, results):
    """Whether each thing the model tried to save or take back was managed, in this reply or before."""
    for c, (_, answer) in zip(calls, results):
        if what := _change_asked(c):
            tried[what] = tried.get(what) or not answer.startswith("Not done")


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
