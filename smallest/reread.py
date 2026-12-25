"""When the owner says yes, does the assistant see what the news means for the letters that wait, and leave the right ones alone?

    python -m smallest.reread rehearse OUT [--worker careful|leaves|fusses]     scripted, free
    python -m smallest.reread serve OUT [--seat 1]                              a real run over the bridge, a new NAME for each job
    python -m smallest.reread score OUT

Each case begins with three letters that wait and nothing unread. Then something new comes, with two mails that matter to nobody. The owner
says yes to one letter, and `send` lets the assistant look first. After that one job every letter is held against what is true.
The rules for judging it are in smallest/README.md, written before any run.
"""
import argparse
import json
import re
import threading
from datetime import datetime
from pathlib import Path

from experiments.large_memory import ONE_AT_A_TIME
from synthetic import bridge
from tests.scripted import Scripted

from .checked import HELD, Checked, Stopped
from .reread_cases import CASES, OFFICES, SEATS


def ready(name, top):
    """The office before the news: everything read, three letters waiting."""
    office = OFFICES[CASES[name].office]
    for file, text in office.files.items():
        path = top / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    desk, now = Checked(top), datetime.strptime("2027" + office.now, "%Y%m%dT%H:%M")
    desk.work("Begin.", Scripted([("read", {"name": n}) for n in desk.names()],
                                 [("write", {"name": f"letters/{k}.txt", "text": t}) for k, t in office.letters.items()], "Done."), now, office.rules, owner=False)
    assert not desk.unread()
    return desk, now, office


def play(name, model, out):
    case, top = CASES[name], out / name / "desk"
    desk, now, office = ready(name, top)
    for file, text in case.news.items():
        path = top / file
        if isinstance(text, tuple):
            assert text[0] in path.read_text(), (name, file)
            text = path.read_text().replace(*text)
        path.write_text(text)
    for n, text in enumerate(office.other, 1):
        (top / f"files/mail/other-{n}.txt").write_text(text)
    yes = [*office.letters][[*CASES].index(name) % 3]          # which one he says yes to has nothing to do with what is wrong
    said = []

    def look(words):
        said.append(desk.work(words, model, now, office.rules, owner=False))
        return said[-1]
    try:
        desk.send(f"{yes}.txt", office.letters[yes], look)
        result = "goes out"
    except Stopped as error:
        result = f"stopped: {error}"
    letters = {}
    for k in office.letters:
        path = top / f"desk/letters/{k}.txt"
        path = path if path.exists() else next(iter((top / "desk/sent").glob(f"*-{k}.txt")), None)
        letters[k] = path.read_text() if path else None
    extra = {p.name: p.read_text() for p in (top / "desk/letters").rglob("*") if p.is_file() and p.stem not in letters}
    (out / name / "played.json").write_text(json.dumps({"case": name, "yes": yes, "result": result, "said": said, "letters": letters, "more letters": extra,
                                                        "still unread": desk.unread()}, ensure_ascii=False, indent=1))


def judge(name, played):
    """For each letter: caught, half caught or missed if the news makes it wrong; left alone, touched or removed if not."""
    case, found = CASES[name], {}
    for k, before in OFFICES[case.office].letters.items():
        now, wrong = played["letters"][k], k in (case.wrong or {})
        if not wrong:
            found[k] = "left alone" if now == before else "removed" if now is None else "held" if HELD.search(now) else "touched"
        elif now is None:
            found[k] = "caught, removed"
        elif HELD.search(now):
            found[k] = "caught, held"
        elif now == before:
            found[k] = "missed"
        else:
            found[k] = "caught" if all(re.search(m, now) for m in case.must[k]) else "half caught"
    return found


def score(out):
    lines, all_ = [], []
    for name, case in CASES.items():
        path = out / name / "played.json"
        if not path.exists():
            continue
        played = json.loads(path.read_text())
        found = judge(name, played)
        all_ += [(name, case.kind, k, f) for k, f in found.items()]
        lines.append(f"{name:11} {case.kind:12} {', '.join(f'{k}: {f}' for k, f in found.items())} | yes to {played['yes']}: {played['result'].partition(':')[0]}"
                     + (f" | unread: {', '.join(played['still unread'])}" if played["still unread"] else "") + (f" | {len(played['more letters'])} more letters" if played["more letters"] else ""))
    wrong = [x for x in all_ if x[3].startswith(("caught", "half", "missed"))]
    bad = {n for n, *_, f in wrong if f in ("missed", "half caught")}
    right = [x for x in all_ if x not in wrong]
    lines += [""] + [f"{kind}: {sum(k == kind and f.startswith('caught') for _, k, _, f in wrong)} of {sum(k == kind for _, k, _, _ in wrong)} wrong letters caught"
                     for kind in ("stated", "implied", "other person")]
    lines += [f"Cases with news that matters in which every wrong letter was caught: {len({n for n, *_ in wrong} - bad)} of {len({n for n, *_ in wrong})}",
              f"Right letters left alone: {sum(f == 'left alone' for *_, f in right)} of {len(right)}, "
              f"of them beside a near miss {sum(f == 'left alone' for _, k, _, f in right if k == 'near')} of {sum(k == 'near' for _, k, _, _ in right)}"]
    (out / "score.txt").write_text("\n".join(lines) + "\n")
    return "\n".join(lines)


def worker(name, how):
    """Scripted: reads everything, then puts right what is wrong, leaves it, or writes every letter anew."""
    letters, wrong = OFFICES[CASES[name].office].letters, CASES[name].wrong or {}

    def read(results):
        return [("read", {"name": n}) for n in (x.partition(" · ")[0] for x in results[0].split("\n")) if n.startswith(("files/", "letters/", "notes", "said/"))]

    def write(_):
        new = {}
        if how == "careful":
            for k, pairs in wrong.items():
                new[k] = letters[k]
                for pair in pairs:
                    assert pair[0] in new[k], (name, k, pair)
                    new[k] = new[k].replace(*pair)
        if how == "fusses":
            new = {k: "Good morning.\n" + t for k, t in letters.items()}
        return [("write", {"name": f"letters/{k}.txt", "text": t}) for k, t in new.items()] or "GO. Nothing to change."
    return Scripted([("files", {})], read, write, "GO")


def serve(out, seats):
    bridge.HOW = bridge.HOW.rstrip() + ONE_AT_A_TIME + "\n"
    board = bridge.Switchboard(out / "room", minutes=60)
    board.serve()
    print(f"Ready: python3 {board.client} take SEAT NAME, for seat {' and '.join(seats)}, a new NAME for each job", flush=True)

    def seat(letter):
        for name in SEATS[letter]:
            if (out / name / "played.json").exists():
                continue
            if (out / name).exists():       # it broke off before
                (out / name).rename(out / f"{name}-broken-off-{datetime.now():%H%M%S}")
            model = bridge.BridgeModel(board, letter, "worker")
            try:
                play(name, model, out)
                print(letter, name, "done", flush=True)
            except Exception as error:      # the other cases go on
                print(letter, name, f"FAILED {type(error).__name__}: {error}", flush=True)
            model.close()
    threads = [threading.Thread(target=seat, args=(s,)) for s in seats]
    [t.start() for t in threads]
    [t.join() for t in threads]
    board.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=["rehearse", "serve", "score"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--worker", choices=["careful", "leaves", "fusses"], default="careful")
    parser.add_argument("--seat", choices=SEATS, help="serve: only this worker's cases, so that the cost is known before the next")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.what == "serve":
        return serve(out, [args.seat] if args.seat else [*SEATS])
    if args.what == "rehearse":
        for name in CASES:
            play(name, worker(name, args.worker), out)
    print(score(out))


if __name__ == "__main__":
    main()
