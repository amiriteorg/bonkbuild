"""The rover's own control code: compiled for this computer, driven in MuJoCo, and compiled for the Pico when PlatformIO is there."""

import os
import shutil

import pytest

pytest.importorskip("mujoco")
from bonkbuild.db import default_db  # noqa: E402
from bonkbuild.design import firmware as F  # noqa: E402

pytestmark = pytest.mark.skipif(not (shutil.which("c++") or shutil.which("g++")), reason="no C++ compiler")


@pytest.fixture(scope="module")
def rover(solved):
    return solved("rover")[0]


def test_drives_the_way_it_should(rover, db):
    for name, ok, text in F.drive(rover, db):
        assert ok, f"{name}: {text}"


def test_commands_are_read_strictly(rover, db):
    c = F.Core(F.numbers(rover, db))
    for good in ("V 0.1 0.2", "V -0.1 0\n", "S", "R", "T L", "T R"):
        assert c.say(good, 0), good
    for bad in ("", "V", "V 0.1", "V nan 0", "V 0.1 inf", "V 0.1 0 9", "T X", "hello"):
        assert not c.say(bad, 0), bad


def test_quadrature_counts_every_edge(rover, db):
    c = F.Core(F.numbers(rover, db))
    ring = [0b00, 0b10, 0b11, 0b01]
    assert [c.lib.quad(a, b) for a, b in zip(ring, ring[1:] + ring[:1], strict=True)] == [1] * 4
    assert [c.lib.quad(b, a) for a, b in zip(ring, ring[1:] + ring[:1], strict=True)] == [-1] * 4


def test_counter_may_wrap(rover, db):
    c = F.Core(F.numbers(rover, db))
    top = 2**31 - 1
    c.step(top - 5, top - 5, 0)
    s = c.step(-(2**31) + 4, -(2**31) + 4, 10)  # ten counts further
    assert 0 < s["x"] < 0.01


@pytest.mark.skipif(not os.environ.get("BONKBUILD_PIO"), reason="set BONKBUILD_PIO=1 to compile for the Pico (large download the first time)")
def test_compiles_for_the_pico(rover, tmp_path):
    for name, text in F.files(rover, default_db()).items():
        (tmp_path / name).parent.mkdir(exist_ok=True, parents=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    r = F.compile_it(tmp_path, F.find())
    assert r["ok"], r["said"]
