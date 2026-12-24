"""Model replies from outside the program, for running without an API key.

A `Switchboard` hands every request for a reply to whoever asks for work on that seat, and
waits for the answer. A fresh Claude that is reached some other way than through an API (a
subagent of a Claude Code session, for one) can then stand in for the model: it runs
`python3 model take SEAT NAME`, reads what the model would be sent, and answers with
`python3 model reply TICKET`. `BridgeModel` is the other end, and looks to LeanAgent like any
model in leanagent/models.py.

Every wait here has a limit, so that a seat nobody fills ends a job instead of hanging it.
"""
import json
import os
import socket
import socketserver
import threading
import time
from pathlib import Path

from leanagent.models import Call, Reply

# A worker is asked to allow each command ten minutes, and a command waits for less than that. Each
# time a worker has to ask again costs it a whole turn, so long waits are cheap and short ones are
# not. A worker whose command was cut off sooner can ask again and is given the same message.
TAKE_WAIT = 500      # seconds one `take` waits for work before it says "nothing yet"
TAKES = 6            # how often one worker may ask again before it is sent home
REPLY_WAIT = 500     # seconds one `reply` or `wait` waits for the next message
UNTAKEN = 600        # a request that nobody picks up in this time fails
UNANSWERED = 1500    # so does one that was picked up and not answered
LINGER = 20          # after a reply with no calls: how long the worker waits for more
PAGE = 20000         # characters of one message a worker is shown at once; its shell cuts off near 30,000

HOW = """HOW THIS WORKS
You are standing in for a language model behind an API, in a test with made-up data. Below are the
system instructions, the tools and the first message, exactly as that model would get them. Act as
that model would: take the system instructions below as your own, use only the tools listed below,
and stop when the conversation is over.

One reply is one run of this command, with your reply as JSON on standard input:

python3 {client} reply {ticket} <<'EOF'
{{"say": "", "calls": [{{"tool": "NAME", "arguments": {{}}}}]}}
EOF

- "calls" holds one call or several. All calls of one reply are carried out together and their
  results come back together, so a call cannot use the result of another call in the same reply.
- "say" is what you say alongside. A reply with no calls is your last word, and ends the conversation.
- A last word may also be sent as plain text:  python3 {client} say {ticket} <<'EOF' ... EOF
- Give every command a timeout of 600000 ms, because an answer can take minutes. If its output tells you
  to wait, run the command it names. If a command is cut off or prints nothing, run:
  python3 {client} wait {ticket}
- A long message comes in parts. Each part but the last ends with the command for the next one. Read
  every part before you reply.
Run no other commands, read no files, and use none of your other tools.
"""


def _prompt(client, ticket, system, tools, first):
    tools = json.dumps(tools, indent=1, ensure_ascii=False) if tools else "None."
    return (HOW.format(client=client, ticket=ticket) + f"\nSYSTEM INSTRUCTIONS\n{system}\n\nTOOLS\n{tools}"
            f"\n\nFIRST MESSAGE\n{first}")


class Switchboard:
    """Holds the requests that wait for a reply. One per run; see `serve`."""

    def __init__(self, folder, minutes=60):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = str(self.folder / "sock")
        self.client = str(self.folder / "model")
        Path(self.client).write_text(CLIENT.format(sock=self.path, page=PAGE), encoding="utf-8")
        self.changed = threading.Condition()
        self.tickets, self.workers, self.over = {}, {}, False
        self.deadline = time.monotonic() + minutes * 60
        self.log = open(self.folder / "bridge.jsonl", "a", encoding="utf-8")

    # --- the program's side ---

    def open(self, seat, label=""):
        with self.changed:
            ticket = f"t{len(self.tickets) + 1}"
            self.tickets[ticket] = {"seat": seat, "label": label, "out": None, "in": None,
                                    "worker": None, "closed": False, "replies": 0}
            self._note("open", ticket, seat=seat, label=label)
            return ticket

    def ask(self, ticket, message):
        """Put a message in front of the worker and wait for the reply. Raises TimeoutError."""
        with self.changed:
            t = self.tickets[ticket]
            if t["closed"]:
                raise TimeoutError(f"Nobody is on {t['seat']} seat {ticket} any more.")
            t["out"], t["in"] = message, None
            self._note("ask", ticket, message=message)
            self.changed.notify_all()
            start = time.monotonic()

            def ready():
                return t["in"] is not None or self._late() or (
                    time.monotonic() - start > (UNANSWERED if t["worker"] else UNTAKEN))
            while not ready():
                self.changed.wait(1)
            if t["in"] is None:
                t["closed"] = True
                self.changed.notify_all()
                why = "took too long to answer" if t["worker"] else "was not filled"
                self._note("failed", ticket, why=why)
                raise TimeoutError(f"The {t['seat']} seat {why}.")
            reply, t["in"] = t["in"], None
            return reply

    def close(self, ticket):
        with self.changed:
            if not self.tickets[ticket]["closed"]:
                self.tickets[ticket]["closed"] = True
                self._note("close", ticket)
                self.changed.notify_all()

    def stop(self, linger=2):
        """End every wait. Then give the workers who were waiting a moment to be told."""
        with self.changed:
            self.over = True
            self._note("stop", "")
            self.changed.notify_all()
        time.sleep(linger)

    # --- the worker's side: each returns the text the worker reads ---

    def take(self, seat, me):
        with self.changed:
            worker = self.workers.setdefault(me, {"takes": 0, "ticket": None})
            if mine := worker["ticket"]:
                t = self.tickets[mine]
                if t["closed"]:
                    return "The conversation is over. Stop now, and say only: done."
                if t["out"] is not None and not t["replies"]:
                    return t["out"]        # it may not have arrived the first time
                return f"You already have {mine}. To go on with it, run: python3 {self.client} wait {mine}"
            worker["takes"] += 1

            def waiting():
                return [k for k, t in self.tickets.items() if t["seat"] == seat and not t["worker"]
                        and not t["closed"] and t["out"] is not None]
            end = time.monotonic() + TAKE_WAIT
            while not waiting() and not self._late() and time.monotonic() < end:
                self.changed.wait(1)
            if not (found := waiting()):
                if self._late() or worker["takes"] >= TAKES:
                    self._note("sent home", "", worker=me)
                    return "There is no work for you. Stop now, and say only: no work."
                return ("Nothing yet. Run the same command again, with a timeout of 600000 ms"
                        f" (try {worker['takes']} of {TAKES}).")
            ticket = found[0]
            t = self.tickets[ticket]
            t["worker"], worker["ticket"] = me, ticket
            self._note("take", ticket, worker=me)
            self.changed.notify_all()
            return t["out"]

    def reply(self, ticket, reply):
        with self.changed:
            t = self.tickets.get(ticket)
            if t is None:
                return f"There is no {ticket}. Use the name you were given."
            if t["closed"]:
                return "The conversation is over. Stop now, and say only: done."
            if t["out"] is None:
                return f"Your last reply is still being dealt with. Run: python3 {self.client} wait {ticket}"
            t["in"], t["out"], t["replies"] = reply, None, t["replies"] + 1
            self._note("reply", ticket, reply=reply)
            self.changed.notify_all()
            return self._next(ticket, LINGER if not reply["calls"] else None)

    def wait(self, ticket):
        with self.changed:
            if ticket not in self.tickets:
                return f"There is no {ticket}. Use the name you were given."
            return self._next(ticket, None)

    def _next(self, ticket, linger):
        t = self.tickets[ticket]
        end = time.monotonic() + (linger or REPLY_WAIT)
        while t["out"] is None and not t["closed"] and not self._late() and time.monotonic() < end:
            self.changed.wait(1)
        if t["out"] is not None and not t["closed"]:
            return t["out"]        # the same message again, if this worker is asking twice
        if t["closed"] or self._late() or linger:
            if not t["closed"]:
                t["closed"] = True
                self._note("close", ticket)
                self.changed.notify_all()
            return "The conversation is over. Stop now, and say only: done."
        return f"Still working on it. Run: python3 {self.client} wait {ticket}"

    def _late(self):
        return self.over or time.monotonic() > self.deadline

    def _note(self, event, ticket, **what):
        at = time.strftime("%H:%M:%S", time.gmtime())
        self.log.write(json.dumps({"at": at, "event": event, "ticket": ticket, **what}) + "\n")
        self.log.flush()

    # --- the socket that workers reach it through ---

    def serve(self):
        """Answer workers in the background until the program ends."""
        board = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    op, *args = json.loads(self.rfile.readline())
                    if op in ("open", "ask", "close"):       # another program of the test itself
                        try:
                            answer = json.dumps({"ok": getattr(board, op)(*args)})
                        except TimeoutError as error:
                            answer = json.dumps({"late": str(error)})
                    else:
                        answer = {"take": board.take, "reply": board.reply, "wait": board.wait}[op](*args)
                except Exception as error:   # a worker's mistake must not stop the others
                    answer = f"Not understood: {type(error).__name__}: {error}"
                self.wfile.write(answer.encode())

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True
            serving = False     # whether a thread serves it, or is about to

            def server_close(self):
                # Stop serving first. A closed socket that is still being served never blocks again,
                # so its thread would spin until the program ends and slow everything after it.
                # Only a server that serves, though: socketserver also closes one that could not
                # bind, and to wait for that one to stop would hang where its error belongs.
                if self.serving:
                    self.shutdown()
                super().server_close()

        try:
            os.unlink(self.path)        # left by an earlier run
        except FileNotFoundError:
            pass
        server = Server(self.path, Handler)
        server.serving = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server


class Elsewhere:
    """The board of another program, reached through its socket. For the program's side only."""

    def __init__(self, path):
        self.path, self.client = str(path), str(Path(path).with_name("model"))

    def _send(self, *request):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(self.path)
            s.sendall(json.dumps(request).encode() + b"\n")
            answer = json.loads(b"".join(iter(lambda: s.recv(65536), b"")))
        if "late" in answer:
            raise TimeoutError(answer["late"])
        return answer["ok"]

    def open(self, seat, label=""):
        return self._send("open", seat, label)

    def ask(self, ticket, message):
        return self._send("ask", ticket, message)

    def close(self, ticket):
        return self._send("close", ticket)


class BridgeModel:
    """A model whose replies come through a Switchboard. `seat` says which workers may answer."""

    def __init__(self, board, seat, label="bridge"):
        self.board, self.seat, self.name = board, seat, f"bridge:{label}"
        self.open = []

    def start(self, system, tools):
        return _Conversation(self, system, tools)

    def close(self):
        """End every conversation this model still has open, so that no worker waits on."""
        for ticket in self.open:
            self.board.close(ticket)
        self.open.clear()


class _Conversation:
    def __init__(self, model, system, tools):
        self.model, self.system, self.tools = model, system, tools
        self.ticket, self.sent, self.replies, self.calls = None, 0, 0, ()

    def say(self, text):
        board = self.model.board
        self.ticket = board.open(self.model.seat, self.model.name)
        self.model.open.append(self.ticket)
        return self._send(_prompt(board.client, self.ticket, self.system, self.tools, text))

    def answer(self, results):
        names = {c.id: c.name for c in self.calls}
        return self._send("\n\n".join(f"RESULT OF CALL {n} ({names.get(i, '?')})\n{text}"
                                      for n, (i, text) in enumerate(results, 1)))

    def _send(self, message):
        raw = self.model.board.ask(self.ticket, message)
        self.replies += 1
        self.calls = tuple(Call(f"c{self.replies}-{n}", c["tool"], c["arguments"])
                           for n, c in enumerate(raw["calls"], 1))
        # Roughly what an API would have counted: it reads everything so far again each time.
        self.sent += len(message) + len(json.dumps(raw))
        return Reply(raw["say"], self.calls, "", self.sent // 4, raw)


# The worker's command, written into the run folder as `model`. It stands alone, so that it
# runs with any Python 3 and nothing installed.
CLIENT = r"""#!/usr/bin/env python3
import json, os, socket, sys

SOCK = {sock!r}
USE = "Use: model take SEAT NAME | model reply TICKET | model say TICKET | model wait TICKET"
HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = {page}


def parts(text):
    # The text cut at line ends into parts that a worker's shell shows whole.
    found, part = [], ""
    for line in text.splitlines(keepends=True):
        if part and len(part) + len(line) > PAGE:
            found.append(part)
            part = ""
        while len(line) > PAGE:
            found.append(line[:PAGE])
            line = line[PAGE:]
        part += line
    return found + [part] if part else found


def shown(key, number):
    # One part of a long message, and how to get the next one.
    try:
        with open(os.path.join(HERE, "pages", key + ".txt"), encoding="utf-8") as file:
            found = parts(file.read())
    except OSError:
        return "There is no such message. " + USE
    if not 1 <= number <= len(found):
        return f"That message has {{len(found)}} parts."
    if number == len(found):
        return found[-1] + f"\n[That was the last part, part {{number}} of {{number}}.]"
    return (found[number - 1] + f"\n[This message is long and comes in {{len(found)}} parts. That was part {{number}}. "
            f"It is not complete. Before you reply, read part {{number + 1}} with:\n"
            f"python3 {{os.path.abspath(__file__)}} more {{key}} {{number + 1}}]")


def whole(text):
    # A long message is kept beside this command and shown a part at a time.
    if len(text) <= PAGE:
        return text
    key = os.urandom(4).hex()
    os.makedirs(os.path.join(HERE, "pages"), exist_ok=True)
    with open(os.path.join(HERE, "pages", key + ".txt"), "w", encoding="utf-8") as file:
        file.write(text)
    return shown(key, 1)


def check(text):
    try:
        reply = json.loads(text, strict=False)
    except ValueError as error:
        raise ValueError(f"The reply was not JSON ({{error}}).") from None
    if not isinstance(reply, dict) or reply.keys() - {{"say", "calls"}}:
        raise ValueError('A reply is an object with "say" and "calls" and nothing else.')
    say, calls = reply.get("say", ""), reply.get("calls", [])
    if not isinstance(say, str) or not isinstance(calls, list):
        raise ValueError('"say" has to be text and "calls" a list.')
    for call in calls:
        if (not isinstance(call, dict) or call.keys() != {{"tool", "arguments"}}
                or not isinstance(call["tool"], str)):
            raise ValueError('Each call is {{"tool": NAME, "arguments": {{...}}}}.')
    return {{"say": say, "calls": calls}}


def main(argv):
    if len(argv) == 3 and argv[0] == "more" and argv[2].isdigit():
        return shown(os.path.basename(argv[1]), int(argv[2]))
    if len(argv) == 3 and argv[0] == "take":
        request = argv
    elif len(argv) == 2 and argv[0] == "wait":
        request = argv
    elif len(argv) == 2 and argv[0] == "say":
        request = ["reply", argv[1], {{"say": sys.stdin.read().strip(), "calls": []}}]
    elif len(argv) == 2 and argv[0] == "reply":
        try:
            request = ["reply", argv[1], check(sys.stdin.read())]
        except ValueError as error:
            return f"Not sent. {{error}} Send it again."
    else:
        return USE
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(SOCK)
            s.sendall(json.dumps(request).encode() + b"\n")
            got = []
            while part := s.recv(65536):
                got.append(part)
    except OSError:
        return "The test is not running. Stop now, and say only: not running."
    return whole(b"".join(got).decode() or "The test has ended. Stop now, and say only: done.")


if __name__ == "__main__":
    print(main(sys.argv[1:]))
"""
