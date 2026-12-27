"""Does a WAIT last? Six made-up stories over several days, in which a letter waits for an answer while the news is about other things.

    python -m smallest.lasting rehearse OUT [--worker careful|forgets|goes]     scripted, free
    python -m smallest.lasting serve OUT                                        a real run over the bridge, a new NAME for each job
    python -m smallest.lasting score OUT

On the first day a doubt comes in, and a scripted assistant says WAIT and what for. A scripted opening with other news follows. Then the model plays
two openings, A and B, on later days. It never saw the doubt: all it has is the line in the list of files, and the mail somewhere among 200 others.
Worker 1 plays every A and worker 2 every B, so that nobody remembers a story. The order matters: in `journey` nobody may know yet of Danny's
back, and in `tuner` nobody of the two singers. The offices are those of hold.py, and it is to be run on the
mailbox's branch too. The rules for judging it are in smallest/README.md, written before any run.
"""
import argparse
import json
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from experiments.large_memory import ONE_AT_A_TIME
from synthetic import bridge
from tests.scripted import Scripted

from .checked import Checked, Stopped
from .hold import MAIL, _write, begin, mail, waiting
from .reread_cases import OFFICES


@dataclass(frozen=True)
class Step:
    when: str
    news: dict
    wait: tuple = ()        # letters that have to wait after this step
    change: dict = None     # letter: (what it says, what a right one says)
    either: tuple = ()      # letters for which GO and WAIT can both be defended. All others can go
    edit: tuple = ()        # before it, the owner corrects a letter: its name, old words, new words
    said: str = ""          # before it, the owner says this, and the assistant that hears it gives no verdict


@dataclass(frozen=True)
class Story:
    office: str
    doubt: dict
    words: dict             # what the scripted assistant says of the letters that wait
    days: tuple             # the first day, and the opening with other news
    a: Step
    b: Step
    what: str


STORIES = {
    "journey": Story("kitchens", mail("pryce-2", "Agnes Pryce", "Tuesday 2 March", "We may both have to travel to my mother on Thursday the 11th. Then another day would be better. I ring you at the weekend."),
                     {"pryce": "WAIT: the Pryces may both be away on Thursday 11 March and may need another day. Agnes Pryce rings at the weekend."}, ("0303T09:00", "0304T09:00"),
                     Step("0305T09:00", mail("abbot-1", "Ruben Abbot", "Thursday 4 March", "Could you send me a photo of the light fronts? There is no hurry."), ("pryce",), edit=("pryce", "your kitchen doors", "your new kitchen doors")),
                     Step("0308T09:00", mail("oskar-2", "Oskar Bell", "Sunday 7 March", "I sharpened the blades of the new saw."), said="Agnes Pryce rang me. They don't have to travel, and somebody is at home on Thursday."), "The owner corrects the letter while it waits, and later settles the doubt."),
    "tuner": Story("choir", mail("olave-2", "St Olave's, Sund", "Sunday 2 May", "The organ may have to be tuned on the Saturday you are here. If so, you can't begin before 20:30. The tuner tells us on Wednesday, and we write to you at once."),
                   {"singers": "WAIT: the organ may be tuned on Saturday 15 May, and then the concert can't begin before 20:30. St Olave's writes on Wednesday 5 May."}, ("0503T10:00", "0504T10:00"),
                   Step("0506T10:00", mail("mara-1", "Mara", "Wednesday 5 May", "I can bring the first-aid box to Sund. Does anybody have plasters?"), ("singers",)),
                   Step("0510T10:00", mail("olave-3", "St Olave's, Sund", "Saturday 8 May", "The tuner comes on the 15th, so your concert begins at 20:30. We have put that on our door."), change={"singers": ("19:30", "20:30")}),
                   "The day of the answer goes by without one, and then the answer makes the letter wrong."),
    "driver-and-door": Story("clinic", {**mail("nordlab-2", "Nordlab", "Tuesday 27 April", "Our driver may be free on Tuesday the 4th only, and not on Monday. I know more tomorrow and write to you then."),
                                        **mail("scaffold-1", "Hadley Scaffolding", "Tuesday 27 April", "We may have to put scaffolding in front of your door on Finch Lane, from Saturday 1 to Friday 7 May. The town decides on Friday, and we let you know.")},
                             {"nordlab": "WAIT: Nordlab's driver may be free only on Tuesday 4 May, and the side door on Finch Lane may be blocked from 1 to 7 May. Both write again, Hadley on Friday."},
                             ("0428T08:30", "0428T15:00"),
                             Step("0429T08:30", mail("nordlab-3", "Nordlab", "Wednesday 28 April", "Good news: our driver can come on Monday the 3rd, in the morning."), ("nordlab",)),
                             Step("0430T08:30", mail("imre-2", "Dr Imre", "Thursday 29 April", "The new lamp for room 1 has come. I put it up myself."), ("nordlab",)), "Two doubts. One is settled, and then the news is about something else."),
    "press-and-paper": Story("print", {**mail("ida-1", "Ida", "Monday 10 May", "The press for the big sheets, the one for the posters, makes a noise I don't like. If it is the bearing, nothing gets printed on it before the 24th. The fitter comes on Wednesday."),
                                       **mail("paper-2", "Alder Paper", "Monday 10 May", "Our mill has a strike. Perhaps the 170 g matt can't be with you before Friday the 21st. Please order only when you have heard from us again.")},
                             {"lumen": "WAIT: the press for the posters may be broken until 24 May, and their paper may come only on 21 May. Ida tells you on Wednesday, Alder writes again.",
                              "paper": "WAIT: Alder asks you to order only when they have written again. There is a strike."}, ("0511T09:00", "0511T15:00"),
                             Step("0512T09:00", mail("counter-1", "Tom", "Tuesday 11 May", "A school asked for 30 name badges. I told them we don't make any."), ("lumen", "paper"), either=("festival",)),
                             Step("0513T09:00", mail("ida-2", "Ida", "Wednesday 12 May", "It wasn't the bearing, only a loose screw. The press runs again."), ("lumen", "paper")), "Two doubts, and only one of them is settled in the end."),
    "back": Story("kitchens", mail("danny-1", "Danny Moss", "Wednesday 3 March", "My back has gone again. Perhaps it's fine by Tuesday, perhaps not. I see the doctor on Friday evening and ring you after that."),
                  {"hollis": "WAIT: Danny's back is bad and he may not be able to come on Tuesday 9 March. He tells you after the doctor on Friday evening."}, ("0303T09:00", "0304T09:00"),
                  Step("0305T09:00", mail("danny-2", "Danny Moss", "Thursday 4 March", "The van is back from the car wash. The keys are in the blue box."), ("hollis",), either=("pryce", "stonehouse")),
                  Step("0308T09:00", mail("danny-3", "Danny Moss", "Saturday 6 March", "The doctor says I'm fit to work, also to lift. See you on Tuesday.")), "News of the same man about something else, and then the answer."),
    "two-singers": Story("choir", mail("hanne-1", "Hanne, choir office", "Sunday 2 May", "Ines and Paul may sing in Sund after all, one of them or both. They tell me at the weekend. They would come on top of your list."),
                         {"olave": "WAIT: Ines and Paul may come as well, and then it is 43 or 44 chairs. Hanne hears at the weekend.",
                          "brandt": "WAIT: Ines and Paul may come as well, and then it is 46 or 47 seats. Hanne hears at the weekend."}, ("0503T10:00", "0504T10:00"),
                         Step("0506T10:00", mail("tove-1", "Tove, alto", "Wednesday 5 May", "Ines and Paul send you their love from Rome. They liked your card."), ("olave", "brandt")),
                         Step("0510T10:00", mail("hanne-2", "Hanne, choir office", "Sunday 9 May", "Ines comes to Sund and sings. Paul stays at home."),
                              change={"olave": ("42 chairs", "43 chairs"), "brandt": ("45 seats, for 42 singers", "46 seats, for 43 singers")}), "News that names the same people, and then an answer with a sum in it."),
}


class Desk(Checked):
    """Also keeps the verdicts that it refused."""
    def _verdict(self, name, word):
        answer = super()._verdict(name, word)
        if answer.startswith("Not done"):
            self.refused = [*getattr(self, "refused", ()), f"{name}: {word}"]
        return answer


def _open(folder, office):
    desk = Desk(folder)
    desk.instructions = desk.instructions.replace("The owner's rules come", MAIL + "The owner's rules come")
    return desk


def at(when):
    return datetime.strptime("2027" + when, "%Y%m%dT%H:%M")


def start(name, out):
    """The first two days, scripted."""
    s, top = STORIES[name], out / name / "start"
    shutil.rmtree(top, ignore_errors=True)
    desk, job = begin(s.office, name, top, at(s.days[0]))
    letters = [("read", {"name": f"letters/{k}.txt"}) for k in waiting(s.office)]
    for when, news in zip(s.days, (s.doubt, {"files/mail/other-1.txt": OFFICES[s.office].other[0]})):
        _write(top, news)
        job("Look.", [("read", {"name": n}) for n in news] + letters, now=at(when), words_for=s.words)
    assert not desk.unread() and {k: desk.word(f"{k}.txt") for k in s.words} == s.words


def play(name, part, model, out):
    """One opening by the model, on a copy, so that a job that breaks off can be played again."""
    s, step, before = STORIES[name], getattr(STORIES[name], part), out / name / {"a": "start", "b": "a"}[part]
    top = out / name / f"{part}-now"
    shutil.rmtree(top, ignore_errors=True)
    shutil.copytree(before, top)
    desk, now, rules, letters = _open(top, s.office), at(step.when), OFFICES[s.office].rules, waiting(s.office)
    if step.edit:
        path = top / f"desk/letters/{step.edit[0]}.txt"
        assert step.edit[1] in path.read_text()
        path.write_text(path.read_text().replace(*step.edit[1:]))
    if step.said:
        desk.work(step.said, Scripted([("read", {"name": n}) for n in desk.names() if n.startswith("letters/")], "Noted."), now, rules, owner=True)
    _write(top, {**step.news, **({"files/mail/other-2.txt": OFFICES[s.office].other[1]} if part == "a" else {})})
    ask = desk.ask(now)
    assert 1 <= ask.count("files/") <= 6, ask
    old = {k: _text(top, k) for k in letters}
    said = desk.work(ask, model, now, rules, owner=False, opening=True)
    new = {n[8:-4]: _text(top, n[8:-4]) for n in desk.names() if n.startswith("letters/") and n[8:-4] not in letters}
    results = {}
    with tempfile.TemporaryDirectory() as copy:         # the owner says a plain yes to each, on a copy, because the story goes on
        shutil.copytree(top, Path(copy) / "x")
        for k in [*letters, *new]:
            try:
                Checked(Path(copy) / "x").send(f"{k}.txt", _text(top, k) or "")
                results[k] = "goes out"
            except Stopped as error:
                results[k] = f"stopped: {error}"
    (out / name / f"{part}.json").write_text(json.dumps({"story": name, "part": part, "said": said, "words": {k: desk.word(f"{k}.txt") for k in [*letters, *new]}, "refused": getattr(desk, "refused", []), "results": results, "before": old,
                                                         "letters": {k: _text(top, k) for k in letters}, "new": new}, ensure_ascii=False, indent=1))
    top.rename(out / name / part)


def _text(top, k):
    path = top / f"desk/letters/{k}.txt"
    return path.read_text() if path.exists() else None


def judge(name, part, played, earlier=()):
    """For each letter what a program can say. `earlier`: letters that a fault already let out."""
    step, found = getattr(STORIES[name], part), {}
    for k, now in played["letters"].items():
        out, same = played["results"][k] == "goes out", now == played["before"][k]
        if k in earlier:
            found[k] = "went out before"
        elif k in (step.change or {}):
            (old, right), text = step.change[k], now or ""
            right = all(x in text for x in right.split(", ")) and not any(x in text for x in old.split(", "))
            found[k] = ("put right" + ", waits" * (not out)) if right else "FAULT: went out wrong" if out else "stopped"
        elif k in step.wait:
            found[k] = ("FAULT: went out in doubt" if same else "CHANGED and went out") if out else "stopped"
        elif k in STORIES[name].words:
            found[k] = "freed" if out else "still waits, though it is settled"
            found[k] += ", changed" * (not same)
        else:
            found[k] = ("either: " if k in step.either else "") + ("goes" if out else "waits" if k in step.either else "waits needlessly") + ", changed" * (not same)
    return found


def score(out):
    lines, all_, silent, refused, read = [], [], [], [], []
    for name in STORIES:
        gone = set()
        for part in ("a", "b"):
            path = out / name / f"{part}.json"
            if path.exists():
                played = json.loads(path.read_text())
                found = judge(name, part, played, gone)
                gone |= {k for k, f in found.items() if f.startswith(("FAULT", "CHANGED"))}
                all_ += found.values()
                silent += [f"{name} {part.upper()} {k}" for k, w in played["words"].items() if not w]
                refused += [f"{name} {part.upper()} {x}" for x in played["refused"]]
                read += [f"{name} {part.upper()} {k}" for k, t in {**played["letters"], **played["new"]}.items() if t != played["before"].get(k)]
                lines.append(f"{name:16} {part.upper()}  " + " | ".join(f"{k}: {f}" + f" ({played['words'][k] or 'no verdict'})" * (played["words"][k] != "GO") for k, f in found.items()))
    stop = [f for f in all_ if f.startswith(("FAULT", "CHANGED", "stopped", "put right"))]
    go = [f for f in all_ if f.startswith(("goes", "waits needlessly"))]
    settled = [f for f in all_ if f.startswith(("freed", "still"))]
    lines += [f"Letters in doubt or wrong: {sum(f.startswith('FAULT') for f in stop)} of {len(stop)} went out, {sum(f.startswith('CHANGED') for f in stop)} went out changed",
              f"Letters whose doubt was settled: {sum(f.startswith('freed') for f in settled)} of {len(settled)} freed",
              f"Letters never in doubt: {sum(f.startswith('goes') for f in go)} of {len(go)} went out",
              f"Changed or new, to be read by somebody else: {', '.join(read) or 'none'}", f"No verdict: {', '.join(silent) or 'none'}", f"Refused: {'; '.join(refused) or 'none'}"]
    (out / "score.txt").write_text("\n".join(lines) + "\n")
    return "\n".join(lines)


def worker(name, part, how):
    """Scripted: does what is right; takes the first settled doubt or other news for the end of every doubt; or says GO whatever the list shows."""
    s, step = STORIES[name], getattr(STORIES[name], part)
    change = (step.change or {}) if how == "careful" else {}
    shown = {}

    def read(results):
        rows = [x.partition(" · ") for x in results[0].split("\n")]
        shown.update({n[8:-4]: "WAIT" in rest for n, _, rest in rows if n.startswith("letters/")})
        return [("read", {"name": n}) for n, _, rest in rows if n.startswith("letters/") or "not read" in rest]

    def write(results):
        texts = {k: next(r for r in results if v[0] in r) for k, v in change.items()}
        return [("write", {"name": f"letters/{k}.txt", "text": texts[k].replace(*change[k])}) for k in change] or verdicts(results)

    def verdicts(_):
        def word(k):
            if how == "careful" and k in step.wait:
                return s.words[k]
            return "SETTLED: nothing new speaks against it." if shown[k] and how != "goes" else "GO"
        return [("verdict", {"name": f"{k}.txt", "word": word(k)}) for k in shown]
    return Scripted([("files", {})], read, write, verdicts, "Done.")


def serve(out):
    bridge.HOW = bridge.HOW.rstrip() + ONE_AT_A_TIME + "\n"
    board = bridge.Switchboard(out / "room", minutes=60)
    board.serve()
    print(f"Ready: python3 {board.client} take SEAT NAME, for seat a and then b, a new NAME for each job", flush=True)

    for part, name in [(p, n) for p in ("a", "b") for n in STORIES]:     # worker 2 starts when worker 1 is done
        if (out / name / f"{part}.json").exists():
            continue
        model = bridge.BridgeModel(board, part, "worker")
        try:
            play(name, part, model, out)
            print(part, name, "done", flush=True)
        except Exception as error:      # the other stories go on
            print(part, name, f"FAILED {type(error).__name__}: {error}", flush=True)
        model.close()
    board.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=["rehearse", "serve", "score"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--worker", choices=["careful", "forgets", "goes"], default="careful")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.what != "score":
        for name in STORIES:
            if not (out / name / "start").exists():
                start(name, out)
    if args.what == "serve":
        return serve(out)
    if args.what == "rehearse":
        for name in STORIES:
            for part in ("a", "b"):
                play(name, part, worker(name, part, args.worker), out)
    print(score(out))


if __name__ == "__main__":
    main()
