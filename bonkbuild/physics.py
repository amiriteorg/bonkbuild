"""Flight and drive physics. Pure functions, SI inside, grams/mm/minutes at the edges.

Every constant that isn't a law of nature is named here and explained in docs/PHYSICS.md.
"""

from __future__ import annotations

from math import cos, pi, radians, sin, sqrt

from .schemas import BatterySpecs, MotorSpecs

G = 9.80665
RHO = 1.225  # kg/m3, sea level, 15 C

USABLE = 0.85  # share of a pack you can use before it sags or gets damaged
PEUKERT = 1.05  # LiPo and Li-ion, referenced to a one hour discharge
C_DERATE = 0.6  # printed C ratings are optimistic; plan with this share of them
PART_LOAD = 0.85  # efficiency a small motor keeps at low throttle when the maker only prints its peak
REG_EFF = 0.85  # onboard 5 V regulator
WIRING_G = 3.0  # leads, connectors, screws and tape on a palm-size drone
WASH_DRAG = 0.6  # share of thrust lost per share of disc area with something in its wash (Cd 1.2 plate)
DUCT_WALL_MM = 3.0  # duct wall plus tip gap on each side of a prop

V_LOADED = {"LiPo": 3.6, "LiHV": 3.65, "Li-ion": 3.5, "NiMH": 1.15}  # per cell, mid-discharge under load
V_FULL = {"LiPo": 4.2, "LiHV": 4.35, "Li-ion": 4.2, "NiMH": 1.45}
V_EMPTY = {"LiPo": 3.3, "LiHV": 3.3, "Li-ion": 3.0, "NiMH": 1.0}

WING_LIFT_TO_DRAG = 6.0  # small foam twin, whole aircraft
WING_PROP_EFF = 0.40  # battery to thrust power, small motors
WING_CRUISE_OVER_STALL = 2.2

ROLLING = {"wheels": 0.03, "tracks": 0.12}  # rolling resistance on hard indoor floor
GRIP = 0.6  # rubber on a clean floor
DRIVE_LOAD_SPEED = 0.9  # speed kept under light load


def disc_area(prop_mm: float) -> float:
    return pi * (prop_mm / 2000) ** 2


def ideal_hover_w(thrust_g: float, prop_mm: float) -> float:
    """Momentum theory: the least power that can make this thrust with this disc."""
    t = thrust_g / 1000 * G
    return t**1.5 / sqrt(2 * RHO * disc_area(prop_mm))


def efficiency(m: MotorSpecs, thrust_g: float) -> float:
    """Ideal power over measured electrical power, interpolated between the maker's bench points.
    A motor with a single point loses some of it towards low thrust, where hovering happens."""
    pts = [(t, ideal_hover_w(t, m.thrust.test_prop_mm) / w) for t, w in sorted(m.thrust.points)]
    if len(pts) == 1:
        return pts[0][1] * (PART_LOAD + (1 - PART_LOAD) * min(1.0, thrust_g / pts[0][0]))
    if thrust_g <= pts[0][0]:
        return pts[0][1]
    for (t0, e0), (t1, e1) in zip(pts, pts[1:], strict=False):
        if thrust_g <= t1:
            return e0 + (e1 - e0) * (thrust_g - t0) / (t1 - t0)
    return pts[-1][1]


def motor_w(m: MotorSpecs, thrust_g: float, prop_mm: float) -> float:
    return ideal_hover_w(thrust_g, prop_mm) / efficiency(m, thrust_g)


def loaded_v(b: BatterySpecs) -> float:
    return b.cells * V_LOADED[b.chemistry]


def full_v(b: BatterySpecs) -> float:
    return b.cells * V_FULL[b.chemistry]


def empty_v(b: BatterySpecs) -> float:
    return b.cells * V_EMPTY[b.chemistry]


def motor_peak(m: MotorSpecs, volts: float, prop_mm: float) -> tuple[float, float]:
    """(thrust g, electrical W) at full throttle and this voltage. Never credits more than the bench test:
    a bigger prop or a fuller battery than the maker used earns nothing."""
    t, w = max(m.thrust.points)
    k = min(1.0, (volts / m.thrust.test_v) ** 2)
    k *= min(1.0, (prop_mm / m.thrust.test_prop_mm) ** (2 / 3))
    return t * k, w * k**1.5


def thrust_at_w(m: MotorSpecs, watts: float, prop_mm: float) -> float:
    """Invert motor_w by bisection (it rises steadily with thrust)."""
    lo, hi = 0.0, max(m.thrust.points)[0]
    if motor_w(m, hi, prop_mm) <= watts:
        return hi
    for _ in range(24):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if motor_w(m, mid, prop_mm) < watts else (lo, mid)
    return lo


def pack_wh(b: BatterySpecs) -> float:
    return b.cells * b.v_nom_cell * b.capacity_mah / 1000


def endurance_min(b: BatterySpecs, watts: float) -> float:
    """Minutes at a steady draw, with Peukert's correction for draining faster than one hour."""
    hours = pack_wh(b) * USABLE / watts
    return 60 * (hours**PEUKERT if hours < 1 else hours)


def scaled_time(published_min: float, auw_g: float, extra_g: float) -> float:
    """Hover time of a bought machine after bolting on extra mass: power goes with weight^1.5."""
    return published_min * (auw_g / (auw_g + extra_g)) ** 1.5


def wing_cruise_w(mass_g: float, stall_mps: float) -> tuple[float, float]:
    v = stall_mps * WING_CRUISE_OVER_STALL
    return v, mass_g / 1000 * G * v / (WING_LIFT_TO_DRAG * WING_PROP_EFF)


def drive_torque_nm(mass_g: float, radius_mm: float, drive: str, slope_deg: float) -> float:
    """Torque per motor, two motors."""
    a = radians(slope_deg)
    return mass_g / 1000 * G * (ROLLING[drive] * cos(a) + sin(a)) * radius_mm / 1000 / 2
