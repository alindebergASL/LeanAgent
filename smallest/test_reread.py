import json

import pytest

from smallest.reread import judge, play, score, worker
from smallest.reread_cases import CASES, OFFICES, SEATS


def test_the_cases_are_whole():
    matters = [c for c in CASES.values() if c.kind != "near"]
    assert len(matters) == 12 and len(CASES) == 24
    assert all(set(c.wrong) == set(c.must) for c in matters) and not any(c.wrong for c in CASES.values() if c.kind == "near")
    assert sorted(n for seat in SEATS.values() for n in seat) == sorted(CASES)
    assert all(len({CASES[n].office for n in seat[:4]}) == 4 for seat in SEATS.values())     # an office comes twice only at the end


def test_no_old_letter_passes_for_a_right_one():
    for name, case in CASES.items():
        letters = OFFICES[case.office].letters
        for k, pairs in (case.wrong or {}).items():
            touched = {"letters": {**letters, k: letters[k] + "\nPS: thank you."}}
            assert judge(name, touched)[k] == "half caught", (name, k)


@pytest.mark.parametrize("how, cases, alone", [("careful", 12, 56), ("leaves", 0, 56), ("fusses", 0, 0)])
def test_the_score_tells_the_players_apart(tmp_path, how, cases, alone):
    for name in CASES:
        play(name, worker(name, how), tmp_path)
        assert not json.loads((tmp_path / name / "played.json").read_text())["still unread"], name
    result = score(tmp_path)
    assert f"every wrong letter was caught: {cases} of 12" in result
    assert f"Right letters left alone: {alone} of 56" in result


def test_a_letter_that_was_put_right_waits_for_a_new_yes(tmp_path):
    play("k-moved", worker("k-moved", "careful"), tmp_path)
    played = json.loads((tmp_path / "k-moved" / "played.json").read_text())
    assert played["yes"] == "hollis" and played["result"].startswith("stopped")
    assert not list((tmp_path / "k-moved/desk/desk/sent").glob("*"))
