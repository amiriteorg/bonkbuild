"""Desk arms driven by serial bus servos."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import product

from .. import mech
from ..db import PartsDB
from ..draft import Draft
from ..schemas import Net, Part, RequirementsSpec, Solid


def candidates(spec: RequirementsSpec, db: PartsDB) -> Iterator[list[tuple[Part, int]]]:
    for arm, sv, bus, psu in product(db.of("arm"), db.of("servo"), db.of("servo_bus"), db.of("psu")):
        if sv.s.mount == arm.s.servo_mount:
            yield [(arm, 1), (sv, arm.s.joints), (bus, 1), (psu, 1)]


def shoulder_kgcm(arm: Part, reach: float, payload_g: float) -> float:
    """Worst gravity torque on the shoulder with the arm straight out, scaled to `reach` (0..1) of full stretch."""
    x = total = 0.0
    for link in arm.s.links:
        total += link.mass_g / 1000 * (x + link.length_mm / 2) / 10 * reach
        x += link.length_mm
    return total + payload_g / 1000 * x / 10 * reach


def payload_at(arm: Part, reach: float, torque_kgcm: float) -> float:
    full = sum(x.length_mm for x in arm.s.links) / 10 * reach
    return max(0.0, (torque_kgcm - shoulder_kgcm(arm, reach, 0)) / full * 1000)


def evaluate(spec: RequirementsSpec, items: list[tuple[Part, int]], db: PartsDB) -> Draft:
    d, c = Draft(spec=spec, items=items), spec.constraints
    arm, sv, bus, psu = (d.part(k) for k in ("arm", "servo", "servo_bus", "psu"))
    d.name, d.firmware = f"{arm.name.removesuffix(' (printed parts)')} with {sv.name}s", "lerobot"
    n = arm.s.joints
    reach = sum(x.length_mm for x in arm.s.links)
    cap = payload_at(arm, 1, sv.s.rated_kgcm)
    carried = min(c.payload_mass_g, cap)  # more than this already fails the payload check below
    half = payload_at(arm, 0.5, sv.s.rated_kgcm)
    hold = shoulder_kgcm(arm, 1, carried)
    d.physics |= {
        "reach_mm": round(reach), "payload_full_reach_g": round(cap), "payload_half_reach_g": round(half),
        "shoulder_kgcm": round(hold, 1), "auw_g": round(sum((p.mass_g or 0) * q for p, q in items)),
        "footprint_mm": max(mech.dims(arm).l, mech.dims(arm).w),
    }  # fmt: skip

    d.check("servo_mount", "mechanical", "Servos in arm", "PASS", f"The printed parts are made for the {arm.s.servo_mount} body. {n} needed.")
    want = c.min_reach_mm
    d.check("reach", "mechanical", "Reach", "PASS" if want is None or reach >= want else "FAIL",
            f"{reach:.0f} mm from shoulder to fingertip.", value=reach, limit=want, unit="mm",
            requirement="min_reach_mm" if want else None)  # fmt: skip
    if c.max_footprint_mm:
        d.check_footprint(d.physics["footprint_mm"])
    d.check("torque", "physics", "Payload at full stretch", "PASS" if c.payload_mass_g <= cap else "FAIL",
            f"Holds {cap:.0f} g all day with the arm straight out, or {half:.0f} g at half reach. "
            f"The shoulder servo is rated for {sv.s.rated_kgcm:g} kg·cm and the arm's own weight uses most of it.",
            value=round(cap), limit=c.payload_mass_g or None, unit="g",
            requirement="payload_mass_g" if c.payload_mass_g else None)  # fmt: skip

    d.check("bus_v", "electrical", "Supply voltage", "PASS" if bus.s.v_min <= psu.s.out_v <= bus.s.v_max else "FAIL",
            f"{psu.s.out_v:g} V supply, adapter takes {bus.s.v_min:g} to {bus.s.v_max:g} V, servos are the {sv.s.test_v:g} V type.",
            value=psu.s.out_v, limit=bus.s.v_max, unit="V")  # fmt: skip
    # Current follows torque. Assume shoulder and elbow work hard at once, the rest idle along.
    per = sv.s.no_load_a + (sv.s.stall_a - sv.s.no_load_a) * min(1, hold / sv.s.stall_kgcm)
    amps = 2 * per + (n - 2) * sv.s.no_load_a
    d.check("psu_hold", "electrical", "Supply current", "PASS" if amps <= psu.s.out_a * 0.8 else "FAIL",
            f"Holding at full stretch takes about {amps:.1f} A of {psu.s.out_a:g} A.", value=round(amps, 1), limit=psu.s.out_a, unit="A")  # fmt: skip
    d.check("psu_stall", "electrical", "If joints jam", "WARN",
            f"All {n} servos stalled would want {n * sv.s.stall_a:.0f} A. Set each servo's torque limit so a jam can't trip the supply.")  # fmt: skip
    d.check("ids", "electrical", "Servo addresses", "WARN", f"New servos all ship with the same ID. Number them 1 to {n} one at a time before wiring.")
    d.check("computer", "mission", "Computer", "WARN", "It needs a computer on USB to run. That isn't priced here.")
    if c.min_flight_time_min:
        d.check("time", "physics", "Running time", "PASS", "Runs from the wall.", requirement="min_flight_time_min")
    d.check_localization()
    d.check_comms(mavlink=False)
    d.check_swarm()
    d.check_budget()
    d.check_mass()
    d.audit = {"pinout_valid": bus.s.v_min <= psu.s.out_v <= bus.s.v_max, "servo_ids": list(range(1, n + 1))}

    nets = [Net(net="12V", from_part=psu.id, from_pin=f"{psu.s.connector} plug", to_part=bus.id, to_pin="DC jack", kind="power")]
    names = ["shoulder pan", "shoulder lift", "elbow", "wrist tilt", "wrist roll", "gripper"]
    for i in range(n):
        nets.append(Net(net="SERVO_BUS", from_part=bus.id if i == 0 else sv.id, from_pin="servo port" if i == 0 else f"servo {i}",
                          to_part=sv.id, to_pin=f"servo {i + 1}", kind="signal", note=f"ID {i + 1}, {names[i] if i < 6 else ''}, 3-wire chain"))  # fmt: skip
    d.wiring = lambda: nets
    d.solids = layout(arm, sv, bus, c.payload_mass_g)
    return d


def layout(arm: Part, sv: Part, bus: Part, payload_g: float) -> list[Solid]:
    base, h = mech.dims(arm), arm.s.base_height_mm
    printed = (arm.mass_g or 0) / (len(arm.s.links) + 1)
    s = [Solid(part_id=arm.id, label="Base", shape="box", size=(base.l, base.w, h * 0.6), pos=(0, 0, h * 0.3), mass_g=printed, collides=False)]
    sd = mech.dims(sv)
    s.append(Solid(part_id=sv.id, label="Servo 1", shape="box", size=(sd.l, sd.w, sd.h), pos=(0, 0, h * 0.6 + sd.h / 2), mass_g=sv.mass_g or 0, collides=False))
    x = 0.0
    for i, link in enumerate(arm.s.links):  # drawn straight out: the worst case the torque check uses
        s.append(Solid(part_id=arm.id, label=link.name.capitalize(), shape="rod", size=(link.length_mm, 26 - 4 * i, 22 - 3 * i),
                       pos=(x + link.length_mm / 2, 0, h), mass_g=printed, collides=False))  # fmt: skip
        s.append(Solid(part_id=sv.id, label=f"Servo {i + 2}", shape="box", size=(sd.l * 0.8, sd.h, sd.w), pos=(x, 0, h), mass_g=sv.mass_g or 0, collides=False))
        x += link.length_mm
    s.append(Solid(part_id=sv.id, label="Servo 6", shape="box", size=(sd.l * 0.8, sd.h, sd.w), pos=(x - 60, 0, h), mass_g=sv.mass_g or 0, collides=False))
    s.append(mech.box(bus, (-base.l / 2 - 30, 0, 8), "Servo adapter"))
    if payload_g:
        s.append(Solid(part_id="payload", label="Payload", shape="box", size=(30, 30, 30), pos=(x, 0, h - 25), mass_g=payload_g, collides=False))
    return s
