"""What holds the pieces together: bolts and welds."""

from math import sqrt

import pytest
from pydantic import ValidationError

from bonkbuild import invent
from bonkbuild.schemas import RequirementsSpec
from bonkbuild.things import joins, ready
from bonkbuild.things.build import judge
from bonkbuild.things.judge import work
from bonkbuild.things.model import Thing, Wish
from bonkbuild.things.sums import value


def arm(material="aluminium", **join):
    j = {"label": "Arm to wall", "kg": 40, "piece": "arm", "wall": 3, **join}
    return Thing.model_validate({"name": "Arm", "about": "An arm on a plate.", "stands": False, "pieces": [
        {"id": "plate", "label": "Plate", "make": "cut", "material": "steel", "shapes": [{"kind": "box", "size": [120, 120, 6]}], "at": [[0, 0, 0, 0, 90, 0]]},
        {"id": "arm", "label": "Arm", "make": "saw", "material": material, "shapes": [{"kind": "box", "size": [300, 40, 40]}], "at": [[156, 0, -20, 0, 0, 0]]}],
        "loads": [{"kg": 40, "held": [6, 0, 0], "pulls": [300, 0, 0]}], "joins": [j] if join is not None else []})  # fmt: skip


def found(thing, id="join_0"):
    return next((c for c in work(Wish(drawn=thing)).checks if c.id == id), None)


@pytest.mark.parametrize(("d", "stress", "along", "across"), [(8, 36.6, 21.1, 14.1), (12, 84.3, 48.6, 32.4), (16, 157, 90.4, 60.3), (20, 245, 141, 94.1)])
def test_bolts_match_the_tables_of_the_standard(d, stress, along, across):
    """Class 8.8, in mm² and kN, as every table for EN 1993-1-8 has them."""
    assert joins.area(d) == pytest.approx(stress, rel=0.005)
    a, b = joins.bolt(d, "8.8")
    assert a / 1000 == pytest.approx(along, rel=0.005) and b / 1000 == pytest.approx(across, rel=0.005)


def test_a_weld_matches_the_standard_and_the_sum_by_hand():
    assert joins.WELD["steel"] == pytest.approx(207.8, abs=0.1)
    u = joins.weld(3, 0, 100, 10000, 0, 1e6, "steel")  # two seams of 3 × 100, 10 kN at 100 mm
    bend, side = 1e6 / (2 * 3 * 100**2 / 6), 10000 / (2 * 3 * 100)
    assert u.share == pytest.approx(2 * sqrt(bend**2 + side**2) / 207.8, rel=1e-3)


def test_bolts_that_are_tipped_open():
    good = found(arm(arm=300, n=4, top=2, lever=80, d=8))
    assert good.status == "PASS" and "M8 of class 8.8" in good.detail
    pull = 40 * 9.81 * 300 / 80 / 2
    assert f"pulled with {pull:,.0f} N" in good.detail
    bad = found(arm(arm=300, n=2, top=1, lever=10, d=4, grade="4.6"))
    assert bad.status == "FAIL" and bad.value < 40 and "the bolt takes more" in bad.detail


def test_a_thin_soft_wall_gives_way_before_the_bolt():
    c = found(arm("pine", kg=400, n=1, d=8, wall=10))
    assert c.status == "FAIL" and "the wall of the hole" in c.detail
    assert found(arm("steel", kg=400, n=1, d=8, wall=10)).status == "PASS"


def test_heat_makes_a_weld_in_aluminium_weak():
    seam = {"how": "weld", "arm": 300, "wall": 2, "seam": 5, "high": 40, "wide": 40}
    steel, soft = found(arm("steel", **seam)), found(arm("aluminium", **seam))
    assert steel.status == "PASS" and soft.value == pytest.approx(steel.value * 64 / 207.8, rel=0.01)
    assert "2 mm thick" in steel.detail  # a seam is never thicker than the wall
    assert found(arm("carbon", **seam)).status == "FAIL"


def test_metal_without_a_word_about_its_joints_is_said():
    t = arm().model_copy(update={"joins": []})
    assert found(t, "joins").status == "UNKNOWN" and found(t) is None
    assert found(arm(), "joins") is None


@pytest.mark.parametrize("wrong", [{"arm": 100}, {"how": "weld"}, {"piece": "nothing"}, {"how": "screws"}])
def test_a_joint_says_enough_to_be_checked(wrong):
    with pytest.raises(ValidationError):
        arm(**wrong)


def test_the_first_look_asks_for_joints_and_a_correction_can_bring_them():
    bare = arm().model_copy(update={"joins": []})
    assert any("`joins`" in x for x in invent.wrong(bare, Wish(drawn=bare)))
    assert not any("`joins`" in x for x in invent.wrong(bare, Wish(drawn=bare), first=False))
    fixed = invent.fixed(bare, invent.Fix.model_validate({"joins": [{"kg": 40, "piece": "arm", "wall": 3}]}))
    assert fixed.joins[0].kg == 40 and not any("`joins`" in x for x in invent.wrong(fixed, Wish(drawn=fixed)))


def test_wood_screws_give_way_like_the_standard_says():
    """5 mm through 60 mm of pine and 60 mm into the next: long enough for the last of the six ways, 1.15 × √(2 M f d)."""
    hole, bends = 0.082 * 320 * 5**-0.3, 0.3 * 600 * (1.1 * 0.65 * 5) ** 2.6
    along, across = joins.screw(5, 60, 60, "pine", end=False)
    assert across == pytest.approx(1.15 * sqrt(2 * bends * hole * 5))
    assert joins.screw(5, 60, 60, "pine", end=True) == (0, pytest.approx(across / 3))
    assert joins.screw(5, 6, 60, "pine", end=False)[1] < across / 2  # a thin board under the head gives way first
    assert along > across


def test_a_screw_that_hardly_reaches_the_other_board_holds_nothing():
    short = found(arm("pine", how="screws", wall=60, d=5, deep=10, n=2))
    assert short.status == "FAIL" and "30 mm" in short.detail
    assert found(arm("pine", how="screws", wall=60, d=8, deep=60, n=4)).status == "PASS"
    pulled = found(arm("pine", how="screws", wall=60, d=8, deep=60, n=4, end=True, arm=200, lever=80, top=2))
    assert pulled.status == "FAIL" and "bracket" in pulled.detail
    assert found(arm("aluminium", how="screws", wall=60, d=8, deep=60, n=4)).status == "UNKNOWN"


@pytest.mark.parametrize("id", ["table", "workbench", "bookshelf", "wall_shelf"])
def test_the_furniture_holds_together_with_the_screws_on_its_list(id):
    for own in ({}, {"kg": 100} if id == "table" else {"kg": 40}) if id != "bookshelf" else ({}, {"w": 1200}):
        b = judge(RequirementsSpec(vehicle_type="object", object=Wish(ready=id, own=own)))
        j = b.thing and next(c for c in b.checks if c.id == "join_0")
        assert j.status == "PASS", j.detail
        thing = ready.get(id).thing
        size = thing.numbers(own)
        length = value(thing.joins[0].wall, size) + value(thing.joins[0].deep, size)
        assert f"× {length:g} mm" in b.thing.buy[0]["name"]
