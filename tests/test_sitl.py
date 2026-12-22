"""Flies in ArduPilot's own simulator. Skipped when it isn't built; the QA record then says the flight was not run."""

import re

import pytest

from bonkbuild import pipeline
from bonkbuild.db import default_db
from bonkbuild.export import ardupilot_param

from .conftest import GOALS

pytest.importorskip("pymavlink")
from bonkbuild.design import sitl  # noqa: E402

needs_sim = pytest.mark.skipif(sitl.find() is None, reason="set BONKBUILD_ARDUCOPTER to ArduPilot's simulator")


@pytest.fixture(scope="module")
def drone():
    return pipeline.run(GOALS["swarm"]).best


@needs_sim
def test_flies_and_holds_with_our_settings(drone):
    r = sitl.fly(drone)
    ok, text = sitl.verdict(r)
    assert ok, text
    assert r["hover_a"] == pytest.approx(drone.physics["hover_a"], rel=0.25)


@needs_sim
def test_wrong_motor_order_crashes(drone):
    """The mistake this test exists for: FRAME_TYPE 12 on a board whose pads follow type 1."""
    text = ardupilot_param(drone, default_db()).replace("FRAME_TYPE,1\n", "FRAME_TYPE,12\n")
    assert not sitl.verdict(sitl.fly(drone, params=text))[0]


@needs_sim
def test_gains_have_margin(drone):
    """Real motors, props and frames differ from the model. Half and one and a half times our gains must still fly calmly."""
    def scaled(k):
        return re.sub(r"(?m)^(ATC_RAT_(?:RLL|PIT)_[PID]),([\d.]+)", lambda m: f"{m[1]},{float(m[2]) * k:.4g}", ardupilot_param(drone, default_db()))

    for k in (0.5, 1.5):
        ok, text = sitl.verdict(sitl.fly(drone, params=scaled(k)))
        assert ok, f"at {k}x: {text}"


@needs_sim
def test_default_gains_are_too_strong(drone):
    text = "\n".join(x for x in ardupilot_param(drone, default_db()).splitlines() if not re.match(r"ATC_RAT_.*_[PID],", x))
    assert not sitl.verdict(sitl.fly(drone, params=text))[0]
