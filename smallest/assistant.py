"""An assistant with one tool: the model writes a program, and the program does the work.

The model decides what to look up, what to save, which pages to keep and what to tell the owner.
The code here keeps only what the model must not be able to get wrong: what counts as read, what a
piece of work rests on, whether the files are still as quoted, the owner's approval, and the
owner's own lines, which the model is never shown.
"""
import difflib
import json
import os
import re
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import agent_memory
from agent_memory.tools import on_hold, show
from pydantic_monty import Monty, MontyError

WHO, FILES = "leanagent", "files"           # who saves what in the memory
DRAFT, PAGE, FILE, LINE, GONE = "DRAFT\n", "PAGE ", "FILE ", "LINE OF ", "GONE FROM "
SECONDS, WAIT, CALLS, SHOWN = 5, 10, 1_000, 20_000   # for one program: its own time, that of all it calls, calls, characters printed
LISTED = 20                                 # waiting drafts a job begins with, besides those on hold
YOURS = "---- Yours from here on. The assistant never sees it, and never changes it. ----"
INSTRUCTIONS = Path(__file__).with_name("instructions.txt").read_text(encoding="utf-8").strip()
TOOL = {
    "name": "run",
    "description": """Run a Python program and get back what it prints. It is all or nothing: if it stops with an error, nothing it saved is kept. No imports beyond the common standard modules, no network. It can call:
find(words): cards of matching entries, best first. find(words, 1000) gives more.
entry(number): one entry in full.
save(text, uses, replaces=[]): save a fact. uses are the numbers of what it is based on, [] for nothing. Gives its number, as do the next three.
draft(text, uses, replaces=None): work for somebody else. In uses, every fact it relies on, and only those: they alone can put it on hold.
page(name, text, uses): the whole of a page, in place of the last one. Its uses add to what it already rests on.
line(name, words): the one line of a file with these words in it, as an entry to use. The program watches that line.
withdraw(number, why): take back an entry of yours.
files(): the names of the owner's files, as a list.
read(name): one file as it is now. Its number stands for the whole file, so prefer line for a single fact.""",
    "input_schema": {"type": "object", "properties": {"program": {"type": "string"}},
                     "required": ["program"], "additionalProperties": False}}


class Refused(Exception):
    """Not done, and why."""


class Desk:
    """One folder: the owner's rules, the memory, the pages, the approved drafts and a record of each job."""

    def __init__(self, folder, files=None):
        self.folder = Path(folder)
        if not self.folder.exists():
            if files and (Path(files).resolve() in (here := self.folder.resolve(), *here.parents) or here in Path(files).resolve().parents):
                raise ValueError("The files and the desk have to be apart, or the assistant could read your own lines.")
            self.folder.mkdir(mode=0o700, parents=True)
            for name in ("jobs", "pages", "approved"):
                (self.folder / name).mkdir()
            (self.folder / "rules.txt").touch()
            self._put("desk.json", json.dumps({"files": files and str(Path(files).resolve()), "seen": None, "cut": {}}))
        self.state = json.loads((self.folder / "desk.json").read_text(encoding="utf-8"))
        self.memory = agent_memory.Memory(self.folder / "memory.db", create=True)
        self.owner = self.memory.owner()         # tell it things with owner.add(text), and settle owner.questions()
        self.owner.allow(WHO)
        self.owner.allow(FILES)

    def _put(self, name, text):
        part = self.folder / (name + ".part")
        part.write_text(text, encoding="utf-8")
        part.replace(self.folder / name)

    def _keep(self, **changes):
        self.state.update(changes)
        self._put("desk.json", json.dumps(self.state))

    # The owner's files. Each file and line the assistant used is an entry, saved by FILES.

    def names(self):
        if not self.state["files"]:
            return []
        top, found = Path(self.state["files"]), []
        for folder, inside, files in os.walk(top, onerror=_fail):
            inside[:] = [d for d in inside if not d.startswith(".")]
            found += [p.relative_to(top).as_posix() for f in files
                      if not (p := Path(folder, f)).is_symlink() and p.is_file() and not f.startswith(".")]
        if not found and self.state["seen"]:
            raise FileNotFoundError(f"The folder with your files is suddenly empty: {top}")
        return sorted(n for n in found if n.isprintable())

    def text(self, name):
        if name not in self.names():
            raise Refused(f"There is no file {name!r}. Use a name exactly as files() gives it.")
        try:
            return Path(self.state["files"], name).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return "(This is not plain text, so it can't be read.)"

    def kept(self, mark, who=WHO):
        """What stands of the entries that start with this mark, oldest first."""
        cards = [c for c in self.owner.find(mark, count=10**9) if c.author == who and c.state in ("current", "on hold")]
        entries = [self.owner.open(c.number)[0] for c in cards]
        # By place in the log: numbers are random, and many entries have the same date.
        place = {n: i for i, n in enumerate(self.memory._ids("select number from entry where author = ? order by id", who))}
        return sorted((e for e in entries if e.text.startswith(mark)), key=lambda e: place[e.number])

    def refresh(self):
        """Every file and line that was used and is different now gets a new entry in its place. So a
        change to a file is a correction like any other, and the memory's own rules do the rest."""
        names, files, before = self.names(), self.memory.session(FILES, FILES), {}
        now = lambda name: self.text(name) if name in names else None
        for e in self.kept(FILE, FILES):
            name, _, old = e.text[len(FILE):].partition("\n")
            before[name], new = old.split("\n"), now(name)
            if new != old:
                files.add(f"{GONE}{name}\nThe whole file." if new is None else f"{FILE}{name}\n{new}", [e.number], uses=[])
        for e in self.kept(LINE, FILES):
            name, _, old = e.text[len(LINE):].partition("\n")
            lines = (now(name) or "").split("\n")
            if old not in lines:
                fresh = [x for x in lines if x.strip() and x not in before.get(name, ())]
                like = difflib.get_close_matches(old, fresh, 1)
                files.add(f"{LINE}{name}\n{like[0]}" if like else f"{GONE}{name}\n{old}", [e.number], uses=[])
        for e in self.kept(GONE, FILES):        # and back again
            name, _, old = e.text[len(GONE):].partition("\n")
            if name in names and (old == "The whole file." or old in now(name).split("\n")):
                files.add(f"{FILE}{name}\n{now(name)}" if old == "The whole file." else f"{LINE}{name}\n{old}", [e.number], uses=[])

    # The pages: one file each, which the owner may edit. Lines the owner adds are moved below YOURS.

    def pages(self, gone=False):
        """{name: the page as it stands}. One that was taken back stands as a page without words."""
        found = {e.text[len(PAGE):].partition("\n")[0]: e for e in self.kept(PAGE)}
        return {n: e for n, e in found.items() if gone or e.text.partition("\n")[2]}

    def write_pages(self):
        for name, e in self.pages(gone=True).items():
            path, yours, cut = self.folder / "pages" / f"{name}.md", "", set(self.state["cut"].get(name, ()))
            if path.exists():
                top, _, yours = path.read_text(encoding="utf-8-sig").partition(YOURS)
                shown = re.search(r"^> Page #(\d+), kept by.*$", top, re.M)     # whatever stands above it is the owner's too
                top = top.replace(shown[0], "", 1) if shown else top
                was = self.owner.open(int(shown[1]) if shown else e.number)[0].text.split("\n")[1:]
                here, was = top.strip("\n").split("\n"), [x for x in was if x not in cut]
                yours = "\n".join([*(x for x in here if x.strip() and x not in was), yours.strip("\n")]).strip("\n")
                cut |= {x for x in was if x.strip() and x not in here}
            lines = e.text.split("\n")[1:]
            # Once the assistant has left such a line out too, it may come back.
            if (cut := sorted(cut.intersection(lines))) != self.state["cut"].get(name, []):
                self._keep(cut={**self.state["cut"], name: cut})
            state = (" TAKEN BACK: your assistant no longer keeps this page." if not any(lines) else
                     "" if e.state == "current" else " OUT OF DATE: something this rests on has changed.")
            text = "\n".join(x for x in lines if x not in cut)
            self._put(f"pages/{name}.md", f"> Page #{e.number}, kept by your assistant.{state}\n{text}\n\n{YOURS}\n{yours}\n")

    # Work.

    def work(self, job, model, now=None, steps=30, tokens=300_000, name=None):
        """Have the model do a job, or go on with the one called `name`. Returns its last words."""
        path = self.folder / "jobs" / f"{name or time.time_ns()}.jsonl"
        past = [json.loads(x) for x in path.read_text().splitlines() if x.endswith("}")] if name else []
        with open(path, "a", encoding="utf-8") as f, Monty(request_timeout=SECONDS + 5) as pool:
            def record(**what):
                f.write(json.dumps(what) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self.refresh()
            self.write_pages()
            hands = Hands(self, path.stem, pool)
            if past:
                job = past[0]["job"]
                told = "\n".join(p.get("output", "") for p in past)
                if any(hands.closed(int(n)) for n in re.findall(r"^#(\d+) · ", told, re.M)):
                    raise Refused("This job has read something that was erased or closed to it since. Start a new one.")
                hands.saw(told)
                job += ("\n\nThis job was stopped partway. What you had done is below. Go on from there, and don't do it again."
                        " A program without an output may or may not have been carried out, so look first.\n"
                        + "\n".join(f"\nPROGRAM\n{p['program']}" if "program" in p else f"\nOUTPUT\n{p['output']}"
                                    for p in past if p.keys() & {"program", "output"}))
            else:
                record(job=job)
            rules = (self.folder / "rules.txt").read_text(encoding="utf-8")
            chat = model.start(f"{INSTRUCTIONS}\nThey are:\n{rules}\nIt is {now or datetime.now():%A %d %B %Y, %H:%M}.", [TOOL])
            first, used, step = f"{hands.standing()}\n\nThe job:\n{job}", 0, 0
            record(first=first)
            reply = chat.say(first)
            while True:
                used, step = used + reply.tokens, step + 1
                if reply.stopped or not reply.calls:
                    break
                if step >= steps or used >= tokens:
                    raise Refused(f"The job stopped at its limit, after {step} steps and {used:,} tokens. Go on with {path.stem}.")
                results = []
                for call in reply.calls:
                    program = call.arguments.get("program") if isinstance(call.arguments, dict) else None
                    record(program=program)
                    results.append((call.id, hands.run(program)))
                    record(output=results[-1][1])
                reply = chat.answer(results)
            record(ended=reply.stopped or "done", said=reply.text, tokens=used)
            self.write_pages()
            if reply.stopped:       # so that a check does not count its news as dealt with
                raise Refused(f"The model was cut short: {reply.stopped}. {reply.text}")
            return reply.text

    def check(self, model, now=None, **limits):
        """Ask the model to bring its pages and drafts up to date, if a file, the day or what they rest on
        has changed since the last check. None if there was nothing to do."""
        now = now or datetime.now()
        self.refresh()
        self.write_pages()
        files = {n: self.text(n) for n in self.names()}
        held = [e.number for e in (*self.pages().values(), *self.drafts()) if e.state == "on hold"]
        old = self.state["seen"] or {"files": {}}
        if (seen := {"files": files, "day": str(now.date()), "held": held}) == old:
            return None
        news = [f"{n} is no longer there." for n in old["files"].keys() - files.keys()]
        for n in files:
            lines = [old["files"].get(n, "").splitlines(), files[n].splitlines()]
            if n not in old["files"]:
                news.append(f"{n} is new.")
            elif lines[0] != lines[1]:
                news += [f"{n} has changed:", *list(difflib.unified_diff(*lines, lineterm="", n=1))[2:]]
        said = self.work("Bring your pages up to date, and any draft that waits. If nothing matters, change nothing and say so.\n"
                         "In the files since the last check:\n" + ("\n".join(news) or "Nothing."), model, now, **limits)
        held = [e.number for e in (*self.pages().values(), *self.drafts()) if e.state == "on hold"]
        self._keep(seen={**seen, "held": held})
        return said

    # Approval.

    def drafts(self):
        return [e for e in self.kept(DRAFT) if not (self.folder / "approved" / f"{e.number}.txt").exists()]

    def approve(self, number, asked=()):
        """Copy a draft to approved/, if all it lists still stands. An open question it depends on is shown
        first. To approve without settling that, give the numbers of those questions in `asked`."""
        self.refresh()
        if number not in [e.number for e in self.drafts()]:
            raise Refused(f"#{number} is not a draft that waits for you. It was replaced, taken back or already approved.")
        try:
            with self.owner.reply():             # nothing in the memory changes until this ends
                if (open_ := {q.number: q.text for q in self.owner.hinges_on(number)}) and set(open_) != set(asked):
                    raise Refused("This draft depends on something you were asked: " + "; ".join(f"#{n}: {t}" for n, t in open_.items()))
                with self.owner.release(number) as text:
                    self._put(f"approved/{number}.txt", text.removeprefix(DRAFT))
        except agent_memory.NotAllowed as error:
            raise Refused(f"Not approved. {error}") from None


class Hands:
    """What the programs of one job can call."""

    def __init__(self, desk, job, pool):
        self.desk, self.memory, self.job, self.pool = desk, desk.memory, job, pool
        self.session = self.memory.session(WHO, job, asks=True)
        self.read_ = set()                   # the numbers of what the model has read

    def standing(self):
        """What the model begins with: its pages, a start of each draft that waits, and what changed under them."""
        numbers = lambda entries: [e.number for e in entries]
        pages, drafts = self.sees(numbers(self.desk.pages().values())), self.sees(numbers(self.desk.drafts()))
        changes = self.sees(dict.fromkeys(now.number for e in (*pages, *drafts) for _, now in self.desk.owner.why_held(e.number)))
        listed = [e for e in drafts if e.state != "current" or e in drafts[-LISTED:]]
        names = [e.text[len(PAGE):].partition("\n")[0] for e in pages]
        cut = [f"{n} | {x}" for n in names for x in self.desk.state["cut"].get(n, ())]
        text = (f"Your pages:\n{_all(pages) or 'None yet.'}"
                + ("\n\nThe owner took these lines off your pages and does not see them. Leave them out."
                   " If one has become true again, word it anew:\n" + "\n".join(cut) if cut else "")
                + "\n\nDrafts that wait for the owner:\n"
                + (_all(replace(e, text=e.text[len(DRAFT):][:160] + "…") for e in listed) or "None.")
                + (f"\nand {len(drafts) - len(listed)} older ones, which find shows." if len(drafts) > len(listed) else "")
                + ("\n\nWhat changed under those on hold:\n" + _all(changes) if changes else ""))
        self.saw(text)
        return text

    def saw(self, printed):
        """An entry counts as read once all of it was in front of the model, and not before."""
        for n in dict.fromkeys(map(int, re.findall(r"^#(\d+) · ", printed, re.M))):
            try:
                body = show(self.owner_sees(n)).partition("\n")[2]
                if body in printed and n not in self.read_:
                    self.session.open(n)
                    self.read_.add(n)
            except agent_memory.NotFound:    # made up, or withdrawn since
                pass

    def sees(self, numbers):
        """These entries as the assistant may see them, without those it may not. Through a session of its own,
        so that it is not on record as opened."""
        probe, found = self.memory.session(WHO), []
        for n in numbers:
            try:
                found.append(probe.open(n)[0])
            except agent_memory.NotFound:
                pass
        return found

    def closed(self, number):
        """Whether the assistant could read this once and may not any more."""
        try:
            state = self.owner_sees(number).state
        except agent_memory.NotFound:       # there never was one
            return False
        return state != "withdrawn" and not self.sees([number])

    def owner_sees(self, number):
        return self.desk.owner.open(number)[0]

    def run(self, program):
        """Everything one program saves is saved together or not at all."""
        if not isinstance(program, str):
            return "NOTHING WAS SAVED. run takes one program, as text."
        said, notes = [], []
        self.notes = notes
        end = time.monotonic() + SECONDS + WAIT

        def timed(do):
            def call(*given, **named):
                if time.monotonic() > end:      # the memory lets nobody else in meanwhile
                    raise TimeoutError("The program took too long. Do it in several, with fewer saves in each.")
                return do(*given, **named)
            return call
        can = {n: timed(getattr(self, n)) for n in ("find", "entry", "save", "draft", "page", "line", "withdraw", "files", "read")}
        try:
            self.desk.refresh()
            with self.session.reply():
                with self.pool.checkout(limits={"max_feed_duration_secs": SECONDS, "max_memory": 100_000_000,
                                                "max_suspensions": CALLS}, os_policy={"sleep": "zero"}) as box:
                    box.feed_run(program, print_callback=lambda _, text: said.append(text), external_lookup=can)
                output = "".join(said)
                cut = f"\n(Cut short. It printed {len(output):,} characters.)" if len(output) > SHOWN else ""
                output = "\n".join([output[:SHOWN] + cut, *notes]).strip("\n") or "Done. It printed nothing."
                self.saw(output)
            return output
        except (MontyError, OSError) as error:
            return "".join(said)[:SHOWN] + f"\nNOTHING WAS SAVED. The program stopped: {str(error)[:1000]}"

    # What a program can call. An error in any of these stops the program, unless it catches it.

    def find(self, words, count=10):
        return _all(self.session.find(str(words), min(int(count), 1000))) or "Nothing found."

    def entry(self, number):
        # Through another session of the same job, so that it is on record as opened, but not yet as read.
        return show(self.memory.session(WHO, self.job).open(int(number))[0])

    def _save(self, text, uses, replaces, draft=False):
        if any(self.owner_sees(n).author == FILES for n in replaces):
            raise ValueError("That is what a file says. Only the file can change it.")
        added = self.session.add(text, replaces, uses=uses, draft=draft)
        self.notes.append(f"Saved #{added.number}: {added.state}{', ' * bool(added.why)}{added.why}." + on_hold(added.held)
                          + ("\nClosest entries, in case this replaces one:\n" + _all(added.closest)
                             if added.closest and not draft else ""))
        return added.number

    def save(self, text, uses=None, replaces=()):
        if re.match(f"{DRAFT}|{PAGE}", text):
            raise ValueError("Use draft or page for that.")
        return self._save(text, uses, list(replaces))

    def draft(self, text, uses=None, replaces=None):
        n = self._save(DRAFT + text, uses, [] if replaces is None else [replaces], draft=True)
        changed = dict.fromkeys(now.number for _, now in self.desk.owner.unlisted_changes(n))
        if found := self.sees(changed):     # the owner is not told, so its writer has to look
            self.notes.append("Something has changed that you had not read when you wrote this. If the draft needs it,"
                              " write it again in a later program, with this in uses:\n" + _all(found))
        return n

    def page(self, name, text, uses=()):
        if not re.fullmatch(r"[\w -]{1,60}", name):
            raise ValueError("Give a page a short name in plain letters.")
        if not text.strip():
            raise ValueError("A page needs words. To stop keeping one, withdraw it.")
        old = self.desk.pages(gone=True).get(name)
        if old:     # the changes the model has read are dealt with by writing the page again
            uses = {*uses, *(now.number for _, now in self.desk.owner.why_held(old.number) if now.number in self.read_)}
        return self._save(f"{PAGE}{name}\n{text.strip(chr(10))}", list(uses), [old.number] if old else [], draft=True)

    def _file(self, text):
        n = self.memory.session(FILES, FILES).add(text, uses=[]).number
        self.entry(n)
        return n

    def line(self, name, words):
        found = [x for x in self.desk.text(name).split("\n") if words.strip() and words in x]
        if len(set(found)) != 1:
            raise ValueError(f"{len(found)} lines of {name} have those words. Give words that only one line has.")
        self.read(name)
        return self._file(f"{LINE}{name}\n{found[0]}")

    def read(self, name):
        return show(self.owner_sees(self._file(f"{FILE}{name}\n{self.desk.text(name)}")))

    def withdraw(self, number, why=""):
        name = next((n for n, e in self.desk.pages().items() if e.number == int(number)), None)
        self.notes.append(f"Withdrawn #{number}." + on_hold(self.session.withdraw(int(number), why)))
        if name:        # the version before it would stand again, and the owner's copy would stay as it was
            old = self.desk.pages(gone=True).get(name)
            self.session.add(f"{PAGE}{name}\n", [old.number] if old else [], uses=[], draft=True)

    def files(self):
        return self.desk.names()


def _all(entries):
    return "\n".join(map(show, entries))


def _fail(error):
    raise error
