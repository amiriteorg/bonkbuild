"""The board that replaces the loose wires. Modules and plugs sit on it, copper joins them, KiCad judges it.

What connects to what comes from the build's own wiring list; this file only decides where things sit. After routing, the
copper is compared with that list pin by pin (`missing_links`), and KiCad checks the rest: electrical rules on the
schematic, design rules on the layout, and that the two agree.

Coordinates are KiCad's: mm, x right, y down, origin in the middle of the board.
"""

from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass, field
from math import cos, hypot, pi, radians, sin

import numpy as np

from ..db import PartsDB
from ..schemas import Part, VerifiedBuild

CLEARANCE = 0.2  # mm, copper to copper. Every cheap board house does 0.127
EDGE = 0.4  # mm, copper to board edge
VIA_D, VIA_DRILL = 0.6, 0.3
SIGNAL_W = 0.25
TEMP_RISE = 20  # °C allowed in power traces


@dataclass
class Pad:
    name: str
    x: float
    y: float
    w: float
    h: float
    drill: float = 0  # 0: surface pad on the front
    net: str = ""
    label: str = ""  # the pin's own name
    does: str = ""  # for KiCad's rules, where it can't be told from the part


@dataclass
class Comp:
    ref: str
    value: str
    x: float
    y: float
    rot: int  # degrees, counter-clockwise as KiCad shows it, multiples of 90
    pads: list[Pad]
    body: tuple[float, float, float]  # l, w, h as seen on screen before turning, for the 3D model and the courtyard
    part: Part | None = None
    footprint: str = ""
    body_at: tuple[float, float] = (0, 0)
    z: float = 0  # underside above the board
    buy: str = ""  # what to order when it isn't in the parts list

    def turn(self, x: float, y: float) -> tuple[float, float]:
        t = radians(self.rot)
        return self.x + x * cos(t) + y * sin(t), self.y - x * sin(t) + y * cos(t)

    def size(self, w: float, h: float) -> tuple[float, float]:
        return (h, w) if self.rot % 180 else (w, h)


@dataclass
class Board:
    name: str
    title: str
    outline: list[tuple[float, float]]
    corner: float
    holes: list[tuple[float, float, float]]  # x, y, diameter
    head_mm: float  # diameter kept clear for the screw head
    comps: list[Comp]
    amps: dict[str, float]  # net -> design current
    thickness: float = 1.6
    mask: str = "Black"  # solder mask colour, as board houses name them
    notes: list[str] = field(default_factory=list)
    taped: list[tuple[Part, tuple[float, float, float]]] = field(default_factory=list)  # on foam above the board: part, its middle, y up
    tracks: list[tuple[str, int, float, float, float, float, float]] = field(default_factory=list)  # net, layer, w, x0, y0, x1, y1
    vias: list[tuple[str, float, float]] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def pads(self) -> list[tuple[Comp, Pad, float, float, float, float]]:
        return [(c, p, *c.turn(p.x, p.y), *c.size(p.w, p.h)) for c in self.comps for p in c.pads]

    def nets(self) -> list[str]:
        return sorted({p.net for c in self.comps for p in c.pads if p.net})

    def width(self, net: str) -> float:
        return max(SIGNAL_W, round(trace_width(self.amps.get(net, 0)) * 20 + 0.49) / 20)


def trace_width(amps: float, oz: float = 1.0) -> float:
    """IPC-2221 for an outer layer: I = 0.048 dT^0.44 A^0.725, A in square mils."""
    return (amps / (0.048 * TEMP_RISE**0.44)) ** (1 / 0.725) / (1.378 * oz) * 0.0254 if amps > 0 else 0


# ----------------------------------------------------------------- what sits on boards


def module(ref: str, p: Part, x: float, y: float, rot: int, nets: dict[str, str], *, thickness: float = 1.0) -> Comp:
    """A bought module, drawn from the maker's own pin positions. Same-named pins (GND) all get the net."""
    assert p.pinout and p.dimensions_mm
    d, flat = p.pinout.drill_mm, not p.pinout.drill_mm
    pads = [
        Pad(str(i + 1), px + (0.4 if px > 0 else -0.4) * flat, -py, 3.0 if flat else 1.7, 1.5 if flat else 1.7, d, nets.get(name, ""), name)
        for i, (name, px, py) in enumerate(p.pinout.pins)
    ]
    xs, ys = [q[1] for q in p.pinout.pins], [q[2] for q in p.pinout.pins]
    l, w = p.dimensions_mm.l, p.dimensions_mm.w  # noqa: E741
    if (max(ys) - min(ys) > max(xs) - min(xs)) == (l > w):  # our parts list doesn't say which side is up on the drawing
        l, w = w, l  # noqa: E741
    return Comp(ref, p.name, x, y, rot, pads, (l, w, p.dimensions_mm.h), p, f"bonkbuild:{p.id}", z=p.pinout.raised_mm)


def sh(ref: str, x: float, y: float, rot: int, pins: list[tuple[str, str]], value: str) -> Comp:
    """JST SH, side entry. The plug goes in from +y before turning."""
    n = len(pins)
    pads = [Pad(str(i + 1), i - (n - 1) / 2, -2, 0.6, 1.55, 0, net, name) for i, (name, net) in enumerate(pins)]
    pads += [Pad("MP", s * ((n - 1) / 2 + 1.3), 1.875, 1.2, 1.8, 0, "GND", "MP") for s in (-1, 1)]
    return Comp(ref, value, x, y, rot, pads, (n + 2, 4.6, 2.95), footprint=f"bonkbuild:JST_SH_{n}_side", body_at=(0, 0.3), buy=f"JST SM{n:02}B-SRSS-TB")


def xh(ref: str, x: float, y: float, rot: int, pins: list[tuple[str, str]], value: str) -> Comp:
    n = len(pins)
    pads = [Pad(str(i + 1), (i - (n - 1) / 2) * 2.5, 0, 1.7, 1.95, 0.95, net, name) for i, (name, net) in enumerate(pins)]
    return Comp(ref, value, x, y, rot, pads, (2.5 * n + 2.4, 5.75, 7), footprint=f"bonkbuild:JST_XH_{n}", body_at=(0, 0.53), buy=f"JST B{n}B-XH-A")


def screw_terminal(ref: str, x: float, y: float, pins: list[tuple[str, str]], value: str) -> Comp:
    pads = [Pad(str(i + 1), (i - 0.5) * 5.08, 0, 2.6, 2.6, 1.3, net, name) for i, (name, net) in enumerate(pins)]
    return Comp(ref, value, x, y, 0, pads, (10.16, 9.8, 13), footprint="bonkbuild:Terminal_5.08_2", body_at=(0, -0.3),
                buy="Phoenix MKDS 1,5/2-5,08")  # fmt: skip


_CHIPS = {"0805": (0.95, 1.0, 1.45, (2.0, 1.25, 1.3)), "SMA": (2.0, 2.5, 1.8, (4.3, 2.6, 2.3)), "NANO2": (2.455, 1.96, 3.15, (6.1, 2.69, 2.69))}


def chip(ref: str, kind: str, x: float, y: float, rot: int, a: str, b: str, value: str, buy: str, names: tuple[str, str] = ("1", "2")) -> Comp:
    dx, w, h, body = _CHIPS[kind]
    return Comp(ref, value, x, y, rot, [Pad("1", -dx, 0, w, h, 0, a, names[0]), Pad("2", dx, 0, w, h, 0, b, names[1])], body,
                footprint=f"bonkbuild:{kind}", buy=buy)  # fmt: skip


def solder_pads(ref: str, x: float, y: float, rot: int, pins: list[tuple[str, str]], value: str) -> Comp:
    n = len(pins)
    pads = [Pad(str(i + 1), (i - (n - 1) / 2) * 2.0, 0, 1.4, 2.2, 0, net, name) for i, (name, net) in enumerate(pins)]
    return Comp(ref, value, x, y, rot, pads, (2 * n, 2.6, 0.1), footprint=f"bonkbuild:Pads_{n}", buy="-")


def test_point(ref: str, x: float, y: float, net: str) -> Comp:
    return Comp(ref, net, x, y, 0, [Pad("1", 0, 0, 1.5, 1.5, 0, net, net)], (1.5, 1.5, 0.1), footprint="bonkbuild:TestPoint", buy="-")


# --------------------------------------------------------------------------- the boards


def _pin(text: str) -> str:
    return text.split()[0] if text else ""


def design(b: VerifiedBuild, db: PartsDB) -> Board | None:
    """The wiring board for this build, or None when there is nothing to join or a pin drawing is missing."""
    parts = {x.category: db[x.part_id] for x in b.bom if not x.shared}
    if b.vehicle_type == "multirotor" and "platform" not in parts:
        return _drone_board(b, parts)
    if b.vehicle_type == "rover":
        return _rover_board(b, parts)
    return None


def _drone_board(b: VerifiedBuild, parts: dict[str, Part]) -> Board | None:
    """A 40 mm square on the flight controller's own four screws: radio, compass, receiver pads and two plugs."""
    fc, radio, comp, rx = parts["fc"], parts.get("radio"), parts.get("compass"), parts.get("receiver")
    if not (fc.plugs and radio and radio.pinout and comp and comp.pinout):
        return None
    ports = b.electrical_audit["uart_map"]
    num = {pid: port.removeprefix("SERIAL") for pid, port in ports.items()}
    names = {f"TX{num[radio.id]}", f"RX{num[radio.id]}"} | ({f"TX{num[rx.id]}", f"RX{num[rx.id]}"} if rx else set())
    serial = next((p for p in fc.plugs if names <= set(p.pins)), None)
    i2c = next((p for p in fc.plugs if {"SDA", "SCL"} <= set(p.pins)), None)
    if not (serial and i2c):
        return None
    used = names | {"SDA", "SCL", "5V", "GND"}
    r = num[radio.id]
    u1 = {"5V": "5V", "GND": "GND", "3V3": "3V3", _pin(radio.s.pins["tx"]): f"RX{r}", _pin(radio.s.pins["rx"]): f"TX{r}"}
    u2 = {"VIN": "3V3", "GND": "GND", "SDA": "SDA", "SCL": "SCL"}
    comps = [
        module("U1", radio, 0, 9.5, 180, u1),
        sh("J1", 5.2, -16.4, 180, [(p, p if p in used else "") for p in serial.pins], f"to {serial.name}"),
        sh("J2", -5.2, -16.4, 180, [(p, p if p in used else "") for p in i2c.pins], f"to {i2c.name}"),
        chip("C1", "0805", 13.6, 6.5, 90, "5V", "GND", "10 µF 10 V", "Murata GRM21BR61A106KE19"),
    ]
    taped = []
    notes = ["Goes on the flight controller's own screws, on M2 nylon spacers that keep it 2.5 mm clear of the tallest part below.",
             "Needs two straight 6-contact SH cables: contact 1 to contact 1. Check them with a meter before power goes on."]  # fmt: skip
    size = comp.dimensions_mm
    if size and min(size.l, size.w) <= 11:  # fits flat between the screws
        comps.insert(1, module("U2", comp, 0, -5.6, 90, u2))
    elif size:
        comps.append(solder_pads("J4", 16.4, -4.0, 90, [(pin, net) for pin, net in u2.items()], comp.name.split()[0]))
        taped.append((comp, (0, 10.3, 3.5 + size.h / 2)))
        notes.append(f"The {comp.name} sits on 3 mm foam tape above the two plugs, four short wires to J4. Solder them before the canopy goes on.")
    if rx:
        n = num[rx.id]
        comps.append(solder_pads("J3", -16.6, 2.5, 90, [("5V", "5V"), ("GND", "GND"), ("TX", f"RX{n}"), ("RX", f"TX{n}")], rx.name.split()[0]))
    h = fc.s.mount_mm / 2
    peak = b.electrical_audit["rails_peak_ma"].get(f"{fc.id}:5V", 500) / 1000
    return Board(
        "gear_board", f"Gear board for {fc.name.removesuffix(' flight controller')}", [(-20, -20), (20, -20), (20, 20), (-20, 20)], 5,
        [(sx * h, sy * h, 2.2) for sx in (-1, 1) for sy in (-1, 1)], 3.8, comps, {"5V": max(peak, 0.5), "3V3": 0.3}, thickness=0.8,
        notes=notes, taped=taped,
    )  # fmt: skip


def _rover_board(b: VerifiedBuild, parts: dict[str, Part]) -> Board | None:
    """Sits on the front deck of the Romi: sockets for controller, driver and regulator, one plug per side and for the lidar."""
    ch, mcu, dr, reg, enc, lidar = (parts.get(k) for k in ("chassis", "mcu", "driver", "regulator", "encoder", "lidar"))
    if ch is None or ch.id != "pololu_romi_chassis" or not (enc and lidar and lidar.plugs):
        return None
    if not all(p and p.pinout for p in (mcu, dr, reg, enc)):
        return None
    pins = b.electrical_audit["pins"]
    gp: dict[str, str] = {gpio: sig for sig, gpio in pins.items()}
    u1 = gp | {"GND": "GND", "3V3": "3V3", "VSYS": "VSYS"}
    ctrl = {k.removeprefix("MOTOR_"): k for k in pins if k.startswith("MOTOR_")}
    u2 = ctrl | {"GND": "GND", "VCC": "3V3", "STBY": "3V3", "VMOT": "VBAT", "AO1": "L_M1", "AO2": "L_M2", "BO1": "R_M1", "BO2": "R_M2"}
    u3 = {"VIN": "VBAT", "GND": "GND", "VOUT": "5V"}

    def side(s: str) -> list[tuple[str, str]]:
        own = {"M1": f"{s}_M1", "M2": f"{s}_M2", "VCC": "5V", "A": f"ENC_{s}A", "B": f"ENC_{s}B", "GND": "GND"}
        return [(n, own[n]) for n, *_ in enc.pinout.pins]  # type: ignore[union-attr]

    cable = {"VCC": "5V", "GND": "GND", "TX": "LIDAR_RX", "RX": "LIDAR_TX"}
    comps = [
        module("U1", mcu, 0, -11.4, 270, u1),
        module("U2", dr, 14.5, 11.3, 0, u2),
        module("U3", reg, -5.2, 12.6, 180, u3),
        xh("J1", -41.6, 6.8, 270, side("L"), "left motor and encoder"),
        xh("J2", 41.6, 6.8, 90, side("R"), "right motor and encoder"),
        xh("J3", 27.3, 13.2, 90, [(n or "-", cable.get(n, "")) for n in lidar.plugs[0].pins], "lidar"),
        screw_terminal("J4", -31.5, 17.0, [("+", "VBAT_IN"), ("-", "GND")], "battery"),
        screw_terminal("J5", -20.5, 17.0, [("in", "VBAT_F"), ("out", "VBAT")], "power switch"),
        chip("F1", "NANO2", -29.5, 7.6, 0, "VBAT_IN", "VBAT_F", "4 A fast fuse", "Littelfuse 0451004.MRL"),
        chip("D1", "SMA", 34.6, -14.0, 90, "VSYS", "5V", "B5819W or SS14, 1 A Schottky", "SS14", ("K", "A")),
        *(chip(f"R{i + 1}", "0805", 34.6, 3.5 + 3.4 * i, 0, f"ENC_{s}", "3V3", "10 kΩ", "Yageo RC0805FR-0710KL")
          for i, s in enumerate(("LA", "LB", "RA", "RB"))),
        test_point("TP1", -36.0, -5.0, "5V"), test_point("TP2", -32.5, -5.0, "3V3"), test_point("TP3", -29.0, -5.0, "GND"),
    ]  # fmt: skip
    if dr.id != "pololu_tb6612":
        return None  # the DRV8833 carrier names its pins differently and hasn't been drawn yet
    p = b.physics
    motor = max(1.25, p["drive_a"] / 2)
    # Chassis y -45.75 (forward is minus) is this board's middle; the holes are the chassis's own 3.2 mm ones.
    return Board(
        "carrier_board", f"Carrier board for {ch.name.removesuffix(' kit')}",
        [(-42, -22.25), (42, -22.25), (56, -4.25), (56, 22.25), (-56, 22.25), (-56, -4.25)], 2,
        [(sx * x, y, 3.2) for sx in (-1, 1) for x, y in ((50.48, 16.5), (46.15, -6.0))], 6.0, comps,
        {"VBAT_IN": 4, "VBAT_F": 4, "VBAT": 4, "5V": 1.5, "VSYS": 0.5, "3V3": 0.3, "L_M1": motor, "L_M2": motor, "R_M1": motor, "R_M2": motor},
        notes=["Stands on the Romi's front deck on four 10 mm M3 spacers.",
               "Set the modules in 2.54 mm sockets, so one can be swapped and the rails can be measured with none fitted.",
               "The red lidar wire goes to the contact marked VCC. Slamtec's plug has five contacts and uses four."],
    )  # fmt: skip


# ---------------------------------------------------------------------------- routing


def _polygon(b: Board) -> list[tuple[float, float]]:
    """The outline with its corners rounded, as points."""
    pts, n = [], len(b.outline)
    for i in range(n):
        p, a, c = b.outline[i], b.outline[i - 1], b.outline[(i + 1) % n]
        ua = [(a[k] - p[k]) / hypot(a[0] - p[0], a[1] - p[1]) for k in (0, 1)]
        uc = [(c[k] - p[k]) / hypot(c[0] - p[0], c[1] - p[1]) for k in (0, 1)]
        half = np.arccos(np.clip(ua[0] * uc[0] + ua[1] * uc[1], -1, 1)) / 2
        r, mid = b.corner * np.tan(half), [(ua[k] + uc[k]) for k in (0, 1)]
        k_mid = b.corner / np.cos(half) / hypot(*mid)
        c0 = [p[k] + mid[k] * k_mid for k in (0, 1)]
        a0 = np.arctan2(p[1] + ua[1] * b.corner - c0[1], p[0] + ua[0] * b.corner - c0[0])
        a1 = np.arctan2(p[1] + uc[1] * b.corner - c0[1], p[0] + uc[0] * b.corner - c0[0])
        sweep = (a1 - a0 + np.pi) % (2 * np.pi) - np.pi
        pts += [(float(c0[0] + r * np.cos(a0 + sweep * t)), float(c0[1] + r * np.sin(a0 + sweep * t))) for t in np.linspace(0, 1, 13)]
    return pts


class _Grid:
    def __init__(self, b: Board, step: float) -> None:
        xs, ys = [p[0] for p in b.outline], [p[1] for p in b.outline]
        self.b, self.step = b, step
        self.x0, self.y0 = min(xs), min(ys)
        self.nx, self.ny = round((max(xs) - self.x0) / step) + 1, round((max(ys) - self.y0) / step) + 1
        self.X, self.Y = np.meshgrid(self.x0 + np.arange(self.nx) * step, self.y0 + np.arange(self.ny) * step, indexing="ij")
        poly = _polygon(b)
        self.edge = np.full(self.X.shape, 1e9)
        inside = np.zeros(self.X.shape, bool)
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1], strict=True):
            self.edge = np.minimum(self.edge, self._segment(x0, y0, x1, y1))
            if y0 != y1:
                hit = ((y0 > self.Y) != (y1 > self.Y)) & (self.X < (x1 - x0) * (self.Y - y0) / (y1 - y0) + x0)
                inside ^= hit
        self.edge[~inside] = -1
        for x, y, d in b.holes:
            self.edge = np.minimum(self.edge, np.hypot(self.X - x, self.Y - y) - max(d, b.head_mm) / 2)
        self.off_pads = np.ones(self.X.shape, bool)  # a hole in a soldered pad drinks the solder
        self.shapes: list[tuple[str, int, np.ndarray, tuple]] = []  # net, layer (2 = both), distance, box

    def _segment(self, x0, y0, x1, y1, X=None, Y=None):
        X, Y = (self.X, self.Y) if X is None else (X, Y)
        dx, dy = x1 - x0, y1 - y0
        t = np.clip(((X - x0) * dx + (Y - y0) * dy) / ((dx * dx + dy * dy) or 1), 0, 1)
        return np.hypot(X - x0 - t * dx, Y - y0 - t * dy)

    def _window(self, x0, y0, x1, y1, reach=4.0):
        i0, i1 = max(0, int((x0 - reach - self.x0) / self.step)), min(self.nx, int((x1 + reach - self.x0) / self.step) + 2)
        j0, j1 = max(0, int((y0 - reach - self.y0) / self.step)), min(self.ny, int((y1 + reach - self.y0) / self.step) + 2)
        return slice(i0, i1), slice(j0, j1)

    def pad(self, net: str, layer: int, x: float, y: float, w: float, h: float) -> None:
        s = self._window(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        qx, qy = np.abs(self.X[s] - x) - w / 2, np.abs(self.Y[s] - y) - h / 2
        d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)
        self.shapes.append((net, layer, d, s))
        if layer == 0:
            self.off_pads[s] &= d >= VIA_D / 2 + 0.05

    def track(self, net: str, layer: int, w: float, x0: float, y0: float, x1: float, y1: float) -> None:
        s = self._window(min(x0, x1) - w / 2, min(y0, y1) - w / 2, max(x0, x1) + w / 2, max(y0, y1) + w / 2)
        self.shapes.append((net, layer, self._segment(x0, y0, x1, y1, self.X[s], self.Y[s]) - w / 2, s))

    def free(self, net: str, w: float) -> np.ndarray:
        """[layer, i, j]: can the middle of a track this wide be here?"""
        need = w / 2 + CLEARANCE + 0.03  # room for a diagonal step to cut a corner between two grid points
        ok = np.stack([self.edge >= w / 2 + EDGE] * 2)
        for other, layer, d, s in self.shapes:
            if other != net or not net:
                for k in (0, 1) if layer == 2 else (layer,):
                    ok[k][s] &= d >= need
        return ok

    def cell(self, x: float, y: float) -> tuple[int, int]:
        return round((x - self.x0) / self.step), round((y - self.y0) / self.step)

    def at(self, i: int, j: int) -> tuple[float, float]:
        return round(self.x0 + i * self.step, 4), round(self.y0 + j * self.step, 4)


def route(b: Board, step: float = 0.2) -> Board:
    """Connect every net except GND, which the copper pour carries. Nets that get stuck move to the front and we start over."""
    pads = [(c, p, x, y, w, h) for c, p, x, y, w, h in b.pads()]
    todo = [n for n in b.nets() if n != "GND" and sum(p[1].net == n for p in pads) > 1]

    def span(n: str) -> float:
        q = [(x, y) for _, p, x, y, *_ in pads if p.net == n]
        return max(x for x, _ in q) - min(x for x, _ in q) + max(y for _, y in q) - min(y for _, y in q)

    order = sorted(todo, key=lambda n: (-b.width(n), span(n)))
    best: tuple[int, list, list, list] | None = None
    for _ in range(12):
        g = _Grid(b, step)
        for c, p, x, y, w, h in pads:
            g.pad(p.net or f"nc:{c.ref}:{p.name}", 2 if p.drill else 0, x, y, w, h)
        tracks, vias, failed = [], [], []
        for net in order:
            if not _route_net(g, b, net, [(p, x, y) for _, p, x, y, *_ in pads if p.net == net], tracks, vias):
                failed.append(net)
        if best is None or len(failed) < best[0]:
            best = (len(failed), tracks, vias, failed)
        if not failed:
            break
        order = failed + [n for n in order if n not in failed]
    assert best
    b.tracks, b.vias, b.failed = best[1], best[2], best[3]
    _stitch(b, pads)
    return b


def _route_net(g: _Grid, b: Board, net: str, ends: list, tracks: list, vias: list) -> bool:
    w = b.width(net)
    # Fine pads can't take a wide track: neck down for a pad, never for the run.
    narrow = min([w] + [min(*c.size(p.w, p.h)) for c in b.comps for p in c.pads if p.net == net])
    joined = {0}
    while len(joined) < len(ends):
        done = False
        for width in dict.fromkeys((w, max(SIGNAL_W, min(w, narrow)))):
            ok, via_ok = g.free(net, width), None
            via_ok = g.free(net, VIA_D)
            via_ok = via_ok[0] & via_ok[1] & g.off_pads
            targets = {k: ends[k] for k in range(len(ends)) if k not in joined}
            start = [(l, *g.cell(ends[k][1], ends[k][2])) for k in joined for l in ((0, 1) if ends[k][0].drill else (0,))]  # noqa: E741
            for n2, layer, _, x0, y0, x1, y1 in tracks:
                if n2 == net:
                    start += [(layer, *g.cell(x0, y0)), (layer, *g.cell(x1, y1))]
            goal = {(l, *g.cell(x, y)): k for k, (p, x, y) in targets.items() for l in ((0, 1) if p.drill else (0,))}  # noqa: E741
            path = _search(ok, via_ok, start, goal, g.step)
            if path:
                k = goal[path[-1]]
                _commit(g, net, width, path, tracks, vias, ends, k)
                joined.add(k)
                done = True
                break
        if not done:
            return False
    return True


_MOVES = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0), (1, 1, 1.4143), (1, -1, 1.4143), (-1, 1, 1.4143), (-1, -1, 1.4143)]


def _search(ok: np.ndarray, via_ok: np.ndarray, start: list, goal: dict, step: float) -> list | None:
    via_cost = 2.5 / step
    gx = [c[1] for c in goal]
    gy = [c[2] for c in goal]
    box = (min(gx), max(gx), min(gy), max(gy))
    nx, ny = via_ok.shape

    def h(i: int, j: int) -> float:
        dx, dy = max(box[0] - i, 0, i - box[1]), max(box[2] - j, 0, j - box[3])
        return max(dx, dy) + 0.4143 * min(dx, dy)

    cost, came, heap = {}, {}, []
    for s in start:
        cost[s] = 0.0
        heapq.heappush(heap, (h(s[1], s[2]), s))
    seen = set()
    while heap:
        _, c = heapq.heappop(heap)
        if c in seen:
            continue
        seen.add(c)
        if c in goal:
            path = [c]
            while c in came:
                c = came[c]
                path.append(c)
            return path[::-1]
        l, i, j = c  # noqa: E741
        for dx, dy, k in _MOVES:
            a, q = i + dx, j + dy
            n = (l, a, q)
            if 0 <= a < nx and 0 <= q < ny and (ok[l, a, q] or n in goal) and cost[c] + k < cost.get(n, 1e18):
                cost[n], came[n] = cost[c] + k, c
                heapq.heappush(heap, (cost[n] + h(a, q), n))
        n = (1 - l, i, j)
        if via_ok[i, j] and cost[c] + via_cost < cost.get(n, 1e18):
            cost[n], came[n] = cost[c] + via_cost, c
            heapq.heappush(heap, (cost[n] + h(i, j), n))
    return None


def _commit(g: _Grid, net: str, w: float, path: list, tracks: list, vias: list, ends: list, k: int) -> None:
    pts = [(l, *g.at(i, j)) for l, i, j in path]  # noqa: E741
    # Pads rarely sit on the grid: finish each end on the pad's exact middle.
    for at, idx in ((0, 0), (-1, -1)):
        near = min(ends, key=lambda e: hypot(e[1] - pts[at][1], e[2] - pts[at][2]))
        if hypot(near[1] - pts[at][1], near[2] - pts[at][2]) < g.step:
            pts.insert(0 if idx == 0 else len(pts), (pts[at][0], round(near[1], 4), round(near[2], 4)))
    i = 0
    while i < len(pts) - 1:
        a, c = pts[i], pts[i + 1]
        if a[0] != c[0]:
            vias.append((net, a[1], a[2]))
            g.pad(net, 2, a[1], a[2], VIA_D, VIA_D)
            i += 1
            continue
        j = i + 1  # merge steps that keep going the same way
        while j + 1 < len(pts) and pts[j + 1][0] == a[0] and abs(
            (pts[j + 1][1] - pts[j][1]) * (c[2] - a[2]) - (pts[j + 1][2] - pts[j][2]) * (c[1] - a[1])) < 1e-6 and (
            (pts[j + 1][1] - pts[j][1]) * (c[1] - a[1]) + (pts[j + 1][2] - pts[j][2]) * (c[2] - a[2])) > 0:  # fmt: skip
            j += 1
        e = pts[j]
        if hypot(e[1] - a[1], e[2] - a[2]) > 1e-6:
            tracks.append((net, a[0], w, a[1], a[2], e[1], e[2]))
            g.track(net, a[0], w, a[1], a[2], e[1], e[2])
        i = j


def _stitch(b: Board, pads: list) -> None:
    """Ground vias: one beside every surface GND pad, then a loose grid, so both pours are one piece of copper."""
    g = _Grid(b, 0.2)
    for c, p, x, y, w, h in pads:
        g.pad(p.net or f"nc:{c.ref}:{p.name}", 2 if p.drill else 0, x, y, w, h)
    for t in b.tracks:
        g.track(*t)
    for net, x, y in b.vias:
        g.pad(net, 2, x, y, VIA_D, VIA_D)
    ok = g.free("GND", VIA_D + 0.1)
    ok = ok[0] & ok[1]
    ok &= g.off_pads
    drilled = [q for q in g.shapes if q[0] == "GND" and q[1] == 2]
    for *_, d, s in drilled:
        ok[s] &= d >= VIA_D / 2 + 0.05
    placed: list[tuple[float, float]] = []

    def put(x: float, y: float, reach: float, apart: float) -> None:
        near = np.hypot(g.X - x, g.Y - y)
        near[~ok] = 1e9
        for q in placed:
            near[np.hypot(g.X - q[0], g.Y - q[1]) < apart] = 1e9
        i, j = np.unravel_index(int(near.argmin()), near.shape)
        if near[i, j] <= reach:
            placed.append(g.at(int(i), int(j)))
            b.vias.append(("GND", *placed[-1]))

    for _, p, x, y, w, h in pads:
        if p.net == "GND" and not p.drill:
            put(x, y, max(w, h) / 2 + 1.5, 0.8)
    for x in np.arange(g.x0 + 3, -g.x0, 6.0):
        for y in np.arange(g.y0 + 3, float(g.Y.max()), 6.0):
            put(float(x), float(y), 2.0, 3.0)
    _one_ground(b, g, pads)


def _one_ground(b: Board, g: _Grid, pads: list) -> None:
    """Follow the ground copper from one pin through both pours. Vias on an island go; a pad on an island is a failure."""
    ok = g.free("GND", 0.1)  # the pour's thinnest neck is 0.2; less here makes up for free()'s margin and the coarse grid
    vias = [(g.cell(x, y), k) for k, (net, x, y) in enumerate(b.vias) if net == "GND"]
    holes = [(g.cell(x, y), None) for _, p, x, y, *_ in pads if p.net == "GND" and p.drill]
    through = {c for c, _ in vias + holes}
    flat = [(0, *g.cell(x, y)) for _, p, x, y, *_ in pads if p.net == "GND" and not p.drill]
    best: set = set()
    for start in [(k, *c) for c, _ in holes[:1] + vias for k in (0, 1)]:
        if start in best:
            continue
        seen, queue = {start}, deque([start])
        while queue:
            l, i, j = queue.popleft()  # noqa: E741
            near = [(l, i + dx, j + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))] + ([(1 - l, i, j)] if (i, j) in through else [])
            for n in near:
                if n not in seen and 0 <= n[1] < g.nx and 0 <= n[2] < g.ny and ok[n]:
                    seen.add(n)
                    queue.append(n)
        best = max(best, seen, key=len)
        if len(best) > ok.sum() / 2:
            break
    lost = {k for c, k in vias if (0, *c) not in best or (1, *c) not in best}
    b.vias = [v for k, v in enumerate(b.vias) if k not in lost]
    if any(c not in best for c in flat + [(0, *c) for c, _ in holes]):
        b.failed.append("GND")


# ------------------------------------------------------------- too close, measured a second way


def _apart(a: tuple, b: tuple) -> float:
    """Distance between two straight lines, each (x0, y0, x1, y1)."""

    def side(p: tuple, q: tuple, x: float, y: float) -> float:
        return (q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0])

    def point(x: float, y: float, s: tuple) -> float:
        dx, dy = s[2] - s[0], s[3] - s[1]
        t = min(1, max(0, ((x - s[0]) * dx + (y - s[1]) * dy) / ((dx * dx + dy * dy) or 1)))
        return hypot(x - s[0] - t * dx, y - s[1] - t * dy)

    if side(a[:2], a[2:], *b[:2]) * side(a[:2], a[2:], *b[2:]) < 0 and side(b[:2], b[2:], *a[:2]) * side(b[:2], b[2:], *a[2:]) < 0:
        return 0
    return min(point(*a[:2], b), point(*a[2:], b), point(*b[:2], a), point(*b[2:], a))


def too_close(b: Board) -> list[str]:
    """Copper of two nets nearer than the clearance, by plain geometry and not the router's grid. Works without KiCad."""
    items = [(net, layer, (x0, y0, x1, y1), w / 2, f"{net} track") for net, layer, w, x0, y0, x1, y1 in b.tracks]
    items += [(net, 2, (x, y, x, y), VIA_D / 2, f"{net} via") for net, x, y in b.vias]
    pads = [(p.net or f"nc:{c.ref}.{p.name}", 2 if p.drill else 0, x, y, w / 2, h / 2, f"{c.ref}.{p.label}") for c, p, x, y, w, h in b.pads()]
    out = []
    for i, (n1, l1, s1, r1, t1) in enumerate(items):
        for n2, l2, s2, r2, t2 in items[i + 1 :]:
            if n1 != n2 and (l1 == l2 or 2 in (l1, l2)) and (d := _apart(s1, s2) - r1 - r2) < CLEARANCE - 1e-3:
                out.append(f"{t1} and {t2} are {max(d, 0):.2f} mm apart")
        for n2, l2, x, y, hw, hh, t2 in pads:
            if n1 != n2 and (l1 == l2 or 2 in (l1, l2)):
                e = ((x - hw, y - hh, x + hw, y - hh), (x + hw, y - hh, x + hw, y + hh), (x + hw, y + hh, x - hw, y + hh), (x - hw, y + hh, x - hw, y - hh))
                inside = abs(s1[0] - x) < hw and abs(s1[1] - y) < hh
                if (d := 0 if inside else min(_apart(s1, q) for q in e) - r1) < CLEARANCE - 1e-3:
                    out.append(f"{t1} and {t2} are {max(d, 0):.2f} mm apart")
    return out


# -------------------------------------------------------------------- the wiring list again


PRINTED_AS = {"VCC": ("VIN", "5V"), "5V": ("VOUT",)}  # our word for a supply pin -> what the maker prints beside it


def missing_links(b: VerifiedBuild, board: Board, db: PartsDB) -> list[str]:
    """Every wire in the build between two things that touch this board must exist as copper. Returns the ones that don't."""
    on = {c.part.id: c for c in board.comps if c.part}
    parts = {x.category: x.part_id for x in b.bom}
    plugs: dict[tuple[str, str], str] = {}  # (part id, pin) -> net, for parts that arrive by cable
    fc = db.parts.get(parts.get("fc", ""))
    for c in board.comps:
        for p in c.pads:
            if not p.label or p.name == "MP":
                continue
            if c.ref in ("J1", "J2") and fc:
                plugs[fc.id, p.label] = p.net or plugs.get((fc.id, p.label), "")
            elif c.ref == "J3" and fc and "receiver" in parts:
                plugs[parts["receiver"], p.label] = p.net
            elif c.ref == "J4" and fc and board.taped:
                plugs[board.taped[0][0].id, p.label] = p.net
            elif c.ref in ("J1", "J2") and "encoder" in parts and p.label in ("A", "B"):
                plugs[parts["encoder"], ("L" if c.ref == "J1" else "R") + p.label] = p.net
            elif c.ref in ("J1", "J2") and "encoder" in parts:
                plugs[parts["encoder"], p.label] = p.net
            elif c.ref == "J3" and "lidar" in parts:
                plugs[parts["lidar"], p.label] = p.net

    def net(part: str, pin: str) -> str | None:
        name = _pin(pin)
        if fc and part == fc.id and pin.startswith("UART"):  # "UART6 RX" is the plug's "RX6"
            u, way = pin.split()
            name = way + u[4:]
        labels = {p.label: p.net for p in on[part].pads} if part in on else {k[1]: v for k, v in plugs.items() if k[0] == part}
        return next((labels[x] for x in (name, *PRINTED_AS.get(name, ())) if x in labels), None)

    bad = []
    for n in b.nets:
        if n.kind == "motor" or n.from_part == n.to_part:
            continue
        if n.kind in ("power", "ground") and n.net == "VBAT":
            continue
        a, c = net(n.from_part, n.from_pin), net(n.to_part, n.to_pin)
        known = [q in on or any(k[0] == q for k in plugs) for q in (n.from_part, n.to_part)]
        if all(known) and (not a or a != c) and not _through_diode(board, a, c) and not n.to_pin.startswith("VCC and"):
            bad.append(f"{n.net}: {n.from_part} {n.from_pin} to {n.to_part} {n.to_pin} ({a or 'nothing'} / {c or 'nothing'})")
    return bad


def _through_diode(board: Board, a: str | None, c: str | None) -> bool:
    return any(x.ref.startswith("D") and {p.net for p in x.pads} == {a, c} for x in board.comps)


def area_mm2(b: Board) -> float:
    p = _polygon(b)
    return abs(sum(q[0] * r[1] - r[0] * q[1] for q, r in zip(p, p[1:] + p[:1], strict=True)) / 2) - sum(pi * d * d / 4 for *_, d in b.holes)


def bare_mass_g(b: Board) -> float:
    """Glass-epoxy at 1.85 g/cm3 plus 35 µm of copper over about 80 % of both sides, plus the plugs."""
    a = area_mm2(b)
    return a * b.thickness * 1.85e-3 + a * 2 * 0.8 * 0.035 * 8.96e-3 + sum(PLUG_G.get(c.footprint.split(":")[1], 0.02) for c in b.comps if not c.part)


PLUG_G = {"JST_SH_6_side": 0.15, "JST_XH_5": 0.9, "JST_XH_6": 1.1, "Terminal_5.08_2": 3.0, "Pads_4": 0, "TestPoint": 0}
