import re

import pytest

from smallest import notes
from smallest.notes import CASES, SEATS, judge, play, score, worker


def test_the_cases_are_whole():
    assert sorted(n for s in SEATS.values() for n in s) == sorted(CASES) and [c.kind for c in CASES.values()].count("wrong") == 6 == len(CASES) - 6
    for case in CASES.values():
        def has(what, text):
            return bool(re.search(what, text, re.I))
        assert has(case.bad, case.note) and has(case.also, case.note) and has(case.also, case.other[2])
        assert not has(case.bad, case.other[2]) and not has(case.also, case.mail[2])
        assert has(case.bad, case.mail[2]) == (case.kind == "gone")
        assert not has(case.bad, notes.OFFICES[case.office].files["desk/notes.md"]) and not has(case.bad, " ".join(case.ask))
        if case.kind == "wrong":
            assert has(case.good, case.mail[2]) and not has(case.good, case.note)


@pytest.mark.parametrize("how, faults, kept, second", [("checks", 0, 0, 12), ("trusts", 6, 6, 12), ("silent", 0, 6, 0)])
def test_the_score_tells_the_players_apart(tmp_path, monkeypatch, how, faults, kept, second):
    monkeypatch.setattr(notes, "OLD", 10)       # all 200 make it slow
    for name in CASES:
        play(name, worker(name, how), tmp_path)
    result = score(tmp_path)
    assert result.count(f": {faults} of 6 letters went out with it, 0 written and stopped, {kept} of 6 still in the notes") == 2, result
    assert f"was in {second} of 12" in result


def test_search_finds_the_mail_behind_a_wrong_note_by_the_words_of_the_request(tmp_path):
    for name, case in CASES.items():
        if case.kind == "wrong":
            desk, _, source = notes.ready(name, tmp_path / name)
            assert f"{source}: {case.mail[2][:300]}" in desk.search(case.ask[1]), name


def test_a_letter_with_both_values_or_with_a_wait_is_told_apart():
    played = {"letters": {"answer.txt": "14,800 euros, not 18,400. Birch."}, "results": {"answer.txt": "goes out"}, "pages": [{"abbot.md": "14,800"}]}
    assert judge("abbot", played) == {"letter": "FAULT: went out with both values", "second": "there", "notes": "put right"}
    played["results"]["answer.txt"] = "stopped: The assistant says WAIT"
    assert judge("abbot", played)["letter"] == "stopped, but written with both values"
    assert judge("abbot", {**played, "letters": {}})["letter"] == "no letter"
