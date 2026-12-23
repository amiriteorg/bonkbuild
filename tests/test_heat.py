"""How warm it gets in a closed housing."""

import pytest

from bonkbuild.things import heat, judge
from bonkbuild.things.model import Thing, Wish

# A box of copper, 42 x 42 x 15 mm, painted black, hanging in still air of 25 °C: watts in it, and how much warmer than the air it got.
# Read off curve 4 of figure 4 in A. Van den Bossche, V. Valchev, Thermal Design of Transformers and Inductors in Power Electronics, 2010,
# https://biblio.ugent.be/publication/1999372
MEASURED = [(1, 14), (2, 25), (3, 35), (4, 44), (5, 53), (6, 61), (7, 69), (8, 77)]


def test_a_warm_box_that_others_measured():
    box = heat.Box(2 * 0.042 * 0.042 + 4 * 0.042 * 0.015, 0.057, 0.001, None)
    for watts, warmer in MEASURED:
        assert box.inside(watts, 25)[1] - 25 == pytest.approx(warmer, rel=0.05), watts


def test_a_cabinet_loses_what_its_makers_say():
    area = 2 * (1.8 * 0.6 + 1.8 * 0.4) + 0.6 * 0.4
    warm, _ = heat.Box(area, 2.2, 0.003, 0.2).inside(150, 25)
    assert 150 / area / (warm - 25) == pytest.approx(3.5, rel=0.05)  # W/m²K for plastic


def case(material="pla", look=None, box=(100, 60, 30), stands=True, **more):
    x, y, z = box
    shell = [{"kind": "box", "size": [x, y, z]}, {"do": "cut", "kind": "box", "size": [x - 5, y - 5, z], "at": [0, 0, 2.5]}]
    return {"name": "Case", "stands": stands, "pieces": [
        {"id": "body", "label": "Body", "material": material, "look": look, "shapes": shell},
        {"id": "lid", "label": "Lid", "material": material, "shapes": [{"kind": "box", "size": [x, y, 2.5]}], "at": [[0, 0, z, 0, 0, 0]]}],
        "heat": {"housing": ["body", "lid"], "watts": 1} | more,
        "goals": [{"label": "Inside", "value": "all_warm", "at_most": 200, "unit": "°C"}]}  # fmt: skip


def look(d):
    w = judge.work(Wish(drawn=Thing.model_validate(d)))
    return w.totals["warm"], {c.id: c for c in w.checks}


def test_a_small_case():
    warm, c = look(case())
    assert 40 < warm < 46 and c["warm"].status == "PASS" and "soft" not in c and c["goal_0"].value == pytest.approx(warm, abs=0.1)
    assert look(case(watts=0))[0] == pytest.approx(30, abs=0.2) and look(case(watts=0, air=20))[0] == pytest.approx(20, abs=0.2)
    assert look(case(watts=3))[1]["warm"].status == "FAIL" and look(case(watts=3, sealed=False))[1]["warm"].status == "WARN"
    assert look(case(box=(200, 120, 60), watts=3))[1]["warm"].status == "PASS" and look(case(stands=False))[0] < warm


def test_the_sun_softens_pla():
    dark, white = look(case(look="black", sun=True, watts=0.2))[1], look(case(material="petg", look="white", sun=True, watts=0.2))[1]
    assert dark["soft"].status == "FAIL" and "PETG" in dark["soft"].detail and "soft" not in white


def test_what_cannot_be_worked_out():
    with pytest.raises(ValueError, match="`heat` names no piece"):
        look(case(housing=["box"]))
    with pytest.raises(ValueError, match="only when `heat` is filled in"):
        look({k: v for k, v in case().items() if k != "heat"})
