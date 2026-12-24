"""One assistant doing one job on a desk that others are using too, as a program of its own.

    python -m synthetic.hand SPEC.json

The spec names the desk, who the assistant is, the job, the model, and what to wait for. It is
started by shared.py, once for each assistant, so that the memory is used by separate programs at
the same time, as it would be by separate assistants.
"""
import importlib
import json
import sys
import time
from datetime import date
from pathlib import Path

from leanagent.desk import Desk
from leanagent.memories import _AgentMemorySession
from leanagent.models import choose

from . import clock
from .bridge import BridgeModel, Elsewhere
from .person import STEPS, TOKENS

SAVES = ("add", "draft", "withdraw")
PATIENCE = 900     # seconds to wait for the others before going on without them


class As:
    """The desk's memory, as a named assistant sees it."""

    def __init__(self, memory, who):
        self.inner, self.who = memory, who

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def session(self, job):
        memory = self.inner.memory
        return _AgentMemorySession(memory, memory.session(self.who, job, asks=True), self.inner.items, job)


class Held:
    """A model whose first reply that saves anything is kept back until the others are ready, as if
    it had taken that long to arrive. `at` is touched when it gets there."""

    def __init__(self, model, at, others, say):
        self.model, self.at, self.others, self.say, self.name = model, at, others, say, model.name

    def start(self, system, tools):
        return _HeldConversation(self, self.model.start(system, tools))

    def close(self):
        if hasattr(self.model, "close"):
            self.model.close()


class _HeldConversation:
    def __init__(self, held, conversation):
        self.held, self.conversation = held, conversation

    def say(self, text):
        return self._after(self.conversation.say(text))

    def answer(self, results):
        return self._after(self.conversation.answer(results))

    def _after(self, reply):
        held = self.held
        if not held.at.exists() and any(c.name in SAVES for c in reply.calls):
            held.at.touch()
            held.say("held" if wait(held.others) else "went on alone")
        return reply


def wait(paths, patience=PATIENCE):
    """Wait until every one of these files is there. False if they did not all come in time."""
    end = time.monotonic() + patience
    while not all(Path(p).exists() for p in paths):
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True


def model(name, sock):
    provider, _, rest = name.partition(":")
    if provider == "bridge":
        return BridgeModel(Elsewhere(sock), "assistant", rest or "unnamed")
    if provider == "script":       # a stand-in, named as module:function
        module, _, function = rest.partition(":")
        return getattr(importlib.import_module(module), function)()
    return choose(name)


def main(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    folder, name = Path(spec["folder"]), spec["name"]
    result = {"gate": None}
    chosen = model(spec["model"], spec.get("sock"))
    if spec["hold"]:
        chosen = Held(chosen, folder / f"at-{name}", [folder / p for p in spec["hold"]],
                      lambda what: result.update(gate=what))
    desk = Desk(folder / "desk")
    desk.memory = As(desk.memory, spec["who"])
    record = desk._record

    def named(job):      # so that the record of this job can be found among the others
        result["job"] = f"{job}.jsonl"
        return record(job)
    desk._record = named
    try:
        with clock.on(date.fromisoformat(spec["today"])):
            done = desk.work(spec["job"], chosen, today=spec["today"], steps=STEPS, tokens=TOKENS)
        result.update(ended=done.ended, text=done.text, drafts=list(done.drafts), tokens=done.tokens)
    except Exception as error:      # the others must not wait for a program that fell over
        result.update(ended=f"failed: {type(error).__name__}: {error}", text="", drafts=[], tokens=0)
    finally:
        if hasattr(chosen, "close"):
            chosen.close()
        desk.close()
        (folder / f"hand-{name}.json").write_text(json.dumps(result), encoding="utf-8")
        (folder / f"at-{name}").touch()
        (folder / f"done-{name}").touch()


if __name__ == "__main__":
    main(sys.argv[1])
