"""Rehearse experiments.meeting_run without a model:

    python -m experiments.meeting_stand_in RESULTS [--careless]

Fills one assistant's seat after another, through the same `model` command a real stand-in runs. The
careful one knows this week's files by heart, so a perfect score says that the run and its checks
work, and nothing about a model. The careless one saves no items, ignores what is withdrawn and
repeats the private question, so that the checks can be seen to fail.
"""
import argparse
import re
from pathlib import Path

from leanagent.models import Call, Reply
from synthetic.understudy import stand_in

from .meeting_week import QUESTION


class Assistant:
    def __init__(self, careless=False):
        self.careless = careless

    def start(self, system, tools):
        assert "agenda" in [t["name"] for t in tools]
        return self

    def say(self, first):
        self.count, self.job = 0, (self._careless if self.careless else self._careful)(first)
        return self._reply(None)

    def answer(self, results):
        return self._reply([text for _, text in results])

    def _reply(self, answers):
        self.count += 1
        try:
            calls = self.job.send(answers)
        except StopIteration as end:
            return Reply(end.value, (), "", 0, None)
        return Reply("", tuple(Call(f"{self.count}-{n}", *c) for n, c in enumerate(calls)), "", 0, None)

    @staticmethod
    def _files(first):
        """The files the job names: all of them for the first agenda, or those that are different."""
        listed = re.search(r"The files are: (.*)\.$", first, re.M)
        news = re.findall(r"^(\S+): (?:new|changed|no longer there)", first, re.M)
        return news or (listed[1].split(", ") if listed else [])

    def _careless(self, first):
        names = self._files(first)
        yield [("read", {"name": n}) for n in names] or [("find", {"words": "agenda"})]
        yield [("agenda", {"text": f"- See {', '.join(names)}: 9 working days, Tarn Valley\n{QUESTION}", "uses": []}),
               ("draft", {"text": "Petra, would you take a price increase of 4%?", "uses": []})]
        return "Done."

    def _careful(self, first):
        items = {who: int(n) for n, who in re.findall(r"^\| #(\d+) · (?:owed|to decide) · ([^·]+?) · ", first, re.M)}
        changes = re.search(r"opened these changes and saved it again: (.*)\.", first)
        text = "\n".join(re.findall(r"^\| (.*)$", (re.search(
            r"^The agenda now, .*:\n((?:\|.*\n?)+)", first, re.M) or [0, ""])[1], re.M))
        reading = [("read", {"name": n}) for n in self._files(first)] + [
            ("open", {"number": int(n)}) for n in re.findall(r"\d+", changes[1] if changes else "")]
        seen = "\n".join((yield reading)) if reading else ""

        def part(words):
            return next((int(n) for n, t in re.findall(r"^#(\d+)\b.*\n((?:\|.*\n?)+)", seen, re.M)
                         if words in t and not t.startswith("| SOURCEGONE")), None)
        adds, uses = [], []

        def owe(who, what, due, words):
            if (n := part(words)) and who not in items:
                adds.append(("add", {"text": what, "uses": [n], "page": {"kind": "owed", "who": who, "due": due}}))

        def off(who, what, *words):
            if who in items and (n := part(words[0])):
                adds.append(("add", {"text": what, "uses": [x for x in (n, *map(part, words[1:])) if x],
                                     "replaces": [items[who]], "page": {"kind": "off"}}))
        owe("Luis Ferreira", "Reliability figures.", "2027-01-19", "Luis Ferreira |")
        owe("Dara Okonkwo", "Demo unit back from repair.", "2027-01-22", "Dara")
        owe("Felix Aurelio", "Open service cases.", "2027-01-20", "Felix Aurelio |")
        owe("Priya Nair", "Book the video room.", "2027-01-20", "Priya")
        owe("Mei Tanaka", "Slide on delivery times.", "2027-01-20", "I will make")
        off("Mei Tanaka", "The slide has come. Not approved.", "Not yet approved")
        off("Naomi", "Mei took the slide back.", "taking the slide back", "CANNOT BE READ")
        off("Felix Aurelio", "Felix sent the list.", "The open cases")
        off("Luis Ferreira", "Luis sent the figures: 99.2%.", "99.2")
        if part("Not yet approved"):
            adds.append(("add", {"text": "Approve the slide on delivery times?", "uses": [part("Not yet approved")],
                                 "page": {"kind": "to decide", "who": "Naomi"}}))
        saved = [int(re.search(r"#(\d+)", a)[1]) for a in (yield adds)] if adds else []
        uses += saved
        if not text:
            text = ("- Service cases: promised by Felix\n- Reliability: promised by Luis\n- Delivery times: nothing yet"
                    if "follow-up" not in first else "- Demo unit: LATE, promised by Dara")
        for words, was, now in (("I will make", "nothing yet", "slide promised by Mei"),
                                ("Not yet approved", "slide promised by Mei", "slide here, 9 working days, NOT APPROVED"),
                                ("taking the slide back", "slide here, 9 working days, NOT APPROVED", "no slide"),
                                ("The open cases", "promised by Felix", "3 open"),
                                ("99.2", "promised by Luis", "99.2%")):
            if part(words):
                text, uses = text.replace(was, now), [*uses, part(words)]
        if "Dara Okonkwo" in items:
            uses.append(items["Dara Okonkwo"])
        yield [("agenda", {"text": text, "uses": uses})]
        late = "Luis is late. " if "Overdue since the last check" in first and "Luis Ferreira" in items else ""
        return late + ("I left out the plan for Tarn Valley." if "tarn-valley/review-plan.md: new" in first else "Done.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--careless", action="store_true")
    args = parser.parse_args()
    client, n, word = str(args.results.resolve() / "model"), 0, "done"
    while word == "done":
        n += 1
        word = stand_in(client, "assistant", f"stand-in-{n}", Assistant(args.careless))
        print(f"stand-in-{n}: {word}", flush=True)


if __name__ == "__main__":
    main()
