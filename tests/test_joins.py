"""What holds the pieces together: bolts and welds."""

from math import sqrt

import pytest
from pydantic import ValidationError

from bonkbuild import invent
from bonkbuild.things import joins
from bonkbuild.things.judge import work
from bonkbuild.things.model import Thing, Wish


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


@pytest.mark.parametrize("wrong", [{"arm": 100}, {"how": "weld"}, {"piece": "nothing"}])
def test_a_joint_says_enough_to_be_checked(wrong):
    with pytest.raises(ValidationError):
        arm(**wrong)


def test_the_first_look_asks_for_joints_and_a_correction_can_bring_them():
    bare = arm().model_copy(update={"joins": []})
    assert any("`joins`" in x for x in invent.wrong(bare, Wish(drawn=bare)))
    assert not any("`joins`" in x for x in invent.wrong(bare, Wish(drawn=bare), first=False))
    fixed = invent.fixed(bare, invent.Fix.model_validate({"joins": [{"kg": 40, "piece": "arm", "wall": 3}]}))
    assert fixed.joins[0].kg == 40 and not any("`joins`" in x for x in invent.wrong(fixed, Wish(drawn=fixed)))
