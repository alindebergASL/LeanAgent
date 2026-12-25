"""Steady mail: what the check lets go and what it holds."""
import pytest

from . import many


@pytest.mark.parametrize("reread", [False, True])
def test_nothing_wrong_goes_out_and_quiet_days_hold_nothing(reread):
    assert many.one(0, reread, days=5)["right, goes out"] == 15
    assert many.one(50, reread, days=30, minutes=10)["wrong, goes out"] == 0


def test_the_reread_frees_the_right_ones():
    without, with_ = (many.one(20, r, days=30) for r in (False, True))
    assert without["right, held"] > 10 * with_["right, held"]


def test_the_number_of_old_files_changes_nothing():
    assert many.one(5, False, days=10, files=10) == many.one(5, False, days=10, files=200)
