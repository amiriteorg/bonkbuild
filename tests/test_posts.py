"""Thin legs: when they bend out to the side and fold."""

from math import pi

import pytest

from bonkbuild.things import posts
from bonkbuild.things.judge import work
from bonkbuild.things.model import Thing, Wish


def table(side=30, wall=2, high=700, kg=100, material="steel", lean=0, legs=4):
    ends = [(x, y) for x in (-300, 300) for y in (-200, 200)][:legs] if legs > 1 else [(0, 0)]
    inner = side - 2 * wall
    return Thing.model_validate({"name": "Table", "about": "A top on legs.", "pieces": [
        {"id": "top", "label": "Top", "make": "cut", "material": "plywood", "shapes": [{"kind": "box", "size": [800, 600, 18]}], "at": [[0, 0, high, 0, 0, 0]]},
        {"id": "foot", "label": "Leg", "make": "saw", "material": material, "at": [[x, y, 0, 0, lean, 0] for x, y in ends], "shapes": [
            {"kind": "box", "size": [side, side, high]}, {"do": "cut", "kind": "box", "size": [inner, inner, high + 2], "at": [0, 0, -1]}]}],
        "loads": [{"kg": kg, "how": "span", "piece": "top", "held": [-300, 0, high], "pulls": [300, 0, high]}]})  # fmt: skip


def legs(thing):
    return next((c for c in work(Wish(drawn=thing)).checks if c.id == "legs"), None)


def test_the_curve_is_the_one_in_the_standard():
    for slender, share in ((0.2, 1.0), (0.5, 0.843), (1.0, 0.540), (1.5, 0.315), (2.0, 0.196), (3.0, 0.095)):  # EN 1993-1-1, curve c
        assert posts.left(slender) == pytest.approx(share, abs=0.001)


def test_a_section_bends_about_its_weak_side():
    turned = [(0, 0), (30, 40), (22, 46), (-8, 6)]  # 50 by 10, turned
    area, least = posts.weakest([turned])
    assert area == pytest.approx(500) and least == pytest.approx(50 * 10**3 / 12)


def test_a_long_thin_leg_folds_like_euler_says():
    """Very slender ones come close to his formula, and stay under it."""
    p = posts.Post(None, 1, 3000, 100, 800)
    euler = pi**2 * 210000 * 800 / 6000**2
    assert 0.95 * euler < 2 * p.carries(120, 210000) < euler  # half of it is our reserve


def test_legs_of_a_table():
    c = legs(table())
    assert c.status == "PASS" and "two of its legs" in c.detail and 50 < c.limit < 65
    thin = legs(table(side=10, wall=1, high=1000, material="aluminium"))
    assert thin.status == "FAIL" and "bends out" in thin.detail
    assert legs(table(legs=1)).limit == pytest.approx(2 * c.limit, rel=0.1)  # one leg gets all of it


def test_only_thin_upright_legs():
    assert legs(table(side=80, wall=3)) is None  # too thick to fold
    assert legs(table(lean=30)) is None
