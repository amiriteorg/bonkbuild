"""Steel sections, pins and wood screws: read from open tables, and as heavy as the standards say."""

import re

import pytest

from bonkbuild.library.find import fits, get, rated
from bonkbuild.library.stock import _lengths, tables


@pytest.mark.parametrize(  # kg/m as printed in EN 10210-2, DIN 1025, DIN 1026-2 and EN 10056-1
    ("id", "kg"),
    [
        ("square-40-4.0", 4.39),
        ("square-100-5.0", 14.7),
        ("rectangular-100-50-5.0", 10.8),
        ("circle-48.3-3.2", 3.56),
        ("circle-60.3-4.0", 5.55),
        ("ipe-ipe100", 8.1),
        ("ipe-ipe200", 22.4),
        ("hea-hea100", 16.7),
        ("heb-heb160", 42.6),
        ("upe-upe100", 9.82),
        ("lnp-equal-lnp50x5", 3.77),
    ],
)
def test_a_meter_weighs_what_the_standard_says(id, kg):
    assert get(id).grams / 1000 == pytest.approx(kg, rel=0.015)


def test_a_file_with_several_tables():
    t = tables(
        '"ISO1Adef"\n"ISO1Bdef"\n"Dia","d"\n"2 mm",2\n"3 mm",3\n\n"ISO1length"\n"nom","min"\n"4",3\n"6",5\n"8",7\n\n"ISO1range"\n"Dia","min_L","max_L"\n"2 mm","4","6"\n"3 mm","11","13"\n'
    )
    assert t["ISO1Adef"] == t["ISO1Bdef"] == [{"Dia": "2 mm", "d": "2"}, {"Dia": "3 mm", "d": "3"}]
    assert _lengths(t, "ISO1", "2 mm", 99) == [4, 6] and _lengths(t, "ISO1", "3 mm", 99) == [] and _lengths(t, "ISO1", "5 mm", 99) == []


@pytest.mark.parametrize(
    ("q", "id"),
    [
        ("square steel tube 40 mm", "square-40-2.6"),
        ("aluminium extrusion 2020", "tslot20x20"),
        ("V-slot 2040", "vslot20x40"),
        ("dowel pin 3x20", "iso2338-3x20"),
        ("wood screw 4x40", "din571-4x40"),
        ("grub screw M4x6", "iso4026-m4x6"),
        ("M5 nyloc nut", "iso7040-m5"),
        ("M5 nut", "iso4032-m5"),
        ("M8 T-slot nut DIN 508", "din508-m8x10"),
    ],
)
def test_it_is_found(q, id):
    i, fit, says = rated(q)[0]
    assert i.id == id and fits(fit, says)


@pytest.mark.parametrize("q", ["titanium tube 10 mm", "copper tube 10 mm", "brass tube", "carbon plate 2 mm", "heat shrink tube"])
def test_another_material_is_no_match(q):
    assert not any(fits(fit, says) for _, fit, says in rated(q))


@pytest.mark.parametrize(("q", "name"), [("carbon tube 10 mm", "carbon"), ("lead screw 8 mm", "threaded spindle|lead screw"), ("M8 T-slot nut", "slot.*nut|nut.*slot")])
def test_what_matches_is_that_and_not_its_neighbor(q, name):
    good = [i for i, fit, says in rated(q) if fits(fit, says)]
    assert good and all(re.search(name, i.name, re.I) for i in good), [i.name for i in good]
