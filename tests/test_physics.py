from math import isclose, pi, sqrt

import pytest

from bonkbuild import mech
from bonkbuild import physics as ph
from bonkbuild.schemas import Solid


def test_ideal_hover_is_momentum_theory():
    t, a = 0.1 * 9.80665, pi * 0.0225**2
    assert isclose(ph.ideal_hover_w(100, 45), t * sqrt(t / (2 * 1.225 * a)), rel_tol=1e-9)


def test_bench_points_come_back_exactly(db):
    for m in db.of("motor"):
        for g, w in m.s.thrust.points:
            assert isclose(ph.motor_w(m.s, g, m.s.thrust.test_prop_mm), w, rel_tol=1e-6), m.id
        assert ph.motor_peak(m.s, 99, 99)[0] == max(m.s.thrust.points)[0], "never credit more than was measured"


def test_thrust_at_w_inverts_motor_w(db):
    m = db["betafpv_lava_1104_7200kv"].s
    assert isclose(ph.thrust_at_w(m, ph.motor_w(m, 80, 55.9), 55.9), 80, rel_tol=1e-3)


def test_flight_time_of_a_real_whoop(db):
    """BETAFPV Meteor75 Pro, 30.5 g dry with camera, 1S 550 mAh. A shop measured 6:40 steady, BETAFPV says 5:30."""
    m, b = db["betafpv_1102_22000kv"].s, db["betafpv_lava_1s_550"]
    watts = 4 * ph.motor_w(m, (30.5 + b.mass_g) / 4, 45) + 3.0
    minutes = ph.endurance_min(b.s, watts)
    assert 6.67 * 0.75 <= minutes <= 6.67 * 1.25


def test_more_weight_never_flies_longer(db):
    m, b = db["betafpv_lava_1102_14000kv"].s, db["betafpv_lava_2s_450"].s
    times = [ph.endurance_min(b, 4 * ph.motor_w(m, g / 4, 45) + 2) for g in range(40, 200, 10)]
    assert times == sorted(times, reverse=True)
    assert ph.scaled_time(10, 37, 0) == 10 and ph.scaled_time(10, 37, 10) < 10


def box(pos, size=(10, 10, 10), **kw):
    return Solid(part_id="x", label="x", shape="box", size=size, pos=pos, mass_g=kw.pop("mass_g", 1), **kw)


def test_overlaps():
    assert mech.overlap_mm(box((0, 0, 0)), box((9, 0, 0))) == pytest.approx(1)
    assert mech.overlap_mm(box((0, 0, 0)), box((10.1, 0, 0))) == 0
    turned = box((12, 0, 0), yaw_deg=45)
    assert mech.overlap_mm(box((0, 0, 0)), turned) == pytest.approx(5 + 5 * sqrt(2) - 12)
    can = Solid(part_id="c", label="c", shape="cylinder", size=(10, 10, 10), pos=(0, 9, 0))
    assert mech.overlap_mm(box((0, 0, 0)), can) == pytest.approx(1)
    assert mech.overlap_mm(box((0, 0, 0)), box((0, 0, 11))) == 0


def test_inertia_of_a_dumbbell():
    m, c, t = mech.inertia([box((50, 0, 0), mass_g=100), box((-50, 0, 0), mass_g=100)])
    own = 0.1 * (0.01**2 + 0.01**2) / 12
    assert m == pytest.approx(0.2) and c == pytest.approx((0, 0, 0))
    assert t[0][0] == pytest.approx(2 * own) and t[2][2] == pytest.approx(2 * (own + 0.1 * 0.05**2))


def test_blocked_share():
    assert mech.blocked_share([box((0, 0, -20), size=(200, 200, 5))], (0, 0), 20) == 1
    assert mech.blocked_share([box((100, 0, -20))], (0, 0), 20) == 0
    assert mech.blocked_share([box((50, 0, -20), size=(100, 200, 5))], (0, 0), 20) == pytest.approx(0.5, abs=0.1)


# BETAFPV's own bench table for the LAVA 1102 14000KV at 8 V with a Gemfan 1608 (40 mm): thrust in g, input in W
BENCH_1102 = [(2.70, 1.24), (9.83, 4.14), (20.03, 8.63), (32.31, 15.25), (46.31, 22.89), (62.05, 31.94), (78.24, 41.78), (95.21, 53.18), (113.08, 67.36), (129.69, 83.43)]


@pytest.mark.parametrize(("thrust", "watts"), BENCH_1102)
def test_hover_power_matches_the_makers_bench(db, thrust, watts):
    """Hover happens at a sixth of full thrust, where a small motor is far less efficient than at the top of its range."""
    assert ph.motor_w(db["betafpv_lava_1102_14000kv"].s, thrust, 40) == pytest.approx(watts, rel=0.05)


def test_flight_time_of_a_real_2s_whoop(db):
    """BETAFPV Pavo Femto: these motors, 40 mm props, 84.4 g with its 2S 550 mAh pack. Oscar Liang flew it for 4:45.
    Its DJI O4 video unit draws about 7 W (our allowance)."""
    m, b = db["betafpv_lava_1102_14000kv"].s, db["betafpv_lava_2s_550"].s
    minutes = ph.endurance_min(b, 4 * ph.motor_w(m, 84.4 / 4, 40) + 7.0)
    assert 4.75 * 0.8 <= minutes <= 4.75 * 1.2


def test_a_motor_with_only_a_peak_figure_is_not_credited_with_peak_efficiency_in_hover(db):
    for id in ("betafpv_1102_18000kv", "betafpv_1102_22000kv"):
        m = db[id].s
        peak = max(m.thrust.points)[0]
        assert ph.efficiency(m, peak * 0.2) < 0.9 * ph.efficiency(m, peak)
        draws = [ph.motor_w(m, t, 40) for t in range(1, 40)]
        assert draws == sorted(draws)
