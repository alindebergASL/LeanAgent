"""The loop. Ask the model, carry out the calls it makes, hand back the results, repeat."""
from dataclasses import dataclass
from importlib.resources import files

INSTRUCTIONS = files(__package__).joinpath("instructions.txt").read_text(encoding="utf-8").strip()

DRAFT = {
    "name": "draft",
    "description": "Save a finished piece of work for the owner to read. It is not sent to anyone.",
    "input_schema": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "The whole draft."},
            "replaces": {"type": "integer",
                         "description": "The number of the earlier draft this one replaces, if any."}},
        "required": ["text"],
        "additionalProperties": False}}


@dataclass(frozen=True)
class Outcome:
    ended: str     # "done", or why the job stopped early
    text: str      # the model's last words to the owner
    drafts: tuple  # the numbers of the drafts it saved
    tokens: int


def work(job, model, memory, rules, today, record, steps=40, tokens=300_000):
    """Do one job.

    `model` starts a conversation (see models.py), `memory` is one job's session (see
    memories.py), and `record` is called with everything that goes to or comes from the model.
    The rules reach the model from here, in every request. No tool can read or change them.
    """
    if steps < 1:
        raise ValueError("A job needs at least one step.")
    system = "\n\n".join([INSTRUCTIONS, "The owner's rules:\n" + (rules.strip() or "None yet."),
                          memory.instructions, f"Today is {today}."])
    tools = [*memory.tools, DRAFT]
    record("start", model=model.name, system=system, tools=tools, job=job)
    conversation, drafts, used = model.start(system, tools), [], 0

    def call(name, arguments):
        if not isinstance(arguments, dict):
            return "Not done. The arguments were not a JSON object."
        if name != "draft":
            return memory.run(name, arguments)
        text, replaces = arguments.get("text"), arguments.get("replaces")
        if (arguments.keys() - {"text", "replaces"} or not isinstance(text, str)
                or type(replaces) not in (int, type(None))):
            return "Not done. A draft takes text and, if it replaces one, that draft's number."
        number, answer = memory.draft(text, replaces)
        if number is not None:
            record("draft", number=number)
            if number not in drafts:
                drafts.append(number)
        return answer

    reply = conversation.say(job)
    for step in range(1, steps + 1):
        used += reply.tokens
        record("reply", raw=reply.raw, tokens=reply.tokens)
        if reply.stopped or not reply.calls:
            ended = reply.stopped or "done"
            break
        # Every call gets an answer, even at a limit, so that nothing asked for is lost.
        results = [(c.id, call(c.name, c.arguments)) for c in reply.calls]
        record("results", results=results)
        if step == steps or used >= tokens:
            ended = "reached the step limit" if step == steps else "reached the token limit"
            break
        reply = conversation.answer(results)
    record("end", ended=ended, tokens=used)
    return Outcome(ended, reply.text, tuple(drafts), used)
