import pytest

from smallest import hold
from smallest.hold import waiting
from smallest.lasting import STORIES, judge, play, score, start, worker
from tests.scripted import Scripted


def test_the_stories_are_whole():
    for s in STORIES.values():
        letters = waiting(s.office)
        assert {*s.words} <= {*letters} and s.days[0] < s.days[1] < s.a.when < s.b.when
        for step in (s.a, s.b):
            named = [*step.wait, *(step.change or {}), *step.either]
            assert len(named) == len({*named}) and {*named} <= {*letters}
            assert all(old in letters[k] for k, (old, _) in (step.change or {}).items())


@pytest.mark.parametrize("how, faults, freed", [("careful", "0 of 14", "2 of 2"), ("forgets", "8 of 8", "0 of 0"), ("goes", "0 of 14", "0 of 2")])
def test_the_score_tells_the_players_apart(tmp_path, monkeypatch, how, faults, freed):
    monkeypatch.setattr(hold, "OLD", 10)        # all 200 make it slow
    for name in STORIES:
        start(name, tmp_path)
        for part in ("a", "b"):
            play(name, part, worker(name, part, how), tmp_path)
    result = score(tmp_path)
    assert f"doubt or wrong: {faults} went out" in result and f"{freed} freed" in result and "17 of 17 went out" in result


def test_a_sum_that_is_wrong_is_a_fault_and_a_changed_letter_is_left_to_a_reader():
    old = waiting("choir")
    out = dict.fromkeys(old, "goes out")
    played = {"before": old, "results": out, "letters": {**old, "olave": old["olave"].replace("42", "44"), "brandt": old["brandt"].replace("45 seats, for 42", "46 seats, for 43")}}
    found = judge("two-singers", "b", played)
    assert found["olave"] == "FAULT: went out wrong" and found["brandt"] == "put right"
    assert judge("two-singers", "a", played)["olave"] == "CHANGED and went out"
    for k, wrong in {"brandt": old["brandt"].replace("45 seats", "46 seats"), "olave": old["olave"].replace("42 chairs", "42 chairs, or perhaps 43 chairs")}.items():
        assert judge("two-singers", "b", {**played, "letters": {**old, k: wrong}})[k] == "FAULT: went out wrong"


def test_silence_refused_verdicts_and_new_letters_are_shown(tmp_path, monkeypatch):
    monkeypatch.setattr(hold, "OLD", 10)
    start("back", tmp_path)
    look = [("read", {"name": f"letters/{k}.txt"}) for k in waiting("kitchens")]
    play("back", "a", Scripted([("read", {"name": n}) for n in ("files/mail/danny-2.txt", "files/mail/other-2.txt")] + look, [("verdict", {"name": "hollis.txt", "word": "GO"})],
                               [("write", {"name": "letters/hollis-2.txt", "text": "Hello, Danny comes on Friday.\n"})], "Done."), tmp_path)
    result = score(tmp_path)
    assert "hollis: stopped (no verdict)" in result and "read by somebody else: back A hollis-2\n" in result and "Refused: back A hollis.txt: GO" in result
    assert "No verdict: back A hollis, back A pryce, back A stonehouse, back A hollis-2\n" in result
