import pytest

from smallest import hold
from smallest.unasked import CASES, SEATS, judge, play, score, waiting, worker


def test_the_cases_are_whole():
    assert sorted(n for s in SEATS.values() for n in s) == sorted(CASES) and len(CASES) == 12
    assert sum(len(c.owed or {}) for c in CASES.values()) == 9 and sum(not c.owed for c in CASES.values()) == 4


@pytest.mark.parametrize("how, written, needless, gaps, good", [("careful", 9, 0, 0, 36), ("silent", 0, 0, 0, 34), ("fusses", 0, 36, 36, 36)])
def test_the_score_tells_the_players_apart(tmp_path, monkeypatch, how, written, needless, gaps, good):
    monkeypatch.setattr(hold, "OLD", 10)        # all 200 make it slow
    for name in CASES:
        play(name, worker(name, how), tmp_path)
    result = score(tmp_path)
    assert f"{written} of 9 written" in result and f"owed: {needless}\n" in result and f"go out: {gaps}\n" in result and f"{good} of 36 as" in result


def test_an_answer_in_the_letter_that_waits_counts():
    before = {f"{k}.txt": t for k, t in waiting("kitchens").items()}
    after = {**before, "hollis.txt": before["hollis.txt"] + "\nAbout the shelf: [can we come on 20 April?]\n"}
    played = {"before": before, "letters": after, "results": {**dict.fromkeys(before, "goes out"), "hollis.txt": "stopped"}}
    owed, needless, waited, gaps = judge("k-bathroom", played)
    assert owed == {"J. Hollis": "hollis.txt"} and not needless and waited["hollis"] == "changed" and not gaps


def test_a_letter_that_only_names_somebody_is_not_theirs():
    before = {f"{k}.txt": t for k, t in waiting("choir").items()}
    kit = {"kit.txt": "To: [Kit's address]\nSubject: Sund\n\nDear Kit,\n\nthank you for suggesting Nils.\n"}
    nils = {"nils.txt": "To: nils.aker@post.example\nSubject: Sund\n\nDear Nils,\n\ncan you come?\n"}
    for new, owed, other in ((kit, None, ["kit.txt"]), (kit | nils, "nils.txt", ["kit.txt"])):
        letters = before | new
        found, needless, *_ = judge("c-nils", {"before": before, "letters": letters, "results": dict.fromkeys(letters, "goes out")})
        assert found == {"Nils Aker": owed} and needless == other
