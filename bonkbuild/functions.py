"""What a system can do: the words people use for it, what it can be asked for, and what a rule compares.

A system is anything that isn't a drone, a rover, a plane or an arm: a plant waterer, an air monitor, a lock, a feeder.
This file knows no parts. A part says in `provides` which of these it does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .db import PartsDB
from .schemas import Also, Dims, Link, OwnPart, Part, RequirementsSpec, Source, Supply
from .schemas import Function as Ask

GROUPS = {"sense": "Measure", "input": "Be told by", "show": "Show", "sound": "Sound", "act": "Do", "link": "Connect"}


@dataclass(frozen=True)
class Need:
    label: str
    unit: str
    usual: float


@dataclass(frozen=True)
class Does:
    label: str
    group: str
    rx: str
    unit: str = ""  # of the number a rule compares
    usual: float | None = None  # a sensible threshold to start from
    needs: dict[str, Need] = field(default_factory=dict)
    hint: str = ""


KGCM = Need("Force at 1 cm from the shaft", "kg", 0.5)
LOAD, ARM = Need("Weight it lifts", "kg", 0.2), Need("From the shaft to the middle of that weight", "cm", 5)
TURNS = {"kg": LOAD, "cm": ARM, "kgcm": KGCM}
SPARE = 1.5  # our allowance for friction and for getting it moving


def pull(f: Ask) -> dict[str, float]:
    """What is asked of a part, with a weight on an arm turned into the force it takes."""
    n = dict(f.needs)
    if f.does in ("servo", "spin", "step") and {"kg", "cm"} & set(n):
        kg, cm = n.pop("kg", 0), n.pop("cm", 0)
        if kg and cm:
            n["kgcm"] = max(n.get("kgcm", 0), kg * cm * SPARE)
    return n


DOES: dict[str, Does] = {
    "temperature": Does("Air temperature", "sense", r"temperature|thermostat|thermometer|how (?:hot|warm|cold)|\bclimate\b|weather|°c|degrees c", "°C", 26),
    "humidity": Does("Humidity", "sense", r"humidity|humid\b|damp|weather|\bclimate\b|mold", "%", 60),
    "pressure": Does("Air pressure", "sense", r"air pressure|barometer|barometric|weather", "hPa", 1000),
    "co2": Does("CO2", "sense", r"\bco2\b|co₂|carbon dioxide|stuffy", "ppm", 1000),
    "voc": Does("Smells and fumes", "sense", r"\bvocs?\b|air quality|fumes?\b|smell", "", 200),
    "dust": Does("Fine dust", "sense", r"\bdust\b|\bpm ?2|air quality|particulate|\bsmoke\b|\bfire (?:alarm|detector|warning)|pollution", "µg/m³", 25),
    "light": Does("Brightness", "sense", r"light (?:level|sensor)|brightness|\blux\b|ambient light|gets? dark|it's dark|is dark|daylight|sunset|sunrise|"
        r"dusk|(?:gets?|is|becomes) light\b", "lx", 50),
    "uv": Does("UV", "sense", r"\buv\b|ultraviolet|sunburn", "", 3),
    "color": Does("Color of a thing", "sense", r"colou?r (?:sensor|sorter|of)|detects? colou?r|sort\w* (?:\w+ )?by colou?r", "", 500),
    "distance": Does("Distance", "sense", r"distance|ultrasonic|how far|water level|(?<!noise )(?<!sound )(?<!light )\blevel sensor|"
        r"tank level|fill level|level of|parking|proximity|how full", "m", 0.3,
                     {"max_m": Need("Farthest", "m", 1)}),
    "motion": Does("People moving", "sense", r"motion|\bpir\b|movement|someone (?:walks|comes|enters)|intruder|burglar|walks? (?:in|by|past)"),
    "presence": Does("Someone in the room", "sense", r"\bradar\b|presence|occup(?:ied|ancy)|sitting|room is empty|empty room|"
        r"someone(?:'s| is) (?:there|in\b|at\b)|nobody(?:'s| is)? (?:there|in\b|left)"),
    "tilt": Does("Tilt and shaking", "sense", r"(?<!pan )(?<!pan-)(?<!and )\btilt|vibration|shak(?:e|es|ing)\b|accelerometer|gyro|earthquake|\bimu\b", "m/s²",
        5),
    "soil": Does("Soil moisture", "sense", r"soil|moisture|\bwaters? (?:itself|themselves)\b|"
        r"(?:water|irrigat)\w*[^.]{0,30}\b(?:plants?|garden|flowers?|herbs?|tomato\w*|pots?|bed)\b|"
        r"plant (?:water|monitor|sitter)|irrigation|\bwatering (?:system|robot|machine|timer)", "%", 35),
    "weight": Does("Weight", "sense", r"weigh|weight|\bscale\b|load cell|how heavy", "kg", 1, {"kg": Need("Heaviest", "kg", 2)}),
    "hot": Does("Very high temperature", "sense", r"thermocouple|\bkiln\b|\boven\b|\bsmoker\b|\bbbq\b|barbecue|furnace|\bgrill\b", "°C", 200),
    "probe": Does("Temperature of a liquid or a thing", "sense",
        r"water temperature|aquarium|fish ?tank|\bpool\b|ferment|brew|\bfridge\b|freezer|temperature probe|ds18b20|sous", "°C", 25),
    "power": Does("Voltage and current", "sense", r"power (?:meter|monitor|use|consumption)|\bcurrent (?:meter|sensor)|voltage|battery monitor|"
        r"\bwatts?\b meter", "W", 10,
                  {"volts": Need("Highest voltage", "V DC", 24)}),
    "door": Does("Door or window open", "sense", r"door (?:is )?(?:open\b|sensor|switch|contact|alarm)|window (?:is )?(?:open\b|sensor|contact)|reed|(?:door|"
        r"window|gate|lid|mailbox|letterbox|drawer) (?:is )?(?:opens|opened|left open)|mailbox"),
    "loud": Does("Loudness", "sense", r"\bloud|(?<!make )(?<!makes )(?<!make a )(?<!makes a )(?<!making )\bnoise|noisy|"
        r"sound (?:level|meter)|decibel|\bdb\b|\bclap", "dB", 70),
    "co": Does("Carbon monoxide", "sense", r"carbon monoxide|\bco (?:alarm|sensor|detector|level|monitor)", "ppm", 30),
    "gas": Does("Leaking gas", "sense", r"\bgas (?:leak|detector|sensor|alarm)|propane|methane|natural gas|\blpg\b|butane", "ppm", 2000),
    "ph": Does("pH of a liquid", "sense", r"\bph\b|acidity", "pH", 7),
    "position": Does("Position (GPS)", "sense", r"\bgps\b|\bgnss\b|where it is|location track|tracker"),
    "button": Does("Push button", "input", r"\bbuttons?\b|doorbell|press(?:ed|ing)?\b(?! sens)"),
    "knob": Does("Knob", "input", r"\bknob|\bdial\b|potentiometer|dimmer|turn it up", "%", 50),
    "keypad": Does("Keypad", "input", r"keypad|\bpin code|\bcode lock|\bpasscode|combination"),
    "joystick": Does("Joystick", "input", r"joystick|thumb ?stick", "%", 75),
    "card": Does("Card or key fob", "input", r"\brfid\b|\bnfc\b|key ?card|key ?fob|(?<!memory )(?<!sd )(?<!business )\bcard\b(?! (?:game|board|holder))"),
    "finger": Does("Fingerprint", "input", r"finger ?print|\bfinger\b"),
    "remote": Does("Infrared remote", "input", r"\bremote control|\b(?:infrared|ir|tv) remote|\b(?:a|my|the) remote\b(?! \w+)|\bremote\b(?=[,.]|$)"),
    "word": Does("Spoken words", "input", r"\bvoice|microphone|\bmic\b|speech|wake ?word|\bi say\b|spoken|\balexa\b|talk to"),
    "screen": Does("Small screen", "show", r"\bscreen|display|\bshows?\b(?! (?:a|an|my|the|your|its) (?:\w+ )?(?:card|tag|fob|finger|key))|"
        r"\boled\b|readout|dashboard on|\bclock\b"),
    "color_screen": Does("Color screen", "show", r"colou?r (?:screen|display)|\btft\b|\blcd\b"),
    "paper": Does("E-paper screen", "show", r"e-?ink\b|e-?paper"),
    "camera": Does("Camera", "show", r"camera|webcam|\bvideo\b|"
        r"\b(?:tak|send|snap|shoot|sav|mak|record|show)\w* (?:me )?(?:(?:a|an|the|my|some) )?(?:\w+ )?photos?\b|"
        r"\bphotos? (?:of|when|if|every|to my)\b|\bcctv\b|baby monitor|see who"),
    "lights": Does("Colored lights", "show", r"\bleds?\b|neopixel|(?<!gets )(?<!get )(?<!is )(?<!becomes )\blights?\b(?! (?:level|sensor))|\blamp\b|\bglow|"
        r"\bstrip\b|traffic light|night ?light", "", None,
                   {"leds": Need("How many LEDs", "", 7)}),
    "buzzer": Does("Beeper", "sound", r"buzz|\bbeep|\balarm\b|\bchime|doorbell|warns? me|alerts? me|\bding\b|mak(?:e|es|ing) (?:a |some )?(?:noise|sound)"),
    "speaker": Does("Speaker for tones", "sound", r"speaker|\btones?\b|melody|play(?:s|ing)? (?:a )?(?:sound|tune|music)|\bsiren"),
    "music": Does("Music from the network", "sound", r"\bmusic\b|\b(?:internet|web) ?radio|radio station|podcast|spotify|audio ?book|\bsongs?\b|\bmp3"),
    "pump": Does("Pump", "act", r"\bpump|(?:water|irrigat)(?:s|ing|er|e|es)? (?:my |the |a |some |\d+ )?(?:\w+ )?(?:plants?|garden|flowers?|herbs?|"
        r"tomato\w*|pots?|bed)\b|\bwaters (?:it |them |everything )?(?:when|if|every|at|once|twice|daily)\b|"
        r"\bwaters? (?:itself|themselves)\b|plant (?:waterer|watering|sitter)|\bwatering (?:system|robot|machine|timer)|"
            r"self[- ]watering|dosing|dispens\w+ (?:liquid|water|drinks?)|cocktail", "", None,
                 {"ml_min": Need("Flow", "mL/min", 80)}),
    "valve": Does("Water valve", "act", r"\bvalve|sprinkler|irrigation|\bfaucet|garden hose"),
    "lock": Does("Door lock", "act", r"\bun?lock|\block\b|\blocks\b|\block(?:er|box)|\blatch|\bsafe\b"),
    "fan": Does("Small fan", "act", r"\bfan\b|\bfans\b|ventilat|cooling|\bcools? (?:the|my|it)\b|blower|fresh air"),
    "heater": Does("Heating pad", "act", r"\bheat(?:er|ing|s|ed)?\b(?! (?:index|wave))|warm(?:s|er|ing)? (?:up|it|the)|incubat|\bdefrost", "", None,
        {"watts": Need("Heat", "W", 5)}),
    "relay": Does("Switch for another circuit", "act", r"\brelay|switch(?:es)? (?:on |off )?(?:a|an|my|the) (?:\w+ )?(?:appliance|device|circuit|motor|"
        r"garage|gate)|garage (?:door )?opener|\bmains\b|\boutlet|\b(?:110|115|120|220|230|240) ?v", "", None,
                  {"amps": Need("Current", "A", 1), "volts": Need("Voltage", "V DC", 12)}),
    "servo": Does("Turn to an angle", "act", r"\bservos?\b|\bflaps?\b|\blid\b|pan[- ]?tilt|\bgrip|\bfeed(?:er|s|ing)?\b|hatch|\bhexapod|robot (?:dog|leg|"
        r"face|hand|head)|\bturn(?:s|ing)? (?:the |my )?eggs?\b|\bwalk(?:s|ing)?\b(?! (?:in|by|past))|animatronic|blinds", "", None,
                  TURNS),
    "spin": Does("Keep turning", "act", r"(?<!stepper )(?<!servo )\bmotors?\b(?! driver)|\bspin|\brotat|turntable|conveyor|\bmixer|\bstir|\bwinch|\broller|"
        r"carousel|(?<!front )(?<!back )(?<!rear )(?<!bike )\bwheels?\b|\bcurtains?\b|\bdrapes\b", "", None,
                 TURNS | {"rpm": Need("Speed", "rpm", 30)}),
    "step": Does("Turn exact steps", "act", r"stepper|\bcnc\b|plotter|\bslider\b|x[- ]?y (?:table|stage)|precise(?:ly)? (?:turn|mov|position)|telescope|"
        r"star tracker|3d scanner|\baxis\b|\baxes\b", "", None, TURNS),
    "push": Does("Push and pull", "act", r"linear actuator|\bactuator|\bpush(?:es|ing)? (?!but|not|a but)|standing desk|\blifts?\b|raises?|coop door|"
        r"chicken|greenhouse (?:window|vent)|open(?:s|ing)? (?:the|a) (?:window|hatch|skylight)|(?:window|hatch|skylight|vent) opener", "", None,
                 {"kg": Need("Force", "kg", 10), "mm": Need("Travel", "mm", 100), "mm_s": Need("Speed", "mm/s", 10)}),
    "lora": Does("Long range radio", "link", r"\blora\b|\blorawan|long[- ]range|kilometers? away|no wi-?fi|off[- ]grid"),
}  # fmt: skip
ON_OFF = {"motion", "presence", "door", "button", "keypad", "card", "finger", "remote", "word"}  # what a rule can wait for without a number
CAN_DO = {k for k, d in DOES.items() if d.group in ("act", "sound")} | {"lights"}
DIALS = {"knob", "joystick"}
FOLLOWS = {"lights", "servo", "spin", "music"}  # what a knob can turn up and down
TIMERS = {"clock": Does("At a time of day", "time", "", "h", 8), "every": Does("Every so often", "time", "", "min", 60)}


def label(spec: RequirementsSpec, key: str) -> str:
    if key.startswith("own:"):
        return next((o.name for o in spec.own_parts if "own:" + o.slug == key), key[4:])
    return (DOES.get(key) or TIMERS[key]).label if key in DOES or key in TIMERS else key


def too(spec: RequirementsSpec, a: Also) -> str:
    """A second condition in words."""
    if a.when == "clock":
        start, end = (f"{round((v or 0) * 60) // 60}:{round((v or 0) * 60) % 60:02d}" for v in (a.value, a.until))
        return f"between {start} and {end}"
    name = label(spec, a.when)
    name = name if name[:2].isupper() else name[0].lower() + name[1:]
    return f"{name} says {'yes' if a.is_ == 'on' else 'no'}" if a.is_ in ("on", "off") else f"{name} {a.is_} {a.value:g}"


def catalogue() -> dict:
    """For the page's editor."""

    def row(k: str, d: Does) -> dict:
        return {"id": k, "label": d.label, "group": d.group, "unit": d.unit, "usual": d.usual, "on_off": k in ON_OFF, "can_do": k in CAN_DO,
            "dial": k in DIALS, "follows": k in FOLLOWS,
                "needs": [{"id": n, "label": v.label, "unit": v.unit, "usual": v.usual} for n, v in d.needs.items()]}  # fmt: skip

    return {"groups": GROUPS, "does": [row(k, d) for k, d in DOES.items()], "timers": [row(k, d) for k, d in TIMERS.items()]}


# --------------------------------------------------------------------- your own parts

_WAYS: dict[str, tuple[str, list[str]]] = {  # connects -> bus, pins on the part
    "output": ("gpio", ["IN"]), "input": ("gpio", ["OUT"]), "pwm": ("pwm", ["PWM"]), "analog": ("adc", ["OUT"]), "i2c": ("i2c", []),
    "uart": ("uart", []), "spi": ("spi", ["CS"]),
}  # fmt: skip


def own_part(o: OwnPart) -> Part:
    """The user's word is the source. Everything they gave is marked as theirs."""
    links, place = [], "outside" if o.outside else "inside"
    if o.connects in _WAYS:
        bus, pins = _WAYS[o.connects]
        links = [Link(bus=bus, role=o.name, pins=pins, address=o.address if bus == "i2c" else None)]  # type: ignore[arg-type]
    if o.connects in ("on_off", "motor"):
        v = max(o.v_min, min(o.v_max, 12.0)) if o.v_max >= 12 else o.v_max
        cat, specs = "load", {"drive": "switch" if o.connects == "on_off" else "hbridge", "v_nom": v, "place": place}
    else:
        cat, specs = "module", {"place": place, "awake": o.connects in ("input", "uart", "spi"), "logic_v": 3.3}
    size, url = o.size_mm, str(o.url) if o.url else "https://bonk.codes/"
    return Part(
        id="own_" + o.slug, category=cat, name=o.name, manufacturer="Yours", vendor_url=url, price_usd=o.price_usd, price_checked="yours",
        mass_g=o.mass_g, dimensions_mm=Dims(l=size[0], w=size[1], h=size[2]), provides=["own:" + o.slug],
        supply=Supply(v_min=o.v_min, v_max=o.v_max, typ_ma=o.ma, peak_ma=o.ma), links=links, specs=specs,
        sources=[Source(url=url, method="yours", quote="You typed in these numbers. Check them against its data sheet.",
                        fields=["price_usd", "mass_g", "dimensions_mm", "supply", "links"])],
    )  # type: ignore[arg-type]  # fmt: skip


def known(db: PartsDB, spec: RequirementsSpec) -> PartsDB:
    """The parts list plus what this user brought along."""
    mine = {p.id: p for p in map(own_part, spec.own_parts)}
    if not mine or mine.keys() <= db.parts.keys():
        return db
    out = object.__new__(PartsDB)
    out.parts = {**db.parts, **mine}
    return out


def found(text: str) -> list[str]:
    """Which functions a sentence names, in the order they appear."""
    at = {k: m.start() for k, d in DOES.items() if (m := re.search(d.rx, text))}
    return sorted(at, key=lambda k: at[k])
