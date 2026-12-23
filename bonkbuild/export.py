"""Files made from a finished build. Plain code on purpose: a language model must never write a pin number.

Everything here reads only the VerifiedBuild and the parts it names, so the same build always gives the same files.
"""

from __future__ import annotations

import csv
import io
from html import escape
from math import cos, log, radians, sin, sqrt

from . import mech
from .db import PartsDB, default_db
from .functions import known
from .report import markdown, part_name
from .schemas import Part, Solid, VerifiedBuild
from .things import paper
from .vehicles.multirotor import MOTORS

TORQUE_RATIO = 0.016  # m, rotor drag torque per newton of thrust, typical for small three-blade props


def slug(b: VerifiedBuild) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in b.name.lower()).strip("_").replace("__", "_")[:60]


def files(b: VerifiedBuild, db: PartsDB | None = None) -> dict[str, str]:
    """File name -> contents."""
    if b.thing:
        return paper.files(b)
    db = known(db or default_db(), b.spec)
    out = {
        "verified_build.json": b.model_dump_json(indent=2),
        "report.md": markdown(b, db),
        "bom.csv": bom_csv(b),
        "wiring.csv": wiring_csv(b),
        "wiring.svg": wiring_svg(b, db),
    }
    if b.vehicle_type == "system":
        return out | _system(b, db)
    out |= {
        "robot.urdf": urdf(b, db),
        "robot.mjcf.xml": mjcf(b, db),
    }
    if b.firmware == "ardupilot" and "platform" not in {x.category for x in b.bom}:
        out["ardupilot.param"] = ardupilot_param(b, db)
    if b.vehicle_type == "rover":
        out["pins.h"] = pins_h(b)
    return out


def _system(b: VerifiedBuild, db: PartsDB) -> dict[str, str]:
    """The program and the case. Nothing here has joints, so there is no model for a simulator."""
    from . import case, esphome, mount
    from .vehicles.system import again, mounts

    if not b.key:
        return {}
    plan, c = again(b.spec, b.key, db)
    prints = {"case.stl": case.stl(case.mesh(case.body(c)), "case"), "lid.stl": case.stl(case.mesh(case.lid(c)), "lid")}
    for id, (p, _) in mounts(plan).items():
        prints[f"mount_{id}.stl"] = case.stl(case.mesh(mount.bracket(p.s.mount)), f"mount_{id}")
    if any({"servo", "push"} & set(u.does) for u in plan.units):
        prints["hinge.stl"] = case.stl(case.mesh(mount.hinge()), "hinge")
    return (esphome.firmware(plan, b.name) if b.status == "FEASIBLE" else {}) | prints


# ------------------------------------------------------------------------ tables


def _csv(rows: list[list]) -> str:
    f = io.StringIO()
    csv.writer(f, lineterminator="\n").writerows([[_safe(v) for v in r] for r in rows])
    return f.getvalue()


def _safe(v):
    """Spreadsheets run cells that start like a formula. Part names come from contributors."""
    return f"'{v}" if isinstance(v, str) and v[:1] in "=+-@\t\r" else v


def bom_csv(b: VerifiedBuild) -> str:
    rows: list[list] = [["part", "category", "qty per machine", "packs to buy", "pack size", "total USD", "mass g", "link"]]
    for x in b.bom:
        rows.append([x.name, x.category, x.qty, x.packs_for_fleet, x.pack_qty,
                     "" if x.fleet_usd is None else f"{x.fleet_usd:.2f}", f"{x.mass_g:.1f}", x.url])  # fmt: skip
    return _csv(rows)


def wiring_csv(b: VerifiedBuild) -> str:
    rows: list[list] = [["net", "from", "from pin", "to", "to pin", "kind", "note"]]
    rows += [[n.net, part_name(b, n.from_part), n.from_pin, part_name(b, n.to_part), n.to_pin, n.kind, n.note]
             for n in b.nets]  # fmt: skip
    return _csv(rows)


# ----------------------------------------------------------------- wiring drawing

WIRE = {"power": "#cf3a24", "ground": "#4a5561", "signal": "#c77700", "motor": "#12805a", "rf": "#2b62d1"}


def wiring_svg(b: VerifiedBuild, db: PartsDB) -> str:
    """Controller in the middle, everything else on both sides. No two wires share a line, and a wire that skips the
    controller goes around it, so nothing looks connected that isn't."""
    if not b.nets:
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 90" font-family="system-ui,sans-serif">'
                '<rect width="640" height="90" fill="#fff"/><text x="24" y="52" fill="#121920" font-size="16">'
                "Wired at the factory. Nothing to connect.</text></svg>")  # fmt: skip
    count: dict[str, int] = {}
    for n in b.nets:
        for p in {n.from_part, n.to_part}:
            count[p] = count.get(p, 0) + 1
    ctrl = next((x.part_id for x in b.bom if x.category in ("fc", "mcu", "platform", "servo_bus", "controller")), max(count, key=count.get))
    others = [p for p in count if p != ctrl]
    left, right = [], []
    load = [0, 0]
    pins: dict[str, list[tuple[str, int, bool]]] = {p: [] for p in count}  # part -> (pin, net index, is_from)
    for i, n in enumerate(b.nets):
        pins[n.from_part].append((n.from_pin, i, True))
        pins[n.to_part].append((n.to_pin, i, False))
    order = ["battery", "psu", "adapter", "pack", "converter", "regulator", "motor", "gearmotor", "driver", "airframe", "servo"]
    cat = {x.part_id: x.category for x in b.bom}
    for p in sorted(others, key=lambda p: order.index(cat.get(p, "")) if cat.get(p) in order else 99):
        side = 0 if load[0] <= load[1] else 1
        (left if side == 0 else right).append(p)
        load[side] += len(pins[p]) + 3
    # Side pins sit on a 22 px grid and the controller's half a row lower, so horizontal runs never coincide.
    row, bw, top, header = 22, 300, 24, 44
    gap_px = 48 + 9 * len(b.nets)
    xl, xc = 24, 24 + bw + gap_px
    xr = xc + bw + gap_px
    spots: dict[tuple[str, int, bool], tuple[float, float, int]] = {}
    boxes: list[str] = []

    def draw(p: str, x: float, y: float, entries: list[tuple[str, int, bool, int]]) -> float:
        name = part_name(b, p, db)
        rows = max((sum(1 for e in entries if e[3] == s) for s in (-1, 1)), default=0)
        h = header + rows * row
        boxes.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{h}" rx="8" fill="#f1f4f7" stroke="#b4c0cb"/>')
        title = name if len(name) < 43 else name[:41] + "…"
        boxes.append(f'<text x="{x + bw / 2}" y="{y + 24}" text-anchor="middle" fill="#121920" font-weight="600" font-size="13">{escape(title)}</text>')
        at = {-1: 0, 1: 0}
        for pin, i, is_from, side in entries:
            py = y + header + 4 + at[side] * row
            at[side] += 1
            px = x if side < 0 else x + bw
            spots[(p, i, is_from)] = (px, py, side)
            tx, anchor = (px + 10, "start") if side < 0 else (px - 10, "end")
            boxes.append(f'<circle cx="{px}" cy="{py - 4}" r="3.5" fill="{WIRE[b.nets[i].kind]}"/>'
                         f'<text x="{tx}" y="{py}" text-anchor="{anchor}" fill="#36424e" font-size="12">{escape(pin)}</text>')  # fmt: skip
        return y + h + 22

    y = top
    for p in left:
        y = draw(p, xl, y, [(*e, 1) for e in pins[p]])
    height = y
    y = top
    for p in right:
        y = draw(p, xr, y, [(*e, -1) for e in pins[p]])
    height = max(height, y)
    # The controller's pins follow the order of what they connect to, which keeps crossings few.
    entries = []
    for pin, i, is_from in pins[ctrl]:
        n = b.nets[i]
        mate = n.to_part if is_from else n.from_part
        side = -1 if mate in left else 1
        entries.append((spots.get((mate, i, not is_from), (0, 0, 0))[1], (pin, i, is_from, side)))
    entries.sort(key=lambda e: e[0])
    height = max(height, draw(ctrl, xc, top + row / 2, [e for _, e in entries]))

    wires = []
    lanes = {-1: xl + bw + 24, 1: xc + bw + 24}

    def lane(x: float) -> int:
        """The next free vertical line in the gap left or right of the controller."""
        side = -1 if x < xc + 1 else 1
        lanes[side] += 9
        return lanes[side] - 9

    for i, n in enumerate(b.nets):
        a, z = spots.get((n.from_part, i, True)), spots.get((n.to_part, i, False))
        if not a or not z:
            continue
        c = WIRE[n.kind]
        (x1, y1, _), (x2, y2, _) = a, z
        y1, y2 = y1 - 4, y2 - 4
        if ctrl not in (n.from_part, n.to_part) and x1 != x2:
            path = f"H{lane(x1)}V{height}H{lane(x2)}V{y2}H{x2}"
            height += 9
        else:
            path = f"H{lane(min(x1, x2))}V{y2}H{x2}"
        tip = escape(f"{n.net}: {n.from_pin} to {n.to_pin}" + (f" ({n.note})" if n.note else ""))
        wires.append(f'<path d="M{x1} {y1}{path}" fill="none" stroke="{c}" stroke-width="1.8" stroke-linejoin="round" '
                     f'data-net="{escape(n.net)}"><title>{tip}</title></path>')  # fmt: skip
    w = xr + bw + 24
    legend = "".join(
        f'<rect x="{24 + i * 110}" y="{height + 4}" width="16" height="4" rx="2" fill="{WIRE[k]}"/>'
        f'<text x="{46 + i * 110}" y="{height + 11}" fill="#53606d" font-size="12">{t}</text>'
        for i, (k, t) in enumerate((("power", "Power"), ("ground", "Ground"), ("signal", "Signal"), ("motor", "Motor")))
    )
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {height + 28}" font-family="system-ui,sans-serif" role="img">'
            f"<title>Wiring of {escape(b.name)}</title>"
            f'<rect width="{w}" height="{height + 28}" fill="#fff"/>{"".join(wires)}{"".join(boxes)}{legend}</svg>')  # fmt: skip


# ---------------------------------------------------------------------- firmware


def starting_tune(prop_in: float) -> dict[str, float]:
    """The first settings ArduPilot's tuning guide asks for, by prop size. Formulas from Mission Planner's
    "Initial Parameters" page (ConfigInitialParams.cs). Tuned for 30 inch props, a 2 inch drone oscillates.
    Held inside the ranges ArduPilot documents, which the formulas overshoot for tiny props."""
    gyro = max(20, round(289.22 * prop_in**-0.838))
    accel = max(10_000, round(-2.613267 * prop_in**3 + 343.39216 * prop_in**2 - 15083.7121 * prop_in + 235_771, -2))
    half = max(10, gyro / 2)
    out = {"INS_GYRO_FILTER": gyro, "INS_ACCEL_FILTER": 10, "MOT_THST_EXPO": min(round(0.15686 * log(prop_in) + 0.23693, 2), 0.8)}
    out |= {f"ATC_ACC_{a}_MAX": min(round(v / 100), 1800) for a, v in (("P", accel), ("R", accel), ("Y", max(8000, round(-900 * prop_in + 36_000, -2))))}
    return out | {f"ATC_RAT_{a}_FLT{x}": half for a in ("RLL", "PIT") for x in "TD"} | {"ATC_RAT_YAW_FLTT": min(half, 50), "ATC_RAT_YAW_FLTE": 2}


ROLL_BANDWIDTH, YAW_BANDWIDTH = 18.0, 8.0  # rad/s the rate loops aim for; modest, because small motors lag by some 25 ms


def starting_gains(b: VerifiedBuild, frame_mm: float) -> dict[str, float]:
    """Rate gains from this machine's own thrust and inertia. ArduPilot's defaults suit a 3 kg quad; on a 100 g one they are
    several times too strong. Gain = wanted bandwidth / (angular acceleration at full output)."""
    _, _, i = mech.inertia(b.solids)
    thrust = b.physics["max_thrust_g"] / 1000 * 9.81
    arm = frame_mm / 1000 / 2 / sqrt(2)
    out = {}
    for axis, inertia in (("RLL", i[0][0]), ("PIT", i[1][1])):
        p = ROLL_BANDWIDTH / (thrust / 2 * arm / inertia)  # full output moves every motor by half its thrust
        out |= {f"ATC_RAT_{axis}_P": p, f"ATC_RAT_{axis}_I": p, f"ATC_RAT_{axis}_D": p * 0.0267}  # ArduPilot's own P:I:D proportions
    p = YAW_BANDWIDTH / (thrust / 2 * TORQUE_RATIO / i[2][2])
    p = max(p, 0.1)  # the lowest ArduPilot documents
    out |= {"ATC_RAT_YAW_P": p, "ATC_RAT_YAW_I": p / 10}
    hover = 1 / b.physics["twr"]
    return {k: float(f"{v:.2g}") for k, v in out.items()} | {
        "MOT_THST_HOVER": round(max(hover, 0.125), 2), "PSC_D_ACC_P": round(0.1 * hover, 3), "PSC_D_ACC_I": round(0.2 * hover, 3)}


def ardupilot_param(b: VerifiedBuild, db: PartsDB) -> str:
    """Only parameters documented on ardupilot.org. Checked against its pages for flow sensors, DroneBridge and the board."""
    parts = {x.category: db[x.part_id] for x in b.bom if not x.shared}
    fc, wing = parts["fc"], b.vehicle_type == "fixed_wing"
    ports = b.electrical_audit.get("uart_map", {})
    out = [
        f"# {b.name}", "# Made by Bonkbuild. Load with props off, then calibrate the accelerometer, compass and radio.",
        "# Check motor order and spin direction one motor at a time before the first flight.",
    ]  # fmt: skip

    def put(name: str, value, why: str = "") -> None:
        if why:  # on its own line: some loaders reject a comment after a value
            out.append(f"# {why}")
        out.append(f"{name},{value}")

    if not wing:
        put("FRAME_CLASS", 1, "quad")
        put("FRAME_TYPE", fc.s.frame_type, "motor order the board expects")
        put("MOT_PWM_TYPE", 5, "DShot300. The motor controllers on these boards only listen to digital signals")
        for name, value in starting_tune(parts["prop"].s.diameter_mm / 25.4).items():
            put(name, value)
        out.append("# Starting gains, worked out from this machine's thrust and inertia. Run AutoTune once it flies.")
        for name, value in starting_gains(b, parts["frame"].s.wheelbase_mm).items():
            put(name, value)
    amps = b.physics.get("max_a")
    limited = any(c.id == "battery_amps" and c.status == "WARN" for c in b.checks)
    if amps and limited and not wing:
        put("MOT_BAT_CURR_MAX", int(amps), "protects the battery")
    batt = parts["battery"]
    put("BATT_MONITOR", 4, "analog voltage and current")
    put("BATT_CAPACITY", round(batt.s.capacity_mah))
    if not wing and batt.s.cells > 1:  # ArduPilot scales thrust with voltage from 6 V up, so not on one cell
        put("MOT_BAT_VOLT_MAX", round(batt.s.cells * (4.35 if batt.s.chemistry == "LiHV" else 4.2), 2))
        put("MOT_BAT_VOLT_MIN", round(batt.s.cells * (3.0 if batt.s.chemistry == "Li-ion" else 3.3), 2))
    put("BATT_LOW_VOLT", round(batt.s.cells * (3.2 if batt.s.chemistry == "Li-ion" else 3.5), 2), "land soon")
    flow = parts.get("flow_sensor")
    for cat, part in parts.items():
        port = ports.get(part.id)
        if not port:
            continue
        link = next(x for x in part.links if x.bus == "uart")
        if cat == "flow_sensor":
            put(f"{port}_PROTOCOL", 1, f"{part.name}, MAVLink 1")
            put(f"{port}_BAUD", 115)
        elif cat == "radio":
            put(f"{port}_PROTOCOL", 2, f"{part.name}, MAVLink 2")
            put(f"{port}_BAUD", 115)
        elif cat == "gnss":
            put(f"{port}_PROTOCOL", 5, part.name)
        elif cat == "receiver":
            put(f"{port}_PROTOCOL", 23, f"{part.name}, {link.role}")
    if fc.s.builtin_rx:
        rc = next((u.port for u in fc.uarts if "receiver" in u.reserved), None)
        if rc:
            put(f"{rc}_PROTOCOL", 23, "onboard receiver")
    if flow:
        put("FLOW_TYPE", 5, "MAVLink")
        put("RNGFND1_TYPE", 10, "MAVLink")
        put("RNGFND1_MAX", flow.s.max_range_m, "metres. On firmware before 4.7 use RNGFND1_MAX_CM")
        put("RNGFND1_ORIENT", 25, "down")
        put("FLOW_ORIENT_YAW", 0, "0 when the sensor's arrow points forward")
    if flow and "gnss" not in parts:
        for k, v, why in (("EK3_SRC1_POSXY", 0, "none"), ("EK3_SRC1_VELXY", 5, "optical flow"), ("EK3_SRC1_POSZ", 1, "barometer"),
                          ("EK3_SRC1_VELZ", 0, "none"), ("EK3_SRC1_YAW", 1, "compass"), ("EK3_SRC_OPTIONS", 0, "")):  # fmt: skip
            put(k, v, why)
        out.append("# Without GPS, set the EKF origin from the ground station after every power-up.")
    if b.spec.fleet_size > 1:
        out.append(f"# Give every machine its own MAVLink system ID, 1 to {b.spec.fleet_size}, or the swarm radio mixes them up.")
    return "\n".join(out) + "\n"


def pins_h(b: VerifiedBuild) -> str:
    pins = b.electrical_audit.get("pins", {})
    out = [f"// {b.name}", "// Made by Bonkbuild. Matches wiring.csv pin for pin.", "#pragma once", ""]
    out += [f"#define PIN_{k:<16} {''.join(c for c in v if c.isdigit())}  // {v}" for k, v in pins.items()]
    out += ["", f"#define WHEEL_RADIUS_M  {_wheel(b)[0]:.4f}f", f"#define TRACK_WIDTH_M   {_wheel(b)[1]:.4f}f"]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------- simulation


def _wheel(b: VerifiedBuild) -> tuple[float, float]:
    ch = default_db()[next(x.part_id for x in b.bom if x.category == "chassis")]
    return ch.s.effective_radius_mm / 1000, ch.s.track_mm / 1000


COLOURS = {"Motor": "0.75 0.76 0.8 1", "Prop": "1 0.74 0.18 0.55", "Duct": "0.2 0.22 0.28 1", "Guard": "0.2 0.22 0.28 1",
           "Battery": "0.16 0.45 0.8 1", "Flight controller": "0.1 0.45 0.3 1"}  # fmt: skip


def _n(*v: float) -> str:
    return " ".join(f"{x:.5g}" for x in v)


def _visual(s: Solid, c: tuple[float, float, float], tag: str = "visual") -> str:
    p = _n(*(s.pos[i] / 1000 - c[i] for i in range(3)))
    if s.shape in ("box", "rod"):
        geo = f'<box size="{_n(*(v / 1000 for v in s.size))}"/>'
    else:
        geo = f'<cylinder radius="{s.size[0] / 2000:.5g}" length="{s.size[2] / 1000:.5g}"/>'
    col = COLOURS.get(s.label, "0.55 0.58 0.66 1")
    mat = f'<material name="{escape(s.label, quote=True)}"><color rgba="{col}"/></material>' if tag == "visual" else ""
    rpy = _n(0, radians(s.pitch_deg), radians(s.yaw_deg))
    return f'    <{tag}><origin xyz="{p}" rpy="{rpy}"/><geometry>{geo}</geometry>{mat}</{tag}>'


def _inertial(mass: float, t: list[list[float]], at: str = "0 0 0") -> str:
    return (f'    <inertial><mass value="{mass:.5g}"/><origin xyz="{at}"/><inertia ixx="{t[0][0]:.4g}" ixy="{t[0][1]:.4g}" '
            f'ixz="{t[0][2]:.4g}" iyy="{t[1][1]:.4g}" iyz="{t[1][2]:.4g}" izz="{t[2][2]:.4g}"/></inertial>')  # fmt: skip


def _head(b: VerifiedBuild) -> list[str]:
    note = f"{b.name}. Made by Bonkbuild. x forward, y left, z up, metres and kilograms.".replace("--", "- ")
    return ['<?xml version="1.0"?>', f"<!-- {escape(note)} -->", f'<robot name="{slug(b)}">']


def _rotors(b: VerifiedBuild, c: tuple[float, float, float]) -> tuple[list[tuple[float, float, float]], float]:
    props = [s for s in b.solids if s.label == "Prop"]
    at = [tuple(s.pos[i] / 1000 - c[i] for i in range(3)) for s in props]
    total = b.physics.get("max_thrust_g") or (b.physics.get("auw_g") or 0) * 2.0  # unpublished: enough to fly gently
    return at, total / 1000 * 9.80665 / 4  # type: ignore[return-value]


def urdf(b: VerifiedBuild, db: PartsDB) -> str:
    """Standard URDF. The bonk_* tags at the end make it drive or fly in Bonk; other tools ignore them."""
    if b.vehicle_type == "manipulator":
        return _arm_urdf(b, db)
    if b.vehicle_type == "rover":
        return _rover_urdf(b, db)
    mass, c, t = mech.inertia(b.solids)
    solids = [s for s in b.solids if s.part_id != "wiring"]
    out = _head(b) + ['  <link name="base_link">', _inertial(mass, t)]
    out += [_visual(s, c) for s in solids]
    out += [_visual(s, c, "collision") for s in _hull(solids, c)] + ["  </link>"]
    if b.vehicle_type == "multirotor":
        at, each = _rotors(b, c)
        for (x, y, z), (_, _, spin) in zip(at, MOTORS, strict=True):
            out.append(f'  <bonk_rotor link="base_link" xyz="{_n(x, y, z)}" dir="{spin}" max_thrust="{each:.4g}" torque_ratio="{TORQUE_RATIO}"/>')
        out.append('  <bonk_imu name="imu" link="base_link"/>')
        if "tof" in (b.spec.constraints.localization) or any(x.category in ("flow_sensor", "addon") for x in b.bom):
            low = min(s.pos[2] - s.size[2] / 2 for s in solids) / 1000 - c[2] - 0.002
            out.append(f'  <bonk_lidar name="range_down" link="base_link" xyz="{_n(0, 0, low)}" rpy="0 1.5708 0" rays="1" fov="0" range="6"/>')
    return "\n".join(out + ["</robot>"]) + "\n"


def _hull(solids: list[Solid], c: tuple[float, float, float]) -> list[Solid]:
    """Ducts plus one box around everything else, centred on the centre of mass.

    Bonk spreads a link's mass evenly over its collision shapes and doesn't read <inertia>, so shapes that don't
    balance would make a balanced machine tip over there. Simulators that read <inertial> don't care.
    """
    ducts = [s for s in solids if s.label == "Duct"]
    body = [s for s in solids if s.label not in ("Prop", "Motor", "Arm", "Duct", "Guard")]
    ext = [(s, mech.half_extents(s)) for s in body]
    hx, hy = (max(abs(s.pos[i] - c[i] * 1000) + e[i] for s, e in ext) for i in (0, 1))
    lo, hi = min(s.pos[2] - e[2] for s, e in ext), max(s.pos[2] + e[2] for s, e in ext)
    box = Solid(part_id="body", label="Body", shape="box", size=(2 * hx, 2 * hy, hi - lo),
                pos=(c[0] * 1000, c[1] * 1000, (lo + hi) / 2))  # fmt: skip
    return [*ducts, box]


def _rover_parts(b: VerifiedBuild) -> tuple[list[Solid], float, float, list[tuple[str, float, float]]]:
    """Body solids, wheel radius, half track, wheels (name, x, y). Tracks become two driven wheels a side."""
    r, track = _wheel(b)
    body = [s for s in b.solids if not s.label.endswith(("wheel", "track"))]
    tracks = any(s.label.endswith("track") for s in b.solids)
    xs = (0.030, -0.030) if tracks else (0.0,)
    names = [("left", 1), ("right", -1)]
    wheels = [(f"{n}{'' if len(xs) == 1 else '_front' if x > 0 else '_rear'}_wheel", x, s * track / 2) for n, s in names for x in xs]
    return body, r, track / 2, wheels


def _wheel_kg(b: VerifiedBuild, n: int) -> float:
    return max(0.004, sum(s.mass_g for s in b.solids if s.label.endswith(("wheel", "track"))) / 1000 / n)


def _rover_urdf(b: VerifiedBuild, db: PartsDB) -> str:
    body, r, _, wheels = _rover_parts(b)
    mass, c, t = mech.inertia(body)
    wm = _wheel_kg(b, len(wheels))
    out = _head(b) + ['  <link name="base_link">', _inertial(mass, t)]
    out += [_visual(s, c) for s in body if s.part_id != "wiring"]
    out += [_visual(s, c, "collision") for s in body if s.label in ("Chassis", "Deck") or s.part_id.startswith("slamtec")]
    casters = []
    if len(wheels) == 2:  # one ball under each end keeps a two-wheeler level
        cr = 0.008
        for i, x in enumerate((0.065, -0.065)):
            casters.append(f"caster{i}")
            ball = f'<origin xyz="{_n(x - c[0], 0, cr + 0.0005 - c[2])}"/><geometry><sphere radius="{cr}"/></geometry>'
            out.append(f'    <collision name="caster{i}">{ball}</collision>')
    out.append("  </link>")
    effort = _motor_nm(b, db)
    top = (b.physics.get("speed_mps") or 0.5) / r * 1.1
    for name, x, y in wheels:
        i1, i2 = wm * r * r / 4 + wm * 0.008**2 / 12, wm * r * r / 2
        geo = f'<origin rpy="1.5708 0 0"/><geometry><cylinder radius="{r:.5g}" length="0.008"/></geometry>'
        out += [f'  <link name="{name}">', _inertial(wm, [[i1, 0, 0], [0, i2, 0], [0, 0, i1]]), f"    <collision>{geo}</collision>",
                f"    <visual>{geo}</visual>", "  </link>",
                f'  <joint name="{name}_joint" type="continuous"><parent link="base_link"/><child link="{name}"/>'
                f'<origin xyz="{_n(x - c[0], y - c[1], r - c[2])}"/><axis xyz="0 1 0"/>'
                f'<limit effort="{effort:.4g}" velocity="{top:.4g}"/></joint>']  # fmt: skip
    for s in b.solids:
        if s.shape == "cylinder" and s.part_id.startswith("slamtec"):
            z = (s.pos[2] + s.size[2] / 2) / 1000 - c[2] + 0.002
            at = _n(s.pos[0] / 1000 - c[0], 0, z)
            out.append(f'  <bonk_lidar name="lidar" link="base_link" xyz="{at}" rays="360" fov="6.2832" range="12"/>')
    out.append('  <bonk_imu name="imu" link="base_link"/>')
    out += [f'  <bonk_friction link="base_link" collision="{n}" value="0.02"/>' for n in casters]
    return "\n".join(out + ["</robot>"]) + "\n"


def _motor_nm(b: VerifiedBuild, db: PartsDB) -> float:
    ch = db[next(x.part_id for x in b.bom if x.category == "chassis")]
    mo = next((db[x.part_id] for x in b.bom if x.category == "gearmotor"), None) or db[ch.s.motors]
    v = ch.s.battery_cells * 1.15
    return min(mo.s.stall_nm * v / mo.s.test_v, mo.s.max_nm or 99)


def _arm_model(b: VerifiedBuild, db: PartsDB) -> tuple[Part, float, list[tuple[str, str, float, float]]]:
    arm = next(db[x.part_id] for x in b.bom if x.category == "arm")
    sv = next(db[x.part_id] for x in b.bom if x.category == "servo")
    joints = ["shoulder_lift", "elbow", "wrist_tilt", "wrist_roll"]
    links = [(joints[i], x.name.replace(" ", "_"), x.length_mm / 1000, x.mass_g / 1000) for i, x in enumerate(arm.s.links)]
    return arm, sv.s.stall_kgcm * 0.0980665, links


def _rod_inertia(m: float, length: float) -> list[list[float]]:
    i = m * length * length / 12 + 1e-6
    return [[2e-5, 0, 0], [0, i, 0], [0, 0, i]]


def _arm_urdf(b: VerifiedBuild, db: PartsDB) -> str:
    arm, effort, links = _arm_model(b, db)
    h = arm.s.base_height_mm / 1000
    out = _head(b)
    out.append("  <!-- Simplified straight links with the project's masses. For exact meshes use TheRobotStudio's own URDF. -->")
    box = f'<origin xyz="0 0 {h * 0.3:.4g}"/><geometry><box size="0.1 0.1 {h * 0.6:.4g}"/></geometry>'
    out += ['  <link name="base_link">', _inertial(0.2, [[4e-4, 0, 0], [0, 4e-4, 0], [0, 0, 4e-4]], f"0 0 {h * 0.3:.4g}"),
            f"    <visual>{box}</visual>", f"    <collision>{box}</collision>", "  </link>",
            '  <link name="turret">', _inertial(0.1, [[5e-5, 0, 0], [0, 5e-5, 0], [0, 0, 5e-5]]),
            '    <visual><geometry><cylinder radius="0.025" length="0.04"/></geometry></visual>', "  </link>",
            f'  <joint name="shoulder_pan" type="revolute"><parent link="base_link"/><child link="turret"/><origin xyz="0 0 {h:.4g}"/>'
            f'<axis xyz="0 0 1"/><limit lower="-1.92" upper="1.92" effort="{effort:.4g}" velocity="4"/></joint>']  # fmt: skip
    parent, x = "turret", 0.0
    for joint, name, length, m in links:
        geo = f'<origin xyz="{length / 2:.4g} 0 0"/><geometry><box size="{length * 0.9:.4g} 0.024 0.02"/></geometry>'
        axis = "1 0 0" if joint == "wrist_roll" else "0 1 0"
        out += [f'  <link name="{name}">', _inertial(m, _rod_inertia(m, length), f"{length / 2:.4g} 0 0"),
                f"    <visual>{geo}</visual>", f"    <collision>{geo}</collision>", "  </link>",
                f'  <joint name="{joint}" type="revolute"><parent link="{parent}"/><child link="{name}"/><origin xyz="{x:.4g} 0 0"/>'
                f'<axis xyz="{axis}"/><limit lower="-1.7" upper="1.7" effort="{effort:.4g}" velocity="4"/></joint>']  # fmt: skip
        parent, x = name, length
    out.append("  <bonk_fixed_base/>")
    return "\n".join(out + ["</robot>"]) + "\n"


# -- MuJoCo


def _quat(yaw: float, pitch: float) -> str:
    y, p = radians(yaw) / 2, radians(pitch) / 2
    return _n(cos(y) * cos(p), -sin(y) * sin(p), cos(y) * sin(p), sin(y) * cos(p))


def _geom(s: Solid, c: tuple[float, float, float], collide: bool) -> str:
    p = _n(*(s.pos[i] / 1000 - c[i] for i in range(3)))
    if s.shape in ("box", "rod"):
        g = f'type="box" size="{_n(*(max(v, 0.2) / 2000 for v in s.size))}"'
    else:
        g = f'type="cylinder" size="{_n(s.size[0] / 2000, s.size[2] / 2000)}"'
    hit = "" if collide else ' contype="0" conaffinity="0"'
    col = COLOURS.get(s.label, "0.55 0.58 0.66 1")
    return f'      <geom {g} pos="{p}" quat="{_quat(s.yaw_deg, s.pitch_deg)}" rgba="{col}" mass="0"{hit}/>'


def _mj_inertial(mass: float, t: list[list[float]]) -> str:
    return (f'      <inertial pos="0 0 0" mass="{mass:.5g}" fullinertia="{t[0][0]:.4g} {t[1][1]:.4g} {t[2][2]:.4g} '
            f'{t[0][1]:.4g} {t[0][2]:.4g} {t[1][2]:.4g}"/>')  # fmt: skip


def mjcf(b: VerifiedBuild, db: PartsDB) -> str:
    note = escape(f"{b.name}. Made by Bonkbuild.".replace("--", "- "))
    out = [f"<!-- {note} -->", f'<mujoco model="{slug(b)}">', '  <compiler angle="radian" autolimits="true"/>',
           '  <option timestep="0.002" integrator="implicitfast"/>', "  <worldbody>", '    <light pos="0 0 3"/>',
           '    <geom name="floor" type="plane" size="5 5 0.1" rgba="0.3 0.3 0.34 1"/>']  # fmt: skip
    act: list[str] = []
    if b.vehicle_type == "manipulator":
        out += _arm_mjcf(b, db, act)
    else:
        rover = b.vehicle_type == "rover"
        body, r, _, wheels = _rover_parts(b) if rover else (b.solids, 0, 0, [])
        mass, c, t = mech.inertia(body)
        low = min(s.pos[2] - mech.half_extents(s)[2] for s in body) / 1000
        z0 = c[2] + 0.0005 if rover else c[2] - low + 0.001
        out += [f'    <body name="base_link" pos="0 0 {z0:.5g}">', "      <freejoint/>", _mj_inertial(mass, t), '      <site name="imu"/>']
        out += [_geom(s, c, s.label not in ("Prop", "Motor", "Arm", "Tail boom") and not rover or s.label == "Chassis")
                for s in body if s.part_id != "wiring"]  # fmt: skip
        if rover:
            effort, wm = _motor_nm(b, db), _wheel_kg(b, len(wheels))
            if len(wheels) == 2:
                for x in (0.065, -0.065):
                    ball = f'type="sphere" size="0.008" pos="{_n(x - c[0], 0, 0.0085 - c[2])}"'
                    out.append(f'      <geom {ball} friction="0.02 0 0" mass="0" condim="3" priority="1"/>')
            for name, x, y in wheels:
                out += [f'      <body name="{name}" pos="{_n(x - c[0], y - c[1], r - c[2])}">',
                        f'        <joint name="{name}_joint" axis="0 1 0" damping="0.0001"/>',
                        f'        <geom type="cylinder" size="{r:.5g} 0.004" euler="1.5708 0 0" mass="{wm:.4g}" '
                        'friction="0.9 0.005 0.0001" rgba="0.12 0.12 0.14 1"/>',
                        "      </body>"]  # fmt: skip
                act.append(f'    <velocity name="{name}" joint="{name}_joint" kv="{effort / 20:.4g}" forcerange="{-effort:.4g} {effort:.4g}"/>')
        elif b.vehicle_type == "multirotor":
            at, each = _rotors(b, c)
            for i, ((x, y, z), (_, _, spin)) in enumerate(zip(at, MOTORS, strict=True)):
                out.append(f'      <site name="rotor{i + 1}" pos="{_n(x, y, z)}"/>')
                act.append(f'    <motor name="motor{i + 1}" site="rotor{i + 1}" gear="0 0 1 0 0 {-spin * TORQUE_RATIO}" ctrlrange="0 {each:.4g}"/>')
        out.append("    </body>")
    out += ["  </worldbody>"]
    if act:
        out += ["  <actuator>", *act, "  </actuator>"]
    if b.vehicle_type != "manipulator":
        out += ["  <sensor>", '    <gyro name="gyro" site="imu"/>', '    <accelerometer name="accel" site="imu"/>', "  </sensor>"]
    return "\n".join(out + ["</mujoco>"]) + "\n"


def _arm_mjcf(b: VerifiedBuild, db: PartsDB, act: list[str]) -> list[str]:
    arm, effort, links = _arm_model(b, db)
    h = arm.s.base_height_mm / 1000
    out = ['    <body name="base_link">', f'      <geom type="box" size="0.05 0.05 {h * 0.3:.4g}" pos="0 0 {h * 0.3:.4g}" mass="0.2"/>',
           f'      <body name="turret" pos="0 0 {h:.4g}">',
           '        <joint name="shoulder_pan" axis="0 0 1" range="-1.92 1.92" damping="0.3" armature="0.01"/>',
           '        <geom type="cylinder" size="0.025 0.02" mass="0.1" contype="0" conaffinity="0"/>']  # fmt: skip
    joints, x = ["shoulder_pan"], 0.0
    for joint, name, length, m in links:
        axis = "1 0 0" if joint == "wrist_roll" else "0 1 0"
        out += [f'        <body name="{name}" pos="{x:.4g} 0 0">',
                f'          <joint name="{joint}" axis="{axis}" range="-1.7 1.7" damping="0.3" armature="0.01"/>',
                f'          <geom type="box" size="{length * 0.45:.4g} 0.012 0.01" pos="{length / 2:.4g} 0 0" mass="{m:.4g}" '
                'contype="0" conaffinity="0"/>']  # fmt: skip
        joints.append(joint)
        x = length
    out += ["        </body>"] * len(links) + ["      </body>", "    </body>"]
    act += [f'    <position name="{j}" joint="{j}" kp="40" forcerange="{-effort:.4g} {effort:.4g}"/>' for j in joints]
    return out

