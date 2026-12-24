"""Anything that isn't a drone, a rover, a plane or an arm: say what it must measure, show, move or switch.

One controller, one source of power, and whatever each job needs. What sits in between follows from those: converters
for the voltages that are missing, a switch or a driver for everything that only takes power, a level shifter for LEDs,
a servo board when the controller runs out of signals. Then the whole circuit is judged with everything on at once.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import product
from math import ceil, floor, prod

from .. import case as box
from .. import functions as fn
from .. import mount
from ..db import PartsDB
from ..draft import Draft
from ..schemas import Also, MadePart, Net, Part, RequirementsSpec, Rule, Solid

LEDC = 8  # PWM channels of an ESP32-S3
RMT = 4  # its channels for addressable LEDs
HEADROOM = 0.8
WIFI_S = 20  # awake for this long to join the Wi-Fi and report
PULSE = 3  # seconds a beep or an unlocked door lasts when no time is given
STAYS = {"servo", "push"}  # what stays where it is without power
WAKES = {"door", "motion"}  # one wire that says yes or no can wake the controller, if it is on one of the first pins
WAKE_PIN = 21  # the last pin that works while an ESP32-S3 sleeps
WAKES_A_DAY = 20  # our guess, and the report says so
DARK_LED = 1.0  # mA that an addressable LED draws though it is dark. Our guess
DOSES_A_DAY = 6  # and this one
NAP_MIN = 720.0  # it reports twice a day even if nothing happened, so you know that the battery isn't empty
BED_MM = 210
NOMINAL = {"3V3": 3.3, "5V": 5.0, "12V": 12.0}
SUN_H = 1.0  # hours of full sun a day we plan with: a gray winter. Ours, not measured
CHARGE = 0.85  # share of the panel's current that ends up in the battery
COMBOS = 48  # sets of parts tried on every controller and every supply
TURNS = ("servo", "spin", "step")
AIR = {"temperature", "humidity", "co2", "voc", "dust", "pressure", "co", "gas"}
Row = tuple[Part, str, float, float]  # part, rail, usual mA, extra mA when it starts


@dataclass
class Unit:
    """One physical part that does something."""

    part: Part
    n: int  # which of its kind, from 1
    of: int
    does: list[str]
    rail: str = ""
    addr: int | None = None
    bus: int = 0  # which pair of I2C wires
    pins: dict[str, str] = field(default_factory=dict)  # pin of the part, or of its driver -> pin of the controller
    stage: Part | None = None
    hub: int | None = None  # channel on the servo board
    between: str = ""  # which of several equal drivers or level shifters is this one's, for the labels

    @property
    def id(self) -> str:
        words = self.part.id.removeprefix("adafruit_").removeprefix("towerpro_")
        return f"{words}{self.n if self.of > 1 else ''}"

    @property
    def mark(self) -> str:
        return f" ({self.n})" if self.of > 1 else ""


@dataclass
class Plan:
    spec: RequirementsSpec
    does: tuple[Part, ...]
    ctrl: Part
    src: Part
    units: list[Unit] = field(default_factory=list)
    items: Items = field(default_factory=lambda: Items())
    volts: dict[str, float] = field(default_factory=dict)
    feeds: dict[str, tuple[Part, str, str]] = field(default_factory=dict)  # rail -> who makes it, its pin, its ground pin
    made_from: dict[str, tuple[str, Part, float]] = field(default_factory=dict)  # rail -> rail it is made from, by what, mA per mA
    hub: Part | None = None
    hub_addr: int | None = None
    bus2: tuple[str, str] | None = None  # SDA and SCL of a second pair, if it takes one
    jack: Part | None = None
    charger: Part | None = None  # solar only, with the panel and what joins the two
    panel: Part | None = None
    lead: Part | None = None
    main: str = "5V"  # the rail everything comes from
    main_a: float = 0
    problems: list[tuple[str, str, str, str | None]] = field(default_factory=list)  # id, label, text, what to give up

    @property
    def battery(self) -> bool:
        return self.src.category == "pack"

    def fail(self, id: str, label: str, text: str, drop: str | None = None) -> None:
        self.problems.append((id, label, text, f"functions:{drop}" if drop else None))


class Items(list):
    """The parts, and the choice they follow from."""

    plan: Plan


# ------------------------------------------------------------------------------- choosing


def _ask(spec: RequirementsSpec) -> list[fn.Function]:
    """What it must do, once each."""
    out: dict[str, fn.Function] = {}
    for f in spec.functions:
        had = out.get(f.does)
        out[f.does] = f if had is None else f.model_copy(update={"qty": max(f.qty, had.qty)})
    return list(out.values())


def _fits(p: Part, f: fn.Function) -> bool:
    if p.id.startswith("own_"):
        return True
    have = p.s.ratings
    return all(have.get(k, 0) >= v - 1e-9 for k, v in fn.pull(f).items() if k != "leds")


def _short(p: Part, f: fn.Function) -> float:
    """How far a part is from what was asked, for picking the nearest."""
    return sum(max(0, 1 - p.s.ratings.get(k, 0) / v) for k, v in fn.pull(f).items() if k != "leds")


def _options(f: fn.Function, spec: RequirementsSpec, db: PartsDB) -> list[Part]:
    every = [p for c in ("module", "load") for p in db.of(c) if f.does in p.provides]
    good = [p for p in every if _fits(p, f)]
    if not good and every:
        least = min(_short(p, f) for p in every)
        good = [p for p in every if _short(p, f) <= least + 1e-9]
    want = {x.does for x in spec.functions}
    return sorted(good, key=lambda p: (_count(p, f) * (p.price_usd or 0) / max(1, len(want & set(p.provides))), p.id))[:5]


def _count(p: Part, f: fn.Function) -> int:
    if f.does == "lights" and "leds" in f.needs and p.category == "module":
        return max(f.qty, ceil(f.needs["leds"] / max(1, p.s.leds)))
    return f.qty


def _assign(asked: list[fn.Function], parts: tuple[Part, ...]) -> dict[str, list[str]] | None:
    """part id -> what it does. None if a part would have nothing to do."""
    out: dict[str, list[str]] = {p.id: [] for p in parts}
    for f in asked:
        if p := next((p for p in parts if f.does in p.provides), None):
            out[p.id].append(f.does)
    return None if any(not v for v in out.values()) else out


def _sets(spec: RequirementsSpec, db: PartsDB) -> list[tuple[Part, ...]]:
    asked = _ask(spec)
    lists = [o for o in (_options(f, spec, db) for f in asked) if o]
    while prod(map(len, lists)) > 3000:  # the dearest option of the longest list goes first
        longest = max(lists, key=len)
        longest.pop()
    seen: dict[tuple[str, ...], tuple[Part, ...]] = {}
    for pick in product(*lists):
        parts = tuple(sorted({p.id: p for p in pick}.values(), key=lambda p: (-len({f.does for f in asked} & set(p.provides)), p.id)))
        key = tuple(p.id for p in parts)
        if key not in seen and _assign(asked, parts) is not None:
            seen[key] = parts
    return sorted(seen.values(), key=lambda ps: (sum(p.price_usd or 0 for p in ps), len(ps)))[:COMBOS]


def candidates(spec: RequirementsSpec, db: PartsDB, *, invent: bool = False) -> Iterator[Items]:
    db = fn.known(db, spec)
    if not spec.functions or invent:
        return
    sources = ([] if spec.power in ("battery", "solar") else db.of("adapter")) + ([] if spec.power == "plug" else db.of("pack"))
    extras = {p.s.on for p in db.of("module")}  # controllers with a camera and a microphone on board: only for who wants those
    for parts in _sets(spec, db):
        used = {p.s.on for p in parts if p.category == "module"}
        for ctrl in db.of("controller"):
            if ctrl.id in extras - used or not all(_goes_on(p, ctrl, spec) for p in parts):
                continue
            for src in sources:
                if src.category == "pack" and ctrl.s.battery is None:
                    continue
                plan = make(spec, parts, ctrl, src, db)
                if src.category == "adapter" and src.s.out_v > 6 and "12V" not in plan.volts:
                    continue  # nothing in it wants 12 V
                yield plan.items


def _goes_on(p: Part, ctrl: Part, spec: RequirementsSpec) -> bool:
    """Some parts are soldered to one controller, and some need its extra memory."""
    if p.category != "module":
        return True
    big = p.s.psram or "music" in p.provides and any(f.does == "music" for f in spec.functions)
    return p.s.on in (None, ctrl.id) and bool(ctrl.s.psram or not big)


# ------------------------------------------------------------------------------- planning


def make(spec: RequirementsSpec, parts: tuple[Part, ...], ctrl: Part, src: Part, db: PartsDB) -> Plan:
    pl = Plan(spec, parts, ctrl, src)
    asked = _ask(spec)
    jobs = _assign(asked, parts) or {p.id: [f.does for f in asked if f.does in p.provides] for p in parts}
    for p in parts:
        n = max((_count(p, f) for f in asked if f.does in jobs[p.id]), default=1)
        pl.units += [Unit(p, i + 1, n, jobs[p.id]) for i in range(n)]
    _voltages(pl)
    _stages(pl, db)
    _supplies(pl, db)
    _addresses(pl)
    _pins(pl, db)
    _tell_apart(pl)
    if pl.charger:
        need = average(pl)[0] * 24 / CHARGE / SUN_H
        panels = sorted(db.of("panel"), key=lambda p: p.s.peak_ma)
        pl.panel = next((p for p in panels if p.s.peak_ma >= need), panels[-1])
        pl.lead = db[pl.panel.s.plug]
    count: dict[str, list] = {}

    def add(p: Part | None, n: int = 1) -> None:
        if p is not None:
            count.setdefault(p.id, [p, 0])[1] += n

    add(ctrl)
    add(src)
    for p in (pl.jack, pl.charger, pl.panel, pl.lead):
        add(p)
    for _, conv, _ in pl.made_from.values():
        add(None if conv is ctrl else conv)
    for u in pl.units:
        add(u.part)
        add(u.stage)
        if u.part.category == "module" and u.part.s.extra:
            add(db[u.part.s.extra.part])
    add(pl.hub)
    pl.items = Items((p, n) for p, n in count.values())
    pl.items.plan = pl
    return pl


def _tell_apart(pl: Plan) -> None:
    """Two pumps need two switches, and their wires must say which."""
    mates = [(u, u.stage.id if u.stage else u.part.s.extra.part if u.part.category == "module" and u.part.s.extra else "") for u in pl.units]
    for name in {m for _, m in mates if m}:
        same = [u for u, m in mates if m == name]
        for i, u in enumerate(same):
            u.between = f" ({i + 1})" if len(same) > 1 else ""


def _voltages(pl: Plan) -> None:
    """Which rail each part hangs on."""
    for u in pl.units:
        s, p = u.part.supply, u.part
        if s is None:
            continue
        if p.category == "load":
            opts = [("5V", 5.0), ("12V", 12.0)] + ([("3V3", 3.3)] if s.peak_ma <= 100 else [])
            opts = sorted((o for o in opts if s.v_min <= o[1] <= s.v_max), key=lambda o: abs(o[1] - p.s.v_nom))
        else:
            opts = [o for o in (("3V3", 3.3), ("5V", 5.0), ("12V", 12.0)) if s.v_min <= o[1] <= s.v_max]
            if len(opts) > 1 and opts[0][0] == "3V3" and s.peak_ma > 300 and not any(x.bus == "i2c" for x in p.links):
                opts = opts[1:]  # too much for the controller's own regulator
        if opts:
            u.rail = opts[0][0]
        else:
            pl.fail("rail_voltage", "Voltages", f"{p.name} wants {s.v_min:g} to {s.v_max:g} V. We can supply 3.3, 5 and 12 V.", u.does[0])


def _supplies(pl: Plan, db: PartsDB) -> None:
    """Source, jack and converters."""
    need = {u.rail for u in pl.units if u.rail}
    c, src = pl.ctrl, pl.src
    pl.volts["3V3"] = 3.3
    pl.feeds["3V3"] = (c, c.rails[0].name, "GND")
    pl.made_from["3V3"] = ("BAT" if pl.battery else "5V", c, 1.0)
    if pl.battery:
        pl.main, pl.main_a, pl.volts["BAT"] = "BAT", src.s.max_a, 3.6
        pl.feeds["BAT"] = (c, c.s.battery.pin, "GND")
        if pl.spec.power == "solar":
            pl.charger = db["adafruit_bq24074"]
            pl.main_a = min(pl.main_a, 1.5)  # what its load output gives
    elif src.s.connector == "usb_c":
        pl.main_a, pl.volts["5V"] = min(src.s.out_a, c.s.pass_a + 0.4), 5.0
        pl.feeds["5V"] = (c, c.s.supply_pin, "GND")
    else:
        pl.jack = db["adafruit_dc_jack"]
        pl.main, pl.main_a = ("12V" if src.s.out_v > 6 else "5V"), src.s.out_a
        pl.volts[pl.main] = src.s.out_v
        pl.feeds[pl.main] = (pl.jack, "+", "−")
    have = pl.volts[pl.main]
    if "12V" in need and pl.main != "12V":
        _convert(pl, db, "12V", 12.0, 3.2 if pl.battery else have)
    if ("5V" in need or pl.main == "12V") and pl.main != "5V":
        _convert(pl, db, "5V", 5.0, 3.2 if pl.battery else have)


def _convert(pl: Plan, db: PartsDB, rail: str, out_v: float, in_v: float) -> None:
    """The cheapest converter that can carry the load, or the strongest if none can."""
    pl.volts[rail] = out_v
    pl.made_from[rail] = (pl.main, pl.ctrl, out_v / in_v)  # so the load can be added up before one is picked
    want = _need_ma(pl, rail) / 1000
    fit = [p for p in db.of("converter") if p.s.out_v == out_v and p.s.in_min <= in_v <= p.s.in_max]

    def limit(p: Part) -> float:
        by_in = p.s.max_in_a * in_v * p.s.efficiency / out_v if p.s.max_in_a else p.s.max_out_a
        return min(p.s.max_out_a, by_in)

    if not fit:
        pl.fail("converter", "Voltages", f"No converter we know makes {out_v:g} V from {in_v:g} V.")
        del pl.made_from[rail]
        return
    good = sorted((p for p in fit if limit(p) >= want), key=lambda p: p.price_usd or 0)
    best = good[0] if good else max(fit, key=limit)
    if not good:
        pl.fail(f"convert_{rail}", f"Current at {out_v:g} V", f"It needs {want:.1f} A at {out_v:g} V. {best.name} gives {limit(best):.1f} A from this supply.")
    pl.feeds[rail] = (best, "VOUT", "GND")
    pl.made_from[rail] = (pl.main, best, out_v / in_v / best.s.efficiency)


def _own_rows(pl: Plan) -> list[Row]:
    rows: list[Row] = []
    for u in pl.units:
        if u.rail:
            a, b = u.part.supply.typ_ma, u.part.supply.peak_ma
            if u.stage and u.stage.s.drive == "hbridge":
                b = min(b, u.stage.s.peak_a * 1000)  # a motor driver limits what a jammed motor can take
            rows.append((u.part, u.rail, a, max(0, b - a)))
    s = pl.ctrl.supply
    return [*rows, (pl.ctrl, "BAT" if pl.battery else "5V", s.typ_ma, s.peak_ma - s.typ_ma)]


def _flow(pl: Plan, rail: str) -> list[tuple[str, float, float]]:
    """Everything drawn from a rail, through converters too: name, usual mA, extra mA when it starts."""
    out = [(p.name, a, b) for p, r, a, b in _own_rows(pl) if r == rail]
    for up, (down, _, k) in pl.made_from.items():
        if down == rail and up != rail:
            out += [(n, a * k, b * k) for n, a, b in _flow(pl, up)]
    return out


def _need_ma(pl: Plan, rail: str) -> float:
    """Everything running, and the hungriest one just starting."""
    f = _flow(pl, rail)
    return sum(x[1] for x in f) + max((x[2] for x in f), default=0)


def _stages(pl: Plan, db: PartsDB) -> None:
    """A switch or a driver for everything that has no signal of its own."""
    for u in pl.units:
        if u.part.category != "load" or not u.rail:
            continue
        s, v = u.part.s, NOMINAL[u.rail]
        a, peak = u.part.supply.typ_ma / 1000, u.part.supply.peak_ma / 1000
        fits = [
            p for p in db.of("stage")
            if p.s.drive == s.drive and p.s.v_min <= v <= p.s.v_max
            and (s.phase_a <= p.s.peak_a if s.phase_a else p.s.cont_a >= a and p.s.peak_a >= min(peak, 2 * a))
        ]  # fmt: skip
        if fits:
            u.stage = min(fits, key=lambda p: (p.price_usd or 0, p.id))
        else:
            what = {"switch": "switch", "hbridge": "motor driver", "stepper": "stepper driver"}[s.drive]
            pl.fail("driver", "Drivers", f"No {what} we know carries {a:.1f} A at {v:g} V for {u.part.name}.", u.does[0])


def _is_servo(u: Unit) -> bool:
    return u.part.category == "module" and any("servo" in x.role and x.bus == "pwm" for x in u.part.links)


def _wants(u: Unit) -> list[tuple[str, str]]:
    """(kind of pin, its name on the part or its driver)"""
    if u.part.category == "load":
        return [(x.bus, p) for x in (u.stage.links if u.stage else []) for p in x.pins]
    out = []
    for x in u.part.links:
        if x.bus == "uart":
            out += [("gpio", "TX"), ("gpio", "RX")]
        elif x.bus != "i2c":
            out += [(x.bus, p) for p in x.pins]
    return out


def _pins(pl: Plan, db: PartsDB) -> None:
    c = pl.ctrl.s
    servos = [u for u in pl.units if _is_servo(u)]
    want = [(u, k, p) for u in pl.units for k, p in _wants(u)]
    pwm = sum(k == "pwm" for _, k, _ in want)
    if servos and (pwm > LEDC or len(want) > len(c.gpio)):  # too many for the controller: the servos get a board of their own
        pl.hub = db["adafruit_pca9685"]
        for i, u in enumerate(servos):
            u.hub = i
        used = {u.addr for u in pl.units if u.bus == 0 and u.addr is not None}
        pl.hub_addr = next((a for a in (pl.hub.links[0].address, *pl.hub.links[0].more_addresses) if a not in used), None)
        if len(servos) > 16:
            pl.fail("pins", "Pins", f"{len(servos)} servos. One servo board drives 16.")
        want = [(u, k, p) for u, k, p in want if u.hub is None]
        pwm = sum(k == "pwm" for _, k, _ in want)
    if pwm > LEDC:
        pl.fail("pins", "Pins", f"It needs {pwm} pulsed signals. The controller makes {LEDC}.")
    adc, free = list(c.adc), [g for g in c.gpio if g not in c.adc]
    for u, _, p in [w for w in want if w[1] == "adc"]:
        if not adc:
            pl.fail("pins", "Pins", f"{pl.ctrl.name} has {len(c.adc)} pins that measure a voltage. This needs more.")
            return
        u.pins[p] = adc.pop(0)
    free += adc
    rest = [w for w in want if w[1] != "adc"]
    if any(u.bus for u in pl.units) and len(free) >= len(rest) + 2:
        pl.bus2, free = (free[-2], free[-1]), free[:-2]
    elif any(u.bus for u in pl.units):
        return pl.fail("pins", "Pins", "No pins left for a second pair of I2C wires.")
    if len(rest) > len(free):
        pl.fail("pins", "Pins", f"It needs {len(want)} pins besides the shared ones. {pl.ctrl.name} has {len(c.gpio)}. Split it into two systems.")
        return
    if pl.battery:
        for w in [w for w in rest if WAKES & set(w[0].does)]:
            if g := next((g for g in free if int(g[4:]) <= WAKE_PIN), None):
                w[0].pins[w[2]] = g
                free.remove(g)
                rest.remove(w)
    for (u, _, p), g in zip(rest, free, strict=False):
        u.pins[p] = g
    if sum(u.part.s.leds > 0 for u in pl.units if u.part.category == "module") > RMT:
        pl.fail("pins", "Pins", f"More than {RMT} separate LED parts. Chain them or take one long strip.")


def _addresses(pl: Plan) -> None:
    """An address for everything on the shared wires: jumpers first, then the controller's second pair of wires."""
    want = [(u, [x.address, *x.more_addresses]) for u in pl.units for x in u.part.links if x.bus == "i2c" and x.address is not None]
    want.sort(key=lambda w: len(w[1]))
    got: set[tuple[int, int]] = set()

    def go(i: int, buses: int) -> bool:
        if i == len(want):
            return True
        u, opts = want[i]
        for spot in ((b, a) for b in range(buses) for a in opts):
            if spot not in got:
                got.add(spot)
                if go(i + 1, buses):
                    u.bus, u.addr = spot
                    return True
                got.discard(spot)
        return False

    if go(0, 1) or go(0, 2):
        return
    for part, n, room in {u.part.id: (u.part, u.of, 2 * len(opts)) for u, opts in want}.values():
        if n > room:
            return pl.fail(
                "i2c_address", "I2C addresses", f"{n} × {part.name}, but only {room} can be told apart.", next(u for u, _ in want if u.part is part).does[0]
            )
    names = ", ".join(sorted({u.part.name for u, _ in want}))
    return pl.fail("i2c_address", "I2C addresses", f"Too many parts answer at the same address: {names}.")


# ------------------------------------------------------------------------------- judging


def evaluate(spec: RequirementsSpec, items: Items, db: PartsDB, made=None) -> Draft:
    db = fn.known(db, spec)
    pl = items.plan
    if pl.spec != spec:  # judged again after a change to the request
        still = tuple(p for p in pl.does if {f.does for f in spec.functions} & set(p.provides))
        pl = make(spec, still, pl.ctrl, pl.src, db)
    d = Draft(spec, pl.items, firmware="esphome", name=_name(spec, pl))
    _check_functions(d, pl)
    _check_rules(d, spec)
    _check_circuit(d, pl)
    _check_case(d, pl)
    _check_time(d, pl)
    d.check_comms(mavlink=False)
    if spec.constraints.payload_mass_g or spec.constraints.min_speed_mps:
        d.check("moves", "mission", "Moving parts", "WARN", "We pick the motors by the force you give them, not by the weight of your machine.")
    d.check_budget()
    pins = {f"{u.id}_{k}": v for u in pl.units for k, v in u.pins.items()}
    d.audit = {"pins": pins, "rails": {r: round(_need_ma(pl, r)) for r in pl.volts}, "addresses": {u.id: hex(u.addr) for u in pl.units if u.addr is not None}}
    d.wiring = lambda: nets(pl, db)
    return d


def _name(spec: RequirementsSpec, pl: Plan) -> str:
    words = [fn.label(spec, f.does) for f in _ask(spec)]
    head = ", ".join([words[0], *(w if w.isupper() or w[:3] in ("CO2", "UV") else w[0].lower() + w[1:] for w in words[1:3])]) if words else "Empty"
    more = f" and {len(words) - 3} more" if len(words) > 3 else ""
    how = "on solar power" if pl.charger else "on battery" if pl.battery else "on a USB-C charger" if pl.src.s.connector == "usb_c" else ""
    how = how or f"on a {pl.src.s.out_v:g} V adapter"
    return f"{head}{more}, {how}"


def _check_functions(d: Draft, pl: Plan) -> None:
    for f in _ask(d.spec):
        name, u = fn.label(d.spec, f.does), next((u for u in pl.units if f.does in u.does), None)
        key = f.does.replace(":", "_")
        if u is None:
            d.check(f"do_{key}", "mission", name, "FAIL", "No part we know does this. You can add one of your own.", requirement=f"functions:{f.does}")
            continue
        many = f"{u.of} × " if u.of > 1 else ""
        d.check(f"do_{key}", "mission", name, "PASS", f"{many}{u.part.name}.", requirement=f"functions:{f.does}")
        if u.part.id.startswith("own_") or f.does not in fn.DOES:
            continue
        if f.does in TURNS and {"kg", "cm"} & set(f.needs):
            _check_pull(d, f, u, name)
        for k, v in f.needs.items():
            if f.does in TURNS and k in ("kg", "cm"):
                continue
            n = fn.DOES[f.does].needs.get(k)
            if n is None:
                d.check(f"need_{key}_{k}", "mission", f"{name}: {k}", "UNKNOWN", f"We can't check {k} for this.", requirement=f"needs:{f.does}.{k}")
                continue
            have = u.part.s.leds * u.of if k == "leds" else u.part.s.ratings.get(k)
            unit = f" {n.unit}" if n.unit else ""
            if have is None:
                d.check(
                    f"need_{key}_{k}", "mission", f"{name}: {n.label.lower()}", "UNKNOWN", "Not published for this part.", requirement=f"needs:{f.does}.{k}"
                )
            else:
                if f.does == "relay" and k == "volts" and v > 60:
                    d.check("need_relay_volts", "mission", name, "FAIL",
                        "We never switch mains. Buy a finished, certified smart plug and add it below as a part of your own.",
                            requirement="functions:relay")  # fmt: skip
                    continue
                d.check(f"need_{key}_{k}", "mission", f"{name}: {n.label.lower()}", "PASS" if have >= v - 1e-9 else "FAIL",
                        f"{u.part.name} manages {have:g}{unit}. You asked for {v:g}{unit}.", value=have, limit=v, unit=n.unit,
                        requirement=f"needs:{f.does}.{k}")  # fmt: skip


def _check_pull(d: Draft, f: fn.Function, u: Unit, name: str) -> None:
    kg, cm, have = f.needs.get("kg"), f.needs.get("cm"), u.part.s.ratings.get("kgcm")
    if not (kg and cm) or have is None:
        text = "Not published for this part." if have is None else f"We also need {'how far that weight sits from the shaft' if kg else 'how much it lifts'}."
        d.check(f"pull_{f.does}", "mission", f"{name}: the weight on it", "WARN", text)
        return
    want, most = kg * cm * fn.SPARE, floor(have / fn.SPARE / cm * 1000) / 1000
    d.check(f"pull_{f.does}", "mission", f"{name}: the weight on it", "PASS" if have >= want - 1e-9 else "FAIL",
            f"{kg:g} kg at {cm:g} cm from the shaft pulls with {kg * cm:.3g} kg·cm. To get it moving we count {want:.3g}. {u.part.name} keeps up {have:g}.",
            value=most, limit=kg, unit="kg", requirement=f"needs:{f.does}.kg")  # fmt: skip


def rule_ok(spec: RequirementsSpec, r: fn.Rule) -> str:
    """Empty if the firmware can do it, otherwise why not."""
    have = {f.does for f in spec.functions}
    own = {"own:" + o.slug: o.connects for o in spec.own_parts}
    if r.when not in fn.TIMERS and r.when not in have:
        return f"{fn.label(spec, r.when)} isn't on the list"
    if r.then not in have:
        return f"{fn.label(spec, r.then)} isn't on the list"
    if r.then not in fn.CAN_DO and own.get(r.then) not in ("on_off", "motor", "output", "pwm"):
        return f"{fn.label(spec, r.then)} can't be switched"
    if r.when.startswith("own:") and own.get(r.when) not in ("input", "analog"):
        return f"the firmware can't read {fn.label(spec, r.when)} by itself"
    if r.when in fn.DOES and r.when not in fn.ON_OFF and fn.DOES[r.when].group not in ("sense", "input"):
        return f"{fn.label(spec, r.when)} doesn't measure anything"
    if r.is_ == "sets":
        if r.also:
            return f"{fn.label(spec, r.when)} turns things up and down directly, without a second condition"
        return "" if r.when in fn.DIALS and r.then in fn.FOLLOWS else f"{fn.label(spec, r.when)} can't turn {fn.label(spec, r.then)} up and down"
    if r.value is None and r.when not in fn.ON_OFF and own.get(r.when) != "input":
        return f"{fn.label(spec, r.when)} needs a number to compare with"
    return next((w for a in r.also if (w := _also_ok(spec, a, own))), "")


def _also_ok(spec: RequirementsSpec, a: Also, own: dict[str, str]) -> str:
    name = fn.label(spec, a.when)
    if a.when == "clock":
        return "" if a.value is not None and a.until is not None else "a part of the day needs a start and an end"
    if a.when not in {f.does for f in spec.functions}:
        return f"{name} isn't on the list"
    yes_no = a.when in fn.ON_OFF or own.get(a.when) == "input"
    if not (yes_no or own.get(a.when) == "analog" or a.when in fn.DOES and fn.DOES[a.when].usual is not None):
        return f"{name} doesn't measure anything"
    if yes_no != (a.is_ in ("on", "off")) or not yes_no and a.value is None:
        return f"{name} needs {'yes or no' if yes_no else 'a number to compare with'}"
    return ""


def _check_rules(d: Draft, spec: RequirementsSpec) -> None:
    bad = [w for r in spec.rules if (w := rule_ok(spec, r))]
    if bad:
        d.check("rules", "mission", "Rules", "WARN", f"Left out of the firmware: {'; '.join(bad)}.")
    elif spec.rules:
        timed = any(k == "clock" for r in spec.rules for k in (r.when, *(a.when for a in r.also)))
        how = "They work without Wi-Fi and without a server."
        if timed:
            how = "They work without a server. The time of day comes over Wi-Fi, once after every power cut."
        d.check("rules", "mission", "Rules", "PASS", f"All of them are in the firmware. {how}")
    elif any(f.does in fn.CAN_DO for f in spec.functions):
        d.check("rules", "mission", "Rules", "WARN", "Nothing happens by itself yet. You switch it from its own web page, or you add a rule.")


def _check_circuit(d: Draft, pl: Plan) -> None:
    for id, label, text, drop in pl.problems:
        if not any(c.id == id for c in d.checks):
            d.check(id, "electrical", label, "FAIL", text, requirement=drop)
    failed = {c.id for c in d.checks if c.status == "FAIL"}
    if "rail_voltage" not in failed and "converter" not in failed:
        d.check("rail_voltage", "electrical", "Voltages", "PASS", "Everything runs at a voltage its maker allows.")
    for rail, (_, conv, _) in pl.made_from.items():
        if rail == "3V3":
            need, limit, who = _need_ma(pl, rail), pl.ctrl.rails[0].max_ma, pl.ctrl.name
            d.check("current_3V3", "electrical", "Current at 3.3 V", "FAIL" if need > limit else "WARN" if need > limit * HEADROOM else "PASS",
                    f"{need:.0f} mA of the {limit:.0f} mA {who} can spare.", value=round(need), limit=limit, unit="mA")  # fmt: skip
        elif f"convert_{rail}" not in failed and conv is not pl.ctrl:
            need = _need_ma(pl, rail) / 1000
            d.check(f"convert_{rail}", "electrical", f"Current at {pl.volts[rail]:g} V", "PASS",
                    f"{need:.2f} A with everything on. {conv.name} can do that.", value=round(need, 2), unit="A")  # fmt: skip
    need, limit = _need_ma(pl, pl.main) / 1000, pl.main_a
    stall = sum(a + b for _, a, b in _flow(pl, pl.main)) / 1000
    status = "FAIL" if need > limit else "WARN" if need > limit * HEADROOM or stall > limit * 1.3 else "PASS"
    text = f"{need:.2f} A with everything running and the biggest one starting. This supply gives {limit:g} A."
    if status == "WARN" and need <= limit * HEADROOM:
        text += f" If every motor starts or jams at once they want {stall:.1f} A, so start them one after another."
    elif status == "WARN":
        text += " That is close to its limit."
    if pl.src.category == "adapter" and pl.src.s.connector == "usb_c":
        text = text.replace("This supply gives", "Through the controller's own USB socket we allow")
    d.check("supply", "electrical", "Power supply", status, text, value=round(need, 2), limit=limit, unit="A")
    if "driver" not in failed and (stages := [u for u in pl.units if u.stage]):
        hot = [u for u in stages if (u.part.s.phase_a or 0) > u.stage.s.cont_a]
        lim = [u for u in stages if u.part.supply.peak_ma / 1000 > u.stage.s.peak_a and u.part.s.drive == "hbridge"]
        if hot:
            text = f"Set the driver to {hot[0].part.s.phase_a:g} A and glue its heat sink on. Without one it gets too hot."
        elif lim:
            text = (
                f"{lim[0].stage.name} limits {lim[0].part.name} to {lim[0].stage.s.peak_a:g} A, so it starts softer and stalls weaker than the maker's figure."
            )
        else:
            text = "Each load has a switch or a driver that carries it."
        d.check("driver", "electrical", "Drivers", "WARN" if hot or lim else "PASS", text)
    if "pins" not in failed:
        n = len({g for u in pl.units for g in u.pins.values()})
        d.check("pins", "electrical", "Pins", "PASS", f"{n} of {len(pl.ctrl.s.gpio)} free pins used." if n else "Everything shares the I2C wires.")
    if "i2c_address" not in failed and any(u.addr is not None for u in pl.units):
        moved = [u for u in pl.units if u.addr is not None and u.addr != u.part.links[0].address]
        d.check("i2c_address", "electrical", "I2C addresses", "WARN" if moved else "PASS",
                "Set " + ", ".join(f"{u.part.name}{u.mark} to 0x{u.addr:02X}" for u in moved) + " with its jumper or solder bridge." if moved
                else "Every part answers at its own.")  # fmt: skip
    own = [u for u in pl.units if u.part.id.startswith("own_") and u.pins and u.part.supply and u.part.supply.v_min > 3.6 and u.part.category == "module"]
    if own:
        d.check(
            "logic",
            "electrical",
            "Signal level",
            "WARN",
            f"{own[0].part.name} runs above 3.3 V. Its signals must stay at 3.3 V, and 3.3 V must be enough for its input.",
        )
    mute = [u.part.name for u in pl.units if u.part.id.startswith("own_") and any(x.bus in ("i2c", "uart", "spi") for x in u.part.links)]
    if mute:
        d.check(
            "own_code",
            "electrical",
            "Your own part",
            "WARN",
            f"{' and '.join(dict.fromkeys(mute))} is wired and powered, but its block in firmware.yaml is up to you.",
        )
    danger = {"heater": "Add a thermal fuse to the heater and never leave it alone", "lock": "Make sure people can always get out when the power fails",
              "push": "Keep fingers out of the way, it doesn't feel them", "relay": "Low voltage only. For mains buy a finished, certified switch",
              "pump": "Keep the electronics higher than the water", "valve": "Keep the electronics higher than the water"}  # fmt: skip
    danger |= dict.fromkeys(("co", "gas"), "This is no alarm to trust your life to. Buy a certified one as well")
    danger |= {"card": "The number of a card can be copied, so don't guard anything valuable with it alone", "camera": "Tell people that a camera is running",
               "word": "Tell people that a microphone is listening"}  # fmt: skip
    if any(r.when == "dust" and r.then in ("buzzer", "speaker") for r in pl.spec.rules):
        danger["dust"] = "This is no smoke alarm to trust your life to. Buy a certified one as well"
    say = dict.fromkeys(t for u in pl.units for k, t in danger.items() if k in u.does)
    if say:
        d.check("safety", "mission", "Safety", "WARN", ". ".join(say) + ".")


# ----------------------------------------------------------------------------------- power


def sleeps(pl: Plan) -> bool:
    """Off between reports: only on a battery, and only if nothing has to stay awake."""
    return bool(pl.battery and (wakes(pl) or pl.spec.report_every_min and pl.spec.report_every_min >= 2 and not _awake(pl)))


def wakes(pl: Plan) -> Unit | None:
    """The one sensor that wakes it. Not a button, a press can be over before the controller has started."""
    alert = [u for u in pl.units if u.part.category == "module" and u.part.s.awake]
    if not pl.battery or len(alert) != 1 or not WAKES & set(alert[0].does) or any(int(g[4:]) > WAKE_PIN for g in alert[0].pins.values()):
        return None
    if any(r.also or r.when == "every" for r in pl.spec.rules) or pl.spec.own_parts:  # a second condition isn't measured yet when it wakes
        return None
    return alert[0] if not _awake(pl, alert[0]) else None


def nap_min(pl: Plan) -> float:
    """How long it sleeps at most."""
    if pl.spec.report_every_min:
        return max(2, pl.spec.report_every_min)
    return 30 if any(fn.DOES[k].group == "sense" and k not in fn.ON_OFF for u in pl.units for k in u.does if k in fn.DOES) else NAP_MIN


def _awake(pl: Plan, waker: Unit | None = None) -> list[str]:
    out = [u.part.name for u in pl.units if u.part.category == "module" and u.part.s.awake and u is not waker]
    if any(r.when == "clock" for r in pl.spec.rules):
        out.append("the clock")
    if any(r.when == "every" and r.value != pl.spec.report_every_min for r in pl.spec.rules):
        out.append("the timer")
    if yours := [k for u in pl.units for k in u.does if k in fn.CAN_DO and k not in {r.then for r in pl.spec.rules}]:
        out.append(f"what you switch yourself ({fn.label(pl.spec, yours[0]).lower()})")
    held = [r.then for r in pl.spec.rules if not lasts(r) and r.then not in STAYS and not rule_ok(pl.spec, r)
            and not (waker and r.when == "motion")]  # it doesn't fall asleep while something moves  # fmt: skip
    out += [f"what it switches ({fn.label(pl.spec, k).lower()})" for k in held]
    return out


def lasts(r: Rule) -> float | None:
    """For how many seconds a rule runs something. None is as long as it holds."""
    return r.seconds or (PULSE if r.then in ("buzzer", "speaker", "lock") or r.when in fn.TIMERS else None)


def awake_s(pl: Plan) -> float:
    return WIFI_S + max((u.part.s.warmup_s for u in pl.units if u.part.category == "module"), default=0)


def _switched(u: Unit) -> bool:
    return u.part.category == "load" or _is_servo(u) or "lights" in u.does


def _duty(pl: Plan, u: Unit) -> float:
    """Share of the day it is on. A guess, and the report says so."""
    rules = [r for r in pl.spec.rules if r.then in u.does]
    if not _switched(u) or not rules:
        return 1
    if not all(lasts(r) for r in rules):
        return 0.25
    return min(1, sum((lasts(r) or 0) * _times(pl, r) for r in rules) / 86400)


def _times(pl: Plan, r: Rule) -> float:
    """How often a day."""
    if r.when == "clock":
        return 1
    if r.when == "every":
        return 1440 / (r.value or 60)
    if (w := wakes(pl)) and r.when in w.does:
        return WAKES_A_DAY
    return DOSES_A_DAY if r.then in ("pump", "valve") else 48


def average(pl: Plan) -> tuple[float, str]:
    """What it draws from the battery over the day, in mA, and how that comes about."""
    k = {"3V3": 1.0, "BAT": 1.0} | {r: v[2] for r, v in pl.made_from.items()}
    loads = [u for u in pl.units if u.rail]
    duty = {u.id: _duty(pl, u) for u in loads if _switched(u)}
    work = sum(k.get(u.rail, 1) * (u.part.supply.typ_ma * duty[u.id] + (DARK_LED * u.part.s.leds * (1 - duty[u.id]) if "lights" in u.does else 0))
               for u in loads if u.id in duty)  # fmt: skip
    rest = [u for u in loads if u.id not in duty]
    on = sum(u.part.supply.typ_ma * k.get(u.rail, 1) for u in rest) + pl.ctrl.supply.typ_ma
    if sleeps(pl):
        nap, up, waker = nap_min(pl), awake_s(pl), wakes(pl)
        gated = bool(pl.ctrl.s.gate)
        idle = pl.ctrl.s.sleep_ma + 0.1 * (len(pl.made_from) - 1) + sum(
            0 if gated and any(x.bus == "i2c" for x in u.part.links)
            else (u.part.supply.sleep_ma if u.part.supply.sleep_ma is not None else u.part.supply.typ_ma) * k.get(u.rail, 1) for u in rest)  # fmt: skip
        if waker and "door" in waker.does:
            idle += 3.3 / 45  # through the controller's own 45 kOhm resistor, as long as the switch is closed
        share = min(1, up * (1 / (nap * 60) + (WAKES_A_DAY / 86400 if waker else 0)) + max(duty.values(), default=0))  # it stays awake for what it switches
        on = on * share + idle * (1 - share) + work
        how = f"About {on:.1f} mA on average, awake for {up:.0f} s every {_long(nap)}"
        if waker:
            how = (f"About {on:.2g} mA on average. It sleeps until {'the door moves' if 'door' in waker.does else 'something moves'}, then it is awake for "
                   f"{up:.0f} s. We assume {WAKES_A_DAY} times a day. It also reports every {_long(nap)}")  # fmt: skip
    else:
        on += work
        how = f"About {on:.0f} mA on average"
        if why := _awake(pl):
            how += f". It can't sleep, because {why[0]} has to stay on"
    if any(x < 1 for x in duty.values()):
        how += ". We assume each load runs only as long as its rule needs"
        often = {r.then: n for r in pl.spec.rules if r.when not in fn.TIMERS and lasts(r) and (n := _times(pl, r)) != WAKES_A_DAY}
        how += ": " * bool(often) + ", ".join(f"{fn.label(pl.spec, k).lower()} {n:g} times a day" for k, n in often.items())
    return on, how


def _long(minutes: float) -> str:
    return f"{minutes / 60:g} hours" if minutes >= 120 and minutes % 60 == 0 else f"{minutes:g} minutes"


def _check_time(d: Draft, pl: Plan) -> None:
    if not pl.battery:
        d.physics["time_min"] = None
        return d.check("time", "physics", "Running time", "PASS", "As long as it is plugged in.")
    on, how = average(pl)
    minutes = pl.src.s.capacity_mah * 0.85 / on * 60
    if pl.panel is None:
        return d.check_time(minutes, how + ". Estimate, give or take 30 %.")
    hours, days = on * 24 / CHARGE / pl.panel.s.peak_ma, minutes / 1440
    text = (
        f"{how}. The panel gives a day's use back in {hours:.1f} hours of full sun, and without any sun the battery lasts {days:.1f} days. "
        f"We plan with {SUN_H:g} hour a day, which is a gray winter. Estimate, give or take 30 %."
    )
    if hours <= SUN_H * 1.02:
        status = "PASS" if days >= 3 else "WARN"
    else:
        status = "WARN" if hours <= 3 else "FAIL"
        text += " It will run dry in winter." if status == "WARN" else " That is more than the sun gives on most days."
    d.physics["time_min"] = None if hours <= 3 else round(minutes, 1)
    d.check("time", "physics", "Running on the sun", status, text, value=round(hours, 1), limit=SUN_H, unit="h of sun")


# ------------------------------------------------------------------------------------ case


def _items(pl: Plan, db: PartsDB) -> tuple[list[box.Item], list[tuple[Part, str]]]:
    """What goes in the case, and what lies beside it."""
    inside: list[box.Item] = []
    outside: list[tuple[Part, str]] = []

    def put(p: Part, place: str = "inside", *, port: tuple[float, float] | None = None, window=None, vent: bool = False, mark: str = "") -> None:
        m = p.dimensions_mm
        if m is None:
            return
        if place == "outside":
            outside.append((p, p.name + mark))
        else:
            long, w = (m.l, m.w) if m.l >= m.w or port else (m.w, m.l)
            if window and m.l < m.w and not port:
                window = (window[1], window[0])
            inside.append(box.Item(p.id, p.name + mark, (long, w, m.h), place, window=window, port=port, vent=vent))  # type: ignore[arg-type]

    usb = pl.ctrl.s.usb_mm or (13, 8, None)
    eye = any("camera" in u.does and u.part.s.on for u in pl.units)  # then the whole board hangs in the lid and looks out
    put(pl.ctrl, pl.ctrl.s.place if eye else "inside", port=usb[:2], window=pl.ctrl.s.window_mm if eye else None)
    inside[-1].port_z = usb[2]
    if pl.jack:
        put(pl.jack, port=(12, 12))
    if pl.battery:
        put(pl.src)
    if pl.charger and pl.panel and pl.lead:
        put(pl.charger, port=(12, 12))
        put(pl.panel, "outside")
        put(pl.lead, "outside")
    for _, conv, _ in pl.made_from.values():
        if conv is not pl.ctrl:
            put(conv)
    for u in pl.units:
        s = u.part.s
        put(u.part, s.place, window=getattr(s, "window_mm", None), vent=bool(AIR & set(u.does)), mark=u.mark)
        if u.stage:
            put(u.stage, mark=u.mark)
        if u.part.category == "module" and s.extra:
            e = db[s.extra.part]
            put(e, e.s.place, window=e.s.window_mm, mark=u.mark)
    if pl.hub:
        put(pl.hub)
    return inside, outside


def _check_case(d: Draft, pl: Plan) -> None:
    db = fn.known(_DB.get(), d.spec)
    inside, outside = _items(pl, db)
    c = box.design(inside, len(outside))
    d.case = c  # type: ignore[attr-defined]
    x, y, z = c.outer
    by = {p.id: p for p, _ in pl.items} | {i.part_id: db[i.part_id] for i in inside}
    top = box.PLA * x * y * box.LID * 1.15
    d.made.parts += [
        MadePart(id="case", label="Case", process="3D print", material="PLA", mass_g=round(c.mass_g - top, 1),
                 how=["Print case.stl standing as it is, without supports.", "Double-sided foam tape holds the parts in their corners."]),
        MadePart(id="lid", label="Lid", process="3D print", material="PLA", mass_g=round(top, 1),
                 how=["Print lid.stl with its outside down, without supports.", "Four M3 × 10 self-tapping screws close it."]),
    ]  # fmt: skip
    d.solids.append(
        Solid(part_id="case", label="Case", shape="box", size=(x, y, z - box.LID), pos=(0, 0, (z - box.LID) / 2), mass_g=c.mass_g - top, collides=False)
    )
    d.solids.append(Solid(part_id="lid", label="Lid", shape="box", size=(x, y, box.LID), pos=(0, 0, z - box.LID / 2), mass_g=top, collides=False))
    for i in c.items:
        d.solids.append(Solid(part_id=i.part_id, label=i.label, shape="box", size=i.size, pos=(i.x, i.y, c.z(i)), yaw_deg=90 if i.turned else 0,
                              mass_g=by[i.part_id].mass_g or 0))  # fmt: skip
    at, col, row = x / 2 + 25, 0.0, -y / 2
    beside = [(p.id, name, (p.dimensions_mm.l, p.dimensions_mm.w, p.dimensions_mm.h), p.mass_g or 0) for p, name in outside]
    for id, (p, n) in mounts(pl).items():
        ops = mount.stands(p.s.mount)
        beside += [(f"mount_{id}", f"Bracket for {p.name}", mount.size(ops), mount.mass_g(ops))] * n
    for id, name, (long, w, h), grams in beside:  # in columns
        long, w = min(long, 180), min(w, 180)
        if row > -y / 2 and row + w > max(y / 2, 60):
            at, row, col = at + col + 12, -y / 2, 0.0
        d.solids.append(Solid(part_id=id, label=name, shape="box", size=(long, w, h), pos=(at + long / 2, row + w / 2, h / 2), mass_g=grams))
        row, col = row + w + 10, max(col, long)
    d.physics["auw_g"] = round(c.mass_g + sum((p.mass_g or 0) * n for p, n in pl.items))
    d.physics["height_mm"] = round(z)
    big = max(x, y) > BED_MM
    text = f"Everything fits in a case of {x:.0f} × {y:.0f} × {z:.0f} mm."
    if outside:
        text += f" {len(outside)} {'part stays' if len(outside) == 1 else 'parts stay'} outside, on a cable."
    if big:
        text += " Many printers are too small for that."
    d.check("case", "mechanical", "Case", "WARN" if big else "PASS", text, value=round(max(x, y)), limit=BED_MM, unit="mm")
    d.check_footprint(max(x, y))
    d.check_mass()
    if d.spec.environment != "indoor":
        d.check("weather", "mechanical", "Rain", "WARN", "The case isn't waterproof. Put it under a roof or in a sealed box.")
    if {"temperature", "humidity"} & {k for u in pl.units for k in u.does if u.part.s.place == "inside"}:
        d.check(
            "warmth",
            "mechanical",
            "Air sensor",
            "WARN",
            "The controller warms the air in the case. Compare with a thermometer once and set the difference in the firmware.",
        )
    _check_mounts(d, pl)


def mounts(pl: Plan) -> dict[str, tuple[Part, int]]:
    """Every motor that gets a bracket, and how many of them there are."""
    out: dict[str, tuple[Part, int]] = {}
    for u in pl.units:
        if u.part.category in ("module", "load") and mount.of(u.part):
            out[u.part.id] = (u.part, out.get(u.part.id, (u.part, 0))[1] + 1)
    return out


def _check_mounts(d: Draft, pl: Plan) -> None:
    held = mounts(pl)
    for id, (p, n) in held.items():
        m = p.s.mount
        mpa = mount.stress_mpa(m, p.s.ratings.get("kgcm", 0))
        d.made.parts.append(
            MadePart(id=f"mount_{id}", label=f"{f'{n} brackets' if n > 1 else 'Bracket'} for {p.name}", process="3D print", material="PLA",
                     mass_g=round(n * mount.mass_g(mount.bracket(m)), 1),
                     how=[f"Print mount_{id}.stl lying as it is, without supports{f', {n} times' if n > 1 else ''}.", f"Holds the motor with {m.screws}."])
        )  # fmt: skip
        warm = " Stepper motors get hot, so print it in PETG." if "step" in p.provides else ""
        d.check(f"mount_{id}", "mechanical", f"Bracket: {p.name}", "PASS" if mpa <= mount.LAYERS_MPA else "FAIL",
                f"Even with the motor blocked, the bracket feels {mpa:.2g} MPa. We count on {mount.LAYERS_MPA:g} between printed layers. "
                f"It takes {m.screws}.{warm}", value=round(mpa, 2), limit=mount.LAYERS_MPA, unit="MPa")  # fmt: skip
    does = {k for u in pl.units for k in u.does}
    if not {"servo", "spin", "step", "push"} & does:
        return
    text = "The bracket for the motor is in the print files. " if len(held) == 1 else "The brackets for the motors are in the print files. " if held else ""
    if {"servo", "push"} & does:
        text += "hinge.stl is a hinge for a lid or a flap. "
    if "push" in does:
        text += "The rod has a hole for a bolt at each end, so it can swing with what it pushes. "
    asked = {f.does: f.needs for f in d.spec.functions}
    loose = [fn.DOES[k].label.lower() for k in TURNS if k in does and not {"kg", "kgcm"} & set(asked.get(k, {}))]
    if loose:
        text += "If it lifts something, enter the weight, and we pick a motor for it. "
    d.check("structure", "mechanical", "What it moves", "WARN", text + "The frame around it is yours to build, and we can't check that.")


class _DB:
    """The shared parts list, for accessories that aren't in a build's own list."""

    @staticmethod
    def get() -> PartsDB:
        from ..db import default_db

        return default_db()


# ---------------------------------------------------------------------------------- wiring


def nets(pl: Plan, db: PartsDB) -> list[Net]:
    return [n for group in groups(pl, db).values() for n in group]


def groups(pl: Plan, db: PartsDB) -> dict[str, list[Net]]:
    """Every wire, under what it is for: "power", the servo board as "hub", or the id of the unit it serves."""
    c, out = pl.ctrl, {"power": []}
    now = out["power"]

    def net(name: str, a: Part, ap: str, b: Part, bp: str, kind: str, note: str = "") -> None:
        now.append(Net(net=name, from_part=a.id, from_pin=ap, to_part=b.id, to_pin=bp, kind=kind, note=note))  # type: ignore[arg-type]

    def power(rail: str, p: Part, pin: str, gnd: str = "GND", mark: str = "", note: str = "") -> None:
        who, plus, minus = pl.feeds[rail]
        net(rail, who, plus, p, pin + mark, "power", note)
        net("GND", who, minus, p, gnd + mark, "ground")

    swap, sock = "check plus and minus first, plugs of other makers are often swapped", f"battery socket ({c.s.battery.connector})" if pl.battery else ""
    if pl.charger and pl.panel and pl.lead:
        net("SUN", pl.panel, "+", pl.lead, "+", "power")
        net("GND", pl.panel, "−", pl.lead, "−", "ground")
        net("SUN", pl.lead, "plug", pl.charger, "DC socket", "power")
        net("CELL", pl.src, "plug", pl.charger, "Lipo Batt socket", "power", swap)
        net("BAT", pl.charger, "Load Out socket", c, sock, "power", "pull it before you plug in USB")
    elif pl.battery:
        net("BAT", pl.src, "plug", c, sock, "power", swap)
    elif pl.jack:
        net(pl.main, pl.src, "plug", pl.jack, "socket", "power")
    else:
        net("5V", pl.src, "USB-C plug", c, "USB-C socket", "power")
    for _, (down, conv, _) in pl.made_from.items():
        if conv is not c:
            power(down, conv, "VIN")
    if pl.jack:
        power("5V", c, c.s.supply_pin, note="unplug this before you plug in USB")
    bus, three = c.i2c[0], pl.feeds["3V3"][1]
    if pl.hub:
        now = out.setdefault("hub", [])
        power("3V3", pl.hub, "VCC")
        five = pl.feeds.get("5V", pl.feeds["3V3"])
        net("5V", five[0], five[1], pl.hub, "V+ terminal", "power", "power of all servos")
        net("GND", five[0], five[2], pl.hub, "GND terminal", "ground")
        net("SDA", c, bus.sda, pl.hub, "SDA", "signal", f"address 0x{pl.hub_addr or 0x40:02X}")
        net("SCL", c, bus.scl, pl.hub, "SCL", "signal")
    for u in pl.units:
        now = out.setdefault(u.id, [])
        p, m, k = u.part, u.mark, u.between
        i2c = next((x for x in p.links if x.bus == "i2c"), None)
        if u.stage:
            s = u.stage
            if u.rail in pl.feeds:
                power(u.rail, s, "V+", mark=k)
            for pin, level in s.s.tie:
                net(level, c, three if level == "3V3" else "GND", s, pin + k, "signal", "keeps it awake")
            if s.s.drive == "stepper":
                net("3V3", c, three, s, "VDD" + k, "power")
            for pin, g in u.pins.items():
                net(f"{u.id}_{pin}".upper(), c, g, s, pin + k, "signal")
            for o, w in zip(s.s.outs, ("coil 1", "coil 2") if s.s.drive == "stepper" else ("+", "−"), strict=False):
                net(f"{u.id}_OUT".upper(), s, o + k, p, w + m, "motor")
            continue
        if u.hub is not None and pl.hub:
            net(f"SERVO_{u.hub}", pl.hub, f"channel {u.hub}", p, "plug" + m, "signal", "the plug carries signal, plus and minus")
            continue
        if u.rail in pl.feeds:
            if i2c and u.rail == "3V3" and c.s.gate and not u.bus:
                net("3V3_I2C", c, "STEMMA QT V+", p, "VIN" + m, "power", "switched off while it sleeps")
                net("GND", c, "STEMMA QT GND", p, "GND" + m, "ground")
            else:
                power(u.rail, p, "V+", mark=m)
        elif p.links and "keypad" not in u.does:
            net("GND", c, "GND", p, "other wire" + m, "ground")
        if i2c:
            note = f"address 0x{u.addr:02X}" if u.addr is not None else ""
            sda, scl = pl.bus2 if u.bus and pl.bus2 else (bus.sda, bus.scl)
            tag = "2" if u.bus else ""
            net("SDA" + tag, c, sda, p, "SDA" + m, "signal", note)
            net("SCL" + tag, c, scl, p, "SCL" + m, "signal", note)
        if any(x.bus == "spi" for x in p.links):
            for a, b in (("clk", "SCK"), ("mosi", "MOSI"), ("miso", "MISO")):
                net(f"SPI_{b}", c, c.s.spi[a], p, b + m, "signal")
        extra = p.s.extra if p.category == "module" else None
        e = db[extra.part] if extra else None
        if e and extra and extra.power:
            power("3V3", e, extra.power, mark=k)
        for pin, g in u.pins.items():
            to, tp = (e, extra.signal + k) if e and extra.signal else (p, pin + m)
            net(f"{u.id}_{pin}".upper().replace(" ", "_"), c, g, to, tp, "signal")
        for a, b in extra.wires if e and extra else []:
            net(f"{u.id}_{a}_TO".upper().replace(" ", "_"), e, b + k, p, a + m, "signal")
    return {k: v for k, v in out.items() if v}


_LAST: dict[tuple[str, tuple[str, ...]], tuple[Plan, box.Case]] = {}


def again(spec: RequirementsSpec, key: list[str], db: PartsDB) -> tuple[Plan, box.Case]:
    """The plan and the case behind a finished build. The last one is kept: files, steps and the 3D view all ask."""
    db = fn.known(db, spec)
    slot = (spec.model_dump_json(), tuple(key))
    if slot in _LAST:
        return _LAST[slot]
    for items in candidates(spec, db):
        if [p.id for p, _ in items] == key:
            d = evaluate(spec, items, db)
            _LAST.clear()
            _LAST[slot] = (items.plan, d.case)  # type: ignore[attr-defined]
            return _LAST[slot]
    raise KeyError("these parts don't belong together")
