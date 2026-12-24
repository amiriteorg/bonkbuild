"""The drone whose motors, battery and tubes are chosen for its load: does the choice hold up, and can what is drawn be built?"""

import re

import pytest

from bonkbuild import physics as ph
from bonkbuild.intake import parse_goal
from bonkbuild.schemas import Constraints, RequirementsSpec
from bonkbuild.solver import solve
from bonkbuild.things import lift, ready
from bonkbuild.things.air import Prop
from bonkbuild.things.build import scene
from bonkbuild.things.judge import work
from bonkbuild.things.model import Wish
from bonkbuild.things.paper import files

BOX = (160.0, 120.0, 100.0)


def spec(**own: float) -> RequirementsSpec:
    return RequirementsSpec(vehicle_type="object", constraints=Constraints(), object=Wish(ready="lift_drone", own=own))


def test_power_goes_through_the_points_that_were_measured() -> None:
    d = next(d for d in lift.drives() if "MN5008" in d.motor.name and "18x6.1" in d.prop.name)
    assert d.points == ((996, 88), (2394, 311), (4215, 754))  # the maker's bench at 23.4 V
    for grams, watts in d.points:
        assert d.watts(grams) == pytest.approx(watts)
        assert d.gives(watts) == pytest.approx(grams, rel=0.001)
    assert d.full()[0] == pytest.approx(4215 * (21.6 / 23.4) ** 2)  # less on a battery that is half empty


def test_the_wind_tunnel_knows_how_fast_the_propellers_of_the_maker_turn() -> None:
    off = []
    for d in lift.drives():
        assert len(d.rpm) == 3 and list(d.rpm) == sorted(d.rpm), d.motor.name
        off += [Prop(d.d / 1000, d.pitch / 1000).turns(g / 1000 * 9.81) / (n / 60) for (g, _), n in zip(d.points, d.rpm, strict=True)]
    off.sort()
    assert len(off) > 250 and off[len(off) // 20] > 0.95 and off[-len(off) // 20] < 1.09


def test_how_fast_an_arm_swings() -> None:
    t = next(t for t in lift.tubes() if (t.out, t.inner) == (16, 14))
    stiff = 3 * lift.E_TUBE * t.second / 273**3 * 1000  # N/m of a beam that is held at one end
    assert lift.swings(t, 273, 206) == pytest.approx((stiff / (0.206 + 0.24 * t.meter * 0.273 / 1000)) ** 0.5 / 6.2832, rel=1e-3)
    assert lift.shakes(100, 40, 50) < 2 and lift.shakes(30, 60, 80) < 1  # far apart
    assert lift.shakes(39.1, 44.1, 56.3) > 6 and lift.shakes(50, 40, 60) == 99  # the first drones for 2 kg had the first pair


@pytest.mark.parametrize(("kg", "minutes"), [(0.2, 10), (0.5, 15), (1, 15), (1, 30), (2, 20), (2, 40), (3, 10), (5, 5)])
def test_no_arm_swings_as_fast_as_its_propeller_turns(kg: float, minutes: float) -> None:
    p = lift.plan(kg, minutes, BOX)
    held = p.frame.far - p.frame.second
    end = p.drive.motor.grams + p.drive.prop.grams
    assert lift.swings(p.arm, held, end + 150) < p.frame.hz < lift.swings(p.arm, held, end)
    for grams in (p.grams, p.grams - 1000 * kg):
        assert not 0.85 < lift.turns(p.drive, grams / 4) / p.frame.hz < 1.15
    assert p.shake <= lift.SHAKE


def test_no_motor_is_used_that_was_made_for_planes() -> None:
    names = {d.motor.name for d in lift.drives()}
    assert len(lift.drives()) > 60 and any("Multirotor" in n for n in names)
    assert not any(re.search(r"\bA[TXM]\d", n) for n in names)


def test_every_weight_of_a_battery_fits_its_size_and_energy() -> None:
    assert len(lift.packs()) > 150
    for p in lift.packs():
        assert 110 < p.wh / p.item.grams * 1000 < 300, p.item.name


@pytest.mark.parametrize(("kg", "minutes"), [(0.2, 15), (1, 15), (1, 30), (2, 20), (2.5, 10)])
def test_nothing_cheaper_in_the_list_would_do(kg: float, minutes: float) -> None:
    p = lift.plan(kg, minutes, BOX)
    assert p.good(minutes, lift.BARE)
    volts = p.pack.cells * ph.V_LOADED["LiPo"]
    assert p.hover == pytest.approx(4 * p.drive.watts(p.grams / 4) * lift.WASH + lift.BOARD_W)
    assert p.hover / volts < p.pack.amps and p.drive.full()[1] <= lift.CALM * lift.BOARD_A
    assert lift.plan(kg, minutes / 2, BOX).usd <= p.usd <= lift.plan(kg * 1.5, minutes, BOX).usd


@pytest.mark.parametrize("own", [
    {}, {"kg": 0.2, "minutes": 5, "long": 40, "wide": 40, "high": 20}, {"kg": 2, "minutes": 20}, {"kg": 3, "minutes": 10}, {"kg": 5, "minutes": 5},
    {"kg": 2, "minutes": 40}, {"kg": 1, "wide": 300, "long": 400, "high": 300}, {"kg": 0.5, "minutes": 40, "wide": 250},
])  # fmt: skip
def test_it_can_be_built_and_weighs_what_the_choice_counted_on(own: dict) -> None:
    b = solve(spec(**own))[0]
    assert b.status == "FEASIBLE", [(c.label, c.detail) for c in b.checks if c.status == "FAIL"]
    checks = {c.id: c for c in b.checks}
    assert checks["clash"].status == "PASS" and "loose" not in checks and checks["level"].status == "PASS"
    p, _ = lift.chosen(own)
    w = work(b.spec.object)
    assert 0.9 * p.grams < w.totals["grams"] < 1.01 * p.grams  # never heavier than what was counted
    assert checks["hover"].value == pytest.approx(p.hover, rel=0.35)  # the sum for any propeller, against the maker's bench


def test_too_much_says_what_would_work() -> None:
    b = solve(spec(kg=9))[0]
    assert b.status == "INFEASIBLE"
    assert b.relaxations[0].text == "Carries: 2.9 kg instead of 9 kg"  # not "5 instead of 9, and 3.3 instead of 5"
    assert solve(RequirementsSpec.model_validate(b.spec.model_dump() | b.relaxations[0].changes))[0].status == "FEASIBLE"


def test_its_settings_are_for_its_own_parts() -> None:
    b = solve(spec(kg=2, minutes=20))[0]
    out = files(b)
    p, _ = lift.chosen({"kg": 2, "minutes": 20})
    rows = dict(r.split(",") for r in out["ardupilot.param"].splitlines() if not r.startswith("#"))
    assert float(rows["BATT_CAPACITY"]) == p.pack.mah and float(rows["MOT_BAT_VOLT_MAX"]) == pytest.approx(p.pack.cells * 4.2)
    assert float(rows["MOT_BAT_CURR_MAX"]) <= p.pack.amps
    assert not any(k.startswith("hub_board") for k in out)
    assert "Get the what it carries" not in out["report.md"] and "Get the GPS with compass" in out["report.md"]


@pytest.mark.parametrize(("goal", "own"), [
    ("a drone that carries a 1 kg camera for 25 minutes", {"kg": 1, "minutes": 25}),
    ("heavy lift drone 3 kg payload", {"kg": 3}),
    ("a delivery drone for 2 kg over 10 km", {"kg": 2, "minutes": 35.3}),
    ("a drone to carry medicine 5 miles one way", {"kg": 0.2, "minutes": 15.4}),
    ("quadcopter to survey my farm, 45 min flight time", {"kg": 0.2, "minutes": 45}),
    ("a drone under 2 kg that carries 500 g outdoors", {"kg": 0.5}),
    ("drone carrying a parcel 30 x 20 x 15 cm of 1.5 kg", {"kg": 1.5, "long": 300, "wide": 200, "high": 150}),
])  # fmt: skip
def test_a_goal_with_a_load_gets_this_drone(goal: str, own: dict) -> None:
    s = parse_goal(goal)
    assert s.object and s.object.ready == "lift_drone" and s.object.own == pytest.approx(own)


@pytest.mark.parametrize("goal", ["a drone under 250 g", "a drone that carries 50 g", "an indoor drone that lifts 300 g", "a small drone that carries 200 g",
                                  "a drone that weighs 1.5 kg and flies 20 minutes", "3 drones for a swarm experiment indoors"])  # fmt: skip
def test_small_ones_stay_small(goal: str) -> None:
    assert parse_goal(goal).vehicle_type == "multirotor"


def test_its_limits_come_along() -> None:
    s = parse_goal("a drone that carries 1 kg for 20 minutes under $900 and under 3 kg")
    assert s.constraints.max_budget_usd == 900 and s.constraints.max_mass_g == 3000 and s.object and s.object.own["kg"] == 1


def test_a_thing_that_code_draws_is_listed_like_the_others() -> None:
    r = ready.get("lift_drone")
    assert r.thing.name == "Drone for a load" and r.thing.pieces[0].id == "lower"


def test_its_propellers_are_shown_with_blades_that_turn_against_each_other() -> None:
    s = scene(solve(spec())[0])
    looks = [i["look"] for i in s["items"] if i["part"] == "prop"]
    assert len(looks) == 4 and looks[0] == looks[2] != looks[1] == looks[3]
