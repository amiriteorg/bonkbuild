"""The circuit of something new: whether it can work, the drawings of it, and the two files the program needs from it.

The language model says which part does what and which pins belong together. Code follows every supply from its source to every pin that
draws from it, through switches, fuses and diodes, and adds up the current. What a pin can take comes from the model or its data sheet, so
that is said wherever it wasn't looked up.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from html import escape

from ..schemas import Check, Status
from .model import Circuit, Device, Pin, Wire

LOSS = 0.85  # what a converter passes on, at least
ESP = "espressif32@6.9.0"
PICO = "https://github.com/maxgerhardt/platform-raspberrypi.git#b106a2793bfc7d17ad6914f17bc8c8e2ddafb723"


@dataclass(frozen=True)
class Chip:
    """Which pins of a controller a circuit may use, from the maker's data sheet."""

    pins: frozenset[int]
    only_in: frozenset[int] = frozenset()
    boot: frozenset[int] = frozenset()  # they decide how it starts, so nothing may pull on them then
    usb: frozenset[int] = frozenset()
    volts: float = 3.3


def _of(*spans: tuple[int, int] | int) -> frozenset[int]:
    return frozenset(n for s in spans for n in (range(s[0], s[1] + 1) if isinstance(s, tuple) else (s,)))


ESP32 = Chip(_of((0, 5), (12, 19), (21, 23), (25, 27), (32, 36), 39), _of(34, 35, 36, 39), _of(0, 2, 5, 12, 15), _of(1, 3))
S3 = Chip(_of((0, 21), (35, 48)), boot=_of(0, 3, 45, 46), usb=_of(19, 20))
C3 = Chip(_of((0, 10), (18, 21)), boot=_of(2, 8, 9), usb=_of(18, 19))
RP = Chip(_of((0, 22), (26, 28)))
AVR = Chip(_of((0, 19)), usb=_of(0, 1), volts=5.0)
BOARDS: dict[str, tuple[str, Chip, str]] = {  # what PlatformIO calls it: our name, its chip, the platform in the version we tried
    "esp32dev": ("ESP32 DevKit", ESP32, ESP),
    "esp32-s3-devkitc-1": ("ESP32-S3-DevKitC-1", S3, ESP),
    "esp32-c3-devkitm-1": ("ESP32-C3-DevKitM-1", C3, ESP),
    "seeed_xiao_esp32s3": ("Seeed XIAO ESP32S3", Chip(_of((1, 9), 43, 44), boot=_of(3), usb=_of(43, 44)), ESP),
    "seeed_xiao_esp32c3": ("Seeed XIAO ESP32C3", Chip(_of((2, 10), 20, 21), boot=_of(2, 8, 9), usb=_of(20, 21)), ESP),
    "adafruit_qtpy_esp32s3_nopsram": ("Adafruit QT Py ESP32-S3", Chip(_of((5, 9), (16, 18), 35, 36, 37, 40, 41)), ESP),
    "adafruit_feather_esp32s3": ("Adafruit Feather ESP32-S3", S3, ESP),
    "rpipicow": ("Raspberry Pi Pico W", RP, PICO),
    "rpipico2w": ("Raspberry Pi Pico 2 W", RP, PICO),
    "uno": ("Arduino Uno", AVR, "atmelavr@5.1.0"),
    "nanoatmega328new": ("Arduino Nano", Chip(_of((0, 19)), usb=_of(0, 1), volts=5.0), "atmelavr@5.1.0"),
}


@dataclass
class Net:
    wire: Wire
    pins: list[tuple[Device, Pin]]

    @property
    def ground(self) -> bool:
        return any(p.does == "ground" for _, p in self.pins)

    @property
    def power(self) -> bool:
        return any(p.does in ("power_in", "power_out") for _, p in self.pins)

    @property
    def kind(self) -> str:
        return "ground" if self.ground else "power" if self.power else "signal"


@dataclass
class Look:
    """What code finds in a circuit."""

    nets: list[Net] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    volts: dict[str, tuple[float, float]] = field(default_factory=dict)  # wire: what it carries
    amps: dict[str, float] = field(default_factory=dict)  # wire that feeds something: what runs through it with everything on

    def say(self, id: str, label: str, status: Status, detail: str) -> None:
        self.checks.append(Check(id=f"wire_{id}", group="electrical", label=label, status=status, detail=detail))

    @property
    def wrong(self) -> list[str]:
        return [f"{c.label}: {c.detail}" for c in self.checks if c.status == "FAIL"]


def look(c: Circuit) -> Look:
    out = Look()
    by = {d.id: d for d in c.devices}
    if twice := [i for i, n in Counter(d.id for d in c.devices).items() if n > 1]:
        out.say("names", "Names", "FAIL", f"Two devices are called {', '.join(twice)}.")
    if twice := [i for i, n in Counter(w.id.upper() for w in c.wires).items() if n > 1]:
        out.say("names", "Names", "FAIL", f"Two wires are called {', '.join(twice)}.")
    used: dict[tuple[str, str], str] = {}
    bad = []
    for w in c.wires:
        pins = []
        for at in w.pins:
            dev, _, name = at.partition(".")
            pin = next((p for p in by[dev].pins if p.name == name), None) if dev in by else None
            if not pin:
                bad.append(f"`{w.id}` goes to `{at}`, but " + (f"`{dev}` has no pin `{name}`" if dev in by else f"there is no device `{dev}`") + ".")
            elif (dev, name) in used:
                bad.append(f"`{at}` is on `{used[dev, name]}` and on `{w.id}`. Join them to one wire.")
            else:
                used[dev, name] = w.id
                pins.append((by[dev], pin))
        out.nets.append(Net(w, pins))
    if bad:
        out.say("pins", "Every wire ends at a pin", "FAIL", " ".join(bad[:6]))
        return out
    if loose := [f"{d.label}, {p.name}" for d in c.devices for p in d.pins if (d.id, p.name) not in used and p.does != "passive"]:
        out.say("loose", "Every pin is connected", "FAIL", f"Not connected: {'; '.join(loose[:6])}. Connect them, or leave pins out that stay free.")
    _supply(c, out)
    _signals(c, out)
    if c.controller:
        _controller(c, out)
    if not out.wrong:
        out.say("ok", "Connections", "PASS", f"{len(c.devices)} parts, {len(c.wires)} connections. Every wire ends at a pin, and no pin is on two.")
    return out


def _rails(c: Circuit, nets: list[Net]) -> list[list[Net]]:
    """Wires that belong together for the current, because it passes a switch, a fuse, a diode or a coil between them."""
    home = {(d.id, p.name): i for i, n in enumerate(nets) for d, p in n.pins}
    part = list(range(len(nets)))

    def top(i: int) -> int:
        while part[i] != i:
            i = part[i]
        return i

    for d in c.devices:
        for a, b in d.through:
            if (d.id, a) in home and (d.id, b) in home:
                part[top(home[d.id, a])] = top(home[d.id, b])
    out: dict[int, list[Net]] = {}
    for i, n in enumerate(nets):
        out.setdefault(top(i), []).append(n)
    return list(out.values())


def _joined(c: Circuit, grounds: list[list[Net]]) -> list[list[Net]]:
    """Grounds that something other than ground joins, so they should be one. A remote control in the hand has its own, and that is right."""
    apart = {d.id: {d.id} for d in c.devices}
    for w in c.wires:
        some = [apart[p.partition(".")[0]] for p in w.pins]
        for s in some[1:]:
            if s is not some[0]:
                some[0] |= s
                for k in s:
                    apart[k] = some[0]
                some = [apart[p.partition(".")[0]] for p in w.pins]
    home = [id(apart[next(d.id for n in g for d, _ in n.pins)]) for g in grounds]
    return [g for g, h in zip(grounds, home, strict=True) if home.count(h) > 1]


def _v(lo: float, hi: float) -> str:
    return f"{lo:g} V" if abs(hi - lo) < 0.01 else f"{lo:g} to {hi:g} V"


def _a(now: float, most: float) -> str:
    return f"{now / 1000:.3g} of {most / 1000:.3g} A" if most >= 10_000 else f"{now:.0f} of {most:.0f} mA"


def _supply(c: Circuit, out: Look) -> None:
    rails = _rails(c, out.nets)
    grounds = [r for r in rails if any(n.ground for n in r)]
    if apart := _joined(c, grounds):
        names = " and ".join(f"`{next(n for n in r if n.ground).wire.id}`" for r in apart[:3])
        out.say("ground", "One ground", "FAIL", f"{names} aren't connected with each other, so signals and supplies between them have no way back.")
    if not grounds:
        return out.say("ground", "One ground", "FAIL", "Nothing is connected to ground.")
    volts_ok, amps_ok, fed, rows = True, True, 0, []
    rail_of = {(d.id, p.name): i for i, r in enumerate(rails) for n in r for d, p in n.pins}
    seen: set[int] = set()

    def load(i: int) -> float:
        """mA that everything on this rail draws, with what converters need for their own outputs."""
        if i in seen:
            return 0.0
        seen.add(i)
        total = 0.0
        for n in rails[i]:
            for d, p in n.pins:
                if p.does != "power_in":
                    continue
                own = p.ma or 0.0
                outs = [q for q in d.pins if q.does == "power_out" and (d.id, q.name) in rail_of and rail_of[d.id, q.name] != i]
                passed = sum(load(rail_of[d.id, q.name]) * (q.high or q.low or 0) / max(0.1, (p.low or q.high or 1) * LOSS) for q in outs)
                total += own + passed if d.id == c.controller else max(own, passed)
        seen.discard(i)
        return total

    for i, rail in enumerate(rails):
        pins = [x for n in rail for x in n.pins]
        source, sink = [x for x in pins if x[1].does == "power_out"], [x for x in pins if x[1].does == "power_in"]
        name = " and ".join(f"`{n.wire.id}`" for n in rail[:2])
        if source and any(n.ground for n in rail):
            out.say("short", "No short circuit", "FAIL",
                    f"{source[0][0].label}, {source[0][1].name} reaches ground on {name}. A load isn't something current passes `through`.")
            continue
        if not source:
            if sink:
                out.say(f"dead_{rail[0].wire.id}", f"{sink[0][0].label} gets power", "FAIL",
                        f"Nothing supplies {name}. If a switch, a fuse or a diode is in between, say so in its `through`.")
            continue
        if gap := [f"{d.label}, {p.name}" for d, p in source + sink if p.low is None or p.high is None]:
            out.say(f"volts_{rail[0].wire.id}", "Voltages", "FAIL", f"Say `low` and `high` for {'; '.join(gap[:4])}.")
            continue
        lo, hi = min(p.low or 0 for _, p in source), max(p.high or 0 for _, p in source)
        for n in rail:
            out.volts[n.wire.id] = (lo, hi)
        for d, p in sink:
            fed += 1
            if hi > (p.high or 0) * 1.01 or lo < (p.low or 0) * 0.98:
                volts_ok = False
                src = " and ".join(dict.fromkeys(x.label for x, _ in source))
                out.say(f"range_{d.id}_{re.sub(r'[^A-Za-z0-9]', '', p.name)}", f"{d.label} gets the right voltage", "FAIL",
                        f"{src} gives {_v(lo, hi)}. {p.name} takes {_v(p.low or 0, p.high or 0)}.")
        if none := [d.label for d, p in sink if p.ma is None]:
            amps_ok = False
            out.say(f"amps_{rail[0].wire.id}", "Current", "FAIL", f"Say in `ma` what {', '.join(none[:4])} draws at most.")
            continue
        most, now = sum(p.ma or 0 for _, p in source), load(i)
        out.amps |= {n.wire.id: now / 1000 for n in rail}
        who = " and ".join(dict.fromkeys(x.label for x, _ in source))
        if not most:
            amps_ok = False
            out.say(f"amps_{rail[0].wire.id}", "Current", "FAIL", f"Say in `ma` how much {who} can give on {name}.")
        elif now > most:
            amps_ok = False
            out.say(f"amps_{rail[0].wire.id}", "Current", "FAIL", f"With everything running, {name} needs {now:.0f} mA. {who} gives {most:.0f} mA.")
        else:
            rows.append(f"{who}: {_a(now, most)}")
            if now > most * 0.8:
                near = _a(now, most).replace(" of ", " of the ")
                out.say(f"near_{rail[0].wire.id}", "Current", "WARN", f"{name} needs up to {near} that {who} gives. That is close.")
    if volts_ok and fed:
        out.say("volts", "Voltages", "PASS", f"All {fed} supply pins get what they take.")
    if amps_ok and rows:
        out.say("amps", "Current", "PASS", f"With everything running at once. {'. '.join(rows)}.")


def _signals(c: Circuit, out: Look) -> None:
    n = 0
    for net in out.nets:
        if net.ground or net.power:
            if drive := [x for x in net.pins if x[1].does == "out"]:
                if net.ground or any(p.does == "power_out" for _, p in net.pins):
                    out.say(f"fight_{net.wire.id}", "Outputs", "FAIL",
                            f"{drive[0][0].label}, {drive[0][1].name} is an output and hangs on a supply.")
            continue
        n += 1
        outs, ins = [x for x in net.pins if x[1].does == "out"], [x for x in net.pins if x[1].does in ("in", "io")]
        if len({d.id for d, _ in outs}) > 1:
            names = " and ".join(f"{d.label}, {p.name}" for d, p in outs[:3])
            out.say(f"fight_{net.wire.id}", "Outputs", "FAIL", f"{names} both drive `{net.wire.id}`. One of them has to listen.")
        level = max((p.high for _, p in net.pins if p.does in ("out", "io") and p.high), default=None)
        for d, p in ins:
            limit = p.high if p.does == "in" else (p.high * 1.12 if p.high else None)
            if level and limit and level > limit * 1.02:
                out.say(f"level_{net.wire.id}", "Signal levels", "FAIL",
                        f"`{net.wire.id}` reaches {level:g} V. {d.label}, {p.name} takes {limit:.2g} V. Put a level shifter or a divider in between.")
                break
    where: dict[tuple[str, str], list[str]] = {}
    for net in out.nets:
        for d, _ in net.pins:
            if d.address:
                where.setdefault((net.wire.id, d.address.lower()), []).append(d.label)
    for (wire, a), names in where.items():
        if len(set(names)) > 1 and not any(x.wire.id == wire and x.kind != "signal" for x in out.nets):
            out.say("address", "Addresses", "FAIL", f"{' and '.join(sorted(set(names)))} both answer at {a} on `{wire}`.")
            break
    if n and not any(k.status == "FAIL" and k.id.startswith(("wire_fight", "wire_level", "wire_address")) for k in out.checks):
        out.say("signals", "Signals", "PASS", f"{n} signal wires. No two outputs work against each other, and no input gets more volts than it takes.")


def _controller(c: Circuit, out: Look) -> None:
    d = next((x for x in c.devices if x.id == c.controller), None)
    if not d:
        return out.say("controller", "Controller", "FAIL", f"There is no device `{c.controller}`.")
    if c.board not in BOARDS:
        return out.say("controller", "Controller", "FAIL", f"`board` has to be one of {', '.join(BOARDS)}.")
    name, chip, _ = BOARDS[c.board]
    pins = {p.name: p for p in d.pins if p.does in ("io", "in", "out")}
    net = {p.name: n for n in out.nets for x, p in n.pins if x.id == d.id}
    if gone := [p.name for p in pins.values() if p.gpio is None]:
        return out.say("gpio", "Pin numbers", "FAIL", f"Say in `gpio` which number the program uses for {', '.join(gone[:6])}.")
    bad = []
    if twice := [g for g, k in Counter(p.gpio for p in pins.values()).items() if k > 1]:
        bad.append(f"GPIO {', '.join(map(str, twice))} is used twice.")
    if off := sorted({p.gpio for p in pins.values()} - chip.pins):
        bad.append(f"{name} has no free GPIO {', '.join(map(str, off))}.")
    if out_ := [p.gpio for p in pins.values() if p.gpio in chip.only_in and p.does in ("out", "io")]:
        bad.append(f"GPIO {', '.join(map(str, out_))} can only listen.")
    if bad:
        return out.say("gpio", "Pin numbers", "FAIL", " ".join(bad))
    out.say("gpio", "Pin numbers", "PASS", f"The {len(pins)} pins exist on the {name} and can do what they are used for.")
    if boot := sorted(p.gpio for p in pins.values() if p.gpio in chip.boot and net.get(p.name)):
        out.say("boot", "Starting up", "WARN",
                f"GPIO {', '.join(map(str, boot))} also decide how the {name} starts. If it doesn't start, unplug what hangs on them.")
    if usb := sorted(p.gpio for p in pins.values() if p.gpio in chip.usb):
        out.say("usb", "USB", "WARN",
                f"GPIO {', '.join(map(str, usb))} also carry the USB or serial port, so messages to the computer can disturb them.")


# --------------------------------------------------------------------------------------------- files


def constant(id: str) -> str:
    return re.sub(r"\W", "_", id).upper()


def pins_h(c: Circuit) -> str:
    """Written by code, so the program and the circuit can't disagree."""
    o = ["// Made from the circuit. Change the circuit, not this file.", "#pragma once", "", "namespace pin {"]
    for name, gpio, to in signals(c):
        o.append(f"constexpr int {name} = {gpio};  // to {to}")
    return "\n".join([*o, "}", ""])


def signals(c: Circuit) -> list[tuple[str, int, str]]:
    """(name in the program, GPIO, where it goes) for every pin of the controller."""
    d = next((x for x in c.devices if x.id == c.controller), None)
    at = {f"{d.id}.{p.name}": p.gpio for p in d.pins if p.gpio is not None and p.does in ("io", "in", "out")} if d else {}
    label = {x.id: x.label for x in c.devices}
    out = []
    for w in c.wires:
        for q in w.pins:
            if q in at:
                to = ", ".join(f"{label.get(o.split('.')[0], '?')} {o.partition('.')[2]}" for o in w.pins if o != q)
                out.append((constant(w.id), at[q], to))
                break
    return out


def platformio(c: Circuit, libs: list[str]) -> str:
    _, _, platform = BOARDS[c.board or "esp32dev"]
    o = ["; Plug the board in, then: pio run -t upload", "[env:thing]", f"platform = {platform}", f"board = {c.board}", "framework = arduino"]
    if platform == PICO:
        o.append("board_build.core = earlephilhower")
    o += ["monitor_speed = 115200", "build_flags = -Wall"]
    return "\n".join(o + (["lib_deps =", *(f"    {x}" for x in libs)] if libs else [])) + "\n"


def wiring_csv(c: Circuit) -> str:
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["connection", "part", "pin", "note"])
    label = {d.id: d.label for d in c.devices}
    for x in c.wires:
        for p in x.pins:
            w.writerow([x.id, label.get(p.split(".")[0], ""), p.partition(".")[2], x.note])
    return f.getvalue()


def _sides(d: Device) -> tuple[list[Pin], list[Pin]]:
    order = {"power_in": 0, "in": 1, "power_out": 0, "ground": 9}
    pins = sorted(d.pins, key=lambda p: order.get(p.does, 5))
    if len(pins) <= 3:
        return pins, []
    half = (len(pins) + 1) // 2
    return pins[:half], pins[half:]


COLOR = {"power": "#c43c22", "ground": "#3d4957", "signal": "#2c62b8"}


def drawing(c: Circuit, name: str) -> str:
    """The circuit as boxes. Pins with the same word next to them are connected."""
    found = look(c)
    net = {(d.id, p.name): n for n in found.nets for d, p in n.pins}
    row, wide, tag, gap = 19, 190, 118, 26
    column = wide + 2 * tag + 18
    boxes = [(d, *_sides(d)) for d in sorted(c.devices, key=lambda d: (d.id != c.controller, -len(d.pins)))]
    high = {d.id: 40 + row * max(len(a), len(b)) + 10 for d, a, b in boxes}
    total = sum(high.values()) + gap * len(boxes)
    cols = max(1, min(4, round((total / 620) ** 0.8) or 1))
    level = [70.0] * cols
    o: list[str] = []
    text = lambda x, y, s, size=12, more="": f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" {more}>{escape(s)}</text>'  # noqa: E731
    for d, left, right in boxes:
        k = level.index(min(level))
        x, y, h = 20 + k * column + tag, level[k], high[d.id]
        level[k] += h + gap
        o.append(f'<rect x="{x}" y="{y:.0f}" width="{wide}" height="{h}" rx="4" fill="#fff" stroke="#24313f" stroke-width="1.4"/>')
        short = d.label if len(d.label) <= 34 else d.label[:33].rstrip(" ,") + "…"
        o.append(text(x + wide / 2, y + 17, short, round(min(12.5, (wide - 12) / (0.6 * len(short))), 1), 'text-anchor="middle" font-weight="600"'))
        if d.value or d.address:
            o.append(text(x + wide / 2, y + 31, d.value or f"address {d.address}", 11, 'text-anchor="middle" fill="#65707c"'))
        for side, pins in ((-1, left), (1, right)):
            for i, p in enumerate(pins):
                py = y + 46 + row * i
                ex = x if side < 0 else x + wide
                n = net.get((d.id, p.name))
                color = COLOR[n.kind] if n else "#9aa3ad"
                o.append(f'<path d="M{ex} {py:.0f}h{side * 14}" stroke="{color}" stroke-width="1.6"/>')
                anchor = "start" if side < 0 else "end"
                gp = f" ({p.gpio})" if p.gpio is not None and str(p.gpio) not in p.name else ""
                o.append(text(ex - side * 6, py + 4, (p.name + gp)[:16], 11, f'text-anchor="{anchor}"'))
                if n:
                    out = f'text-anchor="{"end" if side < 0 else "start"}" fill="{color}" font-weight="600"'
                    o.append(text(ex + side * 18, py + 4, n.wire.id[:16], 11, out))
    w, h = 40 + cols * column - 18, max(level) + 10
    head = text(20, 30, f"Circuit of {name}", 17, 'font-weight="600"')
    head += text(20, 50, "Pins with the same word next to them are connected.", 12, 'fill="#65707c"')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" font-family="system-ui, sans-serif" fill="#24313f">'
            f'<rect width="100%" height="100%" fill="#fff"/>{head}{"".join(o)}</svg>')  # fmt: skip


# --------------------------------------------------------------------------------------------- KiCad

G = 2.54
KINDS = {"power_in": "power_in", "power_out": "power_out", "ground": "passive", "io": "bidirectional", "in": "input", "out": "output", "passive": "passive"}
REF = [(r"resist|Ω|ohm", "R"), (r"capacit|[µunp]F\b", "C"), (r"diode", "D"), (r"fuse", "F"), (r"switch|button", "SW"), (r"motor|servo|pump", "M"),
       (r"batter|cell", "BT"), (r"transistor|mosfet", "Q"), (r"connector|socket|usb-c|plug|terminal", "J")]  # fmt: skip


def _q(s: object) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _id(*what: object) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "bonkbuild/thing/" + "/".join(map(str, what))))


def _fx(size: float = 1.27, more: str = "") -> str:
    return f"(effects (font (size {size} {size})){more})"


def _prop(k: str, v: str, x: float, y: float, hide: bool = True) -> str:
    return f"(property {_q(k)} {_q(v)} (at {x:.2f} {y:.2f} 0) {_fx(1.27, ' (hide yes)' if hide else '')})"


def schematic(c: Circuit, name: str) -> str:
    """The same circuit for KiCad 9, with a symbol made for every part. Footprints are left empty: which one fits depends on the part you buy."""
    found = look(c)
    net = {(d.id, p.name): n for n in found.nets for d, p in n.pins}
    root = _id(name)
    one: set[str] = set()  # wires that already have their source: KiCad allows one power output on a wire
    refs, count, libs, body = {}, Counter(), [], []  # type: ignore[var-annotated]
    x = y = 0.0
    for d in c.devices:
        words = f"{d.label} {d.value}".lower() if len(d.pins) <= 4 else ""
        letter = next((r for rx, r in REF if words and re.search(rx, words, re.I)), "U")
        count[letter] += 1
        ref = refs[d.id] = f"{letter}{count[letter]}"
        left, right = _sides(d)
        rows = max(len(left), len(right))
        hw, hh = 6 * G, round((rows + 1) / 2) * G + G
        sym = _q(f"bonkbuild:{d.id}")
        lib = [f"(symbol {sym} (pin_names (offset 0.6)) (exclude_from_sim no) (in_bom yes) (on_board yes)",
               _prop("Reference", letter, 0, hh + G, False), _prop("Value", d.value or d.label, 0, -hh - G, False), _prop("Footprint", "", 0, 0),
               _prop("Datasheet", "", 0, 0), _prop("Description", d.does, 0, 0), f"(symbol {_q(d.id + '_1_1')}",
               f"(rectangle (start {-hw:.2f} {hh:.2f}) (end {hw:.2f} {-hh:.2f}) (stroke (width 0.25) (type default)) (fill (type background)))"]  # fmt: skip
        if y + 2 * hh + 6 * G > 260:
            x, y = x + 40 * G, 0.0
        cx, cy = round((x + 22 * G) / G) * G, round((y + hh + 6 * G) / G) * G
        y += 2 * hh + 6 * G
        put, no = [], 0
        for side, pins in ((-1, left), (1, right)):
            for i, p in enumerate(pins):
                no += 1
                n = net.get((d.id, p.name))
                kind = KINDS[p.does]
                if kind == "power_out" and n:
                    kind = "passive" if n.wire.id in one else kind
                    one.add(n.wire.id)
                px, py = side * (hw + 2 * G), hh - G - i * G
                lib.append(f"(pin {kind} line (at {px:.2f} {py:.2f} {0 if side < 0 else 180}) (length {2 * G:.2f}) "
                           f"(name {_q(p.name)} {_fx(1.0)}) (number {_q(no)} {_fx(1.0)}))")
                ex, ey = cx + px, cy - py
                if not n:
                    put.append(f"(no_connect (at {ex:.2f} {ey:.2f}) (uuid {_q(_id('nc', d.id, p.name))}))")
                    continue
                fx = ex + side * 2 * G
                put.append(f"(wire (pts (xy {ex:.2f} {ey:.2f}) (xy {fx:.2f} {ey:.2f})) (stroke (width 0) (type default)) (uuid {_q(_id('w', d.id, p.name))}))")
                just = "right" if side < 0 else "left"
                put.append(f"(global_label {_q(n.wire.id)} (shape passive) (at {fx:.2f} {ey:.2f} {180 if side < 0 else 0}) "
                           f"{_fx(1.27, f' (justify {just})')} (uuid {_q(_id('l', d.id, p.name))}))")  # fmt: skip
        libs.append(" ".join(lib) + ") (embedded_fonts no))")
        body.append(" ".join([
            f"(symbol (lib_id {sym}) (at {cx:.2f} {cy:.2f} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid {_q(_id('s', d.id))})",
            _prop("Reference", ref, cx, cy - hh - G, False), _prop("Value", d.value or d.label, cx, cy + hh + G, False), _prop("Footprint", "", cx, cy),
            _prop("Datasheet", "", cx, cy), _prop("Description", d.does, cx, cy), *(f'(pin "{i + 1}" (uuid {_q(_id("p", d.id, i))}))' for i in range(no)),
            f"(instances (project {_q('circuit')} (path {_q('/' + root)} (reference {_q(ref)}) (unit 1)))))"]))  # fmt: skip
        body += put
    o = [f'(kicad_sch (version 20250114) (generator "bonkbuild") (generator_version "9.0") (uuid {_q(root)}) (paper "A2")', f"(title_block (title {_q(name)}))",
         "(lib_symbols", *libs, _FLAG, ")", *body]  # fmt: skip
    need = [n for n in found.nets if any(p.does == "power_in" for _, p in n.pins) and not any(p.does == "power_out" for _, p in n.pins)]
    for i, n in enumerate(need):  # fed through a switch or a fuse. This tells KiCad that power comes in here
        fx, fy = (10 + 14 * i) * G, 152 * G
        o.append(" ".join([
            f'(symbol (lib_id "bonkbuild:PWR_FLAG") (at {fx:.2f} {fy:.2f} 0) (unit 1) (exclude_from_sim no) (in_bom no) (on_board no)',
            f"(dnp no) (uuid {_q(_id('f', i))})",
            _prop("Reference", f"#FLG0{i + 1}", fx, fy), _prop("Value", "PWR_FLAG", fx, fy - 3.8, False), _prop("Footprint", "", fx, fy),
            _prop("Datasheet", "", fx, fy), _prop("Description", "", fx, fy), f'(pin "1" (uuid {_q(_id("fp", i))}))',
            f"(instances (project {_q('circuit')} (path {_q('/' + root)} (reference {_q(f'#FLG0{i + 1}')}) (unit 1)))))"]))  # fmt: skip
        o.append(f"(global_label {_q(n.wire.id)} (shape passive) (at {fx:.2f} {fy:.2f} 270) {_fx(1.27, ' (justify right)')} (uuid {_q(_id('fl', i))}))")
    o.append('(sheet_instances (path "/" (page "1"))) (embedded_fonts no))')
    return "\n".join(o) + "\n"


_FLAG = " ".join([
    '(symbol "bonkbuild:PWR_FLAG" (power) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom no) (on_board no)',
    _prop("Reference", "#FLG", 0, 1.9), _prop("Value", "PWR_FLAG", 0, 3.8, False), _prop("Footprint", "", 0, 0), _prop("Datasheet", "", 0, 0),
    _prop("Description", "", 0, 0),
    f'(symbol "PWR_FLAG_0_0" (pin power_out line (at 0 0 90) (length 0) (name "" {_fx()}) (number "1" {_fx()})))',
    '(symbol "PWR_FLAG_0_1" (polyline (pts (xy 0 0) (xy 0 1.27) (xy -1.016 1.905) (xy 0 2.54) (xy 1.016 1.905) (xy 0 1.27))',
    "(stroke (width 0) (type default)) (fill (type none)))) (embedded_fonts no))",
])  # fmt: skip
