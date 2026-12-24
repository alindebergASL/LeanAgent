"""Try LeanAgent with made-up people, several assistants at once, and a made-up owner's trial."""
import argparse
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from leanagent.memories import MEMORIES
from leanagent.models import choose

from . import judge, shared
from .bridge import BridgeModel, Switchboard
from .play import Unfinished, home, play
from .roles import ROLES
from .shorts import SHORTS
from .trial import TRIALS
from .worlds import PEOPLE, ROSA

WORLDS = {w.name: w for w in (*PEOPLE, *ROLES, *SHORTS, *TRIALS)}
# What `play` plays unless it is told otherwise. Each role carries the habits of one of the other
# three people, and every world costs about as much to play, so those three wait until they are named.
LINEUP = (ROSA, *ROLES)


class Models:
    """Turns "claude:MODEL", "openai:MODEL" or "bridge:LABEL" into a model for a seat. With a
    bridge, the replies come from whoever runs the `model` command in the results folder."""

    def __init__(self, folder, minutes, effort=None):
        self.folder, self.minutes, self.effort, self.board = folder, minutes, effort, None
        self.lock = threading.Lock()

    def seat(self, name, seat):
        provider, _, label = name.partition(":")
        if provider != "bridge":
            return choose(name, self.effort)
        with self.lock:     # desks played at once must share one board
            if self.board is None:
                board = Switchboard(self.folder, self.minutes)
                board.serve()
                self.board = board
                print(f"Waiting for replies from outside. Each one who answers runs:\n"
                      f"    python3 {board.client} take SEAT NAME\n"
                      "with the seat it is to fill and a name of its own.", flush=True)
        return BridgeModel(self.board, seat, label or "unnamed")

    def socket(self, name):
        """For programs started from here: where they reach the bridge, if this model needs one."""
        if name.partition(":")[0] != "bridge":
            return None
        self.seat(name, "assistant")
        return self.board.path

    def stop(self):
        if self.board:
            self.board.stop()


def _together(jobs, at_once):
    """Run the jobs, some at once, and give back the reasons any could not finish."""
    lock, failed = threading.Lock(), []

    def one(job):
        try:
            job()
        except (Unfinished, TimeoutError) as why:
            with lock:
                failed.append(str(why))
    with ThreadPoolExecutor(max(1, at_once)) as pool:
        list(pool.map(one, jobs))
    return failed


def _unread(home):
    raise Unfinished(f"{home.name}: the reader's answers could not be used.")


def _parser():
    parser = argparse.ArgumentParser(prog="python -m synthetic", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="name the people, the shared-memory cases and their days")

    def models(sub, *seats):
        sub.add_argument("--model", required=True, help="claude:MODEL, openai:MODEL or bridge:LABEL")
        for seat in seats:
            sub.add_argument(f"--{seat}", help=f"another model for the {seat}; otherwise the same")
        sub.add_argument("--effort", help="how hard the model thinks, if it takes that setting")
        sub.add_argument("--together", type=int, default=1, help="how many desks to play at once")
        sub.add_argument("--minutes", type=int, default=60,
                         help="with a bridge: stop waiting for replies after this long")

    sub = commands.add_parser("play", help="play the people's days; this costs money or plan usage")
    sub.add_argument("folder", type=Path, help="where the results are kept")
    sub.add_argument("--world", nargs="+", choices=list(WORLDS), default=[w.name for w in LINEUP],
                     metavar="NAME", help=f"otherwise {', '.join(w.name for w in LINEUP)}")
    sub.add_argument("--memory", nargs="+", choices=MEMORIES, default=["agent"])
    sub.add_argument("--repeats", type=int, default=1)
    sub.add_argument("--day", type=int, help="play up to this day and stop; otherwise every day")
    models(sub, "person")
    sub = commands.add_parser("shared", help="play the cases with several assistants on one memory")
    sub.add_argument("folder", type=Path)
    sub.add_argument("--case", nargs="+", choices=list(shared.CASES), default=list(shared.CASES),
                     metavar="NAME")
    sub.add_argument("--repeats", type=int, default=1)
    models(sub)
    sub = commands.add_parser("read", help="have a model that played no part judge each day")
    sub.add_argument("folder", type=Path)
    sub.add_argument("--one", action="store_true",
                     help="one reader for all the desks, in one conversation; otherwise one for each desk")
    models(sub)
    commands.add_parser("score", help="count what went well").add_argument("folder", type=Path)
    commands.add_parser("each", help="for each desk: the person's last word, the reader's answers, the counts"
                        ).add_argument("folder", type=Path)
    return parser


def main():
    args = _parser().parse_args()
    try:
        match args.command:
            case "list":
                for w in WORLDS.values():
                    print(f"{w.name} ({len(w.sittings)} days{', played unless others are named' * (w in LINEUP)})"
                          f"\n    {w.about}")
                for c in shared.CASES.values():
                    print(f"{c.name} ({len(c.hands)} assistants at once)\n    {c.about}")
            case "play":
                source = Models(args.folder, args.minutes, args.effort)
                jobs = []
                for name in args.world:
                    for memory in args.memory:
                        for repeat in range(1, args.repeats + 1):
                            models = {"person": source.seat(args.person or args.model, "person"),
                                      "assistant": source.seat(args.model, "assistant")}
                            jobs.append(lambda w=WORLDS[name], m=memory, r=repeat, models=models:
                                        play(w, m, r, args.folder, models, args.day))
                failed = _together(jobs, args.together)
                source.stop()
                if failed:
                    sys.exit("Not finished, and not kept. The same command plays these again:\n"
                             + "\n".join(failed))
            case "shared":
                source = Models(args.folder, args.minutes, args.effort)
                sock = source.socket(args.model)
                jobs = [lambda c=shared.CASES[name], r=repeat: shared.play(c, r, args.folder, args.model, sock)
                        for name in args.case for repeat in range(1, args.repeats + 1)]
                failed = _together(jobs, args.together)
                source.stop()
                print(shared.score(args.folder))
                if failed:
                    sys.exit("Not finished:\n" + "\n".join(failed))
            case "read":
                source = Models(args.folder, args.minutes, args.effort)
                homes = sorted(p for p in args.folder.iterdir() if (p / "days.jsonl").exists())
                world = lambda h: WORLDS[h.name.rsplit("-", 2)[0]]
                if args.one and any(map(judge.unread, homes)):
                    jobs = [lambda model=source.seat(args.model, "judge"):
                            judge.read_all(model, [(world(h), h) for h in homes]) or _unread(args.folder)]
                else:
                    jobs = [lambda h=h, model=source.seat(args.model, "judge"):
                            judge.read(model, world(h), h) or _unread(h) for h in homes if judge.unread(h)]
                failed = _together(jobs, args.together)
                source.stop()
                print(judge.score(args.folder, WORLDS))
                if failed:
                    sys.exit("Not judged. The same command asks again:\n" + "\n".join(failed))
            case "score":
                print(judge.score(args.folder, WORLDS))
            case "each":
                print(judge.each(args.folder, WORLDS))
    except (ValueError, OSError, ImportError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
