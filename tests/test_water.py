"""Boats. The drawn hull is compared with what a sum on paper gives for the same box."""

from math import radians, sin, tan

import pytest

from bonkbuild.things import water
from bonkbuild.things.judge import work
from bonkbuild.things.kernel import circle, engine
from bonkbuild.things.model import Wish

LONG, WIDE, HIGH = 400, 120, 60


def box(k, x, y, z, at=(0, 0, 0)):
    return k.put(k.pull([[(-x / 2, -y / 2), (x / 2, -y / 2), (x / 2, y / 2), (-x / 2, y / 2)]], z), (0, 0, 0), at)


def tray(k, hole=0):
    t = k.cut(box(k, LONG, WIDE, HIGH), [box(k, LONG - 6, WIDE - 6, HIGH, (0, 0, 3))])
    return k.cut(t, [box(k, hole, hole, 10, (0, 0, -1))]) if hole else t


@pytest.mark.parametrize("make", [lambda k: box(k, LONG, WIDE, HIGH), tray])
def test_a_box_floats_like_on_paper(make):
    k = engine()
    draft, high = 20.0, 25.0
    f = water.floats(k, make(k), LONG * WIDE * draft * water.FRESH, (0, 0, high))
    gm = draft / 2 + WIDE**2 / (12 * draft) - high
    assert f.draft == pytest.approx(draft, rel=0.002)
    assert f.deck == pytest.approx(HIGH - draft, rel=0.002)
    assert f.gm == pytest.approx(gm, rel=0.01)
    assert f.wet == pytest.approx(LONG * WIDE + 2 * (LONG + WIDE) * draft, rel=0.01)
    assert (f.trim, f.heel) == pytest.approx((0, 0), abs=0.01)
    assert (f.long, f.wide) == pytest.approx((LONG, WIDE))
    k.done()


@pytest.mark.parametrize("turned", [False, True])
def test_the_push_that_rights_it(turned):
    """For straight sides there is an exact sum: sin(a) * (GM + BM / 2 * tan(a)²)."""
    k = engine()
    hull, at = (box(k, WIDE, LONG, HIGH), (0, 0, 25.0)) if turned else (box(k, LONG, WIDE, HIGH), (0, 0, 25.0))
    volume, side, tilt = LONG * WIDE * 20.0, 0 if turned else 1, 10
    s = water._sink(k, k.put(hull, (0, tilt, 0) if turned else (tilt, 0, 0), (0, 0, 0)), volume)
    bm, a = WIDE**2 / (12 * 20), radians(tilt)
    assert water._arm(s, at, tilt, side) == pytest.approx(sin(a) * (10 + bm - 25 + bm / 2 * tan(a) ** 2), rel=0.03)
    k.done()


def test_what_makes_it_unsafe():
    k = engine()
    grams = LONG * WIDE * 20 * water.FRESH
    assert water.floats(k, box(k, LONG, WIDE, HIGH), grams, (0, 0, 100)).gm < 0
    assert water.floats(k, box(k, LONG, WIDE, HIGH), grams, (20, 0, 20)).trim > 0.5
    assert water.floats(k, box(k, LONG, WIDE, HIGH), grams, (0, 5, 20)).heel > 3
    assert water.floats(k, box(k, LONG, WIDE, HIGH), LONG * WIDE * HIGH * 1.1e-3, (0, 0, 20)) is None
    low, high = (water.floats(k, box(k, LONG, WIDE, HIGH), grams, (0, 0, z)).back for z in (5, 50))
    assert low > high > 0
    assert water.floats(k, tray(k, hole=20), grams, (0, 0, 10)) is None  # water comes up through the floor and fills it
    assert water.floats(k, tray(k, hole=5), grams, (0, 0, 10)).draft == pytest.approx(20, rel=0.01)  # for a shaft, and sealed
    assert water.floats(k, box(k, LONG, WIDE, HIGH), grams, (0, 0, 20), salt=True).draft < 19.6
    k.done()


def walled(k, hole, high):
    """The tray with a round hole through its end wall, as for a propeller shaft."""
    return k.cut(tray(k), [k.put(k.pull([circle(hole)], 20), (0, 90, 0), (LONG / 2 - 10, 0, high))])


def test_a_hole_in_the_side_only_floods_when_it_is_open_and_under_water():
    k = engine()
    grams = LONG * WIDE * 20 * water.FRESH
    dry = water.floats(k, tray(k), grams, (10, 0, 20))
    shaft = water.floats(k, walled(k, 8, 12), grams, (10, 0, 20))  # the tube in it is glued in
    assert (shaft.draft, shaft.gm, shaft.trim) == pytest.approx((dry.draft, dry.gm, dry.trim), rel=0.02)
    assert water.floats(k, walled(k, 20, 14), grams, (0, 0, 20)) is None  # an open port under water: it fills and sinks
    assert water.floats(k, walled(k, 16, 45), grams, (0, 0, 20)).draft == pytest.approx(20, rel=0.01)  # the same well above the water does nothing
    k.done()


def test_one_flooded_room_does_not_flood_the_next():
    k = engine()
    two = k.join([walled(k, 20, 14), box(k, 4, WIDE, HIGH)])  # a wall in the middle, and a port in the +x end
    volume = LONG * WIDE * 20
    f = water.floats(k, two, volume * water.FRESH, (0, 0, 20))
    half, walls = LONG / 2 * WIDE, (LONG + WIDE) * 3  # the full half carries only with its floor of 3 mm and its walls
    assert f.draft == pytest.approx((volume - 3 * half) / (half + walls), rel=0.02)
    assert f.off[0] > 70  # and what carries it is far from its middle
    k.done()


def test_drag_grows_faster_than_speed():
    k = engine()
    f = water.floats(k, box(k, LONG, WIDE, HIGH), LONG * WIDE * 20 * water.FRESH, (0, 0, 20))
    slow, fast = f.drag(0.4), f.drag(0.8)
    assert 0 < slow and fast > 4 * slow
    assert f.drag(0) == 0
    k.done()


BOAT = {
    "name": "Boat",
    "sizes": [{"id": "v", "label": "Speed", "value": 0.7}],
    "pieces": [
        {"id": "hull", "label": "Hull", "shapes": [{"kind": "box", "size": [200, 100, 50]}, {"do": "cut", "kind": "box", "size": [195, 95, 50], "at": [0, 0, 2.5]}]},
        {"id": "bat", "label": "Battery", "make": "buy", "grams": 200, "usd": 20, "shapes": [{"kind": "box", "size": [60, 30, 20]}], "at": [[0, 0, 3, 0, 0, 0]]},
    ],
    "water": {"hull": ["hull"], "speed": "v"},
    "goals": [{"label": "Power", "value": "all_drag * v", "at_most": 5, "unit": "W"}],
    "stands": False,
}  # fmt: skip


def changed(**kw):
    return Wish.model_validate({"drawn": BOAT | kw})


def test_a_drawn_boat_is_put_into_water():
    w = work(changed())
    by = {c.id: c for c in w.checks}
    assert [by[i].status for i in ("floats", "upright", "level", "goal_0")] == ["PASS", "WARN", "PASS", "PASS"]  # open at the top, so it fills when it tips
    assert by["speed"].status == "WARN" and "bow wave" in by["speed"].detail  # 0.7 m/s is fast for 20 cm
    lid = {"id": "deck", "label": "Deck", "shapes": [{"kind": "box", "size": [200, 100, 2]}], "at": [[0, 0, 50, 0, 0, 0]]}
    by = {c.id: c for c in work(changed(pieces=[*BOAT["pieces"], lid], water={"hull": ["hull", "deck"], "speed": 0.3})).checks}
    assert [by[i].status for i in ("floats", "upright", "level", "speed")] == ["PASS"] * 4
    assert w.totals["draft"] == pytest.approx(w.totals["grams"] / (200 * 100 * water.FRESH), rel=0.01)
    heavy = [BOAT["pieces"][0], BOAT["pieces"][1] | {"grams": 2000}]
    by = {c.id: c for c in work(changed(pieces=heavy)).checks}
    assert by["floats"].status == "FAIL" and "sinks" in by["floats"].detail


def test_mistakes_in_water_are_named():
    with pytest.raises(ValueError, match="names no piece that exists: keel"):
        work(changed(water={"hull": ["keel"]}))
    with pytest.raises(ValueError, match="only when `water` is filled in"):
        work(changed(water=None))


def test_code_moves_the_battery_until_it_floats_level():
    from bonkbuild.schemas import RequirementsSpec
    from bonkbuild.things.tune import tune

    lid = {"id": "deck", "label": "Deck", "shapes": [{"kind": "box", "size": [200, 100, 2]}], "at": [[0, 0, 50, 0, 0, 0]]}
    motor = {"id": "motor", "label": "Motor", "make": "buy", "grams": 100, "usd": 9, "shapes": [{"kind": "box", "size": [30, 30, 30]}], "at": [[-75, 0, 3, 0, 0, 0]]}
    bat = BOAT["pieces"][1] | {"at": [["bx", 0, 3, 0, 0, 0]]}
    place = {"id": "bx", "label": "Battery forward", "value": -20, "min": -25, "max": 65, "tune": True}
    wish = changed(pieces=[BOAT["pieces"][0], lid, motor, bat], sizes=[*BOAT["sizes"], place], water={"hull": ["hull", "deck"], "speed": 0.3})
    level = lambda w: next(c for c in work(w).checks if c.id == "level")  # noqa: E731
    assert level(wish).status != "PASS" and "too far towards -x" in level(wish).detail
    assert level(tune(RequirementsSpec(vehicle_type="object", object=wish), 30).object).status == "PASS"


POD = {
    "name": "Pod",
    "pieces": [
        {"id": "tube", "label": "Tube", "shapes": [{"kind": "box", "size": [200, 100, 100]}, {"do": "cut", "kind": "box", "size": [190, 90, 90], "at": [0, 0, 5]}]},
        {"id": "lead", "label": "Battery", "make": "buy", "grams": 1000, "usd": 20, "shapes": [{"kind": "box", "size": [60, 40, 20]}], "at": [[0, 0, 5, 0, 0, 0]]},
    ],
    "water": {"hull": ["tube"], "speed": 0.5, "depth": 10},
    "goals": [{"label": "Lift", "value": "all_lift", "at_least": -9999, "unit": "g"}],
    "stands": False,
}  # fmt: skip


def dived(battery=1000, *more, hull=(200, 100, 100)):
    pieces = [POD["pieces"][0], POD["pieces"][1] | {"grams": battery}, *more]
    w = work(Wish.model_validate({"drawn": POD | {"pieces": pieces}}))
    return w, {c.id: c for c in w.checks}


def test_what_dives_hovers_when_it_weighs_what_it_pushes_away():
    w, by = dived()
    shell = w.totals["grams"] - 1000
    assert w.totals["lift"] == pytest.approx(200 * 100 * 100 * water.FRESH - 1000 - shell, abs=5)
    assert by["floats"].status == "FAIL" and "of lead" in by["floats"].detail
    w, by = dived(battery=2000 * 0.998 / 1.02 - shell)  # 2 % of lift
    assert by["floats"].status == "PASS" and by["floats"].value == pytest.approx(2, abs=0.3)
    assert [by[i].status for i in ("upright", "level", "pressure")] == ["PASS", "PASS", "WARN"]
    assert "0.98 bar" in by["pressure"].detail and "coated" in by["pressure"].detail
    assert w.totals["drag"] == pytest.approx(0.5 * 998 * 0.25 * 0.01, rel=0.01)
    assert "sinks with" in dived(battery=2500)[1]["floats"].detail


def test_what_hangs_outside_counts_by_its_weight_under_water():
    shell = dived()[0].totals["grams"] - 1000
    room = {"id": "thruster", "label": "Thruster", "make": "buy", "grams": 400, "usd": 90, "shapes": [{"kind": "box", "size": [90, 90, 90]}], "at": [[160, 0, 5, 0, 0, 0]]}
    base = 2000 * 0.998 - 1000 - shell
    w, by = dived(1000, room | {"wet_grams": 150})
    assert w.totals["lift"] == pytest.approx(base - 150, abs=5) and "wet" not in by
    assert by["level"].status == "FAIL" and "towards +x" in by["level"].detail
    w, by = dived(1000, room)
    assert w.totals["lift"] == pytest.approx(base, abs=5) and "Thruster" in by["wet"].detail
    foam = {"id": "foam", "label": "Foam", "make": "buy", "grams": 20, "usd": 3, "shapes": [{"kind": "box", "size": [100, 50, 20]}], "at": [[0, 0, 100, 0, 0, 0]]}
    w, by = dived(1000, foam)
    assert w.totals["lift"] == pytest.approx(base + 100 * 0.998 - 20, abs=5) and "wet" not in by


def test_an_open_hull_can_not_dive():
    open_ = POD["pieces"][0] | {"shapes": [*POD["pieces"][0]["shapes"], {"do": "cut", "kind": "cylinder", "d": 40, "h": 20, "at": [0, 0, 90]}]}
    by = {c.id: c for c in work(Wish.model_validate({"drawn": POD | {"pieces": [open_, POD["pieces"][1]]}})).checks}
    assert by["floats"].status == "FAIL" and "No room" in by["floats"].detail
