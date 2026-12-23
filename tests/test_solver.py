from itertools import product

import pytest

from bonkbuild.intake import parse_goal
from bonkbuild.schemas import Constraints, RequirementsSpec
from bonkbuild.solver import apply, rebuild, search, solve
from bonkbuild.vehicles import multirotor

from .conftest import GOALS


def test_the_full_brief_is_just_out_of_reach(solved):
    b = solved("spec")[0]
    assert b.status == "INFEASIBLE" and b.searched > 1000
    assert [c.requirement for c in b.checks if c.status == "FAIL"] == ["min_flight_time_min", "max_budget_usd"]
    assert b.relaxations[0].changes.keys() == {"min_flight_time_min", "max_budget_usd"}, "small steps come before giving up an ability"


EXTRA = ["outdoor quad carrying 500 g for 12 min, ROS2", "indoor drone under 60 mm for 30 min under $80", "rover at 5 m/s with lidar under $100", "arm lifting 300 g with 60 cm reach",
         "plane for 5 hours under $250", "swarm of 5 drones with esp-now under 100 mm for 9 minutes under $140", "drone that carries 2 kg", "plane that carries 6 kg", "arm lifting 9 kg", "rover that carries 200 kg"]  # fmt: skip


@pytest.mark.parametrize("goal", [*GOALS.values(), *EXTRA])
def test_every_suggestion_really_works(goal):
    spec = parse_goal(goal)
    best = solve(spec)[0]
    if best.status == "FEASIBLE":
        assert not [c for c in best.checks if c.status == "FAIL"]
        assert not [c for c in best.checks if c.status == "UNKNOWN" and c.requirement]
        return
    assert best.relaxations, f"no way out offered for {goal!r}"
    for r in best.relaxations:
        assert solve(apply(spec, r.changes))[0].status == "FEASIBLE", r.text


def test_suggestions_are_minimal():
    """A clearly smaller version of any part of the suggestion must not work."""
    spec = parse_goal(GOALS["spec"])
    r = solve(spec)[0].relaxations[0].changes
    assert solve(apply(spec, r | {"max_budget_usd": r["max_budget_usd"] - 5}))[0].status == "INFEASIBLE"
    assert solve(apply(spec, r | {"min_flight_time_min": r["min_flight_time_min"] + 0.5}))[0].status == "INFEASIBLE"


def test_search_skips_nothing_that_fits(db):
    """Compare with the full cross product, checked by a second, separate reading of the fit rules."""
    want = set()
    for fr, mo, pr, fc, ba in product(*(db.of(c) for c in ("frame", "motor", "prop", "fc", "battery"))):
        holes = fr.s.motor_mount == mo.s.mount and pr.s.shaft_mm == mo.s.shaft_mm and abs(fc.s.mount_mm - fr.s.fc_mount_mm) < 0.7
        volts = ba.s.cells in mo.s.cells and ba.s.cells in fc.s.cells
        plug = fc.s.battery_connector in (None, ba.s.connector)
        slot = fr.s.battery_slot_mm is None or ba.dimensions_mm.w <= fr.s.battery_slot_mm
        if holes and volts and plug and slot and round(pr.s.diameter_mm) == round(fr.s.prop_mm) and not fc.s.wing:
            want.add((fr.id, mo.id, pr.id, fc.id, ba.id))
    spec = RequirementsSpec(vehicle_type="multirotor")
    got = {tuple(p.id for p, _ in items[:5]) for items in multirotor.candidates(spec, db) if items[0][0].category == "frame"}
    assert got == want and len(got) > 10


def test_best_is_best(db):
    spec = parse_goal(GOALS["swarm"])
    builds = solve(spec)
    assert [b.score for b in builds] == sorted((b.score for b in builds), reverse=True)
    ok = [d for d in search(spec, db) if d.feasible]
    assert ok and all(not d.unmet for d in ok)
    cheapest = solve(spec.model_copy(update={"optimize": "cost"}))[0]
    assert cheapest.physics["cost_usd"] <= builds[0].physics["cost_usd"]


def test_unknown_is_not_a_pass():
    """M5Stack doesn't say whether StampFly's guards enclose the props, so it can't satisfy a guard requirement."""
    spec = RequirementsSpec(vehicle_type="multirotor", constraints=Constraints(prop_guards_required=True, max_budget_usd=60, comms_protocol=["esp_now"]))
    assert solve(spec)[0].status == "INFEASIBLE"
    spec.constraints.prop_guards_required = False
    assert solve(spec)[0].key == ["m5stack_stampfly"]


def test_position_hold_needs_the_documented_sensors(solved):
    cats = {x.category for x in solved("swarm")[0].bom}
    assert {"flow_sensor", "compass"} <= cats
    spec = RequirementsSpec(vehicle_type="multirotor", environment="outdoor", constraints=Constraints(position_hold=True, max_footprint_mm=200))
    assert "gnss" in {x.category for x in solve(spec)[0].bom}


def test_leaving_a_part_out():
    spec = parse_goal(GOALS["swarm"])
    first = solve(spec)[0]
    fc = next(x.part_id for x in first.bom if x.category == "fc")
    again = solve(spec, exclude=[fc])
    assert all(fc not in b.key for b in again)


def test_rebuild_gives_the_same_machine():
    spec = parse_goal(GOALS["rover"])
    b = solve(spec)[0]
    again = rebuild(spec, b.key)
    assert again.model_dump(exclude={"searched"}) == b.model_dump(exclude={"searched"})
    with pytest.raises(KeyError):
        rebuild(spec, ["pololu_lis3mdl"])


def test_whole_packs_are_paid_for():
    spec = parse_goal("cheapest drone esp-now")
    one = solve(spec)[0]
    motors = next(x for x in one.bom if x.category == "motor")
    assert motors.fleet_usd == motors.packs_for_fleet * motors.pack_qty * motors.unit_price_usd
    assert one.physics["cost_usd"] == pytest.approx(sum(x.fleet_usd for x in one.bom), abs=0.01)


def test_rover_runs_out_of_pins_on_the_small_board(db):
    spec = parse_goal("rover with lidar")
    small = [d for d in search(spec, db) if d.part("mcu").id == "seeed_xiao_esp32s3" and d.part("driver").id == "pololu_tb6612" and d.part("encoder") and d.part("lidar")]
    assert small and all(any(c.id == "gpio" and c.status == "FAIL" for c in d.checks) for d in small)


@pytest.mark.parametrize("goal", ["drone under 0 dollars", "steel table under $0", "plant watering system under 0 euro", "rover 0 mm wide"])
def test_a_limit_of_nothing_is_left_out_and_said(goal):
    spec = parse_goal(goal)
    c = spec.constraints
    assert (c.max_budget_usd, c.max_mass_g) == (None, None) and c.max_footprint_mm in (None, 150)
    assert any("0" in x and "left" in x for x in spec.assumptions_made)


def test_a_toy_chassis_isnt_said_to_carry_what_nobody_promised():
    b = solve(parse_goal("rover that carries 25 kg"))[0]
    assert b.status == "INFEASIBLE" and any(c.id == "payload" and c.status == "FAIL" for c in b.checks)
    b = solve(parse_goal("rover that carries 1 kg"))[0]
    assert b.status == "FEASIBLE" and any(c.id == "payload" and c.status == "WARN" for c in b.checks)
