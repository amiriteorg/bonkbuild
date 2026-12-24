"""Quadcopters: built from parts, or bought whole and extended with decks."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import product
from math import ceil, hypot, sqrt

from .. import erc, frame, mech
from .. import physics as ph
from ..db import PartsDB
from ..draft import Draft, Made
from ..schemas import Net, Part, RequirementsSpec, Solid

FW_NAMES = {"ardupilot": "ArduPilot", "px4": "PX4", "betaflight": "Betaflight", "inav": "INAV",
            "crazyflie": "Crazyflie firmware", "stampfly": "M5Stack StampFly firmware"}  # fmt: skip
BOARD_G = 3.5  # our own circuit board. The canopy may be left out, the board may not
FW_ORDER = ["ardupilot", "px4", "inav", "betaflight"]

# The four corners: (x, y, spin) with x forward, y left; spin +1 is counter-clockwise seen from above.
MOTORS = [(-1, -1, -1), (1, -1, 1), (-1, 1, 1), (1, 1, -1)]
CORNERS = ["rear right", "front right", "rear left", "front left"]
# Which corner motor 1, 2, 3 and 4 sit on, by ArduPilot FRAME_TYPE. 12 is Betaflight's order, 1 is ArduPilot's own X.
# The spin at each corner is the same in both.
MOTOR_ORDER = {12: (0, 1, 2, 3), 1: (1, 2, 3, 0)}

PERIPHERALS = ("flow_sensor", "compass", "gnss", "radio", "receiver")


def wants(spec: RequirementsSpec) -> dict[str, bool]:
    c = spec.constraints
    loc, com = set(c.localization), set(c.comms_protocol)
    outdoor_hold = c.position_hold and spec.environment == "outdoor"
    return {
        "flow_sensor": bool(loc & {"optical_flow", "tof"}) or (c.position_hold and not outdoor_hold),
        "gnss": "gps" in loc or outdoor_hold,
        "compass": c.position_hold,
        "radio": bool(com & {"esp_now", "wifi", "mavlink", "ros2_dds"}) or "swarm" in spec.mission_tags,
    }


def candidates(spec: RequirementsSpec, db: PartsDB, invent: bool = False) -> Iterator[list[tuple[Part, int]]]:
    """Every combination that physically and electrically pairs up. Nothing is skipped for being unlikely.
    With `invent`, only the ones on a frame we draw ourselves."""
    want = wants(spec)
    flows = [None, *(db.of("flow_sensor") if want["flow_sensor"] else [])]
    heads = [()] + ([(p,) for p in db.of("compass")] if want["compass"] else [])
    heads += [(p,) for p in db.of("gnss")] if want["gnss"] or want["compass"] else []
    links = [(), *((p,) for p in db.of("radio")), *((p,) for p in db.of("receiver"))]
    links += [(a, b) for a in db.of("radio") for b in db.of("receiver")]

    drawn = {(pr.s.diameter_mm, mo.s.mount, w) for mo in db.of("motor") for pr in db.of("prop") for w in frame.WIDER
             if 0 <= pr.s.diameter_mm - mo.s.thrust.test_prop_mm <= 5}  # fmt: skip
    frames = [frame.part(*x) for x in sorted(drawn)] if invent else db.of("frame")
    for fr, mo, pr, fc, ba in product(frames, *(db.of(c) for c in ("motor", "prop", "fc", "battery"))):
        if not pairs_up(fr, mo, pr, fc, ba):
            continue
        core = [(fr, 1), (mo, 4), (pr, 4), (fc, 1), (ba, 1)]
        for flow, head, link in product(flows, heads, links):
            extra = [p for p in (flow, *head, *link) if p]
            if fc.s.builtin_rx and any(p.category == "receiver" for p in extra):
                continue  # it already has one
            yield core + [(p, 1) for p in extra]

    for pf in [] if invent else db.of("platform"):
        addons = [a for a in db.of("addon") if pf.id in a.s.platforms]
        sets = [()] + [(a,) for a in addons]
        packs = [b for b in db.of("battery") if fits_platform(pf, b)] if pf.s.needs_battery else [None]
        for add, pack in product(sets, packs):
            yield [(pf, 1), *((a, 1) for a in add), *([(pack, 1)] if pack else [])]


def fits_platform(pf: Part, b: Part) -> bool:
    return b.s.cells in pf.s.battery_cells and b.s.connector == pf.s.battery_connector


def pairs_up(fr: Part, mo: Part, pr: Part, fc: Part, ba: Part) -> bool:
    return (
        not fc.s.wing
        and mo.s.mount == fr.s.motor_mount
        and abs(pr.s.diameter_mm - fr.s.prop_mm) <= 1
        and pr.s.shaft_mm == mo.s.shaft_mm
        and abs(fc.s.mount_mm - fr.s.fc_mount_mm) <= 0.6
        and ba.s.cells in mo.s.cells
        and ba.s.cells in fc.s.cells
        and (fc.s.battery_connector is None or fc.s.battery_connector == ba.s.connector)
        and (fr.s.battery_slot_mm is None or mech.dims(ba).w <= fr.s.battery_slot_mm)
        and ph.full_v(ba.s) <= fc.supply.v_max
    )


def evaluate(spec: RequirementsSpec, items: list[tuple[Part, int]], db: PartsDB, made: Made | None = None) -> Draft:
    d = Draft(spec=spec, items=items, made=made or Made())
    return _platform(d, db) if d.part("platform") else _custom(d, db)


# ------------------------------------------------------------------ built from parts


def _custom(d: Draft, db: PartsDB) -> Draft:
    c = d.spec.constraints
    fr, mo, pr, fc, ba = (d.part(k) for k in ("frame", "motor", "prop", "fc", "battery"))
    gear = [p for p, _ in d.items if p.category in PERIPHERALS]
    radio, rx = d.part("radio"), d.part("receiver")
    d.name = f"{fr.name.removesuffix(' frame')} with {fc.name.removesuffix(' flight controller')}, {ba.s.cells}S {ba.s.capacity_mah:.0f} mAh"  # noqa: E501
    if radio:
        d.shared = [(radio, 1)]

    # mechanical fit (the pairing rules above already hold; say so)
    d.check("motor_mount", "mechanical", "Motors on frame", "PASS", f"Both use {_mount(mo.s.mount)}.")
    d.check("prop_fit", "mechanical", "Props on motors and frame", "PASS",
            f"{pr.s.diameter_mm:g} mm props, {pr.s.shaft_mm:g} mm shaft, frame made for {fr.s.prop_mm:g} mm.")  # fmt: skip
    off = abs(fc.s.mount_mm - fr.s.fc_mount_mm)
    d.check("fc_mount", "mechanical", "Board on frame", "PASS",
            f"Holes are {fc.s.mount_mm:g} mm apart on the board and {fr.s.fc_mount_mm:g} mm on the frame."
            + (" The rubber grommets take up the difference." if off else ""))  # fmt: skip
    if fr.s.battery_slot_mm:
        d.check("battery_slot", "mechanical", "Battery in slot", "PASS",
                f"{mech.dims(ba).w:g} mm wide pack, {fr.s.battery_slot_mm:g} mm slot.")  # fmt: skip
    if fr.s.printed:
        ok = c.can_print
        d.check("made_frame", "mechanical", "Frame", "WARN" if ok else "FAIL",
                "Drawn for these props and motors. Print it in PETG. Nobody has flown one yet." if ok else "No shop sells it. You would have to print it.",
                requirement="can_print")  # fmt: skip
    d.solids = layout(fr, mo, pr, fc, ba, gear, c.payload_mass_g, d.made)
    wash = _clearances(d, fr, pr)
    d.check_footprint(fr.s.across_mm or fr.s.wheelbase_mm / sqrt(2) + pr.s.diameter_mm + (2 * ph.DUCT_WALL_MM if fr.s.ducted else 0))
    if c.prop_guards_required:
        ok = fr.s.ducted
        d.check("guards", "mechanical", "Prop guards", "PASS" if ok else "FAIL",
                "Ducts surround all four props." if ok else "Open props.", requirement="prop_guards_required")  # fmt: skip

    # electrical
    fw = next((f for f in FW_ORDER if all(f in p.firmware for p in [fc, *gear])), None)
    d.firmware = fw
    if fw:
        d.check("firmware", "electrical", "Firmware", "PASS", f"{FW_NAMES[fw]} supports the board and everything on it.")
    else:
        d.check("firmware", "electrical", "Firmware", "FAIL", "No firmware is documented for this set of parts.")
    w = erc.wire(fc, [fc, *([radio] if radio else [])], gear, fc.i2c)
    _report_wiring(d, fc, gear, w)

    v, hi = ph.loaded_v(ba.s), ph.full_v(ba.s)
    d.check("voltage", "electrical", "Battery voltage", "PASS",
            f"{ba.s.cells}S is {hi:.1f} V full. Board and motors are rated for {ba.s.cells}S.",
            value=round(hi, 2), limit=fc.supply.v_max, unit="V")  # fmt: skip
    if fc.s.battery_connector:
        d.check("connector", "electrical", "Battery plug", "PASS", f"{ba.s.connector} on both.")
    else:
        d.check("connector", "electrical", "Battery plug", "WARN",
                f"The board comes with bare pads. Solder on a lead with a {ba.s.connector} plug to match the pack.")  # fmt: skip

    # flight physics
    avionics = fc.supply.typ_ma / 1000 * 5 / ph.REG_EFF + sum(
        p.supply.typ_ma / 1000 * 5 / ph.REG_EFF for p in gear if p.supply
    )
    auw = sum((p.mass_g or 0) * q for p, q in d.items) + ph.WIRING_G + c.payload_mass_g + d.made.mass_g
    prop = pr.s.diameter_mm
    peak_g, peak_w = ph.motor_peak(mo.s, v, prop)
    amps_full = (4 * peak_w + avionics) / v
    usable_a = ba.s.max_a * ph.C_DERATE
    max_g = peak_g
    if amps_full > usable_a:  # the pack, not the motor, sets the ceiling
        max_g = min(peak_g, ph.thrust_at_w(mo.s, max(0.0, (usable_a * v - avionics) / 4), prop))
    max_g *= 1 - ph.WASH_DRAG * wash
    lift_g = auw / 4 / (1 - ph.WASH_DRAG * wash)  # each prop also carries the drag of what hangs in its wash
    hover_w = 4 * ph.motor_w(mo.s, lift_g, prop) + avionics
    twr = 4 * max_g / auw
    motor_a = peak_w / v
    d.physics |= {
        "auw_g": round(auw, 1), "max_thrust_g": round(4 * max_g, 0), "twr": round(twr, 2),
        "hover_w": round(hover_w, 1), "hover_a": round(hover_w / v, 2), "max_a": round(min(amps_full, usable_a), 1),
        "avionics_w": round(avionics, 2), "battery_wh": round(ph.pack_wh(ba.s), 2),
        "hover_throttle": round(min(1.0, sqrt(lift_g / peak_g)), 2),
        "disc_loading_n_m2": round(auw / 4000 * ph.G / ph.disc_area(prop), 0),
    }  # fmt: skip
    d.check("esc", "electrical", "Motor current",
            "PASS" if motor_a <= fc.s.esc_a else "WARN" if motor_a <= (fc.s.esc_burst_a or 0) else "FAIL",
            f"Each motor pulls up to {motor_a:.1f} A. The board gives {fc.s.esc_a:g} A per motor.",
            value=round(motor_a, 1), limit=fc.s.esc_a, unit="A")  # fmt: skip
    if amps_full <= usable_a:
        d.check("battery_amps", "electrical", "Battery current", "PASS",
                f"Full throttle needs {amps_full:.0f} A. We plan with {usable_a:.0f} A, "
                f"{ph.C_DERATE:.0%} of the {ba.s.max_a:g} A on the label.",
                value=round(amps_full, 1), limit=round(usable_a, 1), unit="A")  # fmt: skip
    else:
        d.check("battery_amps", "electrical", "Battery current", "WARN",
                f"Full throttle would pull {amps_full:.0f} A from a pack we trust for {usable_a:.0f} A. "
                f"Set the firmware's current limit to {usable_a:.0f} A. Thrust here already assumes it.",
                value=round(amps_full, 1), limit=round(usable_a, 1), unit="A")  # fmt: skip
    need = c.min_thrust_to_weight
    d.check("twr", "physics", "Thrust to weight", "PASS" if twr >= need * 1.1 else "WARN" if twr >= need else "FAIL",
            f"{4 * max_g:.0f} g of thrust for {auw:.0f} g of machine.", value=round(twr, 2), limit=need, unit="x",
            requirement="min_thrust_to_weight")  # fmt: skip
    if mo.s.thrust.test_prop_mm != prop:
        d.check("bench_data", "physics", "Motor test data", "WARN",
                f"The maker tested this motor with a {mo.s.thrust.test_prop_mm:g} mm prop, not {prop:g} mm. "
                "Hover power is scaled by disc area.")  # fmt: skip
    if len(mo.s.thrust.points) == 1:
        d.check("peak_only", "physics", "Motor efficiency in hover", "WARN",
                "The maker prints only the figures at full throttle. Power in hover is our estimate from other small motors.")  # fmt: skip
    minutes = ph.endurance_min(ba.s, hover_w)
    d.check_time(minutes, f"Hovering at {hover_w:.0f} W from a {ph.pack_wh(ba.s):.1f} Wh pack. Estimate, give or take 25 %.")  # noqa: E501
    later = minutes * (auw / (auw + BOARD_G)) ** 1.5
    if not d.made.parts and radio and d.part("compass") and later < (c.min_flight_time_min or 0) <= minutes:
        d.check("made_room", "physics", "Room for its own board", "WARN",
                f"With the {BOARD_G:g} g circuit board from `bonkbuild design` it runs about {later:.1f} min.",
                value=round(later, 1), limit=c.min_flight_time_min, unit="min")  # fmt: skip

    # mission
    d.check_localization()
    d.check_comms(mavlink=fw in ("ardupilot", "px4"))
    d.check_swarm()
    if c.position_hold:
        _position_hold(d, fw, fc)
    if not (radio or rx or fc.s.builtin_rx):
        d.check("control", "mission", "Control link", "FAIL", "Nothing on board can receive commands.")
    elif not (rx or fc.s.builtin_rx):
        d.check("kill_switch", "mission", "Kill switch", "WARN",
                "Commands and emergency stop share one radio. Add an RC receiver if people fly close by.")  # fmt: skip
    d.check_budget()
    d.check_mass()
    d.wiring = lambda: _nets(fc, mo, ba, gear, w)
    return d


def _mount(m: str) -> str:
    n, rest = m.split("x", 1)
    screw, circle = rest.split("@")
    return f"{n} {screw} screws on a {circle} mm circle"


def _position_hold(d: Draft, fw: str | None, fc: Part) -> None:
    have, req = d.provides(), "position_hold"
    outdoor = d.spec.environment == "outdoor"
    missing = []
    if outdoor and "gps" not in have:
        missing.append("GPS")
    if not outdoor and not {"optical_flow", "tof"} <= have:
        missing.append("optical flow with range sensing")
    if "compass" not in have and not fc.s.compass:
        missing.append("a compass")
    if fw not in ("ardupilot", "px4"):
        missing.append("ArduPilot or PX4")
    if missing:
        d.check("position_hold", "mission", "Holds position", "FAIL",
                f"Missing {' and '.join(missing)}. The documented setup needs all of it.", requirement=req)  # fmt: skip
    else:
        text = "GPS and compass" if outdoor else "Optical flow, range and compass"
        d.check("position_hold", "mission", "Holds position", "PASS",
                f"{text}, set up the way ArduPilot documents it.", requirement=req)  # fmt: skip


def _report_wiring(d: Draft, fc: Part, gear: list[Part], w: erc.Wiring) -> None:
    report_wiring(d, fc, gear, w)


def report_wiring(d: Draft, ctrl: Part, gear: list[Part], w: erc.Wiring) -> None:
    for id, text in w.problems:
        d.check(id, "electrical", id.replace("_", " ").capitalize(), "FAIL", text)
    serial = [p for p in gear if any(x.bus == "uart" for x in p.links)]
    free = [u for u in ctrl.uarts if not u.reserved]
    if serial and w.uarts:
        d.check("uarts", "electrical", "Serial ports", "PASS",
                f"{len(serial)} of {len(free)} used: " + ", ".join(f"{p.name} on {w.uarts[p.id].name}" for p in serial) + ".",
                value=len(serial), limit=len(free), unit="ports")  # fmt: skip
    i2c = [(p, x) for p in gear for x in p.links if x.bus == "i2c"]
    if i2c and not any(i.startswith("i2c") for i, _ in w.problems):
        d.check("i2c", "electrical", "I2C bus", "PASS",
                "No address clash: " + ", ".join(f"{p.name} at 0x{x.address:02X}" for p, x in i2c) + ".")  # fmt: skip
    for (sid, rail), ma in w.loads.items():
        sup = next(p for p in [ctrl, *(q for q, _ in d.items)] if p.id == sid)
        limit = next(r.max_ma for r in sup.rails if r.name == rail)
        d.check(f"rail_{sid}_{rail}", "electrical", f"{rail} supply",
                "PASS" if ma <= limit * erc.HEADROOM else "WARN" if ma <= limit else "FAIL",
                f"{sup.name} gives {limit:g} mA. Peak load is {ma:.0f} mA.", value=round(ma), limit=limit, unit="mA")  # fmt: skip
    d.audit = {
        "uart_ports_used": len(w.uarts), "uart_ports_available": len(free),
        "uart_map": {p.id: w.uarts[p.id].port or w.uarts[p.id].name for p in serial if p.id in w.uarts},
        "i2c_addresses": {p.id: f"0x{x.address:02X}" for p, x in i2c if x.address is not None},
        "rails_peak_ma": {f"{s}:{r}": round(v) for (s, r), v in w.loads.items()},
        "pinout_valid": not w.problems,
    }  # fmt: skip


def _nets(fc: Part, mo: Part, ba: Part, gear: list[Part], w: erc.Wiring) -> list[Net]:
    plug = ba.s.connector or "plug"
    nets = [
        Net(net="VBAT", from_part=ba.id, from_pin=f"{plug} +", to_part=fc.id, to_pin="BAT +", kind="power"),
        Net(net="GND", from_part=ba.id, from_pin=f"{plug} −", to_part=fc.id, to_pin="BAT −", kind="ground"),
    ]
    for i, corner in enumerate(MOTOR_ORDER[fc.s.frame_type]):
        note = f"{CORNERS[corner]}, {'counter-clockwise' if MOTORS[corner][2] > 0 else 'clockwise'} from above"
        nets.append(Net(net=f"M{i + 1}", from_part=fc.id, from_pin=f"M{i + 1} (3 pads)", to_part=mo.id,
                        to_pin=f"motor {i + 1}, 3 wires", kind="motor", note=note))  # fmt: skip
    return nets + erc.signal_nets(fc, gear, w, fc.i2c)


def layout(fr: Part, mo: Part, pr: Part, fc: Part, ba: Part, gear: list[Part], payload_g: float, made: Made | None = None) -> list[Solid]:
    """Whoop stack: battery and flow sensor below, board on top of the ducts, radio above it."""
    a = fr.s.wheelbase_mm / 2 / sqrt(2)
    prop, h = pr.s.diameter_mm, 13.0
    duct_d = prop + 2 * ph.DUCT_WALL_MM
    up = frame.LOW + frame.FLOOR if fr.s.printed else 0.0  # the printed floor lies under the motors
    s: list[Solid] = []
    for x, y, _ in MOTORS:
        at = (x * a, y * a)
        s.append(Solid(part_id=fr.id, label="Duct", shape="duct", size=(duct_d, duct_d, h), pos=(*at, h / 2),
                       mass_g=(fr.mass_g or 0) * 0.2, collides=False))  # fmt: skip
        md = mech.dims(mo)
        s.append(Solid(part_id=mo.id, label="Motor", shape="cylinder", size=(md.l, md.w, md.h - 5),
                       pos=(*at, up + (md.h - 5) / 2), mass_g=mo.mass_g or 0))  # fmt: skip
        s.append(Solid(part_id=pr.id, label="Prop", shape="cylinder", size=(prop, prop, 1.5),
                       pos=(*at, up + md.h - 5 + 1.5), mass_g=pr.mass_g or 0, collides=False))  # fmt: skip
    plate = 2 * a - 6
    s.append(Solid(part_id=fr.id, label="Frame", shape="box", size=(plate, 10, 2), pos=(0, 0, 1),
                   mass_g=(fr.mass_g or 0) * 0.2, collides=False))  # fmt: skip
    top = h + 1.5
    fd = mech.dims(fc)
    s.append(mech.box(fc, (0, 0, top + fd.h / 2), "Flight controller", yaw_deg=45))
    top += fd.h + 1.5
    by = {p.category: p for p in gear}
    for cat in ("radio", "gnss"):
        if p := by.get(cat):
            s.append(mech.box(p, (0, 0, top + mech.dims(p).h / 2), p.name))
            top += mech.dims(p).h + 1.5
    if p := by.get("compass"):
        s.append(mech.box(p, (-16, 0, top + mech.dims(p).h / 2), p.name))
    if p := by.get("receiver"):
        s.append(mech.box(p, (16, 0, top + mech.dims(p).h / 2), p.name))
    s.append(Solid(part_id="wiring", label="Wires and screws", shape="box", size=(20, 20, 4), pos=(0, 0, h / 2),
                   mass_g=ph.WIRING_G, collides=False))  # fmt: skip

    if made:
        s = made.place(s)

    bd = mech.dims(ba)
    flow = by.get("flow_sensor")
    fl = mech.dims(flow) if flow else None
    low = -1.0
    if payload_g:
        s.append(Solid(part_id="payload", label="Payload", shape="box", size=(30, 30, 15),
                       pos=(0, 0, low - bd.h - 1 - 7.5), mass_g=payload_g))  # fmt: skip
    # Slide the pack along its slot until the machine balances, keeping the sensor just behind it.
    m_rest = sum(x.mass_g * x.pos[0] for x in s)
    fm = (flow.mass_g or 0) if flow else 0
    gap = bd.l / 2 + 1 + fl.l / 2 if fl else 0
    x_b = (fm * gap - m_rest) / ((ba.mass_g or 1) + fm)
    s.append(mech.box(ba, (x_b, 0, low - bd.h / 2), "Battery"))
    if flow and fl:
        s.append(mech.box(flow, (x_b - gap, 0, low - fl.h / 2), "Flow sensor"))
    return s


def _clearances(d: Draft, fr: Part, pr: Part) -> float:
    """Adds the layout checks. Returns the share of prop disc area that has something in its wash."""
    r = pr.s.diameter_mm / 2
    tip = fr.s.wheelbase_mm / sqrt(2) - pr.s.diameter_mm
    d.check("prop_gap", "mechanical", "Prop to prop", "PASS" if tip >= 2 * ph.DUCT_WALL_MM - 4 else "FAIL",
            f"{tip:.0f} mm between neighbouring blade tips.", value=round(tip, 1), limit=2, unit="mm")  # fmt: skip
    props = [s for s in d.solids if s.label == "Prop"]
    worst, name = 99.0, ""
    shells = {s.part_id for s in d.made.solids}  # a canopy encloses other parts on purpose, but it still sits in the wind
    for s in d.solids:
        if not (s.collides or s.part_id in shells) or s.label == "Motor":
            continue
        for p in props:
            dz = abs(s.pos[2] - p.pos[2]) - (s.size[2] + p.size[2]) / 2
            if dz >= worst:
                continue
            gap = max(dz, mech.plan_gap(s, p.pos[:2], r))
            if gap < worst:
                worst, name = gap, s.label
    d.check("prop_clear", "mechanical", "Parts clear of props",
            "PASS" if worst >= 2 else "WARN" if worst > 0.5 else "FAIL",
            f"Closest is the {name[0].lower() + name[1:]}, {worst:.0f} mm away.", value=round(worst, 1), limit=2, unit="mm")  # fmt: skip
    bodies = [s for s in d.solids if (s.collides or s.part_id in shells) and s.label != "Motor"]
    wash = sum(mech.blocked_share(bodies, p.pos[:2], r) for p in props) / 4 + fr.s.blocked
    d.physics["wash_blocked_pct"] = round(wash * 100, 1)
    d.check("wash", "mechanical", "Airflow", "PASS" if wash <= 0.1 else "WARN" if wash <= 0.25 else "FAIL",
            f"Parts cover {wash:.0%} of the prop discs seen from above. The thrust figures include the loss.",
            value=round(wash * 100, 1), limit=25, unit="%")  # fmt: skip
    hits = mech.collisions(d.solids)
    d.check("overlap", "mechanical", "Parts don't overlap", "FAIL" if hits else "PASS",
            "; ".join(f"{a} and {b} overlap by {x:.1f} mm" for a, b, x in hits[:3]) or "Checked every pair in the 3D layout.")  # fmt: skip
    cx, cy, cz = mech.cog(d.solids)
    off = hypot(cx, cy)
    bat = next(s for s in d.solids if s.label == "Battery")
    d.physics |= {"cog_offset_mm": round(off, 1), "battery_shift_mm": round(bat.pos[0], 1)}
    d.check("cog", "mechanical", "Balance", "PASS" if off <= 2 else "WARN",
            f"Centre of mass sits {off:.1f} mm from the middle with the battery {abs(bat.pos[0]):.0f} mm "
            f"{'forward' if bat.pos[0] >= 0 else 'back'}.", value=round(off, 1), limit=2, unit="mm")  # fmt: skip
    if abs(bat.pos[0]) + bat.size[0] / 2 > fr.s.wheelbase_mm / 2 / sqrt(2) + r + ph.DUCT_WALL_MM:
        d.check("battery_overhang", "mechanical", "Battery length", "WARN", "The pack sticks out past the ducts.")
    zs = [z for s in d.solids for z in (s.pos[2] - s.size[2] / 2, s.pos[2] + s.size[2] / 2)]
    d.physics["height_mm"] = round(max(zs) - min(zs), 0)
    if cover := next((p for p in d.made.parts if p.id == "canopy"), None):
        d.check("canopy", "mechanical", "Canopy", "PASS", f"Drawn around this stack. {cover.mass_g:.1f} g, printed in {cover.material}.")
    else:
        d.check("canopy", "mechanical", "Canopy", "WARN", f"The stack is {ceil(max(zs) - min(zs))} mm tall and nobody sells a canopy for this exact set. "
                "`bonkbuild design` draws one.")  # fmt: skip
    return wash


# ---------------------------------------------------------------------- bought whole


def _platform(d: Draft, db: PartsDB) -> Draft:
    c = d.spec.constraints
    pf, pack = d.part("platform"), d.part("battery")
    addons = [p for p, _ in d.items if p.category == "addon"]
    d.name = pf.name + "".join(f" + {a.name}" for a in addons)
    d.firmware = "ardupilot" if "ardupilot" in pf.firmware else pf.firmware[0]
    d.shared = [(db[g], 1) for g in pf.s.ground if g in db.parts]

    d.check("complete", "mechanical", "Fit", "PASS", "Sold as one machine, so its own parts fit each other.")
    if addons:
        used = {a.s.slot for a in addons}
        d.check("slots", "mechanical", "Decks", "PASS", f"{', '.join(a.name for a in addons)} on the {'/'.join(used)} slot.")
    guards = pf.s.guards
    if c.prop_guards_required:
        d.check("guards", "mechanical", "Prop guards", "PASS" if guards else "FAIL" if guards is False else "UNKNOWN",
                "Included." if guards else "It is sold without them." if guards is False else "The maker doesn't say.",
                requirement="prop_guards_required")  # fmt: skip
    d.check_footprint(pf.s.footprint_mm)

    extra = sum(a.mass_g or 0 for a in addons) + c.payload_mass_g
    auw = pf.s.auw_g + extra
    minutes = ph.scaled_time(pf.s.flight_time_min, pf.s.auw_g, extra)
    d.physics |= {"auw_g": round(auw, 1)}
    if pf.s.max_payload_g is not None:
        ok = extra <= pf.s.max_payload_g
        d.check("payload", "physics", "Payload", "PASS" if ok else "FAIL",
                f"{extra:.1f} g added, {pf.s.max_payload_g:g} g allowed by the maker.", value=round(extra, 1),
                limit=pf.s.max_payload_g, unit="g", requirement="payload_mass_g" if c.payload_mass_g else None)  # fmt: skip
    elif extra:
        d.check("payload", "physics", "Payload", "UNKNOWN", "The maker gives no payload limit.",
                requirement="payload_mass_g")  # fmt: skip
    need = c.min_thrust_to_weight
    if pf.s.thrust_total_g:
        twr = pf.s.thrust_total_g / auw
        d.physics |= {"twr": round(twr, 2), "max_thrust_g": pf.s.thrust_total_g}
        d.check("twr", "physics", "Thrust to weight", "PASS" if twr >= need else "FAIL",
                f"{pf.s.thrust_total_g:g} g of thrust for {auw:.0f} g of machine.", value=round(twr, 2), limit=need,
                unit="x", requirement="min_thrust_to_weight")  # fmt: skip
    else:
        d.check("twr", "physics", "Thrust to weight", "WARN", "The maker publishes no thrust figure. It flies as sold.")
    if pack:
        d.check("connector", "electrical", "Battery plug", "PASS", f"{pack.s.connector} on both.")
        d.check("voltage", "electrical", "Battery voltage", "PASS", f"{pack.s.cells}S, as the maker asks for.")
        d.physics["battery_wh"] = round(ph.pack_wh(pack.s), 1)
    else:
        d.check("wiring", "electrical", "Wiring", "PASS", "Wired at the factory. Decks plug in.")
    d.check_time(minutes, f"The maker measured {pf.s.flight_time_min:g} min"
                 + (f". We scaled it for {extra:.1f} g more weight." if extra else "."), published=True)  # fmt: skip

    d.check_localization()
    d.check_comms(mavlink="mavlink" in pf.provides)
    d.check_swarm()
    if c.position_hold:
        hold = pf.s.position_hold or "position_hold" in d.provides()
        gps_only = pf.s.position_hold and "optical_flow" not in d.provides()
        if d.spec.environment == "outdoor" and "gps" not in d.provides():
            d.check("position_hold", "mission", "Holds position", "FAIL", "It has no GPS, so wind would carry it off.",
                    requirement="position_hold")  # fmt: skip
        elif hold and gps_only and d.spec.environment == "indoor":
            d.check("position_hold", "mission", "Holds position", "FAIL", "It holds by GPS, which doesn't work indoors.",
                    requirement="position_hold")  # fmt: skip
        else:
            d.check("position_hold", "mission", "Holds position", "PASS" if hold else "FAIL",
                    "Documented by the maker." if hold else "Needs a positioning deck.", requirement="position_hold")  # fmt: skip
    d.audit = {"pinout_valid": True, "note": "factory wired"}
    d.check_budget()
    d.check_mass()
    d.solids = _platform_solids(pf, addons, pack, c.payload_mass_g)
    nets: list[Net] = []
    if pack:
        plug = pack.s.connector
        nets = [Net(net="VBAT", from_part=pack.id, from_pin=f"{plug} +", to_part=pf.id, to_pin=f"{plug} +", kind="power"),
                  Net(net="GND", from_part=pack.id, from_pin=f"{plug} −", to_part=pf.id, to_pin=f"{plug} −", kind="ground")]  # fmt: skip
    for a in addons:
        nets.append(Net(net="deck", from_part=pf.id, from_pin="expansion header", to_part=a.id,
                          to_pin="expansion header", kind="signal", note=f"{a.s.slot} side, plugs in"))  # fmt: skip
    d.wiring = lambda: nets
    return d


def _platform_solids(pf: Part, addons: list[Part], pack: Part | None, payload_g: float) -> list[Solid]:
    a = pf.s.rotor_span_mm / 2 / sqrt(2)
    k = pf.s.rotor_span_mm / 100
    dry = pf.mass_g or pf.s.auw_g
    s = [Solid(part_id=pf.id, label="Body", shape="box", size=(34 * k, 24 * k, 12 * k), pos=(0, 0, 0), mass_g=dry * 0.6)]
    for x, y, _ in MOTORS:
        s.append(Solid(part_id=pf.id, label="Arm", shape="rod", size=(a * sqrt(2), 5 * k, 3 * k), pos=(x * a / 2, y * a / 2, 0),
                       yaw_deg=45 * (1 if x == y else -1), mass_g=dry * 0.04, collides=False))  # fmt: skip
        s.append(Solid(part_id=pf.id, label="Motor", shape="cylinder", size=(9 * k, 9 * k, 14 * k), pos=(x * a, y * a, 3 * k),
                       mass_g=dry * 0.055, collides=False))  # fmt: skip
        s.append(Solid(part_id=pf.id, label="Prop", shape="cylinder", size=(pf.s.prop_mm, pf.s.prop_mm, 1.5 * k),
                       pos=(x * a, y * a, 11 * k), mass_g=dry * 0.005, collides=False))  # fmt: skip
        if pf.s.guards:
            w = pf.s.prop_mm + 6
            s.append(Solid(part_id=pf.id, label="Guard", shape="duct", size=(w, w, 6 * k), pos=(x * a, y * a, 10 * k),
                           mass_g=0, collides=False))  # fmt: skip
    z = -6 * k
    if pack:
        dm = mech.dims(pack)
        s.append(mech.box(pack, (0, 0, z - dm.h / 2 - 1), "Battery"))
        z -= dm.h + 1
    for p in addons:
        s.append(mech.box(p, (0, 0, z - mech.dims(p).h / 2 - 2), p.name))
        z -= mech.dims(p).h + 2
    if payload_g:
        s.append(Solid(part_id="payload", label="Payload", shape="box", size=(30, 30, 15), pos=(0, 0, z - 9), mass_g=payload_g))
    return s
