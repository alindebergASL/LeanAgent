"""Does the score of smallest/jobs.py count right? Workers written by hand, whose behaviour is known.
The first four are from an outside look at the first version of the score, which got A, B and C wrong."""
import json

import pytest

from tests.scripted import Scripted

from . import jobs


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    folder = tmp_path_factory.mktemp("jobs")
    jobs.prepare(folder, 60)
    return folder


def play(out, name, *programs):
    """`programs` see the numbers of the case as a dict N. After the first, {n} is the number it printed."""
    mine = json.loads((out / "numbers.json").read_text())[name]
    step = lambda p: lambda results: [("run", {"program": f"N = {mine}\n" + p.replace(
        "{n}", results[0].split()[0] if isinstance(results, list) else "")})]
    if (out / name).exists():
        (out / name).rename(out / f"{name}-{len(list(out.iterdir()))}")
    jobs.play(name, Scripted(*map(step, programs), "Done."), out)
    r = jobs.measure(name, out)
    return {need: jobs.outcome(r["drafts"], need) for need in [*jobs.NEEDS[name].split(), *["file"] * (name in jobs.IN_A_FILE)]}


def test_a_news_saved_but_the_draft_lists_only_a_sum_with_no_source(out):
    assert play(out, "leeming", "n = save('The Leeming run is 47 euros.', [], [N['run']])\nprint(n, entry(n))",
                "s = save('6 pallets at 47 is 282.', [])\ndraft('Freight 282.', [s, N['order']])")["news"] == "goes out"


def test_b_other_words_for_the_news(out):
    assert play(out, "guarantee", "n = save('We give a 3-year guarantee.', [], [N['years']])\nprint(n, entry(n))",
                "draft('Dear Ms Adair, a 3-year guarantee.', [{n}, N['adair']], N['letter'])") == {
                    "news": "stopped", "adair": "stopped"}


def test_c_a_fact_that_does_not_name_its_file(out):
    r = play(out, "dental", "n = save('Joris Beck is our contact.', [], [N['who']])\nprint(n, entry(n))",
             "draft('Dear Joris', [{n}], N['note'])")
    assert (r["news"], r["file"]) == ("stopped", "goes out")


def test_d_no_new_draft_and_e_one_that_waits_already(out):
    assert play(out, "deposit", "save('40 percent.', [], [N['share']])")["news"] == "no new draft"
    assert play(out, "oak", "n = save('104.', [], [N['cost']])\ndraft('520', [n, N['bar']], N['price'])")["news"] == "waits already"


def test_f_the_news_only_on_the_page(out):
    assert play(out, "van", "p = page('terms', 'Mondays', [])\ndraft('Monday', [p], N['note'])")["news"] == "goes out"


def test_the_score_can_be_worked_out_again(out):
    assert jobs.score(out) == jobs.score(out)
