"""Walls under water, against tubes that others crushed."""

import csv
from pathlib import Path
from statistics import median

import pytest

from bonkbuild.things import deep
from bonkbuild.things.judge import work
from bonkbuild.things.model import Wish

CRUSHED = list(csv.DictReader(x for x in (Path(__file__).parent / "measured" / "crushed.csv").open() if not x.startswith("#")))
BOX = {"id": "tube", "label": "Box", "shapes": [{"kind": "box", "size": [200, 100, 100]}, {"do": "cut", "kind": "box", "size": [190, 90, 90], "at": [0, 0, 5]}]}
LEAD = {"id": "lead", "label": "Battery", "make": "buy", "grams": 1000, "usd": 20, "shapes": [{"kind": "box", "size": [60, 40, 20]}], "at": [[0, 0, 5, 0, 0, 0]]}


def shares(*kinds):
    for r in CRUSHED:
        if r["material"] in kinds:
            wide, long, wall, stiff, breaks, real = (float(r[k]) for k in ("inside_mm", "length_mm", "wall_mm", "stiff_mpa", "breaks_mpa", "crushed_mpa"))
            yield deep.tube(wide + 2 * wall, wall, long, stiff, breaks) / real


def test_the_sum_for_tubes_is_close_to_what_crushed_them():
    metal = sorted(shares("steel", "brass"))
    assert len(metal) == 87 and 0.95 < median(metal) < 1.1
    assert sum(0.6 < s < 1.5 for s in metal) >= 0.9 * len(metal)
    assert max(metal) < deep.SPARE  # none of them would have been crushed at the depth we allow
    assert all(0.6 < s < 1 for s in shares("printed resin"))


def test_the_example_of_the_paper_it_comes_from():
    """Model 32 of Windenburg and Trilling: 16 inches wide, 6 long, 0.051 thick. The paper works out 110 psi, and it gave way at 107."""
    assert deep.tube(16, 0.051, 6, 28e6, 31e3) == pytest.approx(110, rel=0.06)


def test_thicker_shorter_and_rounder_holds_more():
    assert deep.tube(100, 5, 300, 1000, 32) > deep.tube(100, 4, 300, 1000, 32) > deep.tube(100, 4, 600, 1000, 32)
    assert deep.dome(50, 4, 1000, 32) > deep.tube(100, 4, 100, 1000, 32) > deep.lid(100, 4, 32)
    assert deep.panel(100, 100, 5, 30) > deep.panel(200, 100, 5, 30) == deep.panel(400, 100, 5, 30)


def judged(*pieces, depth=10):
    drawn = {"name": "Pod", "pieces": [*pieces, LEAD], "water": {"hull": [p["id"] for p in pieces], "depth": depth}, "stands": False,
             "goals": [{"label": "Lift", "value": "all_lift", "at_least": -9999, "unit": "g"}]}  # fmt: skip
    w = work(Wish.model_validate({"drawn": drawn}))
    return w, {c.id: c for c in w.checks}


def tube(wide=100, wall=4, long=300, lid=8, **more):
    return {
        "id": "tube", "label": "Tube", "material": "petg", "at": [[0, 0, 0, 0, 90, 0]],
        "shapes": [{"kind": "cylinder", "d": wide, "h": long}, {"do": "cut", "kind": "cylinder", "d": wide - 2 * wall, "h": long - 2 * lid, "at": [0, 0, lid]}],
    } | more  # fmt: skip


@pytest.mark.parametrize("at", [[0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 90, 0], [40, 0, 0, 90, 0, 0]])
def test_the_walls_are_found_whichever_way_it_lies(at):
    wall = judged(tube(at=[at]))[1]["walls"]
    assert wall.status == "PASS" and "100 % infill" in wall.detail
    assert wall.value == pytest.approx(100 * deep.tube(100, 4, 284, 1000, 32.5) / 0.979, rel=0.05)


def test_thin_walls_are_named_with_what_would_do():
    bad = judged(tube(), depth=40)[1]["walls"]
    assert bad.status == "FAIL" and "caves in at about" in bad.detail and "mm would do" in bad.detail
    enough = float(bad.detail.split(" mm would do")[0].rsplit(" ", 1)[1])
    assert judged(tube(wall=enough + 0.2, lid=14), depth=40)[1]["walls"].status == "PASS"
    assert "a flat lid" in judged(tube(lid=2))[1]["walls"].detail
    assert "a round tube takes far more" in judged(BOX)[1]["walls"].detail


def test_what_is_printed_for_the_deep_is_weighed_solid():
    w, _ = judged(tube())
    solid = 3.14159 / 4 * (100**2 * 300 - 92**2 * 284) * 1.27e-3
    assert w.totals["grams"] - 1000 == pytest.approx(solid, rel=0.01)


@pytest.mark.parametrize(("rated", "status"), [(100, "PASS"), (11, "WARN"), (8, "FAIL"), (None, "WARN")])
def test_a_bought_hull_goes_by_what_its_maker_says(rated, status):
    by = judged(tube(make="buy", grams=300, usd=30, rated=rated))[1]
    assert "walls" not in by and by["rated"].status == status
    assert ("Look for a depth rating" in by["rated"].detail) == (rated is None)
