"""Ready-made foam planes with an autopilot added. The endurance figure is the roughest one in Bonkbuild."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import product

from .. import erc, mech
from .. import physics as ph
from ..db import PartsDB
from ..draft import Draft
from ..schemas import Net, Part, RequirementsSpec, Solid
from .multirotor import FW_NAMES, report_wiring

WIRING_G = 15.0
FW_ORDER = ["ardupilot", "inav"]


def candidates(spec: RequirementsSpec, db: PartsDB) -> Iterator[list[tuple[Part, int]]]:
    links = [(p,) for c in ("radio", "receiver") for p in db.of(c)]
    links += [(a, b) for a in db.of("radio") for b in db.of("receiver")]
    for af, fc, ba, gn, link in product(db.of("airframe"), db.of("fc"), db.of("battery"), [None, *db.of("gnss")], links):
        if not fc.s.wing or ba.s.cells not in af.s.cells or ba.s.cells not in fc.s.cells or ba.s.connector == "XT60":
            continue
        yield [(af, 1), (fc, 1), (ba, 1), *((p, 1) for p in (gn, *link) if p)]


def evaluate(spec: RequirementsSpec, items: list[tuple[Part, int]], db: PartsDB) -> Draft:
    d, c = Draft(spec=spec, items=items), spec.constraints
    af, fc, ba, gn = (d.part(k) for k in ("airframe", "fc", "battery", "gnss"))
    gear = [p for p, _ in items if p.category in ("gnss", "radio", "receiver")]
    radio, rx = d.part("radio"), d.part("receiver")
    if radio:
        d.shared = [(radio, 1)]
    d.name = f"{af.name.split(' (')[0]} with {fc.name.removesuffix(' flight controller')}, {ba.s.cells}S {ba.s.capacity_mah:.0f} mAh"
    mass = sum((p.mass_g or 0) * q for p, q in items) + WIRING_G + c.payload_mass_g

    if spec.environment == "indoor":
        d.check("space", "mission", "Room to fly", "FAIL", "A plane can't hover or turn inside a building.", requirement=None)
    fits = mass <= af.s.tow_max_g
    d.check("tow", "physics", "Take-off weight", "PASS" if fits else "FAIL",
            f"{mass:.0f} g. The maker allows {af.s.tow_min_g:g} to {af.s.tow_max_g:g} g."
            + (" Lighter than the range, so check the balance." if mass < af.s.tow_min_g else ""),
            value=round(mass), limit=af.s.tow_max_g, unit="g", requirement="payload_mass_g" if c.payload_mass_g and not fits else None)  # fmt: skip
    d.check_footprint(max(af.s.wingspan_mm, af.s.length_mm))

    fw = next((f for f in FW_ORDER if all(f in p.firmware for p in (fc, *gear))), None)
    d.firmware = fw
    d.check("firmware", "electrical", "Firmware", "PASS" if fw else "FAIL",
            f"{FW_NAMES[fw]} supports the board and everything on it." if fw else "No firmware is documented for this set.")  # fmt: skip
    w = erc.wire(fc, [fc, *([radio] if radio else [])], gear, fc.i2c)
    report_wiring(d, fc, gear, w)
    need = af.s.motors + af.s.servos
    d.check("pwm", "electrical", "Motor and servo outputs", "PASS" if need <= fc.s.pwm_outputs else "FAIL",
            f"Needs {need}, has {fc.s.pwm_outputs}.", value=need, limit=fc.s.pwm_outputs, unit="outputs")  # fmt: skip
    v = ph.loaded_v(ba.s)
    speed, cruise = ph.wing_cruise_w(mass, af.s.stall_mps_max)
    avionics = (fc.supply.typ_ma + sum(p.supply.typ_ma for p in gear if p.supply)) / 1000 * 5 / ph.REG_EFF
    watts = cruise + avionics
    peak_a = af.s.motors * af.s.esc_a
    usable = ba.s.max_a * ph.C_DERATE
    d.check("battery_amps", "electrical", "Battery current", "PASS" if peak_a <= usable else "WARN" if watts / v * 4 <= usable else "FAIL",
            f"Cruise needs {watts / v:.1f} A. The ESCs can pull {peak_a:.0f} A and we trust this pack for {usable:.0f} A"
            + ("." if peak_a <= usable else ", so cap the throttle current in the firmware."),
            value=round(watts / v, 1), limit=round(usable, 1), unit="A")  # fmt: skip
    d.check("connector", "electrical", "Battery plug", "WARN",
            f"The board comes with bare pads. Solder on a lead with a {ba.s.connector} plug to match the pack.")  # fmt: skip
    d.physics |= {"auw_g": round(mass), "speed_mps": round(speed, 1), "cruise_w": round(watts, 1), "cruise_a": round(watts / v, 2),
                  "battery_wh": round(ph.pack_wh(ba.s), 1), "avionics_w": round(avionics, 2)}  # fmt: skip
    d.check_time(ph.endurance_min(ba.s, watts), f"Cruising at {speed:.0f} m/s and {watts:.0f} W in still air.")
    d.check("wing_model", "physics", "Drag model", "WARN",
            "Nobody publishes this plane's drag, so we assume a typical foam twin. The real time could be half or one and a half times this.")  # noqa: E501  # fmt: skip
    if c.min_speed_mps:
        d.check("speed", "physics", "Speed", "PASS" if speed >= c.min_speed_mps else "FAIL", f"Cruises at {speed:.0f} m/s.",
                value=round(speed, 1), limit=c.min_speed_mps, unit="m/s", requirement="min_speed_mps")  # fmt: skip

    d.check_localization()
    d.check_comms(mavlink=fw == "ardupilot")
    d.check_swarm()
    if c.position_hold:
        ok = gn is not None and fw == "ardupilot"
        d.check("position_hold", "mission", "Holds position", "PASS" if ok else "FAIL",
                "Circles a point by GPS. Planes can't stand still." if ok else "Needs GPS and ArduPilot.", requirement="position_hold")  # fmt: skip
    if c.prop_guards_required:
        d.check("guards", "mechanical", "Prop guards", "FAIL", "Open props.", requirement="prop_guards_required")
    if not rx:
        d.check("kill_switch", "mission", "Kill switch", "WARN", "No independent RC receiver. Most countries' rules expect you to be able to take over.")
    d.check_budget()
    d.check_mass()

    plug = ba.s.connector
    nets = [Net(net="VBAT", from_part=ba.id, from_pin=f"{plug} +", to_part=fc.id, to_pin="BAT +", kind="power"),
              Net(net="GND", from_part=ba.id, from_pin=f"{plug} −", to_part=fc.id, to_pin="BAT −", kind="ground")]  # fmt: skip
    outs = ["left motor ESC", "right motor ESC", "left aileron", "right aileron", "elevator", "rudder, if yours has one"]
    for i in range(need):
        what = outs[i] if i < len(outs) else f"servo {i}"
        nets.append(Net(net=f"S{i + 1}", from_part=fc.id, from_pin=f"S{i + 1}", to_part=af.id, to_pin=what, kind="motor" if i < af.s.motors else "signal"))
    nets += erc.signal_nets(fc, gear, w, fc.i2c)
    d.wiring = lambda: nets
    d.solids = layout(af, fc, ba, gear, c.payload_mass_g)
    return d


def layout(af: Part, fc: Part, ba: Part, gear: list[Part], payload_g: float) -> list[Solid]:
    span, length, m = af.s.wingspan_mm, af.s.length_mm, af.mass_g or 0
    def add(label: str, shape: str, size, pos, share: float, part: str = af.id) -> Solid:
        return Solid(part_id=part, label=label, shape=shape, size=size, pos=pos, mass_g=m * share, collides=False)

    s = [
        add("Fuselage", "box", (length * 0.5, 84, 84), (length * 0.06, 0, 0), 0.35),
        add("Wing", "box", (125, span, 12), (10, 0, 9), 0.35),
        add("Tail boom", "rod", (length * 0.36, 14, 14), (-length * 0.45, 0, 10), 0.05),
        add("Tail", "box", (60, 230, 6), (-length * 0.6, 0, 30), 0.09),
    ]
    for side in (1, -1):
        s.append(add("Motor", "cylinder", (18, 18, 22), (80, side * span * 0.22, 40), 0.08))
    x = length * 0.2
    s.append(mech.box(ba, (x, 0, -8), "Battery"))
    s.append(mech.box(fc, (x - mech.dims(ba).l / 2 - 25, 0, -10), "Flight controller"))
    y = -20.0
    for p in gear:
        s.append(mech.box(p, (-60, y, 32 + 12), p.name))
        y += mech.dims(p).w + 4
    s.append(Solid(part_id="wiring", label="Wires", shape="box", size=(80, 20, 6), pos=(0, 0, 0), mass_g=WIRING_G, collides=False))
    if payload_g:
        s.append(Solid(part_id="payload", label="Payload", shape="box", size=(40, 40, 30), pos=(0, 0, -20), mass_g=payload_g, collides=False))
    return s
