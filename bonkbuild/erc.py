"""Electrical rule checks: which pin goes where, and whether the wiring can work.

Works on any controller (flight controller or microcontroller) plus a list of peripherals.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .schemas import I2cBus, Link, Net, Part, Rail, Uart

HEADROOM = 0.8  # warn above this share of a regulator's limit


@dataclass
class Wiring:
    uarts: dict[str, Uart] = field(default_factory=dict)  # part id -> port
    rails: dict[str, tuple[Part, Rail]] = field(default_factory=dict)  # part id -> (supplier, rail)
    loads: dict[tuple[str, str], float] = field(default_factory=dict)  # (supplier id, rail) -> peak mA
    problems: list[tuple[str, str]] = field(default_factory=list)  # (check id, text)


def _links(p: Part, bus: str) -> list[Link]:
    return [x for x in p.links if x.bus == bus]


def _mismatch(u: Uart, link: Link) -> int:
    """Lower is a more natural port for this role, so the wiring follows the board's own labels."""
    role, d = link.role.lower(), u.default.lower()
    if u.suits:  # the maker drew this one: follow the drawing, and leave the port free for that part
        return 0 if u.suits in role else 3
    if "gps" in role:
        return 0 if d == "gps" else 2
    if "receiver" in role:
        return 0 if d in ("rc input", "sbus") else 2
    if "radio" in role:
        return 0 if d.startswith("mavlink") else 1
    return 0 if d.startswith("user") or d == "free" else 1


def assign_uarts(ports: list[Uart], parts: list[Part]) -> dict[str, Uart] | None:
    """Best complete assignment by backtracking, or None if the ports can't serve everyone."""
    need = [(p, link) for p in parts for link in _links(p, "uart")]
    free = [u for u in ports if not u.reserved]
    best: tuple[int, dict[str, Uart]] | None = None

    def go(i: int, used: frozenset[str], cost: int, acc: dict[str, Uart]) -> None:
        nonlocal best
        if best and cost >= best[0]:
            return
        if i == len(need):
            best = (cost, dict(acc))
            return
        part, link = need[i]
        for u in free:
            if u.name in used or not u.rx or (link.needs_tx and not u.tx):
                continue
            go(i + 1, used | {u.name}, cost + _mismatch(u, link), {**acc, part.id: u})

    go(0, frozenset(), 0, {})
    return best[1] if best else None


def i2c_clashes(parts: list[Part]) -> list[tuple[int, list[str]]]:
    seen: dict[int, list[str]] = {}
    for p in parts:
        for link in _links(p, "i2c"):
            if link.address is not None:
                seen.setdefault(link.address, []).append(p.name)
    return [(a, names) for a, names in seen.items() if len(names) > 1]


def wire(controller: Part, suppliers: list[Part], loads: list[Part], buses: list[I2cBus]) -> Wiring:
    """Pick a port and a supply rail for every peripheral. `suppliers` own regulated rails, main one first."""
    w = Wiring()
    uarts = assign_uarts(controller.uarts, loads)
    if uarts is None:
        n = sum(len(_links(p, "uart")) for p in loads)
        free = sum(not u.reserved for u in controller.uarts)
        w.problems.append(("uart_ports", f"{n} parts need a serial port and {controller.name} has {free} usable."))
    else:
        w.uarts = uarts

    if any(_links(p, "i2c") for p in loads) and not buses:
        w.problems.append(("i2c_bus", f"{controller.name} has no documented I2C port."))
    for addr, names in i2c_clashes(loads):
        w.problems.append(("i2c_address", f"{' and '.join(names)} both answer at I2C address 0x{addr:02X}."))

    logic = min((b.logic_v for b in buses), default=3.3)
    for p in loads:
        if p.supply is None:
            continue
        cap = logic * 1.1 if any(x.bus == "i2c" and x.level == "follows_supply" for x in p.links) else 99
        options = [
            (s, r)
            for s in suppliers
            for r in s.rails
            if s.id != p.id and p.supply.v_min <= r.v <= min(p.supply.v_max, cap)
        ]
        if not options:
            why = f" at {logic:g} V, which its I2C lines need" if cap < 99 else ""
            w.problems.append(("rail_voltage", f"No regulated supply suits {p.name}{why}."))
            continue
        w.rails[p.id] = options[0]

    def draw(part_id: str, ma: float, depth: int = 0) -> None:
        if part_id not in w.rails or depth > 4:
            return
        s, r = w.rails[part_id]
        w.loads[(s.id, r.name)] = w.loads.get((s.id, r.name), 0) + ma
        draw(s.id, ma, depth + 1)  # as a linear regulator would: same current upstream

    for p in loads:
        if p.supply:
            draw(p.id, p.supply.peak_ma)
    return w


def signal_nets(controller: Part, loads: list[Part], w: Wiring, buses: list[I2cBus]) -> list[Net]:
    nets: list[Net] = []
    for p in loads:
        if p.id in w.rails:
            s, r = w.rails[p.id]
            vin = getattr(p.s, "power_pin", None) or (getattr(p.s, "pins", None) or {}).get("power", "VCC")
            nets.append(Net(net=f"{r.v:g}V", from_part=s.id, from_pin=r.name, to_part=p.id, to_pin=vin, kind="power"))
            nets.append(Net(net="GND", from_part=s.id, from_pin="GND", to_part=p.id, to_pin="GND", kind="ground"))
        for link in p.links:
            if link.bus == "uart" and p.id in w.uarts:
                u = w.uarts[p.id]
                pins = getattr(p.s, "pins", {}) or {}
                note = f"{link.baud} baud" if link.baud else ""
                nets.append(
                    Net(net=f"{u.name}_RX", from_part=p.id, from_pin=pins.get("tx", "TX"), to_part=controller.id,
                        to_pin=f"{u.name} RX", kind="signal", note=note)
                )  # fmt: skip
                if u.tx:
                    nets.append(
                        Net(net=f"{u.name}_TX", from_part=controller.id, from_pin=f"{u.name} TX", to_part=p.id,
                            to_pin=pins.get("rx", "RX"), kind="signal",
                            note=note if link.needs_tx else "optional, for setup")
                    )  # fmt: skip
            elif link.bus == "i2c" and buses:
                addr = f"address 0x{link.address:02X}" if link.address is not None else ""
                for pin in ("SDA", "SCL"):
                    nets.append(
                        Net(net=f"{buses[0].name}_{pin}", from_part=controller.id, from_pin=pin, to_part=p.id,
                            to_pin=pin, kind="signal", note=addr)
                    )  # fmt: skip
    return nets
