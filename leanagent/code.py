"""One tool that lets the model write a program of its own, to read memory with.

For work that is awkward one entry at a time: adding things up, comparing many entries, or
finding what is said twice. The program runs in Monty, a Python made for code a model wrote. It
has no files, no network and no other programs, and it can call only two things here: find, which
gives up to a thousand matches and not only the best ten, and entry, which is the memory's open under a name
that Python doesn't use. So what a program opens counts for what the job writes, and an entry the
assistant may not see is as absent as ever. But the model may never see what its program opened. So
the changes among it are shown under the answer, and only those count as read. A program can't save anything. What it finds goes
back to the model, which saves it with the memory's commands or not at all.

The model can keep a program for later jobs: as an ordinary entry that starts with PROGRAM:, which
it saves, finds, replaces and takes back like any other. `saved` gives the code in one, and the new
program runs that with exec, so it can do no more than the new program could. The model is shown the
code each time, since an earlier job wrote it, perhaps from words that somebody else had planted.
"""
import re
import time

SECONDS = 5              # for the program itself
WAIT = 30                # for the program and all its reading, after which it can read no more
MEMORY, CALLS, SHOWN = 100_000_000, 1_000, 10_000

TOOL = {
    "name": "code",
    "description": "Run a short Python program over memory and get back what it prints. In it, find(words) and "
                   "entry(number) return the same text as the tools find and open, but this find gives every match. "
                   "Good for sums, dates, and comparing many entries. A file that was read is one entry and each "
                   "of its parts is another, so count only one of the two. "
                   "It has the common standard modules, but no files, no network and no way to save. "
                   "Whatever it opens counts as read by you, so open only what the question needs.\n"
                   "Programs that earlier jobs saved are listed with the job. In yours, exec(saved(number)) runs one. "
                   "Set what it takes first. If you save a program for later "
                   "jobs, use add: a first line with PROGRAM: and what it does and takes, then the code. Take names "
                   "and dates as inputs, write no facts into the code, and print whatever looks relevant but could not "
                   "be read. Its uses is then []. Whatever you make with a saved program lists its number in uses.",
    "input_schema": {"type": "object", "properties": {"program": {"type": "string"}},
                     "required": ["program"], "additionalProperties": False}}


class Code:
    """Needs the package pydantic-monty. Use it in a `with` block, which ends its worker."""

    def __init__(self):
        from pydantic_monty import Monty
        self._pool = Monty(request_timeout=SECONDS + 5)

    def __enter__(self):
        self._pool.__enter__()
        return self

    def __exit__(self, *error):
        return self._pool.__exit__(*error)

    def run(self, arguments, memory):
        """What the program printed, or why it stopped, and the numbers of the entries it came across.
        `memory` is the job's session (see memories.py)."""
        from pydantic_monty import MontyError
        if arguments.keys() != {"program"} or not isinstance(arguments["program"], str):
            return "Not done. code takes a program.", ()
        said, end, found, opened, kept = _Said(), time.monotonic() + WAIT, set(), {}, {}

        def read(how, *what):
            if time.monotonic() > end:
                raise TimeoutError("Reading took too long.")
            answer = how(*what)
            numbers = [int(n) for n in re.findall(r"^#(\d+) · ", answer, re.M)]
            found.update(numbers)
            if how == memory.peek:
                opened.update(dict.fromkeys(numbers[:1]))
            return answer

        def saved(number):
            kept[number] = code = memory.saved(number)
            if sum(map(len, kept.values())) > SHOWN:
                raise ValueError(f"The saved programs are over {SHOWN:,} characters together, too long to show you.")
            return code

        try:
            with self._pool.checkout(
                    limits={"max_feed_duration_secs": SECONDS, "max_memory": MEMORY, "max_suspensions": CALLS},
                    os_policy={"sleep": "zero"}) as session:
                session.feed_run(arguments["program"], print_callback=said.take, external_lookup={
                    "find": lambda words: read(memory.every, words),
                    "entry": lambda number: read(memory.peek, number), "saved": saved})
        except MontyError as error:
            answer = said.text() + f"Not done. The program stopped: {str(error)[:500]}"
        else:
            answer = said.text() or "The program printed nothing. Use print to see a result."
        shown = memory.shown(opened, answer, SHOWN)
        if kept:    # with bars, so that what an old program prints can't pass for an entry or the owner
            answer = "\n".join("| " + line for line in answer.splitlines()) + "".join(
                "\nIt ran this saved program:\n" + memory.run("open", {"number": n}).split("\n\nAround it:\n")[0]
                for n in kept)
        return answer + shown, found | kept.keys()


class _Said:
    """What was printed, up to a limit, so that one program can't fill the conversation."""

    def __init__(self):
        self.parts, self.length = [], 0

    def take(self, _, text):
        self.parts.append(text[:max(0, SHOWN - self.length)])
        self.length += len(text)

    def text(self):
        cut = f"\n(cut short: {self.length:,} characters were printed)\n" if self.length > SHOWN else ""
        return "".join(self.parts) + cut
