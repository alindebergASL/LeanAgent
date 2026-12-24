"""Serve the screen for one desk, to this computer only.

    python -m screen --demo                       made-up data and a scripted stand-in, free
    python -m screen DESK --model claude:MODEL    each message costs money, and so does each check of
                                                  a meeting that finds something different
"""
import argparse
import hmac
import json
import secrets
import sqlite3
import tempfile
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from leanagent import Refused
from leanagent.models import choose

from .screen import Screen

STATIC = Path(__file__).parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}
MOST = 200_000


def handler(screen, key):
    """Anyone may load the page, which holds nothing. Everything else needs the key, sent in a
    header, which another site open in the same browser cannot do."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in FILES:
                return self._send(404, b"Not found.", "text/plain")
            name, kind = FILES[self.path]
            self._send(200, (STATIC / name).read_bytes(), kind)

        def do_POST(self):
            if not hmac.compare_digest(self.headers.get("X-Key", "").encode(), key.encode()):
                return self._json(403, {"error": "Open the link that was printed when the screen started."})
            action = self.path.removeprefix("/api/")
            try:
                size = int(self.headers.get("Content-Length", ""))
                if action not in screen.actions or not 0 <= size <= MOST:
                    raise ValueError
                given = json.loads(self.rfile.read(size))
                call = getattr(screen, action)
            except ValueError:
                return self._json(400, {"error": "The screen does not know how to do that."})
            try:
                self._json(200, call(**given))
            except (Refused, LookupError, PermissionError, ValueError, TypeError,
                    AttributeError, OSError, sqlite3.OperationalError) as error:
                self._json(409, {"error": str(error)})

        def _json(self, status, what):
            self._send(status, json.dumps(what).encode(), "application/json")

        def _send(self, status, body, kind):
            self.send_response(status)
            for name, value in (("Content-Type", f"{kind}; charset=utf-8"),
                                ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                                ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                                ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def watch(screen, every, wait=time.sleep):
    """Check the meeting every so many minutes, until it is over. Looks once more just before the end."""
    while (meeting := screen.meeting()) and not meeting["over"]:
        now, end = screen.clock(), meeting["until"]
        last = end - timedelta(minutes=1)
        wait(max(1, (min(now + timedelta(minutes=every), last if now < last else end) - now).total_seconds()))
        try:
            screen.check(asked=False)
        except Refused:         # a job is at work; the next look will do
            pass


def main():
    parser = argparse.ArgumentParser(prog="screen", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("desk", nargs="?")
    parser.add_argument("--model")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--every", type=float, default=15, metavar="MINUTES", help="how often to check a meeting")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if args.demo == bool(args.desk and args.model):
        parser.error("give a desk and a model, or --demo")
    if args.demo:
        from .demo.week import start
        screen = start(Path(tempfile.mkdtemp()).resolve())
    else:
        choose(args.model)      # so that a missing key is found now
        screen = Screen(args.desk, lambda: choose(args.model))
        threading.Thread(target=watch, args=(screen, args.every), daemon=True).start()
    key = secrets.token_urlsafe(16)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(screen, key)) as server:
        print(f"http://127.0.0.1:{server.server_port}/#{key}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
