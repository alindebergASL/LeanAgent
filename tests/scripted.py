"""A stand-in for a model: it follows a list of steps, so it is free and always the same."""
from leanagent.models import Call, Reply


class Scripted:
    """Each step is the model's last words (a string), a list of (tool, arguments) to call, a
    Reply, or a function that is given the latest input and returns one of those."""

    name = "scripted"

    def __init__(self, *steps):
        self.steps, self.requests = list(steps), []

    def start(self, system, tools):
        self.system, self.tools, self.history = system, tools, []
        return self

    def say(self, text):
        return self._next(text)

    def answer(self, results):
        self.results = [text for _, text in results]
        return self._next(results)

    def recall(self, new, raw):
        """Put back one exchange, as when a job goes on after it stopped."""
        self.history += [new, raw]
        calls = () if isinstance(raw, str) else tuple(
            Call(f"call-{len(self.history) // 2}-{i}", *c) for i, c in enumerate(raw))
        return Reply(raw if isinstance(raw, str) else "", calls, "", 10, raw)

    def _next(self, new):
        self.history.append(new)
        self.requests.append((self.system, self.tools, list(self.history)))
        step = self.steps.pop(0)
        if callable(step):
            step = step(self.results if hasattr(self, "results") else new)
        if isinstance(step, str):
            step = Reply(step, (), "", 10, step)
        if isinstance(step, list):
            calls = tuple(Call(f"call-{len(self.history) // 2 + 1}-{i}", *c) for i, c in enumerate(step))
            step = Reply("", calls, "", 10, [list(c) for c in step])
        self.history.append(step.raw)
        return step
