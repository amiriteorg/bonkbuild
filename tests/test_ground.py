"""Things that drive: wheels, motors, slopes and what the battery has to give."""

import pytest
from pydantic import ValidationError

from bonkbuild.things import ground, judge
from bonkbuild.things.model import Ground, Thing, Wish

MOTOR = ground.Motor(200, 1.0, 3.0, 0.15, 12)


def cart(kg=5.0, long=200, wide=200, motor=MOTOR, driven="all", floor="hard", mid=(0, 0, 60), d=100.0, **more):
    spots = [(x * long / 2, y * wide / 2) for x in (1, -1) for y in (1, -1)]
    return ground.Cart([ground.Wheel(s, d, motor if driven == "all" or s[0] < 0 else None) for s in spots], kg * ground.G, mid, floor, **more)


def rover(battery_x=0.0, grams=800, high=0, caster=True, **more):
    wheel = {"kind": "cylinder", "d": 90, "h": 20}
    return {
        "name": "Rover",
        "pieces": [
            {"id": "plate", "label": "Plate", "make": "cut", "material": "plywood", "shapes": [{"kind": "box", "size": [200, 120, 6]}], "at": [[60, 0, 65, 0, 0, 0]]},
            {"id": "wheel", "label": "Wheel", "make": "buy", "grams": 40, "usd": 4, "shapes": [wheel], "at": [[0, 90, 45, 90, 0, 0], [0, -70, 45, 90, 0, 0]]},
            {"id": "motor", "label": "Motor", "make": "buy", "grams": 100, "usd": 20, "shapes": [{"kind": "cylinder", "d": 25, "h": 55}],
             "at": [[0, 65, 45, 90, 0, 0], [0, -10, 45, 90, 0, 0]]},
            {"id": "battery", "label": "Battery", "make": "buy", "grams": grams, "usd": 25, "shapes": [{"kind": "box", "size": [60, 60, 30]}],
             "at": [[40 + battery_x, 0, 71.3, 0, 0, 0]]},
            *([{"id": "caster", "label": "Caster", "make": "buy", "grams": 20, "usd": 3, "shapes": [{"kind": "ball", "d": 40}], "at": [[140, 0, 20 + high, 0, 0, 0]]}]
              if caster else []),
        ],
        "ground": {"wheels": [{"piece": "wheel", "motor": "motor", "volts": 12, "rpm": 200, "nm": 1, "amps": 3}] + [{"piece": "caster"}] * caster} | more,
        "goals": [{"label": "Drives for", "value": "12 * 2 * 0.8 / (all_drive + 1)", "at_least": 2, "unit": "h"}],
    }  # fmt: skip


def look(d):
    w = judge.work(Wish(drawn=Thing.model_validate(d)))
    return w, {c.id: c for c in w.checks}


def test_the_weight_is_shared_by_the_wheels():
    assert cart().loads() == pytest.approx([5 * 9.81 / 4] * 4)
    front = cart(mid=(50, 0, 60)).loads()
    assert front == pytest.approx([5 * 9.81 * q for q in (0.375, 0.375, 0.125, 0.125)])  # half way to the front axle
    up = cart().loads(30)
    assert up[2] > up[0] and sum(up) == pytest.approx(5 * 9.81 * 0.866, rel=0.001)
    three = ground.Cart([ground.Wheel((0, 50), 90, MOTOR), ground.Wheel((0, -50), 90, MOTOR), ground.Wheel((100, 0), 40)], 10, (25, 0, 50))
    assert three.loads() == pytest.approx([3.75, 3.75, 2.5])
    two = ground.Cart([ground.Wheel((0, 50), 90, MOTOR), ground.Wheel((0, -50), 90, MOTOR)], 10, (0, 25, 50))
    assert two.loads() == pytest.approx([7.5, 2.5])


def test_speed_and_power_by_hand():
    c = cart()
    pull, push = 5 * 9.81 * 0.015, 4 * 1.0 / 0.05
    assert c.drag() == pytest.approx(pull) and c.push == pytest.approx(push) and c.share() == pytest.approx(pull / push)
    free = 200 / 60 * 3.14159 * 0.1
    assert c.fastest == pytest.approx(free * (1 - pull / push), rel=1e-4)
    duty = pull / push + 0.5 / free  # half a meter per second, four motors with the same voltage
    assert c.watts(0.5) == pytest.approx(4 * 12 * duty * (0.15 + 2.85 * pull / push) / 0.95, rel=1e-4)
    assert c.watts(0.5) > pull * 0.5 and cart(pull=5).drag() == pytest.approx(pull + 5)


def test_what_stops_it_on_a_slope():
    weak = ground.Motor(200, 0.2, 1, 0.1, 12)
    assert cart(motor=weak).steepest[1] == "motors" and cart(driven="back", mid=(80, 0, 20)).steepest[1] == "grip"
    assert cart(mid=(-80, 0, 100)).steepest == (11.0, "tips")  # 20 mm in front of the back wheels and 100 mm high: 11.3 degrees
    assert cart(floor="sand").steepest[0] < cart(floor="hard").steepest[0]
    small, large = cart(floor="grass", d=60).drag(), cart(floor="grass", d=240).drag()
    assert small == pytest.approx(2 * large)


def test_a_long_robot_needs_more_to_turn():
    assert cart(long=400).turning() > 1.5 * cart(long=200).turning() and cart(wide=400).turning() < 0.6 * cart(wide=200).turning()


def test_a_rover_that_works():
    w, c = look(rover(speed=0.6, slope=8))
    assert {c[i].status for i in ("drives", "pulls", "slope", "driving", "stands", "goal_0")} == {"PASS"}
    assert not {"grounded", "clearance", "balances", "turns", "steers"} & set(c)
    assert 0.7 < w.totals["fast"] < 0.95 and 0.3 < w.totals["drive"] < 5 and w.totals["climb"] > 9


@pytest.mark.parametrize(
    ("change", "id", "status"),
    [
        ({"speed": 1.5}, "drives", "FAIL"),
        ({"slope": 40}, "slope", "FAIL"),
        ({"high": 12}, "grounded", "FAIL"),
        ({"caster": False}, "balances", "WARN"),
        ({"floor": "grass", "wheels": [{"piece": "wheel", "volts": 12, "rpm": 200, "nm": 0.02}, {"piece": "caster"}]}, "pulls", "FAIL"),
    ],
)
def test_a_rover_that_does_not(change, id, status):
    assert look(rover(**change))[1][id].status == status


def test_belly_and_one_driven_side():
    d = rover(floor="gravel")
    d["pieces"][2]["at"] = [[0, 65, 20, 90, 0, 0]]
    assert "Motor hangs 8 mm" in look(d)[1]["clearance"].detail
    d["pieces"][1]["at"], d["pieces"][4]["at"] = [[0, 90, 45, 90, 0, 0]], [[140, 0, 20, 0, 0, 0], [0, -70, 20, 0, 0, 0]]
    assert look(d)[1]["steers"].status == "WARN" and "steers" not in look(d | {"ground": d["ground"] | {"steers": True}})[1]


def test_what_cannot_be_worked_out():
    with pytest.raises(ValueError, match="needs volts, rpm and nm"):
        look(rover(wheels=[{"piece": "wheel", "motor": "motor"}]))
    with pytest.raises(ValueError, match="nothing in `ground` drives it"):
        look(rover(wheels=[{"piece": "wheel"}]))
    with pytest.raises(ValueError, match="names no piece"):
        look(rover(wheels=[{"piece": "tire"}]))
    with pytest.raises(ValueError, match="only when `ground` is filled in"):
        look({k: v for k, v in rover().items() if k != "ground"})
    with pytest.raises(ValidationError):
        Ground.model_validate({"wheels": []})


def test_what_it_carries_counts():
    """A model drew a cart for 15 kg of firewood, and its climb was worked out for the empty cart."""
    empty, loaded = look(rover(slope=8, load=0)), look(rover(slope=8, load=4, on="plate", high=50))
    assert loaded[1]["pulls"].detail.startswith("Rolling it and its load, together 5.19 kg over a hard floor takes about 0.76 N.")
    assert loaded[0].totals["fast"] < empty[0].totals["fast"] and loaded[0].totals["drive"] > empty[0].totals["drive"]
    assert loaded[1]["slope"].detail.startswith("With its load it gets up")
    assert loaded[0].totals["grams"] == empty[0].totals["grams"]  # it is no part of the thing
    with pytest.raises(ValueError, match="has to name the piece"):
        look(rover(load=4))


def test_a_source_can_know_the_ground_better():
    assert cart(floor="grass", grip=0.7).steepest[0] > cart(floor="grass").steepest[0] and cart(floor="grass", roll=0.2).drag() == pytest.approx(0.2 * 5 * 9.81)
    slips = {"floor": "grass", "slope": 20, "wheels": [{"piece": "wheel", "volts": 12, "rpm": 200, "nm": 3}, {"piece": "caster"}]}
    assert "a grip of 0.2" in look(rover(**slips, grip=0.2))[1]["slope"].detail
    with pytest.raises(ValueError, match="are shares"):
        look(rover(grip=35))
