"""Turns a sentence into a RequirementsSpec without a language model.

Reads numbers and names the user wrote, never makes any up, and lists every reading it had to add itself.
The optional LLM intake (agents.py) fills the same schema and is better with odd phrasing.
"""

from __future__ import annotations

import re

from .schemas import Constraints, RequirementsSpec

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
