"""Two-motor rovers: wheels with a caster, or tracks."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import product
from math import atan, degrees, pi

from .. import erc, mech
from .. import physics as ph
from ..db import PartsDB
from ..draft import Draft, Made
from ..schemas import Net, Part, RequirementsSpec, Solid
from .multirotor import report_wiring

SENSORS = ("lidar", "range_sensor", "gnss", "encoder")
WIRING_G = 15.0
CARRIES = 3.0  # times its own weight, our guess. Pololu doesn't say what its chassis take
LAYER_FILL = 0.7  # share of the deck you can realistically cover
STALL_SHARE = 0.30  # keep steady torque below this share of stall


# Romi chassis, from Pololu's own CAD file: mm above the floor, and forward of the wheel axle.
ROMI_DECK_Z, ROMI_COVER_Z, ROMI_COVER_X = 25.0, 35.0, -13.5
ROMI_MOTOR = (48.9, 45.75)  # middle of each motor: sideways, up
ROMI_COVER_HOLES = [(20.0, 14.5), (25.0, -41.5)]  # 2.3 mm; (sideways, both sides; forward of the axle)


def candidates(spec: RequirementsSpec, db: PartsDB) -> Iterator[list[tuple[Part, int]]]:
    loc = set(spec.constraints.localization)
    lidars = [None, *(db.of("lidar") if "lidar" in loc else [])]
    ranges = [None, *(db.of("range_sensor") if "tof" in loc else [])]
    gnss = [None, *(db.of("gnss") if "gps" in loc else [])]
    for ch in db.of("chassis"):
        cells = [b for b in db.of("battery") if b.s.connector == ch.s.battery_size]
        motors = [db[ch.s.motors]] if ch.s.motors else [m for m in db.of("gearmotor") if m.s.mount == ch.s.motor_mount]
        # The encoder boards we know press onto the Romi's plastic gearmotors.
        encs = [None, *(db.of("encoder") if ch.s.motor_mount == "mini-plastic" else [])]
        for ba, mo, dr, mcu, reg, enc, li, ra, gn in product(
            cells, motors, db.of("driver"), db.of("mcu"), db.of("regulator"), encs, lidars, ranges, gnss
        ):
            if li and not enc and encs != [None]:
                continue  # mapping with a lidar needs wheel odometry where the chassis can have it
            items = [(ch, 1), (ba, ch.s.battery_cells), (dr, 1), (mcu, 1), (reg, 1)]
            if not ch.s.motors:
                items.insert(1, (mo, 2))
            yield items + [(p, 1) for p in (enc, li, ra, gn) if p]


def evaluate(spec: RequirementsSpec, items: list[tuple[Part, int]], db: PartsDB, made: Made | None = None) -> Draft:
    d, c = Draft(spec=spec, items=items, made=made or Made()), spec.constraints
    ch, cell, dr, mcu, reg = (d.part(k) for k in ("chassis", "battery", "driver", "mcu", "regulator"))
    mo = d.part("gearmotor") or db[ch.s.motors]
    gear = [p for p, _ in items if p.category in SENSORS]
    n = ch.s.battery_cells
    d.firmware = "micro_ros" if "ros2_dds" in c.comms_protocol else "arduino"
    d.name = f"{ch.name.removesuffix(' kit')} with {mcu.name}" + "".join(f" + {p.name}" for p in gear if p.category != "encoder")
    pack = cell.s.model_copy(update={"cells": n})
    v, hi, lo = ph.loaded_v(pack), ph.full_v(pack), ph.empty_v(pack)

    if not ch.s.motors:
        d.name = d.name.replace(" with ", f", {mo.name.split()[0]} motors, ", 1)
    if c.drive:
        ok = ch.s.drive == c.drive
        d.check("drive", "mechanical", "Drive", "PASS" if ok else "FAIL", f"Runs on {ch.s.drive}.", requirement="drive")

    # mechanical
    d.check("motor_mount", "mechanical", "Motors on chassis", "PASS",
            "The kit includes its motors." if ch.s.motors else f"{mo.name} fits the chassis cut-outs.")  # fmt: skip
    boards = [p for p in (dr, mcu, reg, *gear) if p.category != "encoder"]
    area = sum(mech.dims(p).l * mech.dims(p).w for p in boards)
    deck = ch.s.deck_mm[0] * ch.s.deck_mm[1]
    d.check("deck", "mechanical", "Room on the deck", "PASS" if area <= deck * LAYER_FILL else "FAIL",
            f"Boards cover {area / deck:.0%} of the deck.", value=round(area / deck * 100), limit=LAYER_FILL * 100, unit="%")  # fmt: skip
    d.check_footprint(max(mech.dims(ch).l, mech.dims(ch).w))
    itself = sum((p.mass_g or 0) * q for p, q in items) + WIRING_G + d.made.mass_g
    mass = itself + c.payload_mass_g
    if c.payload_mass_g:
        most = CARRIES * itself
        d.check("payload", "mechanical", "Payload", "FAIL" if c.payload_mass_g > most else "WARN" if c.payload_mass_g > itself else "PASS",
                f"{c.payload_mass_g:.0f} g on a machine of {itself:.0f} g. The maker doesn't say what the chassis carries. "
                f"We don't count on more than {CARRIES:g} times its own weight, and that is a guess.",
                value=round(most), limit=c.payload_mass_g, unit="g", requirement="payload_mass_g")  # fmt: skip

    # electrical
    w = erc.wire(mcu, [reg, mcu], [mcu, *gear], mcu.i2c)
    pins = pin_map(mcu, dr, gear, w)
    report_wiring(d, mcu, [mcu, *gear], w)
    need = sum(len(x.pins) for p in (dr, *gear) for x in p.links if x.bus == "gpio")
    need += 2 * len(w.uarts) + (2 if any(x.bus == "i2c" for p in gear for x in p.links) else 0)
    have = len(mcu.s.gpio)
    d.check("gpio", "electrical", "Controller pins", "PASS" if pins is not None else "FAIL",
            f"Needs {need} pins and has {have}.", value=need, limit=have, unit="pins")  # fmt: skip
    d.check("regulator", "electrical", "5 V regulator input",
            "PASS" if reg.s.in_min <= lo and hi <= reg.s.in_max else "FAIL",
            f"The pack runs from {lo:.1f} to {hi:.1f} V. The regulator takes {reg.s.in_min:g} to {reg.s.in_max:g} V.",
            value=round(hi, 1), limit=reg.s.in_max, unit="V")  # fmt: skip
    ok = dr.supply.v_min <= lo and hi <= dr.supply.v_max
    d.check("driver_v", "electrical", "Motor driver voltage", "PASS" if ok else "FAIL",
            f"The pack runs from {lo:.1f} to {hi:.1f} V. The driver takes {dr.supply.v_min:g} to {dr.supply.v_max:g} V.",
            value=round(hi, 1), limit=dr.supply.v_max, unit="V")  # fmt: skip
    stall = mo.s.stall_a * hi / mo.s.test_v
    d.check("driver_a", "electrical", "Motor stall current", "PASS" if stall <= dr.s.peak_a else "FAIL",
            f"A stuck motor pulls {stall:.1f} A on fresh cells. The driver peaks at {dr.s.peak_a:g} A.",
            value=round(stall, 1), limit=dr.s.peak_a, unit="A")  # fmt: skip
    d.check("logic", "electrical", "Logic levels",
            "PASS" if dr.s.logic_v_min <= mcu.s.logic_v <= dr.s.logic_v_max else "FAIL",
            f"{mcu.s.logic_v:g} V signals, driver accepts {dr.s.logic_v_min:g} to {dr.s.logic_v_max:g} V.")  # fmt: skip

    # driving
    r = ch.s.effective_radius_mm
    flat = ph.drive_torque_nm(mass, r, ch.s.drive, 0)
    stall_nm = mo.s.stall_nm * v / mo.s.test_v
    speed = mo.s.rpm * (v / mo.s.test_v) * max(0.0, 1 - flat / stall_nm) * 2 * pi / 60 * r / 1000
    usable_nm = min(stall_nm * STALL_SHARE, mo.s.max_nm or 99)
    slope = 0.0
    while slope < 45 and ph.drive_torque_nm(mass, r, ch.s.drive, slope + 0.5) <= usable_nm:
        slope += 0.5
    slope = min(slope, degrees(atan(ph.GRIP)))
    amps = 2 * (mo.s.no_load_a + (mo.s.stall_a - mo.s.no_load_a) * flat / mo.s.stall_nm)
    avionics = sum(p.supply.typ_ma / 1000 * 5 for p in (mcu, *gear) if p.supply) / ph.REG_EFF
    watts = amps * v + avionics
    d.physics |= {"auw_g": round(mass, 0), "speed_mps": round(speed, 2), "max_slope_deg": round(slope, 0),
                  "drive_w": round(watts, 1), "drive_a": round(watts / v, 2), "avionics_w": round(avionics, 2),
                  "battery_wh": round(ph.pack_wh(pack), 1), "height_mm": 0}  # fmt: skip
    steady = amps / 2
    d.check("driver_cont", "electrical", "Motor driving current", "PASS" if steady <= dr.s.cont_a else "FAIL",
            f"{steady:.2f} A per motor on the flat, {dr.s.cont_a:g} A allowed without a break.", value=round(steady, 2),
            limit=dr.s.cont_a, unit="A")  # fmt: skip
    want = c.min_speed_mps
    d.check("speed", "physics", "Speed", "PASS" if want is None or speed >= want else "FAIL",
            f"{speed:.2f} m/s on a flat floor.", value=round(speed, 2), limit=want, unit="m/s",
            requirement="min_speed_mps" if want else None)  # fmt: skip
    hill = c.max_slope_deg
    d.check("slope", "physics", "Slope", "PASS" if hill is None or slope >= hill else "FAIL",
            f"Climbs {slope:.0f}° without overloading the motors.", value=round(slope, 0), limit=hill, unit="°",
            requirement="max_slope_deg" if hill else None)  # fmt: skip
    d.check_time(ph.endurance_min(pack, watts), f"Driving non-stop at {watts:.1f} W from {n} AA cells. Estimate, give or take 25 %.")  # noqa: E501

    # mission
    if "lidar" in {p.category for p in gear} and not d.part("encoder"):
        d.check("odometry", "mission", "Odometry", "WARN", "No wheel encoders fit this chassis. Mapping has to lean on lidar alone.")
    d.check_localization()
    d.check_comms(mavlink=False)
    d.check_swarm()
    if c.position_hold:
        d.check("position_hold", "mission", "Holds position", "PASS", "It stands on the ground.", requirement="position_hold")
    if c.prop_guards_required:
        d.check("guards", "mechanical", "Prop guards", "PASS", "No props.", requirement="prop_guards_required")
    d.check_budget()
    d.check_mass()

    d.solids = layout(ch, cell, mo, dr, mcu, reg, gear, c.payload_mass_g, d.made)
    cx = mech.cog(d.solids)[0]
    zs = [s.pos[2] + s.size[2] / 2 for s in d.solids]
    d.physics["height_mm"] = round(max(zs))
    d.physics["cog_offset_mm"] = round(abs(cx), 1)
    d.audit["pins"] = pins or {}
    d.wiring = lambda: _nets(d, ch, cell, mo, dr, mcu, reg, gear, w, pins or {})
    return d


def pin_map(mcu: Part, dr: Part, gear: list[Part], w: erc.Wiring) -> dict[str, str] | None:
    """Signal name -> GPIO. None when the controller runs out."""
    names = [f"MOTOR_{p}" for x in dr.links for p in x.pins]
    out: dict[str, str] = {}
    # Serial and I2C only work on the pins the chip routes them to, so those go first.
    for p in gear:
        for x in p.links:
            if x.bus == "gpio":
                names += [f"ENC_{s}" for s in x.pins]
            elif x.bus == "uart" and p.id in w.uarts:
                u = w.uarts[p.id]
                out |= {f"{p.category.upper()}_RX": u.rx_pin, f"{p.category.upper()}_TX": u.tx_pin}
    if any(x.bus == "i2c" for p in gear for x in p.links):
        out |= {"I2C_SDA": mcu.i2c[0].sda, "I2C_SCL": mcu.i2c[0].scl}
    # Then everything else, leaving serial pins for last so a debug port stays free if it can.
    serial = {pin for u in mcu.uarts for pin in (u.rx_pin, u.tx_pin)}
    free = sorted((p for p in mcu.s.gpio if p not in out.values()), key=lambda p: p in serial)
    if len(names) > len(free) or len(set(out.values())) < len(out):
        return None
    return dict(zip(names, free, strict=False)) | out


def _nets(d: Draft, ch: Part, cell: Part, mo: Part, dr: Part, mcu: Part, reg: Part, gear: list[Part], w: erc.Wiring,
          pins: dict[str, str]) -> list[Net]:  # fmt: skip
    pack = f"{ch.s.battery_cells} AA holder"
    nets = [Net(net="VBAT", from_part=cell.id, from_pin=f"{pack} +", to_part=p.id, to_pin=t, kind="power", note=note)
            for p, t, note in ((dr, "VIN", "through a power switch"), (reg, "VIN", "through the same switch"))]  # fmt: skip
    nets += [Net(net="GND", from_part=cell.id, from_pin=f"{pack} −", to_part=p.id, to_pin="GND", kind="ground") for p in (dr, reg)]
    nets.append(Net(net="3V3", from_part=mcu.id, from_pin="3V3", to_part=dr.id, to_pin="VCC and STBY / nSLEEP", kind="power"))
    for side, out in (("left", "AO1, AO2"), ("right", "BO1, BO2")):
        nets.append(Net(net=f"MOTOR_{side.upper()}", from_part=dr.id, from_pin=out, to_part=mo.id, to_pin=f"{side} motor", kind="motor"))
    for sig, pin in pins.items():
        if sig.startswith("MOTOR_"):
            nets.append(Net(net=sig, from_part=mcu.id, from_pin=pin, to_part=dr.id, to_pin=sig[6:], kind="signal"))
        elif sig.startswith("ENC_"):
            enc = next(p for p in gear if p.category == "encoder")
            nets.append(Net(net=sig, from_part=enc.id, from_pin=sig[4:], to_part=mcu.id, to_pin=pin, kind="signal", note="pull-up to 3.3 V"))
    swap = {f"{p.category.upper()}_{x}": pins.get(f"{p.category.upper()}_{x}", "") for p in gear for x in ("RX", "TX")}
    for net in erc.signal_nets(mcu, [mcu, *gear], w, mcu.i2c):
        if net.net.endswith(("_RX", "_TX")):  # show the real pin, not the port name
            other = net.from_part if net.to_part == mcu.id else net.to_part
            tag = f"{d.part_by_id(other).category.upper()}_{net.net[-2:]}"
            field = "to_pin" if net.to_part == mcu.id else "from_pin"
            net = net.model_copy(update={field: swap.get(tag, ""), "net": tag})
        elif net.net.endswith(("SDA", "SCL")):
            net = net.model_copy(update={"from_pin": pins.get(f"I2C_{net.net[-3:]}", net.from_pin)})
        nets.append(net)
    return nets


def layout(ch: Part, cell: Part, mo: Part, dr: Part, mcu: Part, reg: Part, gear: list[Part], payload_g: float,
           made: Made | None = None) -> list[Solid]:  # fmt: skip
    cd, r, t = mech.dims(ch), ch.s.effective_radius_mm, ch.s.track_mm / 2
    motors_in_kit = 2 * (mo.mass_g or 0) if ch.s.motors else 0
    body_g = (ch.mass_g or 0) - motors_in_kit
    z0 = max(12.0, r * 0.55)
    romi = ch.id == "pololu_romi_chassis"
    s = [Solid(part_id=ch.id, label="Chassis", shape="box" if ch.s.drive == "tracks" else "cylinder",
               size=(cd.l, 2 * t - 14, 6) if ch.s.drive == "tracks" else (cd.l, cd.l, 6), pos=(0, 0, z0),
               mass_g=body_g * 0.8, collides=False)]  # fmt: skip
    behind = cd.l / 2 - r - 2 if ch.s.drive == "tracks" else 0.0  # the rear sprockets drive the tracks
    for side in (1, -1):
        label = "Left" if side > 0 else "Right"
        if ch.s.drive == "wheels":
            s.append(Solid(part_id=ch.id, label=f"{label} wheel", shape="box", size=(2 * r, 8, 2 * r), pos=(0, side * t, r),
                           mass_g=body_g * 0.1, collides=False))  # fmt: skip
        else:
            s.append(Solid(part_id=ch.id, label=f"{label} track", shape="box", size=(cd.l, 14, 2 * r + 4), pos=(0, side * t, r + 2),
                           mass_g=body_g * 0.1, collides=False))  # fmt: skip
        md = mech.dims(mo)
        size, at = (md.w, md.l, md.h), (-behind, side * (t - 8 - md.l / 2), r)
        if romi:  # its motors stand upright beside the wheels, the can on top
            size, at = (md.w, md.h, md.l), (0, side * ROMI_MOTOR[0], ROMI_MOTOR[1])
        s.append(Solid(part_id=mo.id, label=f"{label} motor", shape="box", size=size, pos=at, mass_g=mo.mass_g or 0, collides=False))
    n, bd = ch.s.battery_cells, mech.dims(cell)
    for i in range(n):
        at = ((i - (n - 1) / 2) * (bd.w + 1) + (8 if behind else 0), 0, z0 + 3 + bd.h / 2 + 1)
        if romi:  # two rows of three in a box behind the axle
            at = (ROMI_COVER_X + (i % 3 - 1) * (bd.w + 1), (i // 3 - 0.5) * (bd.l + 1), ROMI_COVER_Z - 1.5 - bd.h / 2)
        s.append(Solid(part_id=cell.id, label="AA cell", shape="box", size=(bd.w, bd.l, bd.h), pos=at, mass_g=cell.mass_g or 0))
    top = z0 + 3 + bd.h + 4
    size, at = (ch.s.deck_mm[0] * 0.7, ch.s.deck_mm[1] * 0.7, 2), (0, 0, top)
    if romi:
        size, at, top = (67, 150, 1), (ROMI_COVER_X, 0, ROMI_COVER_Z - 0.5), ROMI_COVER_Z
    s.append(Solid(part_id=ch.id, label="Battery box" if romi else "Deck", shape="box", size=size, pos=at, mass_g=0, collides=False))
    z = top + 1
    y = -ch.s.deck_mm[1] * 0.35
    for p in (reg, dr, mcu):  # one row across the back
        pd = mech.dims(p)
        turn = romi and p is mcu  # lengthwise it would hang over the end of the battery box
        wide = pd.l if turn else pd.w
        y += wide / 2
        s.append(mech.box(p, (-34.5 if romi else -ch.s.deck_mm[0] * 0.35 + 14, y, z + pd.h / 2 + 2), p.name, yaw_deg=90 if turn else 0))
        y += wide / 2 + 3
    for p in gear:
        pd = mech.dims(p)
        if p.category == "encoder":
            continue
        if p.category == "lidar":
            s.append(Solid(part_id=p.id, label=p.name, shape="cylinder", size=(pd.l, pd.w, pd.h), pos=(12, 0, z + pd.h / 2 + 14),
                           mass_g=p.mass_g or 0))  # fmt: skip
        elif p.category == "range_sensor":
            s.append(mech.box(p, (ch.s.deck_mm[0] * 0.35 - 2, 0, z + pd.h / 2), p.name))
        else:
            s.append(mech.box(p, (10, ch.s.deck_mm[1] * 0.35 - pd.w / 2, z + pd.h / 2), p.name))
    rest = WIRING_G + sum(p.mass_g or 0 for p in gear if p.category == "encoder")
    s.append(Solid(part_id="wiring", label="Wires and encoders", shape="box", size=(40, 40, 6), pos=(0, 0, z0 + 6), mass_g=rest, collides=False))
    if made:
        s = made.place(s)
    if payload_g:
        s.append(Solid(part_id="payload", label="Payload", shape="box", size=(40, 40, 25), pos=(0, 0, max(x.pos[2] + x.size[2] / 2 for x in s) + 13),
                       mass_g=payload_g))  # fmt: skip
    return s
