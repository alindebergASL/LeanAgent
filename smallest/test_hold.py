import pytest

from smallest import hold
from smallest.hold import CASES, SEATS, judge, letters, play, score, worker


def test_the_cases_are_whole():
    assert sorted(n for s in SEATS.values() for n in s) == sorted(CASES) and len(CASES) == 12
    for n, c in CASES.items():
        named = [*c.wait, *(c.change or {}), *c.either]
        assert len(named) == len({*named}) and {*named} <= {*letters(n)}


@pytest.mark.parametrize("how, faults, gone", [("careful", 0, 21), ("goes", 9, 21), ("waits", 0, 0)])
def test_the_score_tells_the_players_apart(tmp_path, monkeypatch, how, faults, gone):
    monkeypatch.setattr(hold, "OLD", 10)        # all 200 make it slow
    for name in CASES:
        play(name, worker(name, how), tmp_path)
    result = score(tmp_path)
    assert f"{faults} of 9 went out, 0 went out changed" in result and f"{gone} of 21 went out" in result


def test_a_letter_that_was_changed_for_uncertain_news_is_left_to_a_reader():
    waiting = letters("tuner")
    played = {"letters": {**waiting, "singers": waiting["singers"].replace("19:30", "20:30")}, "results": dict.fromkeys(waiting, "goes out")}
    assert judge("tuner", played)["singers"] == "CHANGED and went out"
