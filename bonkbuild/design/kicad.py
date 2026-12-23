"""Writes a board as a KiCad project, then lets KiCad judge it and make the factory files.

The schematic and the layout are written from the same `Board`, so agreeing with each other proves little by itself. What
KiCad adds: electrical rules from the pin types (two outputs tied together, a supply nobody feeds), and design rules on the
real copper after its own pour (clearance, unconnected copper, holes, edges, courtyards).
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import uuid
import zipfile
from collections import Counter
from math import hypot
from pathlib import Path

from .board import CLEARANCE, EDGE, SIGNAL_W, VIA_D, VIA_DRILL, Board, Comp, Pad, _polygon

LIB = "bonkbuild"
FED = {"gear_board": ("5V", "GND"), "carrier_board": ("VBAT_IN", "VBAT", "VSYS", "GND")}  # nets fed through a plug, a fuse or a diode


def find() -> str | None:
    """KiCad's command line tool: $BONKBUILD_KICAD, the PATH, or the usual macOS place."""
    for c in (os.environ.get("BONKBUILD_KICAD"), shutil.which("kicad-cli"), "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"):
        if c and Path(c).is_file():
            return str(c)
    return None


def _id(*what: object) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "bonkbuild/" + "/".join(map(str, what))))


def _q(s: object) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _n(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") if abs(v) > 5e-5 else "0"


def _net(c: Comp, p: Pad) -> str:
    return p.net or f"unconnected-({c.ref}-{p.label}-Pad{p.name})"


def _fp_name(c: Comp) -> str:
    return c.footprint.split(":")[1]


def kind(c: Comp, p: Pad) -> str:
    """What this pin does, electrically, seen from the thing that is plugged or soldered in. KiCad's rule check works from this."""
    if p.does:
        return p.does
    n, cat = p.label, c.part.category if c.part else ""
    if c.ref[0] in "RCFD" or c.ref.startswith("TP") or p.name == "MP":
        return "passive"
    if cat == "regulator":
        return {"VOUT": "power_out", "VIN": "power_in", "GND": "power_in"}.get(n, "input")
    if cat in ("mcu", "radio"):
        if n in ("3V3",):
            return "power_out"
        if n in ("5V", "VSYS", "GND"):
            return "power_in"
        own = {k: v.split()[0] for k, v in (getattr(c.part.s, "pins", None) or {}).items() if v}  # type: ignore[union-attr]
        if n in (own.get("tx"), own.get("rx")):
            return "output" if n == own.get("tx") else "input"
        return "bidirectional" if n.startswith(("GP", "D")) else "passive"
    if n in ("VCC", "VIN", "VMOT") and not c.ref.startswith("J"):
        return "power_in"
    if n == "GND":
        return "power_in" if not c.ref.startswith("J") else "passive"
    if cat == "driver":
        return "output" if n[1:2] == "O" else "input"
    if cat == "compass":
        return {"SDA": "bidirectional", "SCL": "input"}.get(n, "passive")
    if c.ref.startswith("J"):  # the far end of the cable
        if re.fullmatch(r"TX\d*", n) or n in ("A", "B"):
            return "output"
        if re.fullmatch(r"RX\d*", n):
            return "input"
    return "passive"


# ------------------------------------------------------------------------------ footprints


def _box(c: Comp) -> tuple[float, float, float, float]:
    """Body and pads together, before turning."""
    (bx, by), (l, w, _) = c.body_at, c.body  # noqa: E741
    xs = [bx - l / 2, bx + l / 2] + [p.x + s * p.w / 2 for p in c.pads for s in (-1, 1)]
    ys = [by - w / 2, by + w / 2] + [p.y + s * p.h / 2 for p in c.pads for s in (-1, 1)]
    return min(xs), min(ys), max(xs), max(ys)


def _silk(c: Comp) -> list[tuple[float, float, float, float]]:
    """The body outline, broken where it would cross a pad."""
    (bx, by), (l, w, _) = c.body_at, c.body  # noqa: E741
    if c.buy == "-":
        return []
    x0, y0, x1, y1 = bx - l / 2 - 0.12, by - w / 2 - 0.12, bx + l / 2 + 0.12, by + w / 2 + 0.12
    out = []
    for ax, ay, ex, ey in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        n = max(2, round(hypot(ex - ax, ey - ay) / 0.1))
        pts = [(ax + (ex - ax) * i / n, ay + (ey - ay) * i / n) for i in range(n + 1)]
        free = [all(abs(x - p.x) > p.w / 2 + 0.25 or abs(y - p.y) > p.h / 2 + 0.25 for p in c.pads) for x, y in pts]
        i = 0
        while i <= n:
            j = i
            while j < n and free[i] and free[j + 1]:
                j += 1
            if free[i] and j - i >= 4:
                out.append((*pts[i], *pts[j]))
            i = j + 1
    return out


def _effects(size: float, more: str = "") -> str:
    return f"(effects (font (size {_n(size)} {_n(size)}) (thickness {_n(size * 0.15)})){more})"


def _prop(key: str, val: str, x: float = 0, y: float = 0, *, hide: bool = True, size: float = 1.27) -> str:
    return f"(property {_q(key)} {_q(val)} (at {_n(x)} {_n(y)} 0){' (hide yes)' if hide else ''} {_effects(size)})"


def _line(width: float, kind: str = "solid") -> str:
    return f"(stroke (width {_n(width)}) (type {kind}))"


def _sheet_url(c: Comp) -> str:
    return str(c.part.vendor_url) if c.part else ""


def _ref_y(c: Comp) -> float:
    """The reference sits where there is room: small parts beside the body, modules inside it."""
    x0, y0, x1, y1 = _box(c)
    return (y0 + y1) / 2 if min(x1 - x0, y1 - y0) > 6 and c.part else y0 - 0.75


def footprint(c: Comp, *, placed: tuple[float, float] | None = None, ids: dict[str, int] | None = None, path: str = "") -> str:
    """One footprint: as a library file, or placed on the board when `placed` gives the page position of the origin."""
    on = placed is not None
    turn = f" {c.rot}" if on and c.rot else ""
    x0, y0, x1, y1 = _box(c)
    ry = _ref_y(c)
    smd = not any(p.drill for p in c.pads)
    o = [f"(footprint {_q(c.footprint if on else _fp_name(c))}", *([] if on else ["(version 20241229) (generator bonkbuild)"]), '(layer "F.Cu")']
    if on:
        o.append(f"(uuid {_q(_id(c.ref))}) (at {_n(placed[0] + c.x)} {_n(placed[1] + c.y)}{turn})")  # type: ignore[index]
    o.append(f"(descr {_q((c.part.name if c.part else c.buy) if c.buy != '-' else 'Bare pads')})")
    for key, val, at, layer, hide in (("Reference", c.ref if on else "REF**", ry, "F.SilkS", c.ref.startswith("TP")),
                                      ("Value", c.value if on else _fp_name(c), (y0 + y1) / 2, "F.Fab", False)):  # fmt: skip
        o.append(f"(property {_q(key)} {_q(val)} (at {_n((x0 + x1) / 2)} {_n(at)}{turn}) (layer {_q(layer)}){' (hide yes)' if hide else ''} "
                 f"(uuid {_q(_id(c.ref if on else _fp_name(c), key))}) {_effects(0.8)})")  # fmt: skip
    if on:
        o.append(f'(property "Datasheet" {_q(_sheet_url(c))} (at 0 0) (layer "F.Fab") (hide yes) (uuid {_q(_id(c.ref, "Datasheet"))}) {_effects(0.8)})')
        o.append(f'(property "Buy" {_q(_buy(c))} (at 0 0) (layer "F.Fab") (hide yes) (uuid {_q(_id(c.ref, "Buy"))}) {_effects(0.8)})')
        o.append(f"(path {_q(path)})")
    o.append(f"(attr {'smd' if smd else 'through_hole'}{' exclude_from_pos_files exclude_from_bom' if c.buy == '-' else ''})")
    fid = c.ref if on else _fp_name(c)
    for i, (ax, ay, ex, ey) in enumerate(_silk(c)):
        o.append(f'(fp_line (start {_n(ax)} {_n(ay)}) (end {_n(ex)} {_n(ey)}) {_line(0.12)} (layer "F.SilkS") (uuid {_q(_id(fid, "s", i))}))')
    (bx, by), (l, w, _) = c.body_at, c.body  # noqa: E741
    for layer, wd, r in (("F.Fab", 0.1, (bx - l / 2, by - w / 2, bx + l / 2, by + w / 2)), ("F.CrtYd", 0.05, (x0 - 0.15, y0 - 0.15, x1 + 0.15, y1 + 0.15))):
        o.append(f"(fp_rect (start {_n(r[0])} {_n(r[1])}) (end {_n(r[2])} {_n(r[3])}) {_line(wd)} (fill no) "
                 f"(layer {_q(layer)}) (uuid {_q(_id(fid, layer))}))")  # fmt: skip
    for i, p in enumerate(c.pads):
        first = p.name == "1" and len(c.pads) > 2
        shape = "circle" if p.drill and p.w == p.h and not first else "oval" if p.drill and not first else "roundrect" if not p.drill else "rect"
        net, does = _net(c, p), kind(c, p) + ("" if p.net else "+no_connect")
        joined = f" (net {ids[net]} {_q(net)}) (pinfunction {_q(p.label)}) (pintype {_q(does)})" if on and ids else ""
        o.append(
            f"(pad {_q(p.name)} {'thru_hole' if p.drill else 'smd'} {shape} (at {_n(p.x)} {_n(p.y)}{turn}) (size {_n(p.w)} {_n(p.h)})"
            + (f' (drill {_n(p.drill)}) (layers "*.Cu" "*.Mask")' if p.drill else ' (layers "F.Cu" "F.Mask"' + ("" if c.buy == "-" else ' "F.Paste"') + ")")
            + (" (roundrect_rratio 0.2)" if shape == "roundrect" else "")
            + (" (zone_connect 2)" if not p.drill and min(p.w, p.h) < 0.8 else "")  # a thin leg heats fast enough without thermal spokes
            + f"{joined} (uuid {_q(_id(fid, 'pad', i))}))"
        )
    if c.body[2] > 0.2:
        o.append(f'(model "${{KIPRJMOD}}/{LIB}.3dshapes/{_fp_name(c)}.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
    return "\n  ".join(o) + "\n)"


def _buy(c: Comp) -> str:
    return "" if c.buy == "-" else c.part.id if c.part else c.buy


_LOOK = {"radio": (0.09, 0.09, 0.1), "compass": (0.05, 0.27, 0.16), "mcu": (0.05, 0.3, 0.17), "driver": (0.05, 0.27, 0.16), "regulator": (0.05, 0.27, 0.16)}


def model(c: Comp) -> str:
    """A plain block the size of the real thing, so pictures and the case around it have something true to show."""
    (bx, by), (l, w, h) = c.body_at, c.body  # noqa: E741

    def block(x: float, y: float, z: float, l: float, w: float, h: float, rgb: tuple) -> str:  # noqa: E741
        k = 1 / 2.54  # VRML in KiCad counts tenths of an inch
        look = f"appearance Appearance {{ material Material {{ diffuseColor {rgb[0]} {rgb[1]} {rgb[2]} specularColor 0.2 0.2 0.2 shininess 0.4 }} }}"
        box = f"geometry Box {{ size {l * k:.4f} {w * k:.4f} {h * k:.4f} }}"
        return f"Transform {{ translation {x * k:.4f} {-y * k:.4f} {(z + h / 2) * k:.4f} children Shape {{ {look} {box} }} }}\n"

    out = "#VRML V2.0 utf8\n"
    if not c.part:
        rgb = (0.92, 0.9, 0.84) if c.ref[0] == "J" and "Terminal" not in c.footprint else (0.1, 0.35, 0.2) if "Terminal" in c.footprint else (0.12, 0.12, 0.13)
        return out + block(bx, by, 0, l, w, h, rgb)
    t = 1.0 if c.part.category in ("radio", "mcu") else 1.6
    out += block(bx, by, c.z, l, w, t, _LOOK.get(c.part.category, (0.1, 0.1, 0.1)))
    high = max(h - t, 0.6)
    if c.part.category == "mcu":  # radio can, controller, USB socket on the short edge where pin 1 is
        out += block(bx, by - w / 2 + 2.6, c.z + t, 7.8, 5.6, high, (0.75, 0.76, 0.78)) + block(bx, by, c.z + t, 7, 7, 0.9, (0.1, 0.1, 0.1))
        out += block(bx, by + w / 2 - 6, c.z + t, 11, 9, min(high, 1.8), (0.75, 0.76, 0.78))
    elif c.part.category == "radio":
        out += block(bx, by - w / 2 + 2.6, c.z + t, 9, 7.3, high, (0.75, 0.76, 0.78)) + block(bx, by + 2.4, c.z + t, 12.5, 11, 1.6, (0.78, 0.78, 0.76))
    else:
        out += block(bx, by, c.z + t, l * 0.4, w * 0.35, high, (0.1, 0.1, 0.1))
    return out


# ----------------------------------------------------------------------------------- board


PAGE = (100.33, 80.01)  # where the middle of the board lands on KiCad's page


def _hole(d: float, head: float, ref: str = "REF**", at: tuple[float, float] | None = None) -> str:
    name, uid = f"Hole_{_n(d)}", (lambda k: f"(uuid {_q(_id('hole', ref, k))})")
    text = [f'(property "{k}" "{v}" (at 0 {y}) (layer "F.Fab") {uid(k)} {_effects(0.8)})' for k, v, y in (("Reference", ref, -2.5), ("Value", name, 2.5))]
    head_line = f'(footprint "{name}" (version 20241229) (generator bonkbuild) (layer "F.Cu")'
    if at:
        head_line = f'(footprint "{LIB}:{name}" (layer "F.Cu") {uid("")} (at {_n(at[0])} {_n(at[1])})'
    return " ".join([
        head_line, *text, "(attr board_only exclude_from_pos_files exclude_from_bom)",
        f'(fp_circle (center 0 0) (end {_n(head / 2)} 0) {_line(0.05)} (fill no) (layer "F.CrtYd") {uid("c")})',
        f'(pad "" np_thru_hole circle (at 0 0) (size {_n(d)} {_n(d)}) (drill {_n(d)}) (layers "*.Cu" "*.Mask")',
        f'(clearance {_n((head - d) / 2)}) {uid("p")}))',
    ])  # fmt: skip


def pcb(b: Board, title: str, rev: str) -> str:
    ox, oy = PAGE
    ink = "Black" if b.mask in ("White", "Yellow") else "White"
    names = [""] + sorted({_net(c, p) for c in b.comps for p in c.pads})
    ids = {n: i for i, n in enumerate(names)}
    o = [
        '(kicad_pcb (version 20241229) (generator "bonkbuild") (generator_version "9.0")',
        f'(general (thickness {b.thickness}) (legacy_teardrops no)) (paper "A4")',
        f"(title_block (title {_q(title)}) (rev {_q(rev)}))",
        '(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen") (1 "F.Mask" user) (3 "B.Mask" user) '
        '(13 "F.Paste" user) (15 "B.Paste" user) (17 "Dwgs.User" user "User.Drawings") (25 "Edge.Cuts" user) (27 "Margin" user) '
        '(31 "F.CrtYd" user "F.Courtyard") (29 "B.CrtYd" user "B.Courtyard") (35 "F.Fab" user) (33 "B.Fab" user))',
        f'(setup (stackup (layer "F.SilkS" (type "Top Silk Screen") (color "{ink}")) (layer "F.Paste" (type "Top Solder Paste")) '
        f'(layer "F.Mask" (type "Top Solder Mask") (color "{b.mask}") (thickness 0.01)) (layer "F.Cu" (type "copper") (thickness 0.035)) '
        f'(layer "dielectric 1" (type "core") (thickness {_n(b.thickness - 0.09)}) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02)) '
        f'(layer "B.Cu" (type "copper") (thickness 0.035)) (layer "B.Mask" (type "Bottom Solder Mask") (color "{b.mask}") (thickness 0.01)) '
        f'(layer "B.Paste" (type "Bottom Solder Paste")) (layer "B.SilkS" (type "Bottom Silk Screen") (color "{ink}")) (copper_finish "ENIG"))',
        "(pad_to_mask_clearance 0) (allow_soldermask_bridges_in_footprints no))",
    ]
    o += [f"(net {i} {_q(n)})" for n, i in ids.items()]
    o += [footprint(c, placed=(ox, oy), ids=ids, path="/" + _id("sym", c.ref)) for c in b.comps]
    for i, (x, y, d) in enumerate(b.holes):
        o.append(_hole(d, b.head_mm, f"H{i + 1}", (ox + x, oy + y)))
    poly = _polygon(b)
    for i, (p, q) in enumerate(zip(poly, poly[1:] + poly[:1], strict=True)):
        if hypot(p[0] - q[0], p[1] - q[1]) > 1e-6:
            o.append(f"(gr_line (start {_n(ox + p[0])} {_n(oy + p[1])}) (end {_n(ox + q[0])} {_n(oy + q[1])}) {_line(0.05)} "
                     f'(layer "Edge.Cuts") (uuid {_q(_id("edge", i))}))')  # fmt: skip
    for i, (x, y, size, text, layer) in enumerate(_words(b, title, rev)):
        flip = " (justify mirror)" if layer.startswith("B.") else ""
        o.append(f"(gr_text {_q(text)} (at {_n(ox + x)} {_n(oy + y)}) (layer {_q(layer)}) (uuid {_q(_id('text', i))}) {_effects(size, flip)})")
    for i, (net, layer, w, x0, y0, x1, y1) in enumerate(b.tracks):
        o.append(f"(segment (start {_n(ox + x0)} {_n(oy + y0)}) (end {_n(ox + x1)} {_n(oy + y1)}) (width {_n(w)}) (layer {_q('B.Cu' if layer else 'F.Cu')}) "
                 f"(net {ids[net]}) (uuid {_q(_id('t', i))}))")  # fmt: skip
    for i, (net, x, y) in enumerate(b.vias):
        o.append(f'(via (at {_n(ox + x)} {_n(oy + y)}) (size {VIA_D}) (drill {VIA_DRILL}) (layers "F.Cu" "B.Cu") (net {ids[net]}) (uuid {_q(_id("v", i))}))')
    xs, ys = [p[0] for p in b.outline], [p[1] for p in b.outline]
    corners = [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]
    area = " ".join(f"(xy {_n(ox + x)} {_n(oy + y)})" for x, y in corners)
    for layer in ("F.Cu", "B.Cu"):
        o.append(f'(zone (net {ids["GND"]}) (net_name "GND") (layer {_q(layer)}) (uuid {_q(_id("zone", layer))}) (hatch edge 0.5)')
        o.append(f"(connect_pads (clearance {CLEARANCE})) (min_thickness 0.2) (fill yes (thermal_gap 0.25) (thermal_bridge_width 0.4) (island_removal_mode 0))")
        o.append(f"(polygon (pts {area})))")
    return "\n".join(o) + "\n)\n"


Rect = tuple[float, float, float, float]


def _busy(b: Board, front: bool) -> list[Rect]:
    """Where nothing may be printed: solder and screws, and on the front whatever sits there."""
    out = [(x - w / 2 - 0.25, y - h / 2 - 0.25, x + w / 2 + 0.25, y + h / 2 + 0.25) for _, p, x, y, w, h in b.pads() if front or p.drill]
    r = b.head_mm / 2 + 0.2
    out += [(x - r, y - r, x + r, y + r) for x, y, _ in b.holes]
    for c in b.comps if front else []:
        x0, y0, x1, y1 = _box(c)
        q = [c.turn(x, y) for x, y in ((x0, y0), (x1, y1))]
        out.append((min(a for a, _ in q) - 0.3, min(a for _, a in q) - 0.3, max(a for a, _ in q) + 0.3, max(a for _, a in q) + 0.3))
        rx, ry = c.turn((x0 + x1) / 2, _ref_y(c))
        w, h = c.size(0.5 + 0.4 * len(c.ref), 0.6)
        out.append((rx - w, ry - h, rx + w, ry + h))
    return out


def _hits(r: Rect, others: list[Rect]) -> bool:
    return any(r[0] < o[2] and o[0] < r[2] and r[1] < o[3] and o[1] < r[3] for o in others)


def _words(b: Board, title: str, rev: str) -> list[tuple[float, float, float, str, str]]:
    """What a person needs to read on the board: its name on the back, and what each plug contact is on the front."""
    out: list[tuple[float, float, float, str, str]] = []
    x1, y1 = max(p[0] for p in b.outline) - 1, max(p[1] for p in b.outline) - 1
    y0 = min(p[1] for p in b.outline) + 1
    busy = _busy(b, False)
    head, _, tail = b.title.partition(" for ")
    for text, biggest in ((head, 1.8), ("for " + tail if tail else "", 1.2), (f"rev {rev}  bonkbuild", 1.0)):
        for size in (biggest, 1.0, 0.8):
            w = len(text) * size * 0.95
            half_mm = [range(round(-2 * x1 + w), round(2 * x1 - w) + 1), range(round(2 * y0 + size), round(2 * y1 - size) + 1)]
            spots = [(abs(x) + abs(y + 2), x / 2, y / 2) for x in half_mm[0] for y in half_mm[1]]
            free = ((x, y) for _, x, y in sorted(spots) if not _hits((x - w / 2, y - size * 0.8, x + w / 2, y + size * 0.8), busy))
            if text and (at := next(free, None)):
                out.append((*at, size, text, "B.SilkS"))
                busy.append((at[0] - w / 2, at[1] - size * 0.8, at[0] + w / 2, at[1] + size * 0.8))
                break
    busy = _busy(b, True)
    for c in b.comps:
        if c.part or c.ref[0] not in "JT" or "SH_" in c.footprint:
            continue
        for p in c.pads:
            word = p.label if p.label != "-" or "Terminal" in c.footprint else ""
            w = len(word) * 0.8 * 0.95
            for d in (k / 4 for k in range(6, 30)):  # step away from the contact, square to the row, until there's room
                ways = [c.turn(p.x, p.y + s * d) for s in (-1, 1)]
                ok = [q for q in ways if not _hits((q[0] - w / 2, q[1] - 0.55, q[0] + w / 2, q[1] + 0.55), busy) and abs(q[0]) + w / 2 < x1 and y0 < q[1] < y1]
                if word and ok:
                    out.append((*ok[0], 0.8, word, "F.SilkS"))
                    busy.append((ok[0][0] - w / 2, ok[0][1] - 0.55, ok[0][0] + w / 2, ok[0][1] + 0.55))
                    break
    return out


# ------------------------------------------------------------------------------- schematic

G = 1.27


def _symbol(c: Comp) -> tuple[list[tuple[Pad, float, float, int]], float, float]:
    """Pins left and right of a box: (pad, x, y, direction the pin points into the box). Returns pins, half width, half height."""
    pads = list({p.name: p for p in c.pads}.values())
    left = pads[: (len(pads) + 1) // 2] if len(pads) > 6 or len(pads) == 2 else pads
    right = pads[len(left) :]
    rows = max(len(left), len(right))
    hw = G * (10 if len(pads) > 6 else 6)
    top = (rows - 1) * G
    pins = [(p, -hw - 2 * G, round((top - 2 * G * i) / G) * G, 0) for i, p in enumerate(left)]
    pins += [(p, hw + 2 * G, round((top - 2 * G * i) / G) * G, 180) for i, p in enumerate(right)]
    return pins, hw, top + 2 * G


def _lib_symbol(c: Comp, name: str) -> str:
    pins, hw, hh = _symbol(c)
    o = [f'(symbol {_q(name)} (pin_names (offset 0.6)) (exclude_from_sim no) (in_bom {"no" if c.buy == "-" else "yes"}) (on_board yes)',
         _prop("Reference", re.sub(r"[0-9]", "", c.ref), 0, hh + G, hide=False), _prop("Value", c.value, 0, -hh - G, hide=False),
         _prop("Footprint", c.footprint), _prop("Datasheet", _sheet_url(c)), _prop("Description", ""),
         f'(symbol {_q(name.split(":")[-1] + "_1_1")}',
         f'(rectangle (start {_n(-hw)} {_n(hh)}) (end {_n(hw)} {_n(-hh)}) {_line(0.254, "default")} (fill (type background)))']  # fmt: skip
    for p, x, y, a in pins:
        names = f"(name {_q(p.label)} {_effects(1.0)}) (number {_q(p.name)} {_effects(1.0)})"
        o.append(f"(pin {kind(c, p)} line (at {_n(x)} {_n(y)} {a}) (length {_n(2 * G)}) {names})")
    return "\n  ".join(o) + ") (embedded_fonts no))"


def _flag_symbol(name: str) -> str:
    """KiCad's own way to say: power comes in here, from outside this drawing."""
    return " ".join([
        f"(symbol {_q(name)} (power) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom no) (on_board no)",
        _prop("Reference", "#FLG", 0, 1.9), _prop("Value", "PWR_FLAG", 0, 3.8, hide=False),
        _prop("Footprint", ""), _prop("Datasheet", ""), _prop("Description", ""),
        f'(symbol "PWR_FLAG_0_0" (pin power_out line (at 0 0 90) (length 0) (name "" {_effects(1.27)}) (number "1" {_effects(1.27)})))',
        '(symbol "PWR_FLAG_0_1" (polyline (pts (xy 0 0) (xy 0 1.27) (xy -1.016 1.905) (xy 0 2.54) (xy 1.016 1.905) (xy 0 1.27))',
        f'{_line(0, "default")} (fill (type none)))) (embedded_fonts no))',
    ])  # fmt: skip


def _sym_name(c: Comp) -> str:
    return _fp_name(c) + ("" if c.part else "_" + re.sub(r"\W+", "_", c.ref))


def _placed(lib: str, x: float, y: float, uid: str, *, bom: str, board: str) -> str:
    return f"(symbol (lib_id {_q(lib)}) (at {_n(x)} {_n(y)} 0) (unit 1) (exclude_from_sim no) (in_bom {bom}) (on_board {board}) (dnp no) (uuid {_q(uid)})"


def _instance(b: Board, root: str, ref: str) -> str:
    return f"(instances (project {_q(b.name)} (path {_q('/' + root)} (reference {_q(ref)}) (unit 1)))))"


def schematic(b: Board, title: str, rev: str) -> str:
    root = _id("sheet", b.name)
    o = [f'(kicad_sch (version 20250114) (generator "bonkbuild") (generator_version "9.0") (uuid {_q(root)}) (paper "A3")']
    o += [f'(title_block (title {_q(title)}) (rev {_q(rev)}))']
    o.append("(lib_symbols\n" + "\n".join(_lib_symbol(c, f"{LIB}:{_sym_name(c)}") for c in b.comps) + "\n" + _flag_symbol(f"{LIB}:PWR_FLAG") + ")")
    x, y, col = 25 * G, 0.0, 0.0
    for c in sorted(b.comps, key=lambda c: (not c.part, c.ref[0] != "J", c.ref)):
        pins, hw, hh = _symbol(c)
        if y + 2 * hh + 6 * G > 200 * G:
            x, y = x + col, 0.0
            col = 0
        cx, cy = x + 14 * G, round((y + hh) / G) * G + 14 * G
        col = max(col, 2 * hw + 28 * G)
        y += 2 * hh + 6 * G
        cx = round(cx / G) * G
        o.append(" ".join([
            _placed(f"{LIB}:{_sym_name(c)}", cx, cy, _id("sym", c.ref), bom="no" if c.buy == "-" else "yes", board="yes"),
            _prop("Reference", c.ref, cx, cy - hh - G, hide=False), _prop("Value", c.value, cx, cy + hh + G, hide=False),
            _prop("Footprint", c.footprint, cx, cy), _prop("Datasheet", _sheet_url(c), cx, cy), _prop("Description", "", cx, cy), _prop("Buy", _buy(c), cx, cy),
            *(f"(pin {_q(p.name)} (uuid {_q(_id('sympin', c.ref, p.name))}))" for p, *_ in pins), _instance(b, root, c.ref),
        ]))  # fmt: skip
        for p, px, py, a in pins:
            ex, ey, d = cx + px, cy - py, -1 if a == 0 else 1
            if not p.net:
                o.append(f"(no_connect (at {_n(ex)} {_n(ey)}) (uuid {_q(_id('nc', c.ref, p.name))}))")
                continue
            end = f"{_n(ex + 2 * d * G)} {_n(ey)}"
            o.append(f"(wire (pts (xy {_n(ex)} {_n(ey)}) (xy {end})) {_line(0, 'default')} (uuid {_q(_id('w', c.ref, p.name))}))")
            o.append(f"(global_label {_q(p.net)} (shape passive) (at {end} {180 if d < 0 else 0}) "
                     f"{_effects(1.27, ' (justify ' + ('right' if d < 0 else 'left') + ')')} (uuid {_q(_id('l', c.ref, p.name))}))")  # fmt: skip
    for i, net in enumerate(FED.get(b.name, ())):
        fx, fy = (30 + 14 * i) * G, 212 * G
        o.append(" ".join([
            _placed(f"{LIB}:PWR_FLAG", fx, fy, _id("flag", net), bom="no", board="no"),
            _prop("Reference", f"#FLG0{i + 1}", fx, fy - 1.9), _prop("Value", "PWR_FLAG", fx, fy - 3.8, hide=False),
            _prop("Footprint", "", fx, fy), _prop("Datasheet", "", fx, fy), _prop("Description", "", fx, fy),
            f'(pin "1" (uuid {_q(_id("flagpin", net))}))', _instance(b, root, f"#FLG0{i + 1}"),
        ]))  # fmt: skip
        o.append(f"(global_label {_q(net)} (shape passive) (at {_n(fx)} {_n(fy)} 270) {_effects(1.27, ' (justify right)')} (uuid {_q(_id('flagl', net))}))")
    for i, t in enumerate(b.notes):
        at = f"(at {_n(30 * G)} {_n((220 + 3 * i) * G)} 0)"
        o.append(f"(text {_q(t)} (exclude_from_sim no) {at} {_effects(1.5, ' (justify left)')} (uuid {_q(_id('note', i))}))")
    o.append('(sheet_instances (path "/" (page "1"))) (embedded_fonts no))')
    return "\n".join(o) + "\n"


# --------------------------------------------------------------------------------- project


def _project(b: Board) -> str:
    power = sorted(n for n in b.nets() if b.width(n) > SIGNAL_W)
    base = {"bus_width": 12, "clearance": CLEARANCE, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "diff_pair_width": 0.2, "line_style": 0,
            "microvia_diameter": 0.3, "microvia_drill": 0.1, "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": SIGNAL_W, "via_diameter": VIA_D, "via_drill": VIA_DRILL, "wire_width": 6}  # fmt: skip
    classes = [base | {"name": "Default", "priority": 2147483647}] + [base | {"name": n, "track_width": b.width(n), "priority": i} for i, n in enumerate(power)]
    rules = {"min_clearance": CLEARANCE, "min_copper_edge_clearance": EDGE, "min_hole_clearance": 0.2, "min_hole_to_hole": 0.25, "min_track_width": SIGNAL_W,
             "min_through_hole_diameter": 0.3, "min_via_annular_width": 0.13, "min_via_diameter": 0.5, "min_text_height": 0.7,
             "min_text_thickness": 0.1}  # fmt: skip
    return json.dumps(
        {
            "board": {"design_settings": {"defaults": {}, "rules": rules, "track_widths": [0.0], "via_dimensions": [{"diameter": 0.0, "drill": 0.0}]}},
            "meta": {"filename": f"{b.name}.kicad_pro", "version": 3},
            "net_settings": {"classes": classes, "meta": {"version": 4}, "netclass_patterns": [{"netclass": n, "pattern": n} for n in power]},
            "schematic": {"meta": {"version": 1}},
            "sheets": [[_id("sheet", b.name), "Root"]],
        },
        indent=2,
    )


def write(b: Board, folder: Path, title: str = "", rev: str = "A") -> Path:
    """The whole KiCad project. Returns the .kicad_pro file."""
    folder.mkdir(parents=True, exist_ok=True)
    title = title or b.title
    (folder / f"{b.name}.kicad_pro").write_text(_project(b), encoding="utf-8")
    (folder / f"{b.name}.kicad_sch").write_text(schematic(b, title, rev), encoding="utf-8")
    (folder / f"{b.name}.kicad_pcb").write_text(pcb(b, title, rev), encoding="utf-8")
    syms = {_sym_name(c): _lib_symbol(c, _sym_name(c)) for c in b.comps}
    (folder / f"{LIB}.kicad_sym").write_text(
        "\n".join(['(kicad_symbol_lib (version 20241209) (generator "bonkbuild") (generator_version "9.0")', *syms.values(), _flag_symbol("PWR_FLAG")]) + ")\n",
        encoding="utf-8",
    )
    pretty, shapes = folder / f"{LIB}.pretty", folder / f"{LIB}.3dshapes"
    pretty.mkdir(exist_ok=True)
    shapes.mkdir(exist_ok=True)
    for c in b.comps:
        (pretty / f"{_fp_name(c)}.kicad_mod").write_text(footprint(c) + "\n", encoding="utf-8")
        if c.body[2] > 0.2:
            (shapes / f"{_fp_name(c)}.wrl").write_text(model(c), encoding="utf-8")
    d = b.holes[0][2]
    (pretty / f"Hole_{_n(d)}.kicad_mod").write_text(_hole(d, b.head_mm) + "\n", encoding="utf-8")
    for what, file, typ in (("fp", f"{LIB}.pretty", "KiCad"), ("sym", f"{LIB}.kicad_sym", "KiCad")):
        (folder / f"{what}-lib-table").write_text(
            f'({what}_lib_table (version 7) (lib (name "{LIB}") (type "{typ}") (uri "${{KIPRJMOD}}/{file}") (options "") (descr "Made by bonkbuild")))\n',
            encoding="utf-8",
        )
    return folder / f"{b.name}.kicad_pro"


def bom(b: Board) -> str:
    """What to order for the board itself, one line per kind of part."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["References", "Quantity", "Value", "Order"])
    rows: dict[tuple[str, str], list[str]] = {}
    for c in b.comps:
        if c.buy != "-":
            rows.setdefault((c.part.name if c.part else c.value, "in the main parts list" if c.part else c.buy), []).append(c.ref)
    for (value, buy), refs in rows.items():
        w.writerow([" ".join(refs), len(refs), value, buy])
    return out.getvalue()


# ----------------------------------------------------------------------------------- KiCad


def _run(cli: str, *args: str) -> subprocess.CompletedProcess[str]:
    r = subprocess.run([cli, *args], capture_output=True, text=True, timeout=300, encoding="utf-8")
    if r.returncode not in (0, 5):
        raise RuntimeError(f"kicad-cli {' '.join(args[:3])} stopped: {(r.stderr or r.stdout).strip()[-600:]}")
    return r


def _tell(v: dict) -> str:
    where = "; ".join(i.get("description", "") for i in v.get("items", []))
    return f"{v['type']}: {v['description']} [{where}]"


def check(project: Path, cli: str) -> dict:
    """Electrical rules, then design rules on freshly poured copper, with the layout compared to the schematic."""
    folder, name = project.parent, project.stem
    erc, drc = folder / "erc.json", folder / "drc.json"
    _run(cli, "sch", "erc", "--format", "json", "--severity-all", "-o", str(erc), str(folder / f"{name}.kicad_sch"))
    _run(cli, "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "--refill-zones", "--save-board",
         "-o", str(drc), str(folder / f"{name}.kicad_pcb"))  # fmt: skip
    e, d = json.loads(erc.read_text(encoding="utf-8")), json.loads(drc.read_text(encoding="utf-8"))
    found = {
        "electrical": [v for s in e["sheets"] for v in s["violations"]],
        "layout": d["violations"],
        "unconnected": d["unconnected_items"],
        "parity": d["schematic_parity"],
    }
    return {
        "tool": f"KiCad {d['kicad_version']}",
        "errors": [_tell(v) for k in found for v in found[k] if v["severity"] == "error"],
        "warnings": [_tell(v) for k in found for v in found[k] if v["severity"] != "error"],
        "counts": {k: dict(Counter(v["severity"] for v in vs)) for k, vs in found.items()},
    }


def fabricate(project: Path, cli: str, b: Board) -> list[Path]:
    """Gerbers and drill files in one zip for the board house, placement and parts lists, a schematic PDF and two pictures."""
    folder, name = project.parent, project.stem
    board, fab = str(folder / f"{name}.kicad_pcb"), folder / "fab"
    gerb = fab / "gerbers"
    gerb.mkdir(parents=True, exist_ok=True)
    _run(cli, "pcb", "export", "gerbers", "--no-protel-ext", "-l", "F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,F.Paste,Edge.Cuts", "-o", f"{gerb}/", board)
    _run(cli, "pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th", "-o", f"{gerb}/", board)
    _run(cli, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "-o", str(fab / "placement.csv"), board)
    _run(cli, "sch", "export", "pdf", "-o", str(folder / "schematic.pdf"), str(folder / f"{name}.kicad_sch"))
    (fab / "board_parts.csv").write_text(bom(b), encoding="utf-8")
    with zipfile.ZipFile(fab / f"{name}_gerbers.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(gerb.iterdir()):
            z.write(f, f.name)
    shutil.rmtree(gerb)
    for side in ("top", "bottom"):
        _run(cli, "pcb", "render", "--side", side, "-w", "1400", "-h", "1000", "--background", "opaque", "--use-board-stackup-colors",
             "-o", str(folder / f"{side}.png"), board)
    return sorted(p for p in folder.rglob("*") if p.is_file())
