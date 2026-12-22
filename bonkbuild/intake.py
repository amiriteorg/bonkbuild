"""Turns a sentence into a RequirementsSpec without a language model.

Reads numbers and names the user wrote, never makes any up, and lists every reading it had to add itself.
The optional LLM intake (agents.py) fills the same schema and is better with odd phrasing.
"""

from __future__ import annotations

import re

from .functions import CAN_DO, DOES, found
from .schemas import Constraints, Function, RequirementsSpec, Rule

NUM = r"(\d+(?:[.,]\d+)?)"
LESS = r"(?:<|≤|under|below|less than|at most|max(?:imum)?(?: of)?|up to|within|smaller than|no more than)\s*"
MORE = r"(?:>|≥|over|above|more than|at least|min(?:imum)?(?: of)?|longer than)\s*"

LOCALIZATION = {
    "optical_flow": r"optical[- ]?flow|flow sensor",
    "tof": r"\btof\b|time[- ]of[- ]flight|range ?finder|range sens",
    "uwb": r"\buwb\b|ultra[- ]?wide",
    "gps": r"\bgps\b|\bgnss\b|waypoint",
    "mocap": r"mo[- ]?cap|motion[- ]capture|vicon|optitrack",
    "vio": r"\bvio\b|visual[- ]inertial|visual odometry",
    "lidar": r"\blidar\b|\bslam\b|mapping|\bmaps?\b",
}
COMMS = {
    "esp_now": r"esp[- ]?now",
    "wifi": r"wi[- ]?fi",
    "elrs": r"\belrs\b|expresslrs|rc link|radio control",
    "mavlink": r"mavlink|ardupilot|\bpx4\b",
    "ros2_dds": r"\bros ?2?\b",
}
TAGS = {
    "swarm": r"swarm|fleet|multi[- ](?:robot|drone|agent)|several drones",
    "research": r"research|lab\b|university|thesis",
    "mapping": r"mapping|\bmaps?\b|slam",
    "photography": r"photo|camera|film|video|fpv",
    "education": r"teach|class ?room|student|school",
}


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def _mm(value: str, unit: str) -> float:
    return _f(value) * {"mm": 1, "cm": 10, "m": 1000, "in": 25.4, '"': 25.4, "inch": 25.4, "inches": 25.4}[unit]


def _g(value: str, unit: str) -> float:
    return _f(value) * (1000 if unit.startswith("k") else 1)


def parse_goal(text: str) -> RequirementsSpec:
    t = " " + re.sub(r"\s+", " ", text.lower().replace("’", "'")) + " "
    said: list[str] = []  # assumptions
    ask: list[str] = []
    c: dict = {}

    kind = _kind(t)
    if kind == "system":
        return _system(t)

    # What kind of machine
    if re.search(r"\barm\b|manipulator|gripper|pick[- ]and[- ]place|robot arm", t):
        vehicle = "manipulator"
    elif re.search(r"fixed[- ]?wing|\bplane\b|airplane|aeroplane|aircraft|glider|\bwing\b", t):
        vehicle = "fixed_wing"
    elif re.search(r"\brover|\bugv\b|wheeled|ground (?:robot|vehicle)|\bcar\b|\btank\b|tracked|driving|mobile robot", t):
        vehicle = "rover"
    else:
        vehicle = "multirotor"
        if not re.search(r"drone|quad|copter|multirotor|\buav\b|whoop|\bfly", t):
            said.append("You didn't name a kind of machine. We read it as a quadcopter.")

    # Where
    inside = re.search(r"indoor|inside|warehouse|office|\blab\b|\broom\b|house", t)
    outside = re.search(r"outdoor|outside|field\b|farm|forest|garden|survey", t)
    if inside and outside:
        env = "mixed"
    elif inside or outside:
        env = "indoor" if inside else "outdoor"
    else:
        env = "outdoor" if vehicle == "fixed_wing" else "indoor"
        said.append(f"You didn't say where. We assume {env}s." if env != "indoor" else "You didn't say where. We assume indoors.")

    # Numbers with a unit nobody can misread
    if m := re.search(rf"(?:\$|usd ?|€){NUM}(k)?", t) or re.search(rf"{NUM}(k)? ?(?:usd|dollars|bucks|€|eur)", t):
        c["max_budget_usd"] = _f(m[1]) * (1000 if m[2] else 1)
        if "€" in m[0] or "eur" in m[0]:
            said.append("Prices here are in dollars. We read your euro amount as dollars.")
        if re.search(r"(?:total|all together|for (?:all|the whole)|altogether)", t):
            ask.append("Is the budget for the whole fleet? We read it as the price of one machine.")

    if m := re.search(
        rf"{NUM} ?(?:g|kg|grams?) (?:payload|camera|load)|(?:payload|carry|carries|carrying|lift|lifts|lifting|picks? up)[^.;,\d]{{0,25}}{NUM} ?(kg|g)\b",
        t,
    ):
        unit = "kg" if "kg" in m[0] else "g"
        c["payload_mass_g"] = _g(m[1] or m[2], unit)

    if m := re.search(rf"{NUM} ?(?:°|deg)", t):
        c["max_slope_deg"] = min(45.0, _f(m[1]))
    if m := re.search(rf"{NUM} ?(m/s|mps|km/h|kph)", t):
        c["min_speed_mps"] = round(_f(m[1]) / (3.6 if m[2].startswith("k") else 1), 2)

    if m := re.search(rf"(?:{MORE})?{NUM}\+? ?(?:-|to)? ?(minutes?|mins?|hours?|hrs?|h)\b", t):
        c["min_flight_time_min"] = _f(m[1]) * (60 if m[2].startswith("h") else 1)

    lengths = [
        m for m in re.finditer(rf"({LESS}|{MORE})?{NUM} ?(mm|cm|inches|inch|in|\"|m)(?![a-z/])", t)
        if not re.search(r"(range|at|from|every|altitude|high|height)\s*$", t[: m.start()])
        and not re.match(r"\s*(?:range|high|altitude|away)", t[m.end() :])
    ]  # fmt: skip
    if vehicle == "manipulator":
        if hit := next((m for m in lengths), None):
            c["min_reach_mm"] = _mm(hit[2], hit[3])
    elif hit := next((m for m in lengths if m[1] and re.match(LESS, m[1])), None) or next((m for m in lengths if m[3] in ("mm", "cm")), None):
        c["max_footprint_mm"] = _mm(hit[2], hit[3])

    if m := re.search(rf"{NUM}(?: ?x|:1| to 1)? ?(?:thrust|twr)|(?:thrust[- ]to[- ]weight|twr)[^\d]{{0,15}}{NUM}", t):
        c["min_thrust_to_weight"] = max(1.0, _f(m[1] or m[2]))

    # Fleet
    fleet = 1
    noun = r"(?:drones?|units?|robots?|rovers?|machines?|quads?|copters?|vehicles?|agents?)"
    if m := re.search(rf"(\d+) ?(?:-|–|to) ?(\d+)\+? {noun}", t) or re.search(r"(?:fleet|swarm)(?: size)?(?: of)?:? (\d+) ?(?:-|–|to) ?(\d+)", t):
        fleet = int(m[1])
        said.append(f"Costs are worked out for {fleet}, the low end of your {m[1]} to {m[2]}.")
    elif m := re.search(rf"(?<![\d$.])(\d+)\+? {noun}", t) or re.search(r"(?:fleet|swarm)(?: size)?(?: of)?:? (\d+)", t):
        fleet = max(1, int(m[1]))

    # Named things
    tags = [k for k, rx in TAGS.items() if re.search(rx, t)]
    loc = [k for k, rx in LOCALIZATION.items() if re.search(rx, t)]
    com = [k for k, rx in COMMS.items() if re.search(rx, t)]
    if vehicle == "manipulator":
        loc, com = [], [x for x in com if x != "ros2_dds"]
        tags = [x for x in tags if x != "swarm"]
    if "swarm" in tags and fleet == 1:
        fleet = 5
        said.append("You didn't give a number for the swarm. We price it for 5.")

    open_air = re.search(r"no (?:prop )?guards?|without guards|open props", t)
    if re.search(r"duct|guard|whoop|cage|safe around|near people", t) and not open_air:
        c["prop_guards_required"] = True

    hold = re.search(r"hover|position[- ]hold|hold (?:its )?position|autonom|loiter|station[- ]?keep|waypoint", t)
    if vehicle == "multirotor":
        small = re.search(r"\bsmall|\bmicro\b|\bmini\b|\btiny\b|palm", t)
        if small and "max_footprint_mm" not in c:
            c["max_footprint_mm"] = 150.0
            said.append(f'We read "{small[0].strip()}" as 150 mm across or less.')
        if env == "indoor" and "prop_guards_required" not in c and not open_air:
            c["prop_guards_required"] = True
            said.append("Indoors, we ask for prop guards.")
        lab = {"swarm", "research", "mapping", "education"} & set(tags)
        if env == "indoor" and (hold or lab):
            c["position_hold"] = True
            if not {"mocap", "uwb", "vio"} & set(loc):
                added = [x for x in ("optical_flow", "tof") if x not in loc]
                loc += added
                why = "GPS doesn't work indoors, so it holds position with optical flow and a range sensor."
                said.append(why if added else "It should hold position by itself.")
            elif not hold:
                c["position_hold"] = False
        elif env != "indoor" and (hold or "gps" in loc or lab):
            c["position_hold"] = True
            if "gps" not in loc:
                loc.append("gps")
                said.append("Outdoors, it holds position with GPS.")
        if "min_thrust_to_weight" not in c:
            said.append("It should have 2.2 times its weight in thrust, enough to recover from a bump.")
    if vehicle == "multirotor" and re.search(r"3-?d[- ]?print|print(?:ed|able)? (?:my|the|a|own|your)|\bprinter\b|\binvent|custom frame|own frame", t):
        c["can_print"] = True
    if vehicle == "rover" and (m := re.search(r"track(?:s|ed)\b|\btank\b|wheel(?:s|ed)\b", t)):
        c["drive"] = "wheels" if m[0].startswith("wheel") else "tracks"
    if vehicle == "fixed_wing" and "gps" not in loc:
        loc.append("gps")
        said.append("A plane needs GPS to fly by itself.")

    if re.search(r"cheap|lowest cost|low[- ]cost|budget build|least expensive|affordable", t):
        opt = "cost"
    elif re.search(r"long(?:est)?[- ](?:flight|endurance|range|running)|endurance|as long as possible", t):
        opt = "endurance"
    elif re.search(r"light(?:est|weight)|as light as", t):
        opt = "light"
    else:
        opt = "balanced"

    if "photography" in tags:
        ask.append("Cameras aren't in the parts list yet. How heavy is yours? Add it as payload.")
    if "max_budget_usd" not in c:
        ask.append("What is the most one machine may cost? No limit is set.")
    if vehicle == "multirotor" and "min_flight_time_min" not in c:
        ask.append("How many minutes must it fly? No minimum is set.")
    if vehicle == "manipulator" and "payload_mass_g" not in c:
        ask.append("How heavy is the thing it has to lift?")

    return RequirementsSpec(
        vehicle_type=vehicle, environment=env, mission_tags=tags, optimize=opt, fleet_size=min(fleet, 500),
        constraints=Constraints(**c, localization=loc, comms_protocol=com), assumptions_made=said,
        clarifying_questions=ask[:3],
    )  # fmt: skip


# ----------------------------------------------------------------- anything else: a system

FLIES = (
    r"drone|quad|copter|multirotor|\buav\b|whoop|\bfl(?:y|ies|ying|ight)\b|hover|thrust|\btwr\b|swarm|propeller|\bprops?\b|"
    r"payload|optical[- ]?flow|elrs|mavlink|ardupilot|betaflight|\bpx4\b"
)
ARMS = r"\barm\b|manipulator|gripper|pick[- ]and[- ]place|robot arm"
WINGS = r"fixed[- ]?wing|\bplane\b|airplane|aeroplane|aircraft|glider"
DRIVES = r"\brover|\bugv\b|wheeled|ground (?:robot|vehicle)|tracked|mobile robot|robot car|driving robot"
MAYBE = r"\bcar\b|\btank\b|driving|\bwing\b"  # also a car in a garage and a tank full of water


def _kind(t: str) -> str:
    """"system" for everything that doesn't drive, fly or reach."""
    if any(re.search(rx, t) for rx in (FLIES, ARMS, WINGS, DRIVES)):
        return ""
    return "" if re.search(MAYBE, t) and not found(t) else "system"


WORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "twelve": 12, "both": 2}
SPAN = {"s": 1 / 60, "sec": 1 / 60, "min": 1, "h": 60, "hour": 60, "hr": 60, "day": 1440, "week": 10080, "month": 43200, "year": 525600}
FEELS = {  # what people say instead of a sensor: (function, comparison)
    r"\bdry\b|thirsty|dries out": ("soil", "below"), r"\bhot(?:ter)?\b|\bwarmer\b|too warm|overheat": ("temperature", "above"),
        r"\bcold(?:er)?\b|freez|\bfrost": ("temperature", "below"),
    r"\bdark\b|at night|sunset|dusk": ("light", "below"), r"\bbright\b|(?:gets?|is|becomes) light\b|sunrise|dawn|sunny": ("light", "above"),
        r"\bstuffy\b|bad air": ("co2", "above"),
    r"\bdamp\b|\bmuggy\b|steam": ("humidity", "above"), r"\bcode\b": ("keypad", "on"),
    r"\bcloser\b|\bnearer\b|too close|in front of": ("distance", "below"),
}  # fmt: skip
OVER = r"above|over|more than|exceed|higher|rises|reach|goes up|hotter|warmer|>|at least|louder|brighter"
UNDER = r"below|under|less than|drops?|falls?|lower|colder|darker|<|closer|nearer"
STOP = r"\bstops?\b|\b(?:turn|switch)(?:es|s)? (?:\w+ ){0,3}off\b|\bshuts?\b"
USUAL = {"soil": "below", "light": "below", "distance": "below"}
HOLD = {"pump": 8, "lock": 4, "lights": 60, "buzzer": 3, "speaker": 3, "valve": 600, "servo": 2, "relay": 60, "fan": 600, "spin": 5, "push": 20, "step": 5,
    "heater": 600}
NOT_YET = {"A camera": r"camera|\bvideo\b|photo", "A microphone": r"microphone|voice|\bmic\b|speech|noise level", "A fingerprint reader": r"fingerprint",
    "A card reader": r"\brfid\b|\bnfc\b|key ?card|\btags?\b",
           "A memory card": r"\bsd card|memory card", "An e-paper screen": r"e-?ink|e-?paper", "Solar power": r"\bsolar",
               "Gas detection": r"\bgas (?:leak|detector|sensor)|carbon monoxide|propane|methane",
           "pH": r"\bph\b", "Radar": r"\bradar\b", "Infrared remote": r"infrared remote|\bir remote|tv remote"}  # fmt: skip
PAIRS = [("soil", "pump"), ("soil", "valve"), ("keypad", "lock"), ("motion", "lights"), ("motion", "buzzer"), ("door", "buzzer"), ("button", "buzzer"),
    ("button", "speaker"),
         ("temperature", "fan"), ("humidity", "fan"), ("co2", "fan"), ("light", "push"), ("light", "lights"), ("co2", "lights"), ("temperature", "heater"),
             ("probe", "heater"),
         ("button", "servo"), ("button", "spin"), ("button", "push"), ("button", "lock"), ("distance", "buzzer"), ("distance", "pump"), ("motion", "speaker"),
             ("door", "speaker"), ("humidity", "relay"), ("temperature", "relay")]  # fmt: skip


def _minutes(value: str, unit: str) -> float:
    u = unit.rstrip("s") if len(unit) > 1 else unit
    return _f(value) * next(v for k, v in sorted(SPAN.items(), key=lambda kv: -len(kv[0])) if u.startswith(k))


def _needs(k: str, t: str) -> dict[str, float]:
    """Amounts, only where the sentence can mean one thing."""
    out: dict[str, float] = {}

    def take(key: str, rx: str, scale: float = 1.0) -> None:
        if key not in out and (m := re.search(rx, t)):
            out[key] = round(_f(m[1]) * scale, 4)

    if k == "lights":
        take("leds", rf"{NUM} ?(?:\w+ )?(?:leds?|neopixels?|pixels?)\b")
    elif k == "distance":
        take("max_m", rf"{NUM} ?m(?:eters?)?\b")
        take("max_m", rf"{NUM} ?cm\b", 0.01)
    elif k == "weight":
        take("kg", rf"{NUM} ?kg\b")
        take("kg", rf"{NUM} ?g(?:rams?)?\b", 0.001)
    elif k == "pump":
        take("ml_min", rf"{NUM} ?ml ?(?:/|per|a) ?min")
    elif k in ("servo", "spin", "step"):
        take("kgcm", rf"{NUM} ?kg[ ·*-]?cm")
        take("kgcm", rf"{NUM} ?n[ ·*-]?m\b", 10.2)
        if k == "spin":
            take("rpm", rf"{NUM} ?rpm")
    elif k == "push":
        take("kg", rf"{NUM} ?kg\b(?![ ·*-]?cm)")
        take("mm", rf"{NUM} ?mm\b(?! ?/)")
        take("mm", rf"{NUM} ?cm\b", 10)
    elif k == "relay":
        take("volts", rf"{NUM} ?(?:v|volts?)\b")
        take("amps", rf"{NUM} ?(?:a|amps?)\b")
    elif k == "power":
        take("volts", rf"{NUM} ?(?:v|volts?)\b")
    return {a: b for a, b in out.items() if b > 0}


def _qty(k: str, t: str) -> int:
    """A number right before it, unless that number measures something."""
    if DOES[k].group in ("show", "link"):
        return 1
    units = r"(?!(?:v|volts?|kg|g|a|amps?|w|watts?|mm|cm|m|min\w*|hours?|days?|sec\w*|ppm|ml|percent|degrees|leds?|and|or|with|at|over|every)\b)"
    n = 1
    for m in re.finditer(DOES[k].rx, t):
        if before := re.search(rf"(?:^|\s)(\d+|{'|'.join(WORDS)})\s+(?:{units}[a-z-]+\s+){{0,2}}$", t[: m.start()]):
            n = max(n, int(before[1]) if before[1].isdigit() else WORDS[before[1]])
    return min(64, n)


def _threshold(k: str, cond: str) -> tuple[str, float | None, bool]:
    """above or below, the number, and whether the user gave it."""
    way = "above" if re.search(OVER, cond) else "below" if re.search(UNDER, cond) else next((w for rx, (f, w) in FEELS.items() if f == k and re.search(rx,
        cond)), USUAL.get(k, "above"))
    if m := re.search(r"(-?\d+(?:[.,]\d+)?) ?(°? ?f\b|fahrenheit|cm\b|mm\b|g\b|%|°|c\b|ppm|lux|lx|m\b|kg)?", cond):
        v, u = _f(m[1]), (m[2] or "").replace("°", "").strip()
        if k in ("temperature", "hot", "probe") and u.startswith("f"):
            v = round((v - 32) / 1.8, 1)
        if k == "distance":
            v *= {"cm": 0.01, "mm": 0.001}.get(u, 1)
        if k == "weight" and u == "g":
            v /= 1000
        return way, round(v, 4), True
    return way, DOES[k].usual if way == USUAL.get(k, "above") or k != "temperature" else 18.0, False


def _system(t: str) -> RequirementsSpec:
    said: list[str] = []
    ask: list[str] = []
    c: dict = {}
    does = found(t)
    rules: list[Rule] = []

    for part in re.split(r"[.;!?](?!\d)|\n|, and (?=when|if)| and (?=when |if )", t):
        rules += _rules(part, does, said)
    if not rules:
        rules = _obvious([k for k in does if k != "buzzer" or "speaker" not in does], said, bool(re.search(r"thermostat|heat|boiler|radiator", t)))
    for r in rules:  # "when it gets dark" names no sensor, but it needs one
        for k in (r.when, r.then):
            if k in DOES and k not in does:
                does.append(k)
    drop: set[str] = set()
    if {"probe", "temperature"} <= set(does) and not re.search(r"\bair\b|\broom\b|weather", t) or {"hot", "temperature"} <= set(does):
        drop.add("temperature")
        rules = [r.model_copy(update={"when": "hot" if "hot" in does else "probe"}) if r.when == "temperature" else r for r in rules]
    if "relay" in does and _needs("relay", t).get("volts", 0) > 60:
        drop |= {"heater", "pump", "fan", "lights", "spin"}  # that is the thing on the mains, not one we add
    if {"speaker", "buzzer"} <= set(does) and not re.search(r"buzz|beep", t):
        drop.add("buzzer")
    does = [k for k in does if k not in drop]
    rules = list({(r.when, r.is_, r.value, r.then): r for r in rules if r.then not in drop and r.when not in drop}.values())
    if "color_screen" in does and "screen" in does:
        does.remove("screen")
    if {"door", "lock"} <= set(does) and not re.search(r"door (?:is )?(?:open|sensor|contact|alarm)", t):
        does.remove("door")

    if m := re.search(rf"(?:\$|usd ?|€){NUM}", t) or re.search(rf"{NUM} ?(?:usd|dollars|bucks|€|eur)", t):
        c["max_budget_usd"] = _f(m[1])
        if "€" in m[0] or "eur" in m[0]:
            said.append("Prices here are in dollars. We read your euro amount as dollars.")
    if m := re.search(rf"{LESS}{NUM} ?(mm|cm)\b(?: (?:wide|across|big|long|in size))", t):
        c["max_footprint_mm"] = _mm(m[1], m[2])
    if m := re.search(rf"(?:last|run|work|battery|surviv)\w*[^.;]{{0,30}}?(?:{MORE}|for )?(?:{NUM}|\b(a|one|two|three|six)) ?(hours?|days?|weeks?|months?|"
        rf"years?)\b", t):
        c["min_flight_time_min"] = _minutes(m[1] or str(WORDS[m[2]]), m[3])

    power = "battery" if re.search(r"batter(?:y|ies)|\blipo\b|portable|off[- ]grid|cordless|no (?:outlet|socket|plug)",
        t) and not re.search(r"battery monitor", t) else "any"
    if power == "any" and re.search(r"\busb\b|plug(?:ged|s)? in(?:to)?|wall (?:plug|socket|adapter)|power adapter", t):
        power = "plug"
    every = None
    if m := re.search(rf"(?:measur|report|log|send|check|read|updat|record)\w*[^.;]{{0,40}}?every {NUM}? ?(min|h)\w*", t):
        every = _minutes(m[1] or "1", m[2])
    elif power == "battery" and does and not any(k in does for k in ("screen", "color_screen", "button", "motion", "door", "keypad", "knob", "joystick",
        "position")):
        every = 30.0
        said.append("On a battery it sleeps and wakes up every 30 minutes, so it lasts.")

    outside = re.search(r"outdoor|outside|garden|field\b|farm|balcony|greenhouse|\broof|chicken|mailbox|letterbox", t)
    inside = re.search(r"indoor|inside|office|\broom|house\b|kitchen|bedroom|class ?room", t)
    missing = [name for name, rx in NOT_YET.items() if re.search(rx, t)]
    if "speaker" in does and re.search(r"music|bluetooth|spotify|radio|podcast|audio", t):
        missing.append("Playing music")
        said.append("The speaker plays tones and simple tunes, not music.")
    said = list(dict.fromkeys(said))
    if not does:
        said.append("We found nothing in there to measure, show, move or switch. Pick it below.")
    for k, why in (("soil", "one sensor stands for all plants in the same soil"), ("servo", "how strong it must be"), ("spin",
        "how strong and how fast it must be"), ("push", "how hard and how far it must push")):
        if k in does and k != "soil" and not _needs(k, t):
            ask.append(f"{DOES[k].label}: {why}? We took the smallest.")
    if "max_budget_usd" not in c:
        ask.append("What is the most it may cost? No limit is set.")
    return RequirementsSpec(
        vehicle_type="system", environment="mixed" if inside and outside else "outdoor" if outside else "indoor", constraints=Constraints(**c),
        optimize="cost" if re.search(r"cheap|lowest cost|low[- ]cost|affordable", t) else "endurance"
            if re.search(r"as long as possible|long(?:est)? battery", t) else "balanced",
        functions=[Function(does=k, qty=_qty(k, t), needs=_needs(k, t)) for k in does], rules=rules, missing=missing, power=power, report_every_min=every,
        assumptions_made=said, clarifying_questions=ask[:3],
    )  # type: ignore[arg-type]  # fmt: skip


def _can(text: str) -> list[str]:
    return [k for k in found(text) if k in CAN_DO]


def _hears(text: str) -> str | None:
    return next((k for k in found(text) if DOES[k].group in ("sense", "input")), None) or next((f for rx, (f, _) in FEELS.items() if re.search(rx, text)), None)


def _secs(text: str) -> float | None:
    m = re.search(rf"for (?:{NUM}|a|one) ?(sec|s\b|min|h)\w*", text)
    return round(_minutes(m[1] or "1", m[2]) * 60, 1) if m else None


def _rules(part: str, does: list[str], said: list[str]) -> list[Rule]:
    """The rules one sentence states: "when ... , ...", "... when ...", "... at 8:00", "... every 4 hours"."""
    out: list[Rule] = []
    secs = _secs(part)
    if m := re.search(r"\b(when(?:ever)?|if|once|as soon as|while)\b", part):
        before, after = part[: m.start()], part[m.end() :]
        cut = re.search(r",|\bthen\b", after)
        if cut:
            cond, act = after[: cut.start()], after[cut.end() :] + before
        elif _can(before):
            cond, act = after, before
        else:
            verb = re.search(r"\b(?:turn|switch|open|start|run|sound|light|play|pump|water|feed|unlock|beep|buzz|ring|warn|alert)s?\b", after)
            cond, act = (after[: verb.start()], after[verb.start() :]) if verb else (after, before)
        when = _hears(cond)
        targets = _can(act) or [k for k in _can(part) if k != when]
        if when:
            for then in targets:
                if DOES[when].usual is None:
                    out.append(Rule(when=when, then=then, seconds=secs or HOLD.get(then, 5)))
                    continue
                way, value, given = _threshold(when, cond)
                if re.search(STOP, act):
                    way = "below" if way == "above" else "above"
                unit = DOES[when].unit
                if not given and value is not None:
                    said.append(f"{DOES[when].label}: we start with {value:g}{' ' + unit if unit else ''} as the limit.")
                out.append(Rule(when=when, is_=way, value=value, then=then, seconds=secs or (HOLD[then] if then in ("pump", "buzzer", "speaker", "lock")
                    else None)))  # type: ignore[arg-type]
        return out
    acts = [k for k in _can(part)]
    hears = next((k for k in found(part) if DOES[k].group in ("sense", "input") and DOES[k].usual is not None), None)
    if hears and acts and (m := re.search(rf"\b(?:keep|hold|maintain)s?\b[^.;]*?\bat (?:about |around )?{NUM}", part)):  # a thermostat
        value = _threshold(hears, part[m.start(1) :])[1]
        return [Rule(when=hears, is_="below" if k in ("heater", "pump", "relay") else "above", value=value, then=k, seconds=secs
            or (HOLD[k] if k == "pump" else None)) for k in acts]
    if hears and acts and (m := re.search(rf"(?:{OVER}|{UNDER}) ?{NUM}", part)):
        way, value, _ = _threshold(hears, part[m.start() :])
        return [Rule(when=hears, is_=way, value=value, then=k, seconds=secs or (HOLD[k] if k in ("pump", "buzzer", "speaker", "lock") else None))
            for k in acts]  # type: ignore[arg-type]
    for m in re.finditer(r"\bat (\d{1,2})(?::(\d\d))? ?(am|pm|o'clock)?\b|\b(?:and|,) (\d{1,2}):(\d\d)\b", part):
        hour = int(m[1] or m[4]) + (12 if m[3] == "pm" and int(m[1]) < 12 else 0)
        if hour > 23 or not (m[2] or m[3] or m[5]):
            continue
        out += [Rule(when="clock", is_="on", value=round(hour + int(m[2] or m[5] or 0) / 60, 4), then=k, seconds=secs or HOLD.get(k, 5)) for k in acts]
    if not out and (m := re.search(r"\b(?:every|each) (morning|evening|night|noon)\b", part)):
        hour = {"morning": 8, "noon": 12, "evening": 18, "night": 22}[m[1]]
        said.append(f"We read the {m[1]} as {hour}:00.")
        out += [Rule(when="clock", value=hour, then=k, seconds=secs or HOLD.get(k, 5)) for k in acts]
    if not out and (m := re.search(rf"\b(?:every|each) {NUM}? ?(min|hour|h\b|day)\w*",
        part)) and not re.search(r"(?:measur|report|log|send|check|read|updat|record)\w*[^.;]{0,40}?every", part):
        out += [Rule(when="every", value=_minutes(m[1] or "1", m[2]), then=k, seconds=secs or HOLD.get(k, 5)) for k in acts]
    return out


def _obvious(does: list[str], said: list[str], heats: bool = False) -> list[Rule]:
    """What such a machine is plainly for, when nobody spelled it out."""
    for dial in ("knob", "joystick"):
        if dial in does and (then := next((k for k in ("lights", "servo", "spin") if k in does), None)):
            return [Rule(when=dial, is_="sets", then=then)]
    out: list[Rule] = []
    for a, b in PAIRS:
        if a in does and b in does and not any(r.then == b for r in out):
            d = DOES[a]
            if d.usual is None:
                out.append(Rule(when=a, then=b, seconds=HOLD.get(b, 5)))
            else:
                warm = b == "heater" or b == "relay" and heats and a == "temperature"
                way = "below" if warm else USUAL.get(a, "above")
                value = 20.0 if warm and a == "temperature" else d.usual
                out.append(Rule(when=a, is_=way, value=value, then=b, seconds=HOLD[b] if b in ("pump", "buzzer", "speaker", "lock")
                    else None))  # type: ignore[arg-type]
                said.append(f"{DOES[b].label}: on when {d.label if d.label[1].isupper() else d.label.lower()} is {way} "
                    f"{value:g}{' ' + d.unit if d.unit else ''}. That is our guess.")
    return out
