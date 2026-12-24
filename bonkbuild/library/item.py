"""One part of the list, and how the numbers in its text are read."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field

KINDS: dict[str, tuple[str, str]] = {  # id: (name on the page, words in a request)
    "gearmotor": ("Gearmotor", r"gear ?(?:ed )?motors?|geared dc|n20\b"),
    "bldc": ("Brushless motor", r"brushless(?: motors?)?|\bbldc\b|outrunners?|drone motors?|\d ?kv\b"),
    "stepper": ("Stepper motor", r"stepper(?: motors?)?|nema ?\d+"),
    "servo": ("Servo", r"servos?\b(?! (?:driver|controller))"),
    "actuator": ("Actuator", r"(?:linear |robot(?:ic)? )?actuators?|joint motors?"),
    "thruster": ("Thruster", r"(?:underwater )?thrusters?"),
    "motor": ("DC motor", r"(?:dc |brushed )?motors?\b(?! (?:driver|controller|shield|bracket|mount))"),
    "esc": ("ESC", r"\bescs?\b|speed controllers?"),
    "motor_driver": ("Motor controller", r"(?:motor|servo|stepper) (?:drivers?|controllers?|shields?|control)|h-?bridge"),
    "encoder": ("Encoder", r"(?:rotary |magnetic |absolute |quadrature )?encoders?"),
    "battery": ("Battery", r"batter(?:y|ies)|\blipo\b|li-?ion|nimh|18650|(?<!load )\bcells?\b"),
    "charger": ("Charger", r"(?:(?:li-?po|li-?ion|battery) )*charg(?:er|ing)|battery management|\bbms\b"),
    "regulator": ("Voltage regulator", r"(?:voltage )?regulators?|\bbuck\b|\bboost\b|step-?(?:up|down)|\bldo\b|dc-?dc|power suppl(?:y|ies)"),
    "propeller": ("Propeller", r"prop(?:eller)?s?\b"),
    "flight": ("Flight controller", r"flight controllers?|autopilots?|pixhawk"),
    "board": ("Controller board", r"(?:dev(?:elopment)? |controller |micro ?controller )boards?|arduino|raspberry|esp32(?: board)?"),
    "mcu": ("Microcontroller", r"micro ?controllers?|\bmcus?\b"),
    "radio": ("Radio module", r"radios?|wi-?fi modules?|bluetooth modules?|\blora\b|receivers?|telemetry|antennas?|\brfid\b|\bnfc\b"),
    "gnss": ("GPS", r"\bgps\b|\bgnss\b|\brtk\b"),
    "sensor": ("Sensor", r"sensors?|load cells?|\bimu\b|gyros?|accelerometers?|\blidar\b|hall|thermistors?|microphones?"),
    "display": ("Display", r"displays?|\boleds?\b|\blcds?\b|screens?"),
    "led": ("LED", r"\bleds?\b|lights?"),
    "sound": ("Buzzer or speaker", r"buzzers?|speakers?"),
    "relay": ("Relay", r"relays?"),
    "switch": ("Switch", r"switch(?:es)?|buttons?|potentiometers?"),
    "connector": ("Connector", r"connectors?|(?:cable )?(?:penetrators?|glands?)|\bjst\b"
                  r"|\busb(?:-c)? (?:port|socket|connector)|headers?|sockets?|terminal blocks?|\bplugs?\b"),
    "cable": ("Cable", r"cables?(?: glands?)?|wires?|tethers?"),
    "resistor": ("Resistor", r"resistors?|\d ?(?:k|m)?(?:ohm|Ω)"),
    "capacitor": ("Capacitor", r"capacitors?|\d ?[unp]f\b"),
    "inductor": ("Inductor", r"inductors?|\d ?[un]h\b"),
    "diode": ("Diode", r"diodes?|\btvs\b|zeners?|schottky|rectifiers?"),
    "transistor": ("Transistor", r"transistors?|mosfets?|\bigbt\b"),
    "fuse": ("Fuse", r"fuses?"),
    "crystal": ("Crystal", r"crystals?|oscillators?"),
    "chip": ("Chip", r"\bics?\b|chips?|op-?amps?|transceivers?|\badcs?\b|\bdacs?\b|eeprom|flash|logic|optocouplers?"),
    "screw": ("Screw", r"screws?|bolts?|countersunk(?: torx)?|(?:socket|button|pan|hex) head"),
    "nut": ("Nut", r"\bnuts?\b"),
    "insert": ("Threaded insert", r"inserts?|heat ?-?sets?"),
    "pin": ("Pin", r"(?:dowel|spring|roll|split|clevis|cotter|taper(?:ed)?|locating) pins?"),
    "washer": ("Washer", r"washers?"),
    "standoff": ("Standoff", r"stand-?offs?|spacers?"),
    "bearing": ("Bearing", r"bearings?"),
    "ring": ("Retaining ring", r"(?:retaining|snap|circlips?) ?(?:rings?)?|circlips?"),
    "oring": ("O-ring", r"o-?rings?|seals?"),
    "wheel": ("Wheel", r"wheels?|ty?ires?|casters?|tracks?"),
    "hub": ("Hub or shaft adapter", r"hubs?|(?:shaft )?(?:adapters?|couplers?|couplings?)"),
    "fan": ("Fan", r"\bfans?\b|blowers?"),
    "cooler": ("Peltier cooler", r"peltier|thermoelectric|\btec\b"),
    "bracket": ("Bracket", r"brackets?|mounts?"),
    "heatsink": ("Heat sink", r"heat ?-?sinks?|cooling fins?"),
    "magnet": ("Magnet", r"magnets?\b"),
    "spring": ("Spring", r"(?:compression |extension |torsion |tension )?springs?\b(?! (?:pins?|washers?))"),
    "hinge": ("Hinge", r"hinges?"),
    "linear": (
        "Rail, shaft or lead screw",
        r"(?:linear|guide|profiled?) (?:rails?|guides?|bearings?|shafts?|slides?|motion)|lead ?screws?|ball ?screws?|trapezoidal (?:screws?|spindles?)"
        r"|drawer slides?|telescopic (?:rails?|slides?)|precision shafts?",
    ),
    "pump": ("Pump or valve", r"pumps?|(?:solenoid |water |air )?valves?"),
    "pneumatic": ("Air fitting or cylinder", r"pneumatics?|(?:air|pneumatic) (?:cylinders?|fittings?|regulators?|grippers?|hoses?)|push-?in fittings?"),
    "solar": ("Solar panel", r"solar (?:panels?|cells?|modules?)|photovoltaic"),
    "gear": ("Gear", r"\bgears?\b|pulleys?|belts?"),
    "chassis": ("Chassis", r"chassis"),
    "profile": (
        "Metal section",
        r"extrusions?|thread(?:ed)? rods?|\b[tv]-?slots?\b|box sections?|tub(?:es?|ing)\b|pipes?|beams?\b|angle iron|steel (?:angles?|channels?)"
        r"|(?:steel|aluminium|aluminum|carbon(?: fib(?:er|re))?) (?:profiles?|rods?|bars?|strips?|sheets?)",
    ),
    "hull": (
        "Watertight tube or cap",
        r"watertight(?: \w+)* (?:tubes?|housings?|enclosures?|box(?:es)?|caps?|domes?|flanges?)|watertight|pressure (?:housings?|hulls?|vessels?)"
        r"|(?:underwater|subsea|waterproof)(?: \w+)* (?:tubes?|housings?|enclosures?|box(?:es)?)|end ?caps?",
    ),
    "float": ("Float or ballast", r"ballast|buoyancy|syntactic|floats?\b"),
    "tool": ("Tool", r"tools?|programmers?"),
    "other": ("Other", r"(?!)"),
}


@dataclass
class Item:
    id: str
    name: str
    kind: str
    maker: str = ""
    specs: dict[str, str] = field(default_factory=dict)  # as the source writes them
    size_mm: list[float] | None = None  # long, wide, high. For something round: diameter, diameter, length
    round: bool = False
    grams: float | None = None
    usd: float | None = None
    url: str = ""
    datasheet: str = ""
    worked_out: list[str] = field(default_factory=list)  # fields that we calculated instead of read
    source: str = ""
    checked: str = ""

    def line(self) -> str:
        d = {k: v for k, v in asdict(self).items() if v not in (None, "", [], {}, False) and k not in ("source", "checked")}
        return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------------------------------------- numbers with units

UNITS: dict[str, tuple[str, float]] = {  # as written: (what it measures, how many of our unit)
    "N·m": ("Nm", 1),
    "Nm": ("Nm", 1),
    "N.m": ("Nm", 1),
    "mN·m": ("Nm", 1e-3),
    "mNm": ("Nm", 1e-3),
    "kg·cm": ("Nm", 0.0980665),
    "kg-cm": ("Nm", 0.0980665),
    "kg.cm": ("Nm", 0.0980665),
    "kgcm": ("Nm", 0.0980665),
    "kgf·cm": ("Nm", 0.0980665),
    "kgf.cm": ("Nm", 0.0980665),
    "oz·in": ("Nm", 0.00706155),
    "oz-in": ("Nm", 0.00706155),
    "kg⋅cm": ("Nm", 0.0980665),
    "oz⋅in": ("Nm", 0.00706155),
    "N⋅m": ("Nm", 1),
    "lb·in": ("Nm", 0.112985),
    "mV": ("V", 1e-3),
    "kV": ("V", 1e3),
    "V": ("V", 1),
    "volts": ("V", 1),
    "volt": ("V", 1),
    "VDC": ("V", 1),
    "KV": ("kv", 1),
    "kv": ("kv", 1),
    "rpm/V": ("kv", 1),
    "RPM/V": ("kv", 1),
    "uA": ("A", 1e-6),
    "μA": ("A", 1e-6),
    "µA": ("A", 1e-6),
    "mA": ("A", 1e-3),
    "A": ("A", 1),
    "amps": ("A", 1),
    "amp": ("A", 1),
    "mAh": ("Ah", 1e-3),
    "mah": ("Ah", 1e-3),
    "Ah": ("Ah", 1),
    "Wh": ("Wh", 1),
    "mW": ("W", 1e-3),
    "W": ("W", 1),
    "kW": ("W", 1e3),
    "watts": ("W", 1),
    "rpm": ("rpm", 1),
    "RPM": ("rpm", 1),
    "r/min": ("rpm", 1),
    "mg": ("g", 1e-3),
    "g": ("g", 1),
    "grams": ("g", 1),
    "gram": ("g", 1),
    "kg": ("g", 1000),
    "lb": ("g", 453.6),
    "lbs": ("g", 453.6),
    "oz": ("g", 28.35),
    "um": ("mm", 1e-3),
    "μm": ("mm", 1e-3),
    "mm": ("mm", 1),
    "cm": ("mm", 10),
    "m": ("mm", 1000),
    "in": ("mm", 25.4),
    "inch": ("mm", 25.4),
    "inches": ("mm", 25.4),
    "″": ("mm", 25.4),
    '"': ("mm", 25.4),
    "Hz": ("Hz", 1),
    "kHz": ("Hz", 1e3),
    "MHz": ("Hz", 1e6),
    "GHz": ("Hz", 1e9),
    "mΩ": ("ohm", 1e-3),
    "Ω": ("ohm", 1),
    "ohm": ("ohm", 1),
    "ohms": ("ohm", 1),
    "kΩ": ("ohm", 1e3),
    "kohm": ("ohm", 1e3),
    "MΩ": ("ohm", 1e6),
    "pF": ("F", 1e-12),
    "nF": ("F", 1e-9),
    "uF": ("F", 1e-6),
    "μF": ("F", 1e-6),
    "µF": ("F", 1e-6),
    "nH": ("H", 1e-9),
    "uH": ("H", 1e-6),
    "μH": ("H", 1e-6),
    "µH": ("H", 1e-6),
    "mH": ("H", 1e-3),
    "CPR": ("cpr", 1),
    "cpr": ("cpr", 1),
    "PPR": ("cpr", 1),
    "°C": ("°C", 1),
    "℃": ("°C", 1),
    "N/mm": ("N/mm", 1),
    "kN": ("N", 1e3),
    "N": ("N", 1),
    "kgf": ("N", 9.80665),
    "kgf-cm": ("Nm", 0.0980665),
    "gf": ("N", 9.80665e-3),
    "MPa": ("MPa", 1),
    "kPa": ("MPa", 1e-3),
    "bar": ("MPa", 0.1),
    "psi": ("MPa", 6.8948e-3),
    "PSI": ("MPa", 6.8948e-3),
    "bit": ("bit", 1),
    "bits": ("bit", 1),
    "$": ("usd", 1),
}
SMALL = {k.lower(): v for k, v in reversed(UNITS.items())} | {
    "ma": UNITS["mA"],
    "mv": UNITS["mV"],
    "a": UNITS["A"],
    "v": UNITS["V"],
    "w": UNITS["W"],
    "mw": UNITS["mW"],
    "nm": UNITS["Nm"],
    "k": ("ohm", 1e3),
    "mhz": UNITS["MHz"],
    "kv": UNITS["KV"],
    "m": UNITS["m"],
    "mah": UNITS["mAh"],
    "kohm": UNITS["kΩ"],
    "mm": UNITS["mm"],
}
_N = r"[-+±]?\d+(?:[.,]\d+)?"
_UNIT = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
_LOW = "|".join(re.escape(u) for u in sorted(SMALL, key=len, reverse=True))
_READ = re.compile(rf"(?<![\w.])({_N})\s?(?:(?:{_UNIT})?\s?(?:-|–|~|to)\s?\+?({_N})\s?)?({_UNIT})(?![A-Za-zµμ·⋅]|/(?!pcs?\b|piece)[A-Za-z])")
_GIVE = re.compile(rf"(?<=\d)\s?(?:(?:{_UNIT})\s?(?:±|\+ ?/ ?-)\s?\d+(?:[.,]\d+)?(?=\s?(?:{_UNIT}))|(?:±|\+ ?/ ?-)\s?\d+(?:[.,]\d+)?)")  # how far it may be off
_ASKED = re.compile(rf"(?<![\w.])(\$)?({_N})\s?(?:(?:{_LOW})?\s?(?:-|–|~|to)\s?({_N})\s?)?({_LOW})?(?![\w·⋅])")


_PART = re.compile(r"(?<![\w./])(?:(\d+)[- ])?(\d{1,2})/(2|4|8|16|32|64)(?= ?(?:\"|in\b|inch))")


def decimal(text: str) -> str:
    """Inches the way shops write them, `1-1/4 in` and `5.00”`, as `1.25 in` and `5.00"`."""
    return _PART.sub(lambda m: f"{int(m[1] or 0) + int(m[2]) / int(m[3]):g}", re.sub("[”″]", '"', text))


def _f(s: str) -> float:
    return float(re.sub(r"[±+]|,(?=\d{3}\b)", "", s).replace(",", "."))


def amounts(text: str) -> Iterator[tuple[str, float, float]]:
    """(what, from, to) for every number with a unit, in our units."""
    for m in _READ.finditer(_GIVE.sub("", decimal(text))):
        what, k = UNITS[m[3]]
        a, b = _f(m[1]) * k, _f(m[2] or m[1]) * k
        yield what, min(a, b), max(a, b)
