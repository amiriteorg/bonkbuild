"""Sizes the user leaves open: the program picks them so that a ready thing does what was asked, or costs and weighs as little as the checks allow."""

import pytest

from bonkbuild.intake import parse_goal
from bonkbuild.solver import solve
from bonkbuild.things import ready
from bonkbuild.things.build import judge
from bonkbuild.things.paper import files


def size(b, id: str) -> float:
    return next(s.value for s in b.thing.sizes if s.id == id)


def test_a_long_table_gets_a_higher_frame_by_itself() -> None:
    spec = parse_goal("a table 2 m long")
    assert judge(spec).status == "INFEASIBLE"  # with the usual frame
    b = solve(spec)[0]
    assert b.status == "FEASIBLE" and size(b, "l") == 2000 and size(b, "rail") == 115
    s = next(s for s in b.thing.sizes if s.id == "rail")
    assert not s.set and s.picked.startswith("Usually 90 mm. ") and b.thing.tuned["sizes"] == ["Frame height: 115 mm instead of 90 mm"]
    assert "Frame height: 115 mm instead of 90 mm" in files(b)["report.md"] and b.spec.object.own == {"l": 2000}


def test_what_the_user_sets_is_left_alone() -> None:
    b = solve(parse_goal("a table 2 m long"))[0]
    b.spec.object.own["rail"] = 90
    again = solve(b.spec)[0]
    assert again.status == "INFEASIBLE" and size(again, "rail") == 90 and again.relaxations and not again.spec.object.better


def test_what_was_picked_for_one_length_is_forgotten_for_the_next() -> None:
    b = solve(parse_goal("a table 2 m long"))[0]
    b.spec.object.own["l"] = 1200
    assert size(solve(b.spec)[0], "rail") == 90


def test_nothing_is_picked_when_no_size_that_was_left_open_helps() -> None:
    b = solve(parse_goal("a table 2.4 m long that holds 300 kg"))[0]
    assert b.status == "INFEASIBLE" and not b.spec.object.better and b.relaxations


@pytest.mark.parametrize("words", ["the cheapest workbench that holds 200 kg", "a workbench that holds 200 kg, as light as possible"])
def test_as_little_as_the_checks_allow(words: str) -> None:
    spec = parse_goal(words)
    usual, b = judge(spec), solve(spec)[0]
    assert b.status == "FEASIBLE" and not spec.unread and size(b, "kg") == 200
    assert b.physics["cost_usd"] < 0.95 * usual.physics["cost_usd"] and b.physics["auw_g"] < 0.95 * usual.physics["auw_g"]
    warn = lambda x: {c.id for c in x.checks if c.status == "WARN"}  # noqa: E731
    assert warn(b) <= warn(usual)
    for s in ready.get("workbench").thing.sizes:
        if s.tune:
            assert size(b, s.id) >= 0.8 * s.value
    assert solve(b.spec)[0].physics == b.physics  # the same again


def test_a_warning_never_gets_worse_to_save_money() -> None:
    spec = parse_goal("the cheapest bookshelf 120 cm wide")
    sag = lambda b: next(c.value for c in b.checks if c.id == "bend_0")  # noqa: E731
    assert sag(solve(spec)[0]) <= sag(judge(spec)) * 1.01


@pytest.mark.parametrize(("goal", "what", "aim"), [
    ("a wall shelf 80 cm wide that holds 30 kg, as light as possible", "wall_shelf", "light"), ("the cheapest stool", "stool", "cost"),
    ("a bracket that holds 20 kg with as little plastic as possible", "bracket", "light"), ("a table 1 m long", "table", "balanced"),
])  # fmt: skip
def test_as_light_as_possible_is_no_lamp(goal: str, what: str, aim: str) -> None:
    s = parse_goal(goal)
    assert s.object.ready == what and s.optimize == aim and not s.unread


def test_a_lamp_is_still_one() -> None:
    assert parse_goal("a night light").vehicle_type == "system" and parse_goal("a table with a light").vehicle_type == "system"


def test_a_table_top_is_checked_between_its_rails() -> None:
    spec = parse_goal("a table 1200 mm deep")
    spec.object.own |= {"t": 15}
    top = next(c for c in judge(spec).checks if c.id == "bend_1")
    wide, span = 100 + 0.6 * 1080, 1080  # a strip of the board, as for a weight on one spot of a slab
    assert top.status == "WARN" and top.value == pytest.approx(80 * 9.81 * span**3 / 48 / (6000 * wide * 15**3 / 12), rel=0.05)
