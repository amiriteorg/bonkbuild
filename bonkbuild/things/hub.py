"""A circuit board for the circuit of something new: one plug for each part, and copper instead of loose wires between them.

It carries signals and small supplies. What draws more than a plug takes stays a thick wire, and the board says which ones. Every part comes by
cable, so nothing has to be known about where its pins sit. Resistors and capacitors are soldered onto the board.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from html import escape
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory

from ..design import kicad
from ..design.board import VIA_D, Board, Comp, Pad, route, too_close, xh
from .circuit import Look, look
from .model import Circuit, Device

MOST = 3.0  # A that a contact of a JST XH plug carries
SINK = 1500.0  # mA. What draws more gets its own wire from the source
PLUG = 8  # contacts, so that one can still be pulled out by hand
ROW, SIDE, GAP = 13.0, 9.0, 1.6  # mm: from row to row, room for the screws at both ends, between plugs
Contact = tuple[str, str]  # pin, net


@dataclass
class Plan:
    """What goes onto the board, before it is known where."""

    plugs: list[tuple[Device, list[Contact]]] = field(default_factory=list)
    small: list[tuple[Device, list[Contact]]] = field(default_factory=list)
    amps: dict[str, float] = field(default_factory=dict)
    wires: list[str] = field(default_factory=list)  # what stays off it, in words
    taps: list[str] = field(default_factory=list)  # thin wires from something that can give far more


def _small(d: Device) -> str | None:
    if len(d.pins) != 2 or not d.value:
        return None
    return "R" if re.search(r"Ω|ohm", d.value, re.I) else "C" if re.search(r"\d\s*[µunp]F\b", d.value) else None


def plan(c: Circuit, found: Look | None = None) -> Plan:
    found = found or look(c)
    out, small = Plan(), {d.id for d in c.devices if _small(d)}
    near = _reach(c, found)
    word = lambda d, p: f"{d.label} {p.name}"  # noqa: E731
    thick: dict[str, float] = {}  # devices with a wire of their own: what runs through it
    on: dict[str, dict[str, str]] = defaultdict(dict)  # device: pin: net
    for n in found.nets:
        pins = [(d, p) for d, p in n.pins if d.id in near and not re.search(r"\busb\b", d.label, re.I)]
        if n.ground or len(pins) < 2:
            continue
        load = found.amps.get(n.wire.id)
        if load is None:  # a signal. Between two parts that both come by cable it goes straight from one to the other
            if any(d.id == c.controller or d.id in small for d, _ in pins):
                for d, p in pins:
                    on[d.id][p.name] = n.wire.id
            else:
                out.wires.append(f"{n.wire.id}: {' to '.join(word(d, p) for d, p in pins)}")
            continue
        if load > MOST:
            sinks = sorted((q for q in pins if q[1].does == "power_in" and (q[1].ma or 0) <= SINK), key=lambda q: q[1].ma or 0)
            fit = []
            for q in sinks:
                if sum(x[1].ma or 0 for x in [*fit, q]) <= MOST * 1000:
                    fit.append(q)
            fit += [q for q in pins if q[0].id in small]
            source = next((q for how in ("power_out", "passive") for q in pins if q[1].does == how and q[0].id not in small), None)
            away = [q for q in pins if q not in fit and q != source]
            if away:
                out.wires.append(f"{n.wire.id}: {' to '.join(word(d, p) for d, p in ([source] if source else []) + away)}, up to {load:.0f} A")
                thick |= {q[0].id: max(load, thick.get(q[0].id, 0)) for q in ([source] if source else []) + away}
            if not fit or not source:
                continue
            pins, load = [source, *fit], sum(q[1].ma or 0 for q in fit) / 1000
            fuse = next((a for a in (0.5, 1, 2) if a >= 1.25 * load), MOST)
            out.taps.append(f"{fuse:g} A for {n.wire.id} from {word(*source)}")
        out.amps[n.wire.id] = max(load, 0.1)
        for d, p in pins:
            on[d.id][p.name] = n.wire.id
    grounds = [n for n in found.nets if n.ground and any(d.id == c.controller for d, _ in n.pins)]
    for n in grounds[:1]:
        back = [q for q in n.pins if q[0].id in thick]
        if len(back) > 1:  # the same current has to come back, and not through a plug
            out.wires.append(f"{n.wire.id}: {' to '.join(word(d, p) for d, p in back)}, up to {max(thick.values()):.0f} A")
        for d, p in n.pins:
            if d.id in on:
                on[d.id][p.name] = "GND"
    for d in c.devices:
        if got := on.get(d.id):
            contacts = [(p.name, got[p.name]) for p in d.pins if p.name in got]
            (out.small if d.id in small and len(contacts) == 2 else out.plugs).append((d, contacts))
    if out.amps:
        out.amps["GND"] = min(MOST, sum(out.amps.values()))
    return out


def _reach(c: Circuit, found: Look) -> set[str]:
    """Everything the controller is connected with. A remote control has a circuit of its own."""
    seen = {c.controller or c.devices[0].id}
    while new := {d.id for n in found.nets for d, _ in n.pins if any(x.id in seen for x, _ in n.pins)} - seen:
        seen |= new
    return seen


def _plugs(p: Plan, first: str | None) -> list[tuple[str, Device, str, list[Contact]]]:
    """Each plug with its number, what it is for, its name and its contacts. The controller comes first. Long ones are split."""
    out, seen = [], defaultdict(int)
    for d, contacts in sorted(p.plugs, key=lambda q: q[0].id != first):
        parts = [contacts[i : i + PLUG] for i in range(0, len(contacts), PLUG)]
        if len(parts) > 1 and len(parts[-1]) == 1:
            parts[-2:] = [parts[-2][:-1], [parts[-2][-1], *parts[-1]]]
        label = d.label if len(d.label) <= 40 else d.label[:40].rsplit(" ", 1)[0].rstrip(" ,.(")
        seen[label] += 1
        label += f" #{seen[label]}" if seen[label] > 1 else ""
        out += [(f"J{len(out) + i + 1}", d, label + (f", {i + 1} of {len(parts)}" if len(parts) > 1 else ""), part) for i, part in enumerate(parts)]
    return out


def _hole(name: str, x: float, y: float, net: str, label: str) -> Pad:
    return Pad(name, x, y, 1.7, 1.7, 0.9, net, label, "passive")


def _resistor(ref: str, d: Device, contacts: list[Contact]) -> Comp:
    """A quarter watt one with legs, 10.16 mm from hole to hole. A small capacitor fits the same way with 5 mm."""
    r = ref[0] == "R"
    half, body = (5.08, (6.3, 2.5, 2.5)) if r else (2.5, (10.0, 10.0, 12.0) if _big(d.value) else (5.0, 3.0, 5.0))
    pads = [_hole(str(i + 1), s * half, 0, net, pin) for i, (s, (pin, net)) in enumerate(zip((-1, 1), contacts, strict=True))]
    name = "Resistor_10.16" if r else f"Capacitor_5.0_{body[0]:g}"
    return Comp(ref, d.value, 0, 0, 0, pads, body, footprint=f"bonkbuild:{name}",
                buy=f"{d.value}, 1/4 W, with legs" if r else f"{d.value}, 5 mm between its legs")  # fmt: skip


def _big(value: str) -> bool:
    m = re.search(r"([\d.,]+)\s*[µu]F", value)
    return bool(m and float(m[1].replace(",", ".")) >= 10)


def _wide(c: Comp) -> float:
    return max(c.body[0], max(p.x for p in c.pads) - min(p.x for p in c.pads) + 2)


def design(c: Circuit, name: str) -> Board | None:
    """The board, not routed yet. None when there is nothing for it to join."""
    p = plan(c)
    order = {net: i for d, contacts in p.plugs if d.id == c.controller for i, (_, net) in enumerate(contacts)}
    middle, others = [], []
    for ref, d, label, contacts in _plugs(p, c.controller):
        comp = xh(ref, 0, 0, 0, [*contacts, *[("-", "")] * (2 - len(contacts))], label)
        for q in comp.pads:
            q.does = "passive"
        (middle if d.id == c.controller else others).append(comp)
    if len(middle) + len(others) < 3:
        return None
    n: dict[str, int] = defaultdict(int)
    bits = []
    for d, contacts in p.small:
        kind = _small(d) or "R"
        n[kind] += 1
        bits.append(_resistor(f"{kind}{n[kind]}", d, contacts))
    where = lambda q: sum(order.get(x.net, 0) for x in q.pads if x.net != "GND") / max(1, sum(x.net not in ("", "GND") for x in q.pads))  # noqa: E731
    others.sort(key=where)
    total = sum(_wide(q) + GAP for q in others)
    rows: list[list[Comp]] = [[], []]
    wide = max(total / 2, sum(_wide(q) + GAP for q in middle))
    for q in others:  # half of them above the controller, half below, each near the contacts it goes to
        rows[sum(_wide(x) + GAP for x in rows[0]) > sum(_wide(x) + GAP for x in rows[1])].append(q)
    bit_rows = _shelves(sorted(bits, key=where), max(wide, 24))
    rows = [r for r in (rows[0], middle, *bit_rows, rows[1]) if r]
    wide = max(sum(_wide(q) + GAP for q in r) - GAP for r in rows) + 2 * SIDE
    high = ROW * len(rows) + 2
    for k, r in enumerate(rows):
        free = (wide - 2 * SIDE - sum(map(_wide, r))) / max(1, len(r))
        x = -wide / 2 + SIDE + free / 2
        for q in r:
            q.x, q.y = round((x + _wide(q) / 2) * 2) / 2, round((ROW * (k + 0.5) + 1 - high / 2) * 2) / 2
            x += _wide(q) + free
    w, h = ceil(wide) / 2, ceil(high) / 2
    notes = [f"The board is {2 * w:g} × {2 * h:g} mm, with four 3.2 mm holes 4 mm from its corners.",
             "Each plug is a JST XH. Its contacts are printed beside it. Check every cable with a meter before power goes on."]  # fmt: skip
    if p.taps:
        notes.append(f"Put a fuse at the start of each of these thin wires, because what feeds them can melt them: {', '.join(p.taps)}.")
    if p.wires:
        notes.append("These stay wires beside the board: " + ". ".join(p.wires) + ".")
    edge, screws = [(-w, -h), (w, -h), (w, h), (-w, h)], [(sx * (w - 4), sy * (h - 4), 3.2) for sx in (-1, 1) for sy in (-1, 1)]
    return Board("hub_board", f"Hub board for {name}", edge, 2, screws, 6.0, [*middle, *others, *bits], p.amps, mask="Green", notes=notes)


def _shelves(bits: list[Comp], wide: float) -> list[list[Comp]]:
    out: list[list[Comp]] = []
    for q in bits:
        if out and sum(_wide(x) + GAP for x in out[-1]) + _wide(q) <= wide:
            out[-1].append(q)
        else:
            out.append([q])
    return out


@lru_cache(maxsize=16)
def _made(text: str, name: str) -> Board | None:
    b = design(Circuit.model_validate_json(text), name)
    return route(b) if b else None


def made(c: Circuit, name: str) -> Board | None:
    """Placed and routed. `failed` names what couldn't be joined. None when nothing in it runs a program that signals go to."""
    if not c.controller:
        return None
    return _made(c.model_dump_json(), name)


def missing(c: Circuit, b: Board) -> list[str]:
    """The copper against the circuit once more: every contact has to be on the net its wire says, and every net in one piece."""
    have = {(q.ref, x.label): x.net for q in b.comps for x in q.pads}
    want = {(ref, pin): (label, net) for ref, _, label, contacts in _plugs(plan(c), c.controller) for pin, net in contacts}
    return [f"{label}, {pin}" for (ref, pin), (label, net) in want.items() if have.get((ref, pin)) != net] + [f"{n} isn't joined" for n in b.failed]


def picture(b: Board) -> str:
    """Both sides at once, from above: red copper on the front, blue on the back. The ground copper that fills the rest is left out."""
    (w, h), o, over = b.outline[2], [], []
    for net, layer, wide, x0, y0, x1, y1 in sorted(b.tracks, key=lambda t: -t[1]):
        o.append(f'<path d="M{x0:.2f} {y0:.2f}L{x1:.2f} {y1:.2f}" stroke="{"#2c62b8" if layer else "#c43c22"}" stroke-width="{wide}" stroke-linecap="round">'
                 f"<title>{escape(net)}</title></path>")  # fmt: skip
    o += [f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{VIA_D / 2}" fill="#8a94a0"/>' for net, x, y in b.vias if net != "GND"]
    for c in b.comps:
        (l, d, _), (bx, by) = c.body, c.body_at  # noqa: E741
        o.append(f'<path d="M{c.x + bx - l / 2:.2f} {c.y + by - d / 2:.2f}h{l:.2f}v{d:.2f}h{-l:.2f}z" fill="none" stroke="#24313f" stroke-width=".15"/>')
        name = f"{c.ref} {c.value}"
        size = min(1.3, 1.7 * _wide(c) / len(name))
        over.append(f'<text x="{c.x:.2f}" y="{c.y + by - d / 2 - 0.6:.2f}" font-size="{size:.2f}" text-anchor="middle" font-weight="600">{escape(name)}</text>')
        for p in c.pads:
            x, y = c.x + p.x, c.y + p.y
            o.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{p.w / 2}" fill="#c9a24a"><title>{escape(p.net or "free")}</title></circle>'
                     f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{p.drill / 2}" fill="#fff"/>')  # fmt: skip
            if c.ref[0] == "J" and p.net:
                at = f"{x:.2f} {y + 4.6:.2f}"
                over.append(f'<text transform="translate({at}) rotate(-40)" font-size=".85" text-anchor="end">{escape(p.label)}</text>')
    holes = "".join(f'<circle cx="{x}" cy="{y}" r="{d / 2}" fill="#fff" stroke="#24313f" stroke-width=".15"/>' for x, y, d in b.holes)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-w - 2} {-h - 2} {2 * w + 4} {2 * h + 4}" font-family="system-ui, sans-serif" fill="#24313f">'
            f'<rect x="{-w}" y="{-h}" width="{2 * w}" height="{2 * h}" rx="2" fill="#f4f7f2" stroke="#24313f" stroke-width=".25"/>{holes}{"".join(o)}'
            f'<g stroke="#f4f7f2" stroke-width=".35" paint-order="stroke" stroke-linejoin="round">{"".join(over)}</g></svg>')  # fmt: skip


def size(c: Circuit) -> str:
    """For whoever draws the thing: what to leave room for. Empty when there is no such board."""
    b = made(c, "the circuit")
    if not b or missing(c, b) or too_close(b):
        return ""
    (w, h), (x, y, d) = b.outline[2], b.holes[-1]
    return (f"Code has made a circuit board that joins these parts by plug: {2 * w:g} × {2 * h:g} × 1.6 mm, a {d:g} mm hole at ±{x:g}, ±{y:g} from its middle, "
            "and 20 mm above it for plugs and their cables. Draw it as a `make: board` piece where there is room. Leave it out if the thing has to be smaller, "
            "and say in `open` how the parts are joined then.")  # fmt: skip


def _place(b: Board, places: list[tuple[str, float, float]]) -> str:
    """Whether a circuit board that is in the drawing leaves room for this one."""
    (w, h), size = b.outline[2], lambda x, y: f"{x:.0f} × {y:.0f} mm"
    fits = [q for q in places if max(q[1:]) >= 2 * max(w, h) and min(q[1:]) >= 2 * min(w, h)]
    if fits:
        return f"It fits where the drawing has {fits[0][0]}, {size(*fits[0][1:])}. Its screw holes sit elsewhere."
    there = f" The board that it has, {places[0][0]}, is only {size(*places[0][1:])}." if places else ""
    return f"The drawing has no place for this board.{there} Find room for it before you order it."


def files(c: Circuit, name: str, places: list[tuple[str, float, float]] | None = None) -> dict[str, str]:
    """The KiCad project, its parts, a picture and what to know. Empty when the circuit needs no board or it couldn't be routed."""
    b = made(c, name)
    if not b or missing(c, b) or too_close(b):
        return {}
    with TemporaryDirectory() as t:
        kicad.write(b, Path(t))
        out = {f"hub_board/{p.relative_to(t).as_posix()}": p.read_text(encoding="utf-8") for p in sorted(Path(t).rglob("*")) if p.is_file()}
    said, wires = [b.notes[0], _place(b, places or []), *b.notes[1:]], plan(c).wires
    if wires:
        said[-1:] = ["These stay wires beside the board:", *(f"  - {x}" for x in wires)]
    text = [f"# {b.title}", "", "One plug for each part, and copper instead of loose wires between them. Nobody has made this board yet.", "",
            *(n if n[0] == " " else f"- {n}" for n in said), "",
            "Open `hub_board.kicad_pro` in KiCad 9 or later, press B in the board editor so that the ground copper fills, and run the design rules check. "
            "File, Fabrication Outputs then makes the files a board house needs."]  # fmt: skip
    return out | {"hub_board/parts.csv": kicad.bom(b), "hub_board/hub_board.svg": picture(b), "hub_board/README.md": "\n".join(text) + "\n"}
