"""Our sums against what others have measured. The files in measured/ name who measured it, and under which license."""

import csv
from pathlib import Path

import pytest

from bonkbuild.things import water
from bonkbuild.things.judge import STUFF

HERE = Path(__file__).parent / "measured"


def rows(name):
    lines = [x for x in (HERE / name).read_text(encoding="utf-8").splitlines() if not x.startswith("#")]
    return [{k: v if k == "hull" else float(v) for k, v in r.items()} for r in csv.DictReader(lines)]


def drag_of(r):
    """Our drag of a hull as in the towing tank, per 1000 of its weight."""
    long = r["rn"] * water.NU / (r["fn"] * (9.81) ** 0.5)
    long = long ** (2 / 3)  # the length that gives this Froude and this Reynolds number together
    volume = (long / r["slender"]) ** 3
    f = water.Float(0, 0, 0, 0, 0, 180, long * 1000, 0, r["wet"] * volume ** (2 / 3) * 1e6, volume * 1e9)
    return f.drag(r["fn"] * (9.81 * long) ** 0.5) / (998 * 9.81 * volume) * 1000


@pytest.mark.parametrize(("low", "high"), [(0.12, 0.3), (0.3, 0.45), (0.45, 0.65), (0.65, 1.2)])
def test_the_drag_of_a_boat(low, high):
    ratios = sorted(drag_of(r) / r["pull"] for r in rows("hulls.csv") if low <= r["fn"] < high)
    n = len(ratios)
    assert n > 90
    assert ratios[n // 2] == pytest.approx(1, abs=0.05)  # neither too high nor too low
    assert ratios[n // 20] > 0.7 and ratios[-1 - n // 20] < 1.3  # nine out of ten


def test_we_load_nothing_with_more_than_two_fifths_of_what_broke_it():
    lines = [x for x in (HERE / "strength.csv").read_text(encoding="utf-8").splitlines() if not x.startswith("#")]
    for r in csv.DictReader(lines):
        assert r["mpa"] in r["quote"] and r["url"].startswith("https://doi.org/")
        assert getattr(STUFF[r["material"]], r["way"]) <= 0.4 * float(r["mpa"]), r
