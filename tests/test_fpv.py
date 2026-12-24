"""The drone that is flown through goggles, whose motors, propellers and battery are chosen from what their maker measured."""

import re
from math import hypot, sqrt

import pytest

from bonkbuild.intake import parse_goal
from bonkbuild.schemas import Constraints, RequirementsSpec
from bonkbuild.solver import solve
from bonkbuild.things import fpv, lift
from bonkbuild.things.judge import work
from bonkbuild.things.model import Wish
from bonkbuild.things.paper import files

ASKS = [{}, {"inch": 5, "punch": 8, "minutes": 4}, {"inch": 7, "punch": 3, "minutes": 15}, {"inch": 7, "punch": 3, "minutes": 25}, {"inch": 5, "extra": 155},
        {"inch": 8, "punch": 3.5}, {"inch": 8, "punch": 3, "minutes": 15, "extra": 155}]  # fmt: skip


def spec(**own: float) -> RequirementsSpec:
    return RequirementsSpec(vehicle_type="object", constraints=Constraints(), object=Wish(ready="fpv_drone", own=own))


def test_every_pair_was_measured_and_can_be_bought() -> None:
    assert len(fpv.drives()) > 35
    for d in fpv.drives():
        assert len(d.points) >= 4 and list(d.points) == sorted(d.points) and list(d.rpm) == sorted(d.rpm), d.motor.name
        assert d.motor.usd and d.motor.grams and d.prop.usd and d.prop.grams, d.motor.name
        assert abs(d.d - 25.4 * float(d.prop.specs["Diameter"].split()[0])) < 0.1


@pytest.mark.parametrize("own", ASKS)
def test_it_can_be_built_and_weighs_what_the_choice_counted_on(own: dict) -> None:
    b = solve(spec(**own))[0]
    assert b.status == "FEASIBLE", [(c.label, c.detail) for c in b.checks if c.status == "FAIL"]
    checks = {c.id: c for c in b.checks}
    assert checks["clash"].status == "PASS" and "loose" not in checks and checks["level"].status == "PASS"
    p, q = fpv.chosen(own)
    w = work(b.spec.object)
    assert 0.97 * p.grams < w.totals["grams"] < 1.01 * p.grams
    assert checks["hover"].value == pytest.approx(p.hover, rel=0.35)  # the sum for any propeller, against the maker's bench
    assert p.minutes >= q["minutes"] and p.spare >= q["punch"] and p.shake <= lift.SHAKE


@pytest.mark.parametrize("own", ASKS)
def test_no_propeller_touches_another_one_or_the_battery(own: dict) -> None:
    p, _ = fpv.chosen(own)
    at, r = p.frame.far / sqrt(2), p.drive.d / 2
    assert 2 * at > 2 * r + fpv.GAP
    long, wide, _ = p.pack.size
    assert hypot(max(0, at - long / 2), max(0, at - wide / 2)) > r + fpv.GAP - 1


def test_more_costs_more() -> None:
    few = fpv.plan(5, 5, 6, 0)
    assert few.usd <= fpv.plan(5, 8, 6, 0).usd and few.usd <= fpv.plan(5, 5, 9, 0).usd and few.usd <= fpv.plan(5, 5, 6, 155).usd


def test_a_size_between_two_gets_the_closest_propeller() -> None:
    assert round(fpv.plan(5.75, 5, 6, 0).drive.d / 25.4) == 5 and round(fpv.plan(6.2, 5, 6, 0).drive.d / 25.4) == 7


def test_what_no_set_can_do_is_said() -> None:
    b = solve(spec(inch=5, punch=9, minutes=25))[0]
    assert b.status == "INFEASIBLE" and [c.label for c in b.checks if c.status == "FAIL"] == ["Hovering time"]
    assert re.fullmatch(r"Hovers for: 1[23](\.\d)? min instead of 25 min", b.relaxations[0].text)


def test_its_settings_are_for_its_own_parts() -> None:
    out = files(solve(spec())[0])
    p, _ = fpv.chosen({})
    rows = dict(r.split(",") for r in out["ardupilot.param"].splitlines() if not r.startswith("#"))
    assert float(rows["BATT_CAPACITY"]) == p.pack.mah and float(rows["MOT_BAT_VOLT_MAX"]) == pytest.approx(p.pack.cells * 4.2)
    assert float(rows["MOT_BAT_CURR_MAX"]) <= p.pack.amps and rows["OSD_TYPE"] == "5"


@pytest.mark.parametrize(("goal", "own"), [
    ("a 5 inch fpv drone", {"inch": 5}),
    ('a 5" quad for freestyle with 8 minutes of flight', {"inch": 5, "minutes": 8}),
    ("an fpv racing drone", {"punch": 8, "minutes": 4}),
    ("racing drone, thrust to weight of 5", {"punch": 5, "minutes": 4}),
    ("7 inch long range fpv drone", {"inch": 7, "punch": 3, "minutes": 15}),
    ("an fpv drone that flies 20 minutes", {"inch": 7, "punch": 3, "minutes": 20}),
    ("a freestyle quad that carries a gopro", {"extra": 155}),
    ("a long range fpv quad that carries a 150 g camera", {"inch": 7, "punch": 3, "minutes": 15, "extra": 150}),
    ("a 5 inch quadcopter", {"inch": 5}),
])  # fmt: skip
def test_a_goal_gets_this_drone(goal: str, own: dict) -> None:
    s = parse_goal(goal)
    assert s.object and s.object.ready == "fpv_drone" and s.object.own == pytest.approx(own) and not s.missing and not s.unread
    assert solve(s)[0].status == "FEASIBLE"


@pytest.mark.parametrize("goal", ["a tiny whoop for fpv", "an fpv drone under 250 g", "fpv cinewhoop with ducts", "a 3 inch fpv drone", "a drone under 6 inches wide",
                                  "an indoor fpv drone", "a drone with a camera for video", "an fpv plane", "a robot car that races"])  # fmt: skip
def test_and_other_goals_dont(goal: str) -> None:
    assert parse_goal(goal).object is None


def test_a_size_that_cant_be_drawn_is_said() -> None:
    s = parse_goal("6 inch fpv drone with 6s battery")
    assert s.object and s.object.own["inch"] == 7 and any("6 inch" in a for a in s.assumptions_made) and "6s" in s.unread


def test_its_limits_come_along() -> None:
    b = solve(parse_goal("fpv drone under $400"))[0]
    assert b.status == "INFEASIBLE" and re.search(r"\$4\d\d", b.relaxations[0].text)
