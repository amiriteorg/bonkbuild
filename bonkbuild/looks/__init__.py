"""What a machine looks like: one drawing per part, put where the fit check puts the part.

scene() returns plain data. The web page draws it with three.js and cad.py turns it into a STEP file, so both show the same machine.
Every part says where its shape comes from: the maker's own drawing or CAD, an open model, product photos, or only the size on the page.
"""

from __future__ import annotations

from math import atan2, cos, degrees, radians, sin, sqrt
from typing import Any

from .. import frame as fr
from .. import mech
from ..db import PartsDB, default_db
from ..schemas import Part, Solid, VerifiedBuild
from . import air, gear, ground, parts, wires
from . import elec as e
from . import made as mk
from .kit import MATERIALS, Pen, circle, euler, mul, on, rect, rpy, turned, used

SHAPE_FROM = {
    "drawing": "Shape from the maker’s drawing or CAD file.",
    "open": "Shape from an open 3D model.",
    "photos": "Size from the maker, details from photos.",
    "size": "Only the size is the maker’s. The details are typical for such a part.",
    "made": "Drawn by Bonkbuild. This is the part you make.",
    "": "",
}


class Scene:
    def __init__(self) -> None:
        self.looks: list[list[dict]] = []
        self.keys: dict[str, int] = {}
        self.items: list[dict[str, Any]] = []
        self.view: list[float] | None = None  # where the first look comes from, if not from ahead and to the left

    def add(
        self,
        part: str,
        label: str,
        pen: Pen | None,
        pos: tuple | list,
        turn: tuple | list = (0, 0, 0),
        *,
        key: str = "",
        src: str = "",
        spin: int = 0,
        mid: float = 0,
    ) -> None:
        """`key` names a drawing that is used more than once. `mid` is how far above its origin the part's middle is."""
        key = key or f"{part}#{len(self.items)}"
        if key not in self.keys:
            assert pen is not None
            self.keys[key] = len(self.looks)
            self.looks.append(pen.shapes)
        item = {"part": part, "label": label, "look": self.keys[key], "pos": [round(v, 3) for v in pos], "src": src}
        if any(turn):
            item["turn"] = [round(v, 3) for v in turn]
        if spin:
            item["spin"] = spin
        if mid:
            item["mid"] = round(mid, 2)
        self.items.append(item)

    def has(self, key: str) -> bool:
        return key in self.keys

    def out(self) -> dict[str, Any]:
        names = sorted({m for look in self.looks for m in used(look)})
        table = {m: ([int(m[1:], 16), 0.55, 0] if m.startswith("#") else list(MATERIALS[m])) for m in names}
        return {"items": self.items, "looks": self.looks, "materials": table, "shape_from": SHAPE_FROM, "view": self.view}


def _turn(s: Solid, extra: float = 0) -> list[float]:
    return euler(mul(rpy(0, s.pitch_deg, s.yaw_deg), rpy(0, 0, extra)))


def _low(s: Solid) -> tuple[float, float, float]:
    return s.pos[0], s.pos[1], s.pos[2] - s.size[2] / 2


def _board(sc: Scene, p: Part, s: Solid, quarter: float | None = None) -> None:
    """A part with a drawing of its own, turned so that its long side lies the way the fit check has it."""
    if p.id in parts.LOOKS:
        draw, src, (w, h) = parts.LOOKS[p.id]
        if quarter is None:
            quarter = -90.0 if abs(s.size[0] - w) + abs(s.size[1] - h) > abs(s.size[0] - h) + abs(s.size[1] - w) + 0.2 else 0.0
        sc.add(p.id, s.label, None if sc.has(p.id) else draw(p), _low(s), _turn(s, quarter), key=p.id, src=src, mid=s.size[2] / 2)
    else:
        sc.add(p.id, s.label, parts.generic_board(*s.size), _low(s), _turn(s), src="size", mid=s.size[2] / 2)


def _plain(sc: Scene, s: Solid) -> None:
    """For what has no drawing: the box or cylinder the checks use, with broken edges."""
    p, (w, h, t) = Pen(), s.size
    m = "payload" if s.part_id == "payload" else "dark"
    if s.shape in ("cylinder", "duct"):
        p.ext(circle(w), t, m, b=min(1.0, t / 6))
    else:
        p.ext(rect(w, h, min(w, h) * 0.12), t, m, b=min(1.0, t / 6))
    if s.part_id == "payload":
        p.text("PAYLOAD", min(w, h) * 0.17, "label", (0, 0, t + 0.05))
    sc.add(s.part_id, s.label, p, _low(s), _turn(s), mid=t / 2)


def scene(b: VerifiedBuild, db: PartsDB, made: mk.Made | None = None) -> dict[str, Any]:
    """Everything needed to draw the machine. Lengths in mm, x forward, y left, z up, as in the solids."""
    if b.thing:
        from ..things.build import scene as thing

        return thing(b)
    solids, sc = b.solids, Scene()
    if b.vehicle_type == "system":
        _system(sc, b, db)
        sc.view = [0.42, -0.72, 0.66]  # from the front, so screens and keys can be read
        return sc.out()
    known: dict[str, Part] = {}
    for s in solids:
        if p := fr.by_id(s.part_id) or db.parts.get(s.part_id):
            known[s.part_id] = p
    kinds = {p.category: p for p in known.values()}
    if made:  # those have drawings of their own, exactly in place
        solids = _made(sc, made, solids)
    if b.vehicle_type == "manipulator":
        _arm(sc, solids, known)
    elif "frame" in kinds:
        _whoop(sc, b, solids, known, kinds, made)
    elif "platform" in kinds:
        _platform(sc, solids, known, kinds)
    elif "chassis" in kinds:
        _rover(sc, b, solids, known, kinds, made)
    elif "airframe" in kinds:
        _plane(sc, solids, known, kinds)
    else:
        for s in solids:
            _plain(sc, s)
    return sc.out()


def _made(sc: Scene, m: mk.Made, solids: list[Solid]) -> list[Solid]:
    """Draws the design stage's parts and returns the solids that are left to draw."""
    done = set(m.prints)
    for id, (label, bodies) in m.prints.items():
        for pen, _ in bodies:
            sc.add(id, label, pen, (0, 0, 0), src="made", mid=next((s.pos[2] for s in solids if s.part_id == id), 0))
    if m.board:
        done.add(m.board.name)
        sc.add(m.board.name, m.board.title.split(" for ")[0], mk.board(m.board), m.at, (0, 0, m.yaw), src="made")
        for c in m.board.comps:
            if c.part and c.part.id in parts.LOOKS:
                (x, y, z), turn = mk.module_at(c)
                x, y = turned(x, y, m.yaw)
                draw, src, _ = parts.LOOKS[c.part.id]
                sc.add(c.part.id, c.part.name, draw(c.part), (m.at[0] + x, m.at[1] + y, m.at[2] + z), (0, 0, m.yaw + turn), src=src, mid=3)
                done.add(c.part.id)
    return [s for s in solids if s.part_id not in done]


# ---------------------------------------------------------------------------- whoops


def _whoop(sc: Scene, b: VerifiedBuild, solids: list[Solid], known: dict[str, Part], kinds: dict[str, Part], made: mk.Made | None) -> None:
    f, mo, ba = kinds["frame"], kinds["motor"], kinds.get("battery")
    n, rest = mo.s.mount.split("x")
    printed = fr.read(f.id)
    if not (made and f.id in made.prints):
        if printed:
            look, src = air.printed_frame(printed), "made"
        elif "meteor" in f.id:
            look, src = air.ring_frame(f, ba, "pa_black"), "photos"
        else:
            look, src = air.duct_frame(f, ba, "pa_black"), "size"
        sc.add(f.id, "Frame", look, (0, 0, 0), src=src, mid=6)
    lava = "lava" in mo.id
    spins = iter((-1, 1, 1, -1))
    seat = 0.0
    fc = next((s for s in solids if known.get(s.part_id) and known[s.part_id].category == "fc"), None)
    motors = [s for s in solids if s.label == "Motor"]
    for s in motors:
        seat = s.pos[2] - s.size[2] / 2
        if not sc.has(mo.id):
            name = f"{mo.name.split()[1 if lava else 0]} {mo.s.kv}KV"
            d = air.motor(
                s.size[0],
                s.size[2],
                mo.s.shaft_mm,
                5.0,
                int(n),
                float(rest.split("@")[1]),
                name,
                "orange" if lava else "gunmetal",
                "gunmetal" if lava else "satin",
            )
        inwards = 45 + (180 if s.pos[0] > 0 else 0) if (s.pos[0] > 0) == (s.pos[1] > 0) else (135 if s.pos[0] > 0 else -45)
        sc.add(
            mo.id,
            "Motor",
            d,
            _low(s),
            (0, 0, inwards + 180),
            key=mo.id,
            src="drawing" if mo.id == "betafpv_lava_1102_14000kv" else "photos" if lava else "size",
            mid=s.size[2] / 2,
        )
    for s in solids:
        p = known.get(s.part_id)
        if s.label in ("Motor", "Duct", "Frame") or s.part_id == "wiring":
            continue
        if s.label == "Prop" and p:
            way = next(spins)
            key = f"{p.id}/{way}"
            pen = None if sc.has(key) else air.prop(s.size[0], air.PITCH.get(p.id, s.size[0] * 0.6), 3, way, "clear")
            sc.add(p.id, "Prop", pen, (s.pos[0], s.pos[1], s.pos[2] + 0.4), (0, 0, 20 + 35 * way), key=key, src="photos", spin=way)
        elif p and p.category == "battery":
            sc.add(p.id, s.label, air.pack(p), _low(s), _turn(s), src="photos" if "lava" in p.id else "size", mid=s.size[2] / 2)
            if printed:
                sc.add("wiring", "Strap", air.strap(s.size[1], s.size[2]), (0, 0, fr.LOW + fr.FLOOR + 0.9))
            _leads(sc, p, s, fc)
        elif p and p.category == "receiver" and made and made.board and "canopy" in made.prints:
            _under_canopy(sc, p, s, made)
        elif p:
            _board(sc, p, s)
        else:
            _plain(sc, s)
    if fc:
        _screws(sc, f, fc)
        _motor_leads(sc, motors, fc, seat)
        _stack_tape(sc, solids, known, fc)
        _fc_cables(sc, b, solids, known, fc)
        if made and made.board:
            _board_cables(sc, made, solids, known, fc)


def _under_canopy(sc: Scene, p: Part, s: Solid, made: mk.Made) -> None:
    """The receiver's antenna goes down the wall, out between the two cable plugs, and up the outside."""
    x0, y0 = turned(s.pos[0] - made.at[0], s.pos[1] - made.at[1], -made.yaw)
    low, wall = made.at[2] - (s.pos[2] - s.size[2] / 2), max(q[1] for q in made.board.outline) - y0
    way = [
        [-3.0, 6.0, 1.6],
        [-1.6, wall - 1.4, 0.6],
        [-x0, wall - 0.5, low + 4.0],
        [-x0, wall + 1.2, low + 1.5],
        [-x0, wall + 3.4, low + 3.2],
        [-x0, wall + 3.2, low + 24],
    ]
    sc.add(p.id, s.label, parts.nano_rx(p, way), _low(s), (0, 0, made.yaw), src="size")


def _screws(sc: Scene, f: Part, fc: Solid) -> None:
    """The board floats on rubber grommets."""
    p, r = Pen(), f.s.fc_mount_mm / sqrt(2)
    low = fc.pos[2] - fc.size[2] / 2
    for i in range(4):
        x, y = turned(r, 0, 90 * i)
        p.rev([[1.0, 0], [2.7, 0], [2.7, 1.5], [1.95, 1.7], [1.95, 2.9], [2.7, 3.1], [2.7, 4.4], [1.0, 4.4]], "rubber", (x, y, low + 1.2)).put(
            e.screw(2.0, 9.0, 3.6), (x, y, low + 5.7)
        )
    sc.add("wiring", "Grommets and screws", p, (0, 0, 0), mid=fc.pos[2])


def _motor_leads(sc: Scene, motors: list[Solid], fc: Solid, seat: float) -> None:
    """Three wires a motor, under the prop to the middle and up to the nearest pads."""
    pads = {(1, 1): (90 - 45 + 17, 0), (-1, 1): (135 - 18, 0), (1, -1): (-45 - 17, 0), (-1, -1): (-135 + 18, 0)}
    top = fc.pos[2] - fc.size[2] / 2 + 3.6
    p = Pen()
    for s in motors:
        sx, sy = (1 if s.pos[0] > 0 else -1), (1 if s.pos[1] > 0 else -1)
        x, y = s.pos[0], s.pos[1]
        a = pads[sx, sy][0]
        px, py = 18.2 * cos(radians(a)), 18.2 * sin(radians(a))
        ux, uy = -sx / sqrt(2), -sy / sqrt(2)
        path = [
            (x + ux * 6.0, y + uy * 6.0, seat + 1.7),
            (x + ux * 11, y + uy * 11, seat + 2.6),
            (x + ux * 19, y + uy * 19, seat + 3.4),
            (px * 0.72, py * 0.72, seat + 7.5),
            (px * 0.86, py * 0.86, top - 3.2),
            (px * 0.98, py * 0.98, top + 0.4),
        ]
        wires.twisted(p, path, 0.85, ("black", "black", "black"), 9.0)
    sc.add("wiring", "Motor wires", p, (0, 0, 0), mid=6)


def _leads(sc: Scene, ba: Part, s: Solid, fc: Solid | None) -> None:
    """The pack's own lead, the plug pair in front of it, and the pigtail that goes up to the board."""
    x0, z0 = s.pos[0] + s.size[0] / 2 - 1.5, s.pos[2]
    plug = (ba.s.connector or "").upper()
    p, big = Pen(), "60" in plug
    wire = 3.4 if big else 2.0 if ba.s.cells > 1 else 1.5
    bt = "BT2" in plug
    x1, y1, z1 = x0 + 15, 7.0, z0 + s.size[2] * 0.22
    wires.twisted(p, [(x0, -1.0, z0 + s.size[2] * 0.25), (x0 + 7, -4.0, z1 + 1), (x0 + 13, -8.5, z1), (x1 + 0.5, -12, z1)], wire, ("red", "black"), 24)
    half = air.bt20() if bt else air.xt(60 if big else 30)
    p.put(half, (x1, -11.5, z1, 0, 0, 90))
    long = 12.0 if not big else 16.0
    p.put(half, (x1, -11.5 + 2 * long - 1.0, z1, 0, 0, -90))
    if fc:
        zf = fc.pos[2] - fc.size[2] / 2 + 3.4
        back = -11.5 + 2 * long
        path = [
            (x1, back - 2, z1),
            (x1 - 1, back + 3, z1 + 2),
            (x1 - 8, back + 1, z1 + 7),
            (x0 - 14, y1, 4.2),
            (6, 5.0, 4.4),
            (-7, -1.0, 6.5),
            (-13.5, -6.8, zf - 4),
            (-15.4, -7.6, zf + 1),
        ]
        wires.twisted(p, path, wire, ("red", "black"), 24)
    if ba.s.cells > 1:
        n = ba.s.cells + 1
        colours = ["black", *["blue", "yellow", "orange", "white"][: n - 2], "red"]
        a = [(x0, 2.5 + 1.1 * i, z0 + s.size[2] * 0.3) for i in range(n)]
        end = (x0 + 7, 9.0, z0 - s.size[2] * 0.12)
        wires.ribbon(
            p,
            [(x0 + 4, 5.0, z0 + s.size[2] * 0.22), (x0 + 6, 7.0, z0)],
            0.9,
            colours,
            a,
            [(end[0] + 2.5 * (i - (n - 1) / 2) * 0.6, end[1], end[2]) for i in range(n)],
        )
        p.put(air.balance(n), (*end, 0, 0, 90))
    sc.add(ba.id, "Battery lead", p, (0, 0, 0), mid=z1)


def _stack_tape(sc: Scene, solids: list[Solid], known: dict[str, Part], fc: Solid) -> None:
    """Foam tape under whatever rides on top of the board."""
    p, any_ = Pen(), False
    for s in solids:
        k = known.get(s.part_id)
        if k and k.category in ("radio", "gnss", "compass", "receiver") and s.yaw_deg == 0:
            low = s.pos[2] - s.size[2] / 2
            under = max(
                (
                    q.pos[2] + q.size[2] / 2
                    for q in solids
                    if q is not s and q.pos[2] < s.pos[2] and mech.plan_gap(q, (s.pos[0], s.pos[1]), 1.0) < 6 and q.label != "Prop"
                ),
                default=None,
            )
            if under is not None and 0.3 < low - under < 9:
                w = min(9.0, s.size[1] * 0.6)
                x = s.pos[0] * 0.55
                p.box(min(8.0, s.size[0] * 0.5), w, low - under + 0.6, "foam", (x, s.pos[1], under - 0.4))
                any_ = True
    if any_:
        sc.add("wiring", "Foam tape", p, (0, 0, 0), mid=fc.pos[2] + 8)


# where the plug is on each part (its own frame), which way it faces, and what is on its pins
PLUGS = {
    "micoair_mtf_02p": ((10.8, -2.4, 3.0), (1, 0), 4),
    "micoair_mtf_01": ((0, -8.5, 12.8), (0, -1), 4),
    "adafruit_qmc5883p": ((12.7, 0, 3.0), (1, 0), 4),
    "pololu_lis3mdl": ((-3.8, 2.5, 1.2), (-1, 0), 4),
    "seeed_xiao_esp32c3": ((-7.6, -6.3, 1.1), (-1, 0), 4),
    "micoair_mg_a01": ((0, -12.5, 1.4), (0, -1), 6),
    "radiomaster_ep1": ((0, -4.6, 1.0), (0, -1), 4),
}
FC_PLUGS = {
    "flow": ((-18.0 * 0 + 5.0, -18.0, 2.0), (0, -1)),
    "gps": ((18.0, -6.2, 5.4), (1, 0)),
    "rc": ((6.0, -18.0, 5.4), (0, -1)),
    "under": ((18.0, 4.0, 1.6), (1, 0)),
}


def _placed(s: Solid, at: tuple, way: tuple, extra: float) -> tuple[list[float], list[float]]:
    m = mul(rpy(0, s.pitch_deg, s.yaw_deg), rpy(0, 0, extra))
    q, w = on(m, at), on(m, (*way, 0))
    return [q[0] + s.pos[0], q[1] + s.pos[1], q[2] + s.pos[2] - s.size[2] / 2], w


def _fc_cables(sc: Scene, b: VerifiedBuild, solids: list[Solid], known: dict[str, Part], fc: Solid) -> None:
    """Sensor and radio cables to the flight controller, in the colours of the wiring list."""
    if known[fc.part_id].s.cells == [1]:
        ports = {"flow": ((0, -13.4, 3.2), (0, -1))} | {k: ((x, -13.4, 3.2), (0, -1)) for k, x in (("gps", 4), ("rc", -4), ("under", 0))}
        turn = 0.0
    else:
        ports, turn = FC_PLUGS, 0.0
    where = {"flow_sensor": "flow", "compass": "gps", "gnss": "gps", "radio": "rc", "receiver": "under"}
    p, n = Pen(), 0
    for s in solids:
        k = known.get(s.part_id)
        if not k or k.category not in where or s.part_id not in PLUGS or s.yaw_deg == -45:  # those hang on the gear board
            continue
        nets = [x for x in b.nets if s.part_id in (x.from_part, x.to_part)]
        names = [x.net if x.kind in ("power", "ground") else (x.to_pin if x.to_part == s.part_id else x.from_pin) for x in nets] or ["5V", "GND", "TX", "RX"]
        names = ["GND" if x.kind == "ground" else "5V" if x.kind == "power" else q for x, q in zip(nets, names, strict=False)] or names
        at, way, pins = PLUGS[s.part_id]
        w, h = parts.LOOKS[s.part_id][2]
        extra = -90.0 if abs(s.size[0] - w) > 0.3 and abs(s.size[0] - h) < 0.3 else 0.0
        a, aw = _placed(s, at, way, extra)
        c, cw = _placed(fc, *ports[where[k.category]], turn)
        colours, m = wires.signal(names[:6]), min(6, len(names))
        across_a, across_c = (-aw[1], aw[0]), (-cw[1], cw[0])
        plugged = k.category in ("flow_sensor", "compass", "gnss")
        out_a = 4.6 if plugged else 0.0
        if plugged:
            p.put(e.sh_plug(pins), (a[0], a[1], a[2] - 1.4, 0, 0, degrees(atan2(aw[1], aw[0])) - 90))
        starts = [
            (
                a[0] + aw[0] * out_a + across_a[0] * (i - (m - 1) / 2) * (1.0 if plugged else 2.4),
                a[1] + aw[1] * out_a + across_a[1] * (i - (m - 1) / 2) * (1.0 if plugged else 2.4),
                a[2],
            )
            for i in range(m)
        ]
        ends = [(c[0] + cw[0] * 4.6 + across_c[0] * (i - (m - 1) / 2), c[1] + cw[1] * 4.6 + across_c[1] * (i - (m - 1) / 2), c[2]) for i in range(m)]
        if turn == 0.0 and known[fc.part_id].s.cells != [1]:
            p.put(e.sh_plug(6 if where[k.category] != "flow" else 4), (c[0], c[1], c[2] - 1.4, 0, 0, degrees(atan2(cw[1], cw[0])) - 90))
        rise = 2.0 if a[2] > c[2] else -2.0
        mid = [(a[0] + aw[0] * 9, a[1] + aw[1] * 9, a[2] + rise * 0.3), (c[0] + cw[0] * 8.5, c[1] + cw[1] * 8.5, c[2] + rise)]
        wires.ribbon(p, mid, 0.75, colours, starts, ends)
        n += 1
    if n:
        sc.add("wiring", "Cables", p, (0, 0, 0), mid=fc.pos[2] + 3)


def _board_cables(sc: Scene, made: mk.Made, solids: list[Solid], known: dict[str, Part], fc: Solid) -> None:
    """The gear board's two plugs to the controller's, and the wires of what is taped on top of it."""
    p, board = Pen(), made.board
    assert board

    def place(at: tuple, way: tuple = (0, 0)) -> tuple[list[float], list[float]]:
        x, y = turned(at[0], at[1], made.yaw)
        return [made.at[0] + x, made.at[1] + y, made.at[2] + at[2]], [*turned(*way, made.yaw), 0]

    ends = {"J1": "under", "J2": "gps"}
    for c in board.comps:
        if c.ref in ends:
            a, aw = place(*mk.plug_at(c))
            q, qw = _placed(fc, *FC_PLUGS[ends[c.ref]], 0)
            names = [x.label for x in c.pads if x.label != "MP"]
            _cable(p, a, aw, q, qw, wires.signal(names), 0.8)
        elif c.ref in ("J3", "J4"):
            kind = "receiver" if c.ref == "J3" else "compass"
            s = next((s for s in solids if known.get(s.part_id) and known[s.part_id].category == kind), None)
            if s:
                pads = [place((*_up(c.turn(x.x, x.y)), 0.3))[0] for x in c.pads]
                pins = known[s.part_id].pinout
                m = rpy(0, 0, s.yaw_deg)
                spots = {n: (x, y) for n, x, y in pins.pins} if pins else {n: (-3.6 + 2.4 * i, -4.2) for i, n in enumerate(("5V", "GND", "TX", "RX"))}
                for q, x, colour in zip(pads, c.pads, wires.signal([x.label for x in c.pads]), strict=True):
                    px, py = spots.get(x.label, (0, 0))
                    w = on(m, (px, py, 0))
                    end = [s.pos[0] + w[0], s.pos[1] + w[1], s.pos[2] - s.size[2] / 2 + 1.2]
                    out = [q[i] + (q[i] - made.at[i]) * 0.10 for i in (0, 1)]
                    p.tube(wires.curve([q, (*out, q[2] + 2.0), ((out[0] + end[0]) / 2, (out[1] + end[1]) / 2, end[2] + 1.5), end], 1.6), 0.8, colour)
    sc.add("wiring", "Cables", p, (0, 0, 0), mid=made.at[2] - 3)


def _up(q: tuple[float, float]) -> tuple[float, float]:
    return q[0], -q[1]


def _cable(p: Pen, a: list, aw: list, c: list, cw: list, colours: list[str], d: float) -> None:
    """A short cable with a plug on each end."""
    n = len(colours)
    for at, way in ((a, aw), (c, cw)):
        p.put(e.sh_plug(n), (at[0], at[1], at[2] - 1.4, 0, 0, degrees(atan2(way[1], way[0])) - 90))
    for i, m in enumerate(colours):
        k = i - (n - 1) / 2
        start = [a[0] + aw[0] * 4.4 - aw[1] * k, a[1] + aw[1] * 4.4 + aw[0] * k, a[2]]
        end = [c[0] + cw[0] * 4.4 - cw[1] * k, c[1] + cw[1] * 4.4 + cw[0] * k, c[2]]
        p.tube(
            wires.curve(
                [start, [start[0] + aw[0] * 5, start[1] + aw[1] * 5, start[2] - 0.4], [end[0] + cw[0] * 5, end[1] + cw[1] * 5, end[2] + 0.4], end], 1.4
            ),
            d,
            m,
        )


# --------------------------------------------------------------------- whole drones


def _platform(sc: Scene, solids: list[Solid], known: dict[str, Part], kinds: dict[str, Part]) -> None:
    pf = kinds["platform"]
    look, src = {
        "holybro_x500_v2_kit": (air.x500, "open"),
        "crazyflie_21_plus": (air.crazyflie, "open"),
        "crazyflie_21_brushless": (air.crazyflie_brushless, "photos"),
        "m5stack_stampfly": (air.stampfly, "photos"),
    }.get(pf.id, (None, ""))
    if look is None:
        for s in solids:
            _plain(sc, s)
        return
    sc.add(pf.id, pf.name, look(pf), (0, 0, 0), src=src)
    for s in solids:
        p = known.get(s.part_id)
        if p is pf or s.part_id == "wiring":
            continue
        if p and p.category == "battery":
            sc.add(p.id, s.label, air.pack(p), _low(s), _turn(s), src="size", mid=s.size[2] / 2)
            _leads(sc, p, s, None)
        elif p:
            _board(sc, p, s)
        else:
            _plain(sc, s)


# --------------------------------------------------------------------------- rovers


def _rover(sc: Scene, b: VerifiedBuild, solids: list[Solid], known: dict[str, Part], kinds: dict[str, Part], made: mk.Made | None) -> None:
    ch = kinds["chassis"]
    romi = ch.id == "pololu_romi_chassis"
    sc.add(ch.id, "Chassis", ground.romi() if romi else ground.zumo(ch), (0, 0, 0), src="drawing" if romi else "photos", mid=20)
    for s in solids:
        p = known.get(s.part_id)
        side = 1 if s.pos[1] > 0 else -1
        if s.part_id == "wiring":
            continue
        if p is ch:
            if s.label == "Deck":
                sc.add(ch.id, "Deck", ground.acrylic(s.size[0], s.size[1]), s.pos, src="size")
        elif p and p.category == "gearmotor":
            if "plastic" in p.id:
                sc.add(p.id, s.label, ground.plastic_gearmotor(side), (0, s.pos[1], ch.s.effective_radius_mm), src="drawing", mid=10)
            else:
                sc.add(p.id, s.label, ground.micro_gearmotor(p, side), (s.pos[0], s.pos[1], s.pos[2]), src="drawing")
        elif s.label == "AA cell" and p:
            sc.add(p.id, s.label, None if sc.has("aa") else ground.cell(p), s.pos, (0, 0, 180 if round(s.pos[0]) % 2 else 0), key="aa", src="size")
        elif p:
            _board(sc, p, s, LIDAR_TURN if made and p.category == "lidar" else None)
        else:
            _plain(sc, s)
    li = next((s for s in solids if known.get(s.part_id) and known[s.part_id].category == "lidar"), None)
    if li and romi and not made:
        low = li.pos[2] - li.size[2] / 2
        at = [(li.pos[0] + x * 21.5, li.pos[1] + y * 21.5, 35.0) for x in (1, -1) for y in (1, -1)]
        sc.add("wiring", "Standoffs", Pen().put(e.standoffs([(0, 0, 0)], low - 35.0), at), (0, 0, 0), mid=(low + 35) / 2)
    enc = next((p for i in b.bom if (p := known.get(i.part_id) or default_db().parts.get(i.part_id)) and p.category == "encoder"), None)
    if romi and enc:
        for side in (1, -1):
            pen = None if sc.has(enc.id) else parts.romi_encoder(enc)
            sc.add(
                enc.id,
                "Encoder",
                pen,
                (0, side * 33.4, ch.s.effective_radius_mm + ground.ROMI_AXIS - 1.0),
                (90, 0 if side > 0 else 180, 0),
                key=enc.id,
                src="drawing",
            )
            sc.add(
                enc.id,
                "Magnet",
                None if sc.has("magnet") else Pen().cyl(9.8, 1.8, "black", b=0.2),
                (0, side * 31.6, ch.s.effective_radius_mm + ground.ROMI_AXIS),
                (90 * side, 0, 0),
                key="magnet",
                src="photos",
            )
    _rover_wires(sc, b, solids, known, made)


LIDAR_TURN = 180.0  # on the carrier board its plug is on the right
RENAME = {"VIN": "VMOT", "VCC and STBY / nSLEEP": "VCC", "5V": "VOUT", "AO1, AO2": "AO1", "BO1, BO2": "BO1"}


def _rover_wires(sc: Scene, b: VerifiedBuild, solids: list[Solid], known: dict[str, Part], made: mk.Made | None) -> None:
    """One wire for every line of the wiring list that ends on a pin whose place we know."""
    where = {s.part_id: s for s in solids}
    spots: dict[tuple[str, str], list[float]] = {}
    enc = next((n.from_part for n in b.nets if n.net.startswith("ENC_")), None)
    lidar = next((s for s in solids if known.get(s.part_id) and known[s.part_id].category == "lidar"), None)
    cells = next((s.part_id for s in solids if s.label == "AA cell"), None)
    p, z_enc = Pen(), 44.4
    for side, s in ((1, "L"), (-1, "R")):
        for i, n in enumerate(("M1", "M2", "VCC", "A", "B", "GND")):
            spots[enc or "", f"{s}/{n}"] = [side * (-6.35 + 2.54 * i), side * 30.6, z_enc]
    if lidar:
        low = lidar.pos[2] - lidar.size[2] / 2
        turn = lidar.yaw_deg + (LIDAR_TURN if made else 0)
        for i, n in enumerate(("VCC", "TX", "RX", "GND")):
            x, y = turned((i - 2) * 2.5, 28.6, turn)
            spots[lidar.part_id, n] = [lidar.pos[0] + x, lidar.pos[1] + y, low + 6.0]
    if made and made.board:
        _carrier_wires(p, made, spots, enc or "", lidar)
        sc.add("wiring", "Cables", p, (0, 0, 0), mid=48)
        return
    turns = {pid: (s.yaw_deg - (90.0 if pid in parts.LOOKS and abs(s.size[0] - parts.LOOKS[pid][2][0]) > 0.3 else 0.0)) for pid, s in where.items()}

    def pin(pid: str, name: str) -> list[float] | None:
        q = known.get(pid)
        if pid == cells:
            return [-40.0, -48.0 if name.endswith("+") else -44.0, 35.0]
        if (pid, name) in spots:
            return spots[pid, name]
        if not (q and q.pinout and pid in where):
            return None
        s = where[pid]
        want = name if q.category != "driver" and name != "5V" else RENAME.get(name, name)
        for n, x, y in q.pinout.pins:
            if n == want:
                u, v = turned(x, y, turns[pid])
                return [s.pos[0] + u, s.pos[1] + v, s.pos[2] - s.size[2] / 2 + 1.2]
        return None

    k = 0
    for n in b.nets:
        a_pin, c_pin = n.from_pin, n.to_pin
        if n.kind == "motor":  # both wires of a motor, to the encoder board it is soldered to
            side = "L" if "left" in n.to_pin else "R"
            for i, m in ((1, "red"), (2, "black")):
                a = pin(n.from_part, f"{'A' if side == 'L' else 'B'}O{i}")
                c = spots.get((enc or "", f"{side}/M{i}"))
                if a and c:
                    p.tube(_arch(a, c, 9 + i), 1.2, m)
            continue
        if n.net.startswith("ENC_"):
            a_pin = f"{n.net[4]}/{n.net[5]}"
        ends = [(a_pin, c_pin)] if n.to_part != enc else [(a_pin, f"{s}/{c_pin}") for s in "LR"]
        for u, v in ends:
            a, c = pin(n.from_part, u), pin(n.to_part, v)
            if a and c:
                colour = {"power": "red", "ground": "black"}.get(n.kind, wires.SIGNALS[k % 5])
                p.tube(_arch(a, c, 7 + (k * 5) % 9), 1.7 if n.net == "VBAT" else 1.0, colour)
                k += 1
    if p.shapes:
        sc.add("wiring", "Jumper wires", p, (0, 0, 0), mid=50)


def _arch(a: list[float], c: list[float], up: float) -> list[list[float]]:
    """A loose jumper: up from one pin, over, and down on the other."""
    up = min(up, 2.0 + 0.45 * sqrt((a[0] - c[0]) ** 2 + (a[1] - c[1]) ** 2))
    top = max(a[2], c[2]) + up * 0.8
    f = [[a[i] + (c[i] - a[i]) * t for i in (0, 1)] for t in (0.12, 0.5, 0.88)]
    return wires.curve([a, [*f[0], a[2] + (top - a[2]) * 0.8], [*f[1], top], [*f[2], c[2] + (top - c[2]) * 0.8], c], 3.0)


def _carrier_wires(p: Pen, made: mk.Made, spots: dict, enc: str, lidar: Solid | None) -> None:
    board = made.board
    assert board
    for c in board.comps:
        if c.ref not in ("J1", "J2", "J3", "J4"):
            continue
        names = [x.label for x in c.pads]
        ends = []
        for x in c.pads:
            q = turned(*_up(c.turn(x.x, x.y)), made.yaw)
            ends.append([made.at[0] + q[0], made.at[1] + q[1], made.at[2] + (11.5 if c.ref != "J4" else 3.6)])
        if c.ref == "J4":
            for q, m, y in zip(ends, ("red", "black"), (6.0, 3.0), strict=True):
                p.tube(
                    wires.curve(
                        [
                            [q[0] - 2.4, q[1], q[2]],
                            [q[0] - 7, q[1], q[2] - 1.5],
                            [q[0] - 14, q[1] * 0.96, 38.5],
                            [2.0, q[1] * 0.85 + y - 4, 36.0],
                            [-2, q[1] * 0.8 + y - 4, 32],
                        ],
                        2.5,
                    ),
                    2.0,
                    m,
                )
            continue
        q, turn = turned(c.x, -c.y, made.yaw), made.yaw + c.rot
        p.put(e.xh_plug(len(names)), (made.at[0] + q[0], made.at[1] + q[1], made.at[2], 0, 0, turn))
        key = enc if c.ref != "J3" else (lidar.part_id if lidar else "")
        side = {"J1": "L/", "J2": "R/", "J3": ""}[c.ref]
        for a, n, m in zip(ends, names, wires.signal(names), strict=True):
            to = spots.get((key, side + n))
            if to:
                out = 7.0 if c.ref == "J3" else 0.0
                near = [to[0], to[1] + (out if to[1] > 0 else -out), to[2] + (1 if c.ref == "J3" else -5)]
                p.tube(wires.curve([a, [a[0], a[1], a[2] + 5], [(a[0] + near[0]) / 2, (a[1] + near[1]) / 2, max(a[2], near[2]) + 4], near, to], 2.5), 1.1, m)


# ------------------------------------------------------------------------- the arm


def _arm(sc: Scene, solids: list[Solid], known: dict[str, Part]) -> None:
    """The checks load the arm stretched out. It is drawn reaching, which is how you will see it."""
    arm, sv = next(p for p in known.values() if p.category == "arm"), next(p for p in known.values() if p.category == "servo")
    names = {"base": "Base", "shoulder": "Shoulder", "upper_arm": "Upper arm", "lower_arm": "Forearm", "wrist": "Wrist", "gripper": "Gripper", "jaw": "Jaw"}
    for i, (link, (at, turn)) in enumerate(ground.arm_links().items()):
        sc.add(arm.id, names[link], Pen().mesh(f"so101/{link}", "pla_white" if link != "jaw" else "pla_orange"), at, euler(turn), src="open")
        if link in ground.SERVOS:
            xyz, rot, mesh = ground.SERVOS[link]
            q = ground.arm_place(link, xyz, rot)
            sc.add(sv.id, f"Servo {i + 1}", None if sc.has(mesh) else Pen().mesh(f"so101/{mesh}", "satin"), q[:3], q[3:], key=mesh, src="open")
    for s in solids:
        p = known.get(s.part_id)
        if s.part_id == "payload":
            q = ground.arm_place("gripper", (ground.TIP[0], ground.TIP[1], ground.TIP[2] + 14))
            k = min(24.0, s.size[0])
            sc.add("payload", "Payload", Pen().box(k, k, k, "payload", (0, 0, -k / 2), b=1.0), q[:3], q[3:])
        elif p and p.category == "servo_bus":
            _board(sc, p, s)


# --------------------------------------------------------------------------- planes


def _plane(sc: Scene, solids: list[Solid], known: dict[str, Part], kinds: dict[str, Part]) -> None:
    af = kinds["airframe"]
    sc.add(af.id, af.name, air.ranger(af), (0, 0, 0), src="photos")
    for s in solids:
        p = known.get(s.part_id)
        if p is af or s.part_id == "wiring":
            continue
        if p and p.category == "battery":
            sc.add(p.id, s.label, air.pack(p), _low(s), _turn(s), src="size", mid=s.size[2] / 2)
        elif p:
            _board(sc, p, s)
        else:
            _plain(sc, s)


# --------------------------------------------------------------------------- systems


def _system(sc: Scene, b: VerifiedBuild, db: PartsDB) -> None:
    """The printed case as it will come off the printer, everything in its place, and a cable to every part."""
    from .. import case as box
    from ..functions import known
    from ..vehicles.system import again

    db = known(db, b.spec)
    pl, c = again(b.spec, b.key, db)
    height = c.outer[2]
    rest = -0.45 * height  # taken apart, the boards rise out of the case, and what is beside it stays on the table
    for id, label, ops in (("case", "Case", box.body(c)), ("lid", "Lid", box.lid(c))):
        v, f = box.mesh(ops)
        pen = Pen()
        if id == "lid":  # the file is upside down for printing
            v = [(x, -y, height - z) for x, y, z in v]
        pen.shapes.append({"k": "tri", "m": "pla_white", "v": [round(q, 2) for p in v for q in p], "f": [i for t in f for i in t]})
        sc.add(id, label, pen, (0, 0, 0), src="made", mid=rest if id == "case" else height)
    spots: dict[str, list[Solid]] = {}
    for s in b.solids:
        if s.part_id in ("case", "lid"):
            continue
        spots.setdefault(s.part_id, []).append(s)
        p = db.parts.get(s.part_id)
        pen = _bracket(db[s.part_id[6:]]) if s.part_id.startswith("mount_") else gear.draw(p) if p else None
        if pen is None:
            _plain(sc, s)
            continue
        src = "" if s.part_id.startswith("own_") else "made" if s.part_id.startswith("mount_") else "size"
        sc.add(s.part_id, s.label, None if sc.has(s.part_id) else pen, _low(s), _turn(s), key=s.part_id, src=src,
               mid=rest if s.pos[0] > c.outer[0] / 2 else s.size[2] / 2)
    _cables(sc, c, pl, spots)


def _bracket(p: Part) -> Pen:
    from .. import case, mount

    v, f = case.mesh(mount.stands(p.s.mount))
    (lx, ly), (hx, hy) = ([pick(q[k] for q in v) for k in (0, 1)] for pick in (min, max))
    pen = Pen()
    pen.shapes.append({"k": "tri", "m": "pla_white", "v": [round(c, 2) for x, y, z in v for c in (x - (lx + hx) / 2, y - (ly + hy) / 2, z)],
                       "f": [i for t in f for i in t]})  # fmt: skip
    return pen


COLOR_OF = {"power": "red", "ground": "black", "signal": "yellow", "motor": "white"}


def _cables(sc: Scene, c: Any, pl: Any, spots: dict[str, list[Solid]]) -> None:
    """One bundle per pair of parts, with as many wires as the list has, kept under the lid and out through the slots."""
    from ..vehicles.system import groups

    bundles: dict[tuple[int, int], list[str]] = {}
    where = [s for ss in spots.values() for s in ss]
    turn: dict[str, int] = {}
    for key, nets in groups(pl, default_db_of(pl)).items():
        unit = next((u for u in pl.units if u.id == key), None)
        for n in nets:
            ends = []
            for id in (n.from_part, n.to_part):
                ss = spots.get(id, [])
                k = (unit.n - 1) if unit and unit.part.id == id else turn.get(f"{key}/{id}", 0)
                ends.append(where.index(ss[min(k, len(ss) - 1)]) if ss else -1)
            if -1 not in ends and ends[0] != ends[1]:
                a, z = ends
                bundles.setdefault((min(a, z), max(a, z)), []).append(COLOR_OF.get(n.kind, "yellow"))
    x, y, _ = c.inner
    wall = x / 2
    slot = 0
    outside = sorted({i for k in bundles for i in k if where[i].pos[0] > wall}, key=lambda i: where[i].pos[1])
    n = max(1, min(len(outside), max(1, int((y - 2 * 8) // 8))))
    exits = {i: ((min(k, n - 1) - (n - 1) / 2) * 8) for k, i in enumerate(outside)}
    pen = Pen()
    for (i, j), colours in bundles.items():
        a, z = where[i], where[j]
        if a.pos[0] > z.pos[0]:
            i, j, a, z = j, i, z, a
        slot += 1
        colours = (sorted(set(colours), key=["red", "black", "yellow", "white"].index) + ["green", "blue", "orange"])[: max(2, min(4, len(colours)))]
        start, end = _edge(a, z.pos), _edge(z, a.pos)
        high = min(c.outer[2] - box_lid() - 3.5, max(start[2], end[2] if j not in exits else 0) + 4 + slot % 3)
        if j in exits:
            ex = exits[j]
            points = [start, [(start[0] + wall) / 2, (start[1] + ex) / 2, high], [wall - 2, ex, c.outer[2] - 5], [wall + 5, ex, c.outer[2] - 5.4],
                      [wall + 14, (ex + end[1]) / 2, 4], [end[0] - 3, end[1], max(1.4, end[2])], end]  # fmt: skip
        else:
            points = [start, [start[0] * 0.75 + end[0] * 0.25, start[1] * 0.75 + end[1] * 0.25, high], [start[0] * 0.25 + end[0] * 0.75,
                start[1] * 0.25 + end[1] * 0.75, high], end]
        wires.twisted(pen, points, 1.0, colours, 18.0)
    if pen.shapes:
        sc.add("wiring", "Wires", pen, (0, 0, 0), mid=-0.45 * c.outer[2])


def box_lid() -> float:
    from ..case import LID

    return LID


def default_db_of(pl: Any) -> PartsDB:
    from ..functions import known

    return known(default_db(), pl.spec)


def _edge(s: Solid, to: tuple[float, float, float]) -> list[float]:
    """A point just inside a part's edge, on the side that looks at the other one."""
    from ..mech import half_extents

    hx, hy, hz = half_extents(s)
    dx, dy = to[0] - s.pos[0], to[1] - s.pos[1]
    k = min(hx / abs(dx) if dx else 9e9, hy / abs(dy) if dy else 9e9, 1)
    return [s.pos[0] + dx * k * 0.86, s.pos[1] + dy * k * 0.86, s.pos[2] - hz + min(2 * hz, 2.2)]
