"""Model providers. Each is about thirty lines, and nothing else in LeanAgent knows about them.

A model has a `name` and `start(system, tools)`, which returns a conversation. A conversation
has `say(text)` and `answer([(call id, result), ...])`, and both return a Reply. It keeps its
own history in the provider's format and only ever adds to it. `recall(new, raw)` puts back what
was said or answered before and the raw reply to it, without asking anyone, and returns that Reply.
"""
from dataclasses import dataclass
import json

MAX_REPLY = 16_000


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    arguments: object   # a dict, or None if the model wrote something that is not JSON


@dataclass(frozen=True)
class Reply:
    text: str
    calls: tuple        # what the model wants done
    stopped: str        # why it was cut short, in which case no call is carried out
    tokens: int         # read and written, cached ones included
    raw: object         # exactly what came back, for the record


class Claude:
    """Anthropic's Messages API. Needs `pip install anthropic` and a key or sign-in."""

    def __init__(self, model, effort=None, client=None):
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        self.name, self.client = f"claude:{model}", client
        self.settings = {"model": model, "max_tokens": MAX_REPLY,
                         "cache_control": {"type": "ephemeral"}}
        if effort:
            self.settings["output_config"] = {"effort": effort}

    def start(self, system, tools):
        return _ClaudeConversation(self.client, {**self.settings, "system": system, "tools": tools})


class _ClaudeConversation:
    def __init__(self, client, request):
        self.client, self.request, self.messages = client, request, []

    def say(self, text):
        return self._send(text)

    def answer(self, results):
        return self._send(self._results(results))

    def recall(self, new, raw):
        from anthropic.types import Message
        self.messages.append({"role": "user", "content": new if isinstance(new, str) else self._results(new)})
        return self._heard(Message.construct(**raw))

    def _results(self, results):
        return [{"type": "tool_result", "tool_use_id": i, "content": text} for i, text in results]

    def _send(self, content):
        self.messages.append({"role": "user", "content": content})
        return self._heard(self.client.messages.create(**self.request, messages=self.messages))

    def _heard(self, r):
        self.messages.append({"role": "assistant", "content": r.content})
        u = r.usage
        return Reply(
            text="".join(b.text for b in r.content if b.type == "text"),
            calls=tuple(Call(b.id, b.name, b.input) for b in r.content if b.type == "tool_use"),
            # A refusal is reported, not retried on another model, so that a job is
            # always the work of the model that was chosen for it.
            stopped="" if r.stop_reason in ("end_turn", "tool_use") else f"stopped: {r.stop_reason}",
            tokens=(u.input_tokens + u.output_tokens + (u.cache_read_input_tokens or 0)
                    + (u.cache_creation_input_tokens or 0)),
            raw=r.model_dump(mode="json", exclude_unset=True))


class OpenAI:
    """OpenAI's Responses API. Needs `pip install openai` and a key."""

    def __init__(self, model, effort=None, client=None):
        if client is None:
            import openai
            client = openai.OpenAI()
        self.name, self.client = f"openai:{model}", client
        self.settings = {"model": model, "max_output_tokens": MAX_REPLY, "store": False,
                         "include": ["reasoning.encrypted_content"]}
        if effort:
            self.settings["reasoning"] = {"effort": effort}

    def start(self, system, tools):
        tools = [{"type": "function", "name": t["name"], "description": t["description"],
                  "parameters": t["input_schema"], "strict": False} for t in tools]
        return _OpenAIConversation(self.client, {**self.settings, "instructions": system,
                                                 "tools": tools})


class _OpenAIConversation:
    def __init__(self, client, request):
        self.client, self.request, self.items = client, request, []

    def say(self, text):
        return self._send(self._items(text))

    def answer(self, results):
        return self._send(self._items(results))

    def recall(self, new, raw):
        from openai.types.responses import Response
        self.items += self._items(new)
        return self._heard(Response.construct(**raw))

    def _items(self, new):
        if isinstance(new, str):
            return [{"role": "user", "content": new}]
        return [{"type": "function_call_output", "call_id": i, "output": text} for i, text in new]

    def _send(self, items):
        self.items += items
        return self._heard(self.client.responses.create(**self.request, input=self.items))

    def _heard(self, r):
        self.items += r.output
        refused = any(part.type == "refusal" for item in r.output if item.type == "message"
                      for part in item.content)
        why = r.incomplete_details.reason if r.incomplete_details else r.status
        return Reply(
            text=r.output_text,
            calls=tuple(Call(i.call_id, i.name, _parse(i.arguments))
                        for i in r.output if i.type == "function_call"),
            stopped="stopped: refusal" if refused else
                    "" if r.status == "completed" else f"stopped: {why}",
            tokens=r.usage.total_tokens if r.usage else 0,
            raw=r.model_dump(mode="json", exclude_unset=True))


def _parse(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


PROVIDERS = {"claude": Claude, "openai": OpenAI}


def choose(name, effort=None):
    """Turn "claude:MODEL" or "openai:MODEL" into a model."""
    provider, _, model = name.partition(":")
    if provider not in PROVIDERS or not model:
        raise ValueError(f"Name the model as provider:model, with one of: {', '.join(PROVIDERS)}.")
    return PROVIDERS[provider](model, effort)
