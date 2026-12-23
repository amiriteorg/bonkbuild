"""Small overlaps that code clears by itself."""

import pytest

from bonkbuild.things.judge import work
from bonkbuild.things.model import Thing, Wish
from bonkbuild.things.nudge import nudged

TRAY = {"id": "tray", "label": "Tray", "shapes": [{"kind": "box", "size": [80, 60, 30]}, {"do": "cut", "kind": "box", "size": [74, 54, 30], "at": [0, 0, 3]}]}


def cell(label="Battery", at=(0, 0, 2), **more):
    return {"id": "cell", "label": label, "make": "buy", "grams": 50, "usd": 5, "shapes": [{"kind": "box", "size": [40, 30, 10]}], "at": [[*at, 0, 0, 0]], **more}


def moved(*pieces, sizes=()):
    thing = Thing.model_validate({"name": "Box", "pieces": [TRAY, *pieces], "sizes": list(sizes)})
    return thing, nudged(thing, Wish(drawn=thing))


def clash(t):
    return next(c.status for c in work(Wish(drawn=t)).checks if c.id == "clash")


@pytest.mark.parametrize("z", [2, "base - 1"])
def test_a_part_that_sinks_into_the_floor_is_lifted(z):
    was, now = moved(cell(at=(0, 0, z)), sizes=[{"id": "base", "label": "Base", "value": 3}])
    assert clash(was) == "FAIL" and clash(now) == "PASS"
    assert now.pieces[0] == was.pieces[0]  # what we make stays, the bought part moves
    lift = min(v[2] for *_, t in [p for p in work(Wish(drawn=now)).placed if p[0] == "cell"] for v in t[0])
    assert 3.2 < lift < 3.4


@pytest.mark.parametrize("part", [cell(at=(0, 0, -2)), cell("Motor"), cell(at=(0, 0, 3))])
def test_what_is_far_off_has_to_line_up_or_is_right_already_stays(part):
    was, now = moved(part)
    assert now is was


def test_no_move_when_it_only_shifts_the_trouble():
    lid = {"id": "lid", "label": "Lid", "shapes": [{"kind": "box", "size": [74, 54, 3]}], "at": [[0, 0, 12, 0, 0, 0]]}
    was, now = moved(cell(), lid)  # 9 mm of room for 10 mm
    assert now is was
