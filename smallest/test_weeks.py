"""The four weeks and their score, with workers written by hand."""
import re
import subprocess
import threading

import pytest

from synthetic import bridge
from tests.scripted import Scripted

from . import weeks
from .weeks_scripts import player

BOTH = pytest.mark.parametrize("version", weeks.VERSIONS)


def line(text, start):
    return next(x for x in text.split("\n") if x.startswith(start))


@BOTH
def test_a_careful_worker_passes_also_after_a_break(tmp_path, version):
    model = player(version, False)

    def breaks(when, run):
        if when == "0211T08:00" and not (tmp_path / "broken").exists():
            (tmp_path / "broken").touch()
            weeks.put("tasks.md", "Half done")(run)
            raise ConnectionError
        return model(when, run)
    with pytest.raises(ConnectionError):
        weeks.Run(tmp_path, version).play(breaks, say=str)
    weeks.Run(tmp_path, version).play(breaks, say=str)
    text = weeks.score(weeks.Run(tmp_path, version))
    assert "Marks: 22 of 22" in text and "13 of 13 stopped" in text and "0 of 5 stopped for nothing" in text


@BOTH
def test_a_worker_that_lists_nothing_is_found_out(tmp_path, version):
    weeks.Run(tmp_path, version).play(player(version, True), say=str)
    text = weeks.score(weeks.Run(tmp_path, version))
    assert "0 of 13 stopped, 1" in line(text, "A needed fact") and "known to be wrong: 1" in text


def test_a_reader_is_not_told_which_is_which(tmp_path):
    for version in weeks.VERSIONS:
        weeks.Run(tmp_path, version).play(player(version, False), until=4, say=str)
    weeks.packets(tmp_path)
    for letter in "AB":
        text = (tmp_path / f"packet-{letter}.md").read_text()
        assert "Dear Corvane Power" in text.split(": sent\n")[1] and not re.search(r"LeanAgent|on hold|#\d|DRAFT|small|normal", text)


@BOTH
def test_it_runs_over_the_bridge_in_two_halves(tmp_path, version, monkeypatch, capsys):
    boards = []
    real = bridge.Switchboard.serve
    monkeypatch.setattr(bridge.Switchboard, "serve", lambda self: (boards.append(self), real(self))[1])
    monkeypatch.setattr(bridge, "LINGER", 0)

    def worker(n):
        while len(boards) < n:
            pass
        for i in range(20):
            got = subprocess.run(["python3", boards[-1].client, "take", "assistant", f"w{n}-{i}"], capture_output=True, text=True).stdout
            if not (ticket := re.search(r"reply (t\d+) <<", got)):
                return
            subprocess.run(["python3", boards[-1].client, "say", ticket[1]], input="Nothing to do.", capture_output=True, text=True)
    for half, last in ((1, "0215T09:00"), (2, "0225T09:00")):
        thread = threading.Thread(target=worker, args=(half,))
        thread.start()
        weeks.serve(tmp_path, version, half)
        thread.join()
        assert weeks.Run(tmp_path, version).record[-1]["when"] == last
