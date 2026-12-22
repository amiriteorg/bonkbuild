"""The order to build a machine in. What can be checked early comes early, and nothing that spins or burns comes before the check that makes it safe.

Every wire of the wiring list belongs to exactly one step: the first one that takes wires and has both of its ends there.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .db import PartsDB, default_db
from .schemas import Net, VerifiedBuild

SETTINGS = {
    "ardupilot": "Put ArduPilot on it over USB and load ardupilot.param.",
    "px4": "Put PX4 on it over USB.",
    "betaflight": "Put Betaflight on it over USB.",
    "inav": "Put INAV on it over USB.",
}


@dataclass
class Step:
    title: str
    text: str
    parts: list[str] = field(default_factory=list)  # what goes on in this step, to light up in the 3D view
    wires: list[Net] = field(default_factory=list)
    takes: list[str] | None = None  # only wires that end at one of these parts. An empty list: none yet


def _screws(mount: str) -> str:
    """4xM2@9 is four M2 screws on a 9 mm circle."""
    n, size = mount.split("@")[0].split("x")
    return f"{n} {size} screws each"


def steps(b: VerifiedBuild, db: PartsDB | None = None) -> list[Step]:
    db = db or default_db()
    if not b.bom:
        return []
    ids: dict[str, list[str]] = {}
    for x in b.bom:
        if not x.shared:
            ids.setdefault(x.category, []).append(x.part_id)
    warn = {c.id: c.detail for c in b.checks if c.status == "WARN"}
    make = {"rover": _rover, "manipulator": _arm, "fixed_wing": _plane}.get(b.vehicle_type, _kit if "platform" in ids else _whoop)
    out = make(b, db, ids, warn)
    _wire(b, out)
    return out


def as_data(b: VerifiedBuild, db: PartsDB | None = None) -> list[dict]:
    """For the page."""
    return [{"title": s.title, "text": s.text, "parts": s.parts, "wires": [n.model_dump(mode="json") for n in s.wires]} for s in steps(b, db)]


def _wire(b: VerifiedBuild, out: list[Step]) -> None:
    for n in b.nets:
        both, there = {n.from_part, n.to_part}, set()
        for s in out:
            there |= set(s.parts)
            if both <= there and (s.takes is None or both & set(s.takes)):
                s.wires.append(n)
                break
        else:
            raise ValueError(f"no step for the wire {n.net} from {n.from_part} to {n.to_part}")


def _made(b: VerifiedBuild) -> list[Step]:
    """What has to be ordered or printed first, because it takes longest."""
    out = [
        Step(f"Print the {m.label.lower()}", f"{m.material}. Weigh it: the drawing says {m.mass_g:.1f} g.", [m.id]) for m in b.made if m.process == "3D print"
    ]
    for m in b.made:
        if m.process == "circuit board":
            out.append(
                Step(
                    "Order and fill the circuit board",
                    "Send board/ to a factory. Solder the flat parts first and the sockets last. Then measure 5V to GND with nothing plugged in: "
                    "more than 1000 ohm. "
                    "It carries most of the wires listed below, so those are plugs instead of solder.",
                    [m.id],
                )
            )
    return out


def _whoop(b: VerifiedBuild, db: PartsDB, ids: dict[str, list[str]], warn: dict[str, str]) -> list[Step]:
    fc, motor, frame, battery = ids["fc"], ids["motor"], ids["frame"], ids["battery"]
    limit = " " + warn["battery_amps"].split(". ")[1].rstrip(".") + "." if "battery_amps" in warn else ""
    out = _made(b)
    if not out and db.parts.get(frame[0]) is None:
        out.append(Step("Print the frame", "`bonkbuild design` writes the files and checks its strength.", frame))
    out += [
        Step(
            "Set up the flight controller",
            f"On the desk, before anything is in the way. {SETTINGS.get(b.firmware or '', 'Put the firmware on it over USB.')}{limit}",
            fc,
        ),
        Step(
            "Screw on the motors",
            f"{_screws(db[motor[0]].s.mount)}. Turn every motor by hand, then check with a meter that no screw touches its windings. "
            "A screw that is too long kills the motor.",
            [*frame, *motor],
            takes=[],
        ),
        Step("Mount the board and solder the motors", "It sits on its rubber grommets, with its arrow to the front. Tin the pads first.", fc),
        Step("Solder the battery lead", "Red to plus. Then measure plus to minus with a meter: it must not beep. Don't plug the battery in yet.", battery),
    ]
    out += [Step(f"Put the {m.label.split(' for ')[0].lower()} on top", " ".join(m.how), [m.id]) for m in b.made if m.process == "circuit board"]
    for kind, title, how in (
        ("flow_sensor", "Add the flow sensor", "Under the frame, looking down, with nothing in its view."),
        ("range_sensor", "Add the range sensor", "Looking down, with nothing in its view."),
        ("compass", "Add the compass", "On top, as far from the battery wires as it goes."),
        ("gnss", "Add the GPS", "On top, with a clear view of the sky."),
        ("radio", "Add the radio", "Load its program over USB before it goes in."),
        ("receiver", "Add the receiver", "Bind it to your transmitter first. Keep the antenna away from the props and the battery."),
    ):
        if kind in ids:
            out.append(Step(title, how, ids[kind]))
    out += [
        Step(
            "Power it up without props",
            "Through a current limiter the first time. The ground station should see every sensor. "
            "Run the motor test: order and direction as in wiring.svg. Then try the emergency stop and switch the transmitter off.",
            [*fc, *motor],
        ),
        Step("Close it up", f"Strap the battery in and weigh it: about {b.physics['auw_g']:.0f} g. It should balance in the middle of the frame.", battery),
        Step(
            "Put the props on",
            "Last. Two turn clockwise and two counter-clockwise. First flight in a net or outdoors, low, with one hand on the emergency stop.",
            ids["prop"],
        ),
    ]
    return out


def _kit(b: VerifiedBuild, db: PartsDB, ids: dict[str, list[str]], warn: dict[str, str]) -> list[Step]:
    rest = [p for c, ps in ids.items() if c not in ("platform", "battery") for p in ps]
    out = [Step("Put the kit together", "Follow the maker's guide. Leave the props off if they come separately.", ids["platform"])]
    if rest:
        out.append(Step("Add the rest", "With the power off.", rest))
    if "battery" in ids:
        out.append(Step("Connect the battery", "Check plus and minus on both plugs before the first time.", ids["battery"]))
    out.append(Step("Test without props", "Calibrate the sensors and check motor order, emergency stop and lost radio. Props come last.", ids["platform"]))
    return out


def _rover(b: VerifiedBuild, db: PartsDB, ids: dict[str, list[str]], warn: dict[str, str]) -> list[Step]:
    mcu, battery, regulator, bought = ids["mcu"], ids["battery"], ids.get("regulator", []), {x.part_id for x in b.bom}
    motors = ids.get("gearmotor") or sorted({n.to_part for n in b.nets if n.kind == "motor"} - bought)  # a kit brings its own
    board = next((m for m in b.made if m.process == "circuit board"), None)
    out = _made(b)
    if "encoder" in ids:
        out.append(Step("Solder the encoders to the motors", "They sit on the back of each motor, with the magnet disc on its shaft.", ids["encoder"]))
    out.append(Step("Put the chassis together", "Everything that turns. No batteries yet.", [*ids["chassis"], *motors]))
    if board:
        out.append(Step("Put the carrier board on", " ".join(board.how), [board.id]))
    power = "Put a switch in the plus wire. With the switch off, check plus and minus at the battery terminal."
    if regulator:
        power += " Switch on and measure the regulator before anything hangs on it: 4.85 to 5.2 V. Then take one battery out again."
    out += [
        Step("Wire the power", power, [*battery, *regulator], takes=battery),
        Step(
            "Add the controller",
            "Load its program over USB first. "
            + ("It is in firmware/." if b.made else "pins.h has the pin numbers. Never connect USB and the battery at the same time."),
            mcu,
        ),
        Step("Wire the motor driver", "One motor at a time.", ids["driver"]),
    ]
    for kind, title, how in (
        ("lidar", "Add the lidar", "Check its plug with a meter first: 5 V on the wrong contact can kill it."),
        ("range_sensor", "Add the range sensor", "Looking forward."),
    ):
        if kind in ids:
            out.append(Step(title, how, ids[kind]))
    fix = "change local.h as it says there" if b.made else "swap that motor's two wires"
    count = " Its count must go up too. If not, swap that encoder's A and B." if "encoder" in ids and not b.made else ""
    out.append(
        Step("Try it with the wheels in the air", f"Both sides must turn forward when told to. If one doesn't, {fix}.{count} Then put it on the floor.", motors)
    )
    return out


def _arm(b: VerifiedBuild, db: PartsDB, ids: dict[str, list[str]], warn: dict[str, str]) -> list[Step]:
    servo, hub = ids["servo"], ids["servo_bus"]
    return [
        Step("Number the servos", "They all come with the same number. Connect one at a time to the adapter and number them 1 to 6.", [*hub, *servo], takes=[]),
        Step(
            "Print and build the arm",
            "Follow the SO-101 guide, from the base up. Servo 1 turns the base and servo 6 is the gripper. "
            "Put each servo in its middle position before its horn goes on.",
            ids["arm"],
        ),
        Step("Chain the servos", "A cable from each servo to the next. Move every joint by hand to both ends: no cable may go tight.", servo),
        Step("Connect the power", "The plug goes into the adapter, never into a servo. " + warn.get("psu_stall", ""), ids["psu"]),
        Step("Calibrate", "With LeRobot on a computer. Keep your hands out of its reach when it first moves.", ids["arm"]),
    ]


def _plane(b: VerifiedBuild, db: PartsDB, ids: dict[str, list[str]], warn: dict[str, str]) -> list[Step]:
    out = [Step("Set up the flight controller", f"On the desk. {SETTINGS.get(b.firmware or '', 'Put the firmware on it over USB.')}", ids["fc"])]
    if "receiver" in ids:
        out.append(Step("Add the receiver", "Bind it to your transmitter first.", ids["receiver"]))
    if "gnss" in ids:
        out.append(Step("Add the GPS", "Clear view of the sky, away from the motor wires. Its arrow points forward.", ids["gnss"]))
    out += [
        Step("Put the plane together", "Props off. The servo and ESC wires go to the board.", ids["airframe"]),
        Step("Connect the battery", "Check plus and minus first. " + warn.get("connector", ""), ids["battery"]),
        Step(
            "Check every surface",
            "Stick right: the right aileron goes up. Stick back: the elevator goes up. "
            "Then tilt the plane by hand in a stabilized mode: the surfaces must push back.",
            ids["airframe"],
        ),
        Step("Balance it", f"Slide the battery until it balances where the maker's manual says. Weigh it: about {b.physics['auw_g']:.0f} g.", ids["battery"]),
        Step("Put the props on", "Last. Check that both blow backwards.", ids["airframe"]),
    ]
    return out
