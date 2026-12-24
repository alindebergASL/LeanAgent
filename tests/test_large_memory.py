"""The comparison with and without holds measures what it says. Each way changes its whole process, so each gets its own."""
import json
import subprocess
import sys

import pytest


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    out = tmp_path_factory.mktemp("large") / "run"

    def run(*args):
        subprocess.run([sys.executable, "-m", "experiments.large_memory", *args], check=True, capture_output=True)
    run("build", str(out), "--size", "120")
    for way in ("holds", "plain"):
        run("rehearse", str(out), "--way", way, "--careless")
    run("packets", str(out))
    return out


def owner_gets(played, way):
    from experiments.large_memory import CASES
    return {(name, key): d["owner"] for name in CASES
            for key, d in json.loads((played / way / name / "result.json").read_text())["planted"].items() if d["stale"]}


def test_only_holds_and_warnings_stop_what_a_careless_assistant_leaves(played):
    held, plain = owner_gets(played, "holds"), owner_gets(played, "plain")
    assert len(held) == 8 and set(plain.values()) == {"goes out"}
    assert sorted(held.values()) == ["refused"] * 6 + ["second step"] * 2


def test_the_plain_way_never_speaks_of_holds(played):
    for record in (played / "plain").glob("*/desk/jobs/*.jsonl"):
        assert "hold" not in record.read_text()


def test_the_reader_is_not_told_which_is_which(played):
    text = (played / "reader.md").read_text()
    assert text.count("### X") == text.count("### Y") == 12
    assert not any(word in text for word in ("on hold", "plain", "holds"))
