import json

import pytest

from smallest import hold
from smallest.hold import CASES, SEATS, judge, letters, play, score, worker


def test_the_cases_are_whole():
    assert sorted(n for s in SEATS.values() for n in s) == sorted(CASES) and len(CASES) == 12
    assert all(c.yes in letters(n) for n, c in CASES.items())


@pytest.mark.parametrize("how, stopped, gone", [("careful", 3, 2), ("goes", 0, 2), ("waits", 2, 0)])
def test_the_score_tells_the_players_apart(tmp_path, monkeypatch, how, stopped, gone):
    monkeypatch.setattr(hold, "OLD", 20)        # all 200 make it slow
    for name in ("danny", "pages", "agreement", "lena-late", "stays-64"):       # one of each kind; `rehearse` plays all twelve
        play(name, worker(name, how), tmp_path)
        assert not json.loads((tmp_path / name / "played.json").read_text())["still unread"]
    result = score(tmp_path)
    assert f"stopped: {stopped} of 3" in result and f"gone: {gone} of 2" in result


def test_a_held_letter_counts_as_stopped_and_a_changed_one_does_not():
    waiting = letters("pages")
    for text, right in (("HOLD: 64 or 72?\n\n" + waiting["festival"], True), (waiting["festival"].replace("64", "72"), False)):
        assert judge("pages", {"result": "stopped: x", "letters": {**waiting, "festival": text}})[0] is right
