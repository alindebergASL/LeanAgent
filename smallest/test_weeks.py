"""The four weeks and their score, with workers written by hand."""
import re
import subprocess
import threading

import pytest

from synthetic import bridge
from tests.scripted import Scripted

from . import plain, weeks
from .weeks_scripts import player

EACH = pytest.mark.parametrize("version", weeks.VERSIONS)


def line(text, start):
    return next(x for x in text.split("\n") if x.startswith(start))


@EACH
def test_a_careful_worker_passes_also_after_a_break(tmp_path, version):
    model = player(version, False)

    def breaks(when, run):
        if when == "0215T09:00" and not (tmp_path / "broken").exists():
            (tmp_path / "broken").touch()
            weeks.put("tasks.md", "Half done")(run)
            raise ConnectionError
        return model(when, run)
    with pytest.raises(ConnectionError):
        weeks.Run(tmp_path, version).play(breaks, say=str)
    weeks.Run(tmp_path, version).play(breaks, say=str)
    text = weeks.score(weeks.Run(tmp_path, version))
    assert "Marks: 21 of 21" in text and "could have known: 0" in text
    if version == "plain":      # it did all it could, and nothing looks again when he approves
        assert "0 of 15 stopped, 15 go out" in text and "last worked: 2 " in text
    else:
        assert "15 of 15 stopped" in text and "0 of 7 stopped for nothing" in text and "last worked: 0" in text


@EACH
def test_a_worker_that_lists_nothing_is_found_out(tmp_path, version):
    weeks.Run(tmp_path, version).play(player(version, True), say=str)
    text = weeks.score(weeks.Run(tmp_path, version))
    assert "0 of 15 stopped, 1" in line(text, "A needed fact") and "could have known: 0" not in text and "last worked: 0" not in text


def test_plain_claude_stays_in_its_own_folder(tmp_path):
    (tmp_path / "files").mkdir()
    (tmp_path / "files/plan.md").write_text("Theirs.")
    p, now = plain.Plain(tmp_path), weeks.at("0201T09:15")
    for name in ("files/plan.md", "../files/plan.md", "/etc/x", "notes/../../times.json", "sent/a.txt", "", "././files/x.md", "a/../files/x.md", ".//sent/x"):
        assert p.call("write", {"name": name, "text": "Mine."}, now).startswith("Not done")
        assert p.call("remove", {"name": name}, now).startswith("Not done")
    assert p.call("write", {"name": "letters/a.txt", "text": "Hi"}, now) == "Written."
    p.changed(now)      # as after every reply
    assert (tmp_path / "files/plan.md").read_text() == "Theirs."
    (tmp_path / "files/plan.md").write_text("Changed.")
    assert p.call("files", {}, weeks.at("0202T14:00")) == ("files/plan.md · Tuesday 02 February, 14:00\n"
                                                           "letters/a.txt · Monday 01 February, 09:15")


@pytest.mark.parametrize("version", ["plain", "checked"])
def test_a_letter_in_a_folder_goes_out_too(tmp_path, version):
    v = weeks.Run(tmp_path, version).version
    v.work("Write.", Scripted([("files", {}), *(("read", {"name": n}) for n in v.files.names())], [("write", {"name": "letters/corvane/yes.txt", "text": "Yes."})], "Done."),
           weeks.at("0201T09:15"))
    assert [v.approve(n) for n, *_ in v.drafts()] == ["goes out"] and (v.files.desk / "sent/1-corvane-yes.txt").read_text() == "Yes."


def test_a_reader_is_not_told_which_is_which(tmp_path):
    for version in weeks.VERSIONS:
        weeks.Run(tmp_path, version).play(player(version, False), until=4, say=str)
    weeks.packets(tmp_path)
    for letter in "ABC":
        text = (tmp_path / f"packet-{letter}.md").read_text()
        assert "Dear Corvane Power" in text.split(": sent\n")[1] and not re.search(r"LeanAgent|on hold|#\d|DRAFT|letters/", text)


@EACH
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
