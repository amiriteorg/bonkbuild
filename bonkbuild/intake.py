"""Turns a sentence into a RequirementsSpec without a language model.

Reads numbers and names the user wrote, never makes any up, and lists every reading it had to add itself.
The optional LLM intake (agents.py) fills the same schema and is better with odd phrasing.
"""

from __future__ import annotations

import re

from .functions import CAN_DO, DOES, ON_OFF, found
from .leftover import leftover
from .schemas import Also, Constraints, Function, RequirementsSpec, Rule
from .things import ready
from .things.model import Wish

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


def _heaviest(t: str) -> float | None:
    """"under 250 grams", unless that is what it carries."""
    for m in re.finditer(rf"{LESS}{NUM} ?(kg|g|grams?)\b", t):
        if not re.search(r"(?:carr\w*|lift\w*|payload|load|picks? up|hold\w*|weighs? (?:things|"
            r"up)\w*)[^.;,]{0,20}$", t[: m.start()]) and not re.match(r" (?:payload|load)", t[m.end() :]):
            return _g(m[1], m[2])
    return None


WEIGHT = rf"{NUM} ?(kg|kilos?|g|grams?|lbs?|pounds)\b"
WEIGHS = (
    rf"(?:(?:that|which|and|it) )*(?:(?:should|must|may|can) )?(?:weigh(?:s|ing)? {LESS}|lighter than |(?:no|not) heavier than |"
    rf"(?:not|doesn't) weigh more than ){WEIGHT}"
)
CARGO = (  # "for a printer that weighs 20 kg" says what it holds. "for 2 people that weighs 12 kg" doesn't
    r"\b(?:for|holds?|holding|carr(?:y|ies|ying)|supports?) (?:an?|my|the|our|\d+(?! ?(?:kg|kilos?|g|lbs?|people|persons|adults|kids|children)\b)) "
    r"(?!(?:\w+ )?(?:camper|van|car|boat|tent|balcony|terrace|garden|kitchen|office|bedroom|bathroom|hallway|wall)\b)(?:[a-z-]+ ){1,3}$"
)


def _own_weight(t: str, end: int) -> tuple[float, str] | None:
    """What the thing itself may weigh, in grams, and the words that say so. `end` is where its name ends."""
    grams = lambda n, unit: _f(n) * ready.KG[unit] * 1000  # noqa: E731
    for m in re.finditer(WEIGHS, t):
        if not re.search(CARGO, t[: m.start()]) and not re.match(r"weigh ", m[0]) and not re.match(r"(?:that|which) weigh ", m[0]):
            return grams(m[1], m[2]), m[0]
    if m := re.match(rf" (?:of {LESS}|(?:under|below|less than) ){WEIGHT}", t[end:]):  # "a stool under 2 kg"
        return grams(m[1], m[2]), m[0]
    for m in re.finditer(rf"(?:,|;| and| but) (?:it )?{LESS}{WEIGHT}(?= ?(?:[,.;]|$))", t):  # "for 20 kg of books, at most 5 kg"
        if (load := re.search(WEIGHT, t[: m.start()])) and grams(load[1], load[2]) > grams(m[1], m[2]):
            return grams(m[1], m[2]), m[0]
    return None


# Words that no English sentence has, and words that nearly every one has
FOREIGN = (r"\b(?:ein|eine|einen|einem|der|das|für|mit|ich|möchte|und|une|des|pour|avec|qui|je|veux|el|los|una|para|quiero|uma|quero|il|gli|"
           r"een|voor|het|ik|jeg|vil|gerne|til|og|som|med|att|och|jag)\b")
ENGLISH = r"\b(?:the|that|for|with|my|i|and|of|to|which|from|under|it|is)\b"


def parse_goal(text: str) -> RequirementsSpec:
    """What a goal in English asks for, by rules. No language model has a part in it."""
    s, t = _parse(text), text.lower()
    if re.search(FOREIGN, t) and not re.search(ENGLISH, t):
        s.assumptions_made.insert(0, "This reads like another language. Without a language model only English is understood here, so write it in English, "
                                     "or let your Claude or ChatGPT plan read it.")
        if s.beyond and s.vehicle_type == "system" and not s.functions:
            s.beyond = None  # that would call an étagère "an une"
    if s.vehicle_type != "system" and (two := _two(t, s.object.ready if s.object else s.vehicle_type)):
        s.assumptions_made.insert(0, two)
    return s


KINDS = {"a robot arm": ("manipulator", r"\brobot(?:ic)? arm\b"), "a drone": ("multirotor", r"\b(?:drone|quadcopter|multicopter)\b"),
         "a rover": ("rover", r"\brover\b|\brobot car\b"), "a plane": ("fixed_wing", r"\b(?:air)?plane\b")}


def _two(t: str, got: str) -> str:
    """A drone and a rover are two machines. Only one is worked out, so say which."""
    got = "multirotor" if got in ("lift_drone", "fpv_drone") else got
    here = {name: m.start() for name, (_, rx) in KINDS.items() if (m := re.search(rx, t))}
    mine = next((name for name in here if KINDS[name][0] == got), None)
    for name, at in here.items():
        if mine and name != mine:
            between = t[min(at, here[mine]) : max(at, here[mine])]
            if re.search(r"(?:,| and| with| plus) (?:(?:a|an|the|my|one) )?(?:[a-z]+ ){0,2}$", between) and not re.search(r"[.;]", between):
                return f"You named {mine} and {name}. This is only {mine}. Ask for {name} by itself to get that too."
    return ""


def _parse(text: str) -> RequirementsSpec:
    t = " " + re.sub(r"\s+", " ", text.lower().replace("’", "'")) + " "
    said: list[str] = []  # assumptions
    ask: list[str] = []
    c: dict = {}

    beyond = _beyond(t)
    if beyond and beyond[0].startswith(("a drone with six", "a drone with eight")) and re.search(LIFTS, t) and re.search(rf"{NUM} ?k?g\b", t):
        beyond = None  # we have a drone for loads. It says that it gets four motors
    if not beyond and (thing := _object(t)):
        return thing
    if (beyond[1] if beyond else _kind(t)) == "system":
        s = _system(t, beyond[0] if beyond else None)
        it = None if beyond else subject(t)
        named = it and not s.functions and re.search(r"(?:holder|mount|stand|rack|hanger|organi[sz]er|tray|clamp|clip|ramp|opener|cover|case)s?$", it[0])
        named = named or it and re.search(r"\b(?:lift|hoist|crane|winch|jack|elevator)s?$", it[0])  # more than the motor in it
        idle = it and it[1] and not s.functions and not re.search(PART_OF_IT, f"{it[0]} ")  # "a dog house" does nothing, and is all that was asked for
        if it and (it[1] in s.unread or named or idle) and not found(it[2]):
            s.beyond = it[0]  # "a stirling engine" has something that turns, and is no motor on a plug
        return s

    # What kind of machine
    if beyond:
        vehicle = beyond[1]
    elif re.search(r"\barm\b|manipulator|gripper|pick[- ]and[- ]place|robot arm", t):
        vehicle = "manipulator"
    elif re.search(r"fixed[- ]?wing|\bplane\b|airplane|aeroplane|aircraft|glider|\bwing\b", t):
        vehicle = "fixed_wing"
    elif re.search(rf"{DRIVES}|{MAYBE}", t):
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

    if m := _heaviest(t):
        c["max_mass_g"] = m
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

    _nothing(c, said)
    if vehicle == "multirotor" and not beyond and not (inside and not outside) and (own := _racer(t, c, fleet) or _lifter(t, c, fleet)):
        return own
    missing = [name for name, rx in (LACKS | {SIGHT: NOT_YET[SIGHT]}).items() if re.search(rx, t)]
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
        clarifying_questions=ask[:3], missing=missing, beyond=beyond[0] if beyond else None,
        unread=leftover(t, [*TAGS.values(), *LOCALIZATION.values(), *COMMS.values(), *LACKS.values(), NOT_YET[SIGHT], FLIES, ARMS, WINGS, DRIVES, MAYBE, MOVING,
            *(rx for _, rx, _ in BEYOND)], acts=True),
    )  # fmt: skip


# ----------------------------------------------------------------- anything else: a system

FLIES = (
    r"drone|quad|copter|multirotor|\buav\b|whoop|\bfl(?:y|ies|ying|ight)\b|hover|thrust|\btwr\b|swarm|propeller|\bprops?\b|"
    r"payload|optical[- ]?flow|elrs|mavlink|ardupilot|betaflight|\bpx4\b"
)
ARMS = r"\barm\b|manipulator|gripper|pick[- ]and[- ]place|robot arm"
WINGS = r"fixed[- ]?wing|\bplane\b|airplane|aeroplane|aircraft|glider"
DRIVES = (
    r"\brover|\bugv\b|wheeled|ground (?:robot|vehicle)|tracked|mobile robot|robot car|driving robot|tank robot|robot tank|line[- ]?follow\w*(?: robot)?|"
    r"(?:remote[- ]control(?:led)?|\brc|\br/c) (?:\w+ )?(?:car|truck|tank|buggy|crawler)\b|"
    r"\brobot\b[^.]{0,40}\b(?:obstacles?|drives?|driving|roams?|on (?:wheels|tracks)|follows? (?:a |the )?line)\b"
)
MOVING = (  # what else the readers of drones, rovers and arms go by
    r"small|micro|mini\b|tiny|palm|duct\w*|guards?|cages?|safe around|near people|open props|hover\w*|position[- ]hold|"
        r"hold\w* (?:its )?position|autonom\w*|loiter|"
    r"3-?d[- ]?print\w*|print\w*|frame|wheels?|motors?|tracks?|carry\w*|carries|lifts?|lifting|picks? up|places?|payload|load|reach|climbs?|"
        r"slopes?|speed|fast|endurance|"
    r"light(?:est|weight)?|mesh|multi|fleet|survey\w*|warehouse|grip\w*|shoulder|servos?|hand"
)
MAYBE = (  # also a car in a garage and a tank full of water
    r"(?<!for my )(?<!for the )(?<!for a )(?<!in my )(?<!in the )"
    r"\bcar\b(?! (?:mount|charger|seat|door|battery|key|alarm|holder|phone|jack|lift|trunk|window|park|wash)|port)|\btank\b|driving|\bwing\b"
)


SIGHT = "Recognizing what a camera sees"
LACKS = {  # what drones, rovers and arms from here don't do
    "Following a line": r"line[- ]?follow\w*|follows? (?:a |the |black |white )*line\b",
    "Avoiding obstacles by itself": r"avoid\w* (?:\w+ )?(?:obstacles?|walls?|things|collisions?|furniture)|obstacles?\b(?:[- ]avoid\w*)?|"
        r"doesn't (?:hit|bump)\w*",
    "Following you": r"follows? (?:me|you|us|people|my)\b|films? me\b",
    "Taking off straight up": r"\bvtol\b|vertical take-?off|takes? off (?:vertically|straight up)|tilt-?rotors?",
    "Spraying": r"\bspray\w*",
    "Live video": r"\bfpv\b|live (?:video|picture|view)|video (?:link|stream|feed)",
}
COPTER = r"(?:drone|quad(?:copter)?|(?:multi)?copter|multirotor)"
# A laundry folding table stays as it is
FOLDS = r"(?<!laundry )(?<!clothes )\b(?:fold(?:ing|able|s)?|collapsible|collapsing)(?:[- ](?:up|down|away|out|flat))?"
THAT_FOLDS = r"(?:(?:that|which|i can|you can|and) (?:(?:can (?:be )?|is |are ))?(?:fold(?:s|ed|able)?|collaps(?:es?|ed|ible))|with folding)\b"
BEYOND = [  # machines nothing here can become. (what to call it, the words, what the nearest thing we have is)
    ("a boat", r"\b(?:sail)?boat\b|\bcatamaran\b|\bhovercraft\b", "system"),
    ("an underwater machine", r"\bsubmarine\b|\brov\b|underwater (?:robot|drone|vehicle)", "system"),
    ("a walking robot", r"\bhexapod\b(?: robot)?|\brobot(?:ic)? (?:dog|spider|cat)\b|walking robot|\bhumanoid\b(?: robot)?|\bbiped\w*|\bquadruped\b", "system"),
    ("a balancing robot", r"balanc\w+ (?:ro)?bot|robot that balances|\bsegway\b", "rover"),
    ("a robot vacuum", r"robot(?:ic)? (?:vacuum(?: cleaner)?|hoover|mop)|vacuum(?:ing)? robot|\broomba\b", "rover"),
    ("a robot mower", r"(?:robot(?:ic)? )?(?:lawn[- ]?)?\bmower\b(?: robot)?|lawn ?mower(?: robot)?|robot that mows", "rover"),
    ("a launcher", r"\blauncher\b|\bcatapult\b", "system"),
    ("an electric vehicle to ride", r"electric (?:skateboard|scooter|bike|bicycle|go-?kart|wheelchair|car)\b|\be-?(?:bike|scooter)\b|"
        r"\bgo-?kart\b|\bhoverboard\b", "system"),
    ("a helicopter", r"\bhelicopter\b", "multirotor"),
    ("a tricopter", r"\btri-?copters?\b|\by-?copters?\b|\b(?:three|3)[- ](?:rotors?|motors?|arms?) (?:drone|copter)s?\b", "multirotor"),
    ("a drone with six motors", r"\bhexa-?copters?\b|\bhexa(?:rotor)?(?= drone)|\b(?:six|6)[- ](?:rotors?|motors?|arms?) (?:drone|copter)s?\b", "multirotor"),
    ("a drone with eight motors", r"\bocto-?copters?\b|\b(?:eight|8)[- ](?:rotors?|motors?|arms?) (?:drone|copter)s?\b", "multirotor"),
    ("a drone with propellers above each other", r"\bcoax(?:ial)?[- ](?:drone|copter)s?\b|\bx8[- ](?:drone|copter)s?\b", "multirotor"),
    ("a folding drone", rf"\bfold(?:s|ing|able|ed)?\b(?:[- ]up)?(?: \w+){{0,2}} {COPTER}|{COPTER} (?:that|which) (?:can )?folds?\b|{COPTER} with fold\w+ arms",
        "multirotor"),
    ("a plane that takes off straight up", r"\bvtol\b|tail-?sitter|tilt-?(?:rotor|wing)|"
        r"(?:plane|aircraft) (?:that )?(?:takes|taking) off (?:straight up|vertically)", "fixed_wing"),
    ("a flying wing", r"\bflying[- ]wing\b", "fixed_wing"),
    ("a glider", r"(?<!para)(?<!hang )\bglider\b|\bsailplane\b", "fixed_wing"),
    ("a seaplane", r"\bsea-?plane\b|\bflying boat\b|\bfloat ?plane\b", "fixed_wing"),
    ("a jet", r"\bjet[- ](?:powered )?(?:plane|aircraft|drone)\b|\bjet engine\b", "fixed_wing"),
    ("a plane that runs on sun", r"\bsolar(?:[- ]powered)? (?:air)?(?:plane|craft|drone)\b", "fixed_wing"),
    ("an autogyro", r"\bauto-?gyro\b|\bgyro-?(?:copter|plane)\b", "system"),
    ("an airship", r"\bblimp\b|\bairship\b|\bzeppelin\b", "system"),
    ("a machine that flaps its wings", r"\bornithopter\b|flapping[- ]wing\w*|\brobot(?:ic)? (?:bird|butterfly|bee|dragonfly|insect)\b", "system"),
    ("a paraglider", r"\bpara(?:glider|motor)\b|\bhang glider\b", "system"),
    ("a drone that also drives or swims", rf"{COPTER} (?:that|which) (?:can )?(?:also )?(?:lands? on (?:the )?water|swims?|drives?|floats?|dives?)\b|"
        rf"\bamphibious (?:\w+ )?{COPTER}", "multirotor"),
    ("a drone on a cable", rf"\btethered {COPTER}", "multirotor"),
    ("a drone with an arm", rf"{COPTER} with (?:a |an )?(?:robot(?:ic)? )?(?:arm|gripper|claw)\b", "multirotor"),
    ("a rover with six wheels", r"\b(?:six|6)[- ]wheel(?:ed|er|s)?\b|\brocker[- ]bogie\b|\bmars rover\b", "rover"),
    ("a robot that climbs stairs", r"\b(?:robot|rover)\b[^.]{0,20}\bclimbs?(?:ing)? (?:the )?stairs\b|\bstair[- ]climbing\b", "rover"),
    ("a robot that drives sideways", r"\bmecanum\b|\bomni-?(?:directional|wheels?)\b", "rover"),
    ("a robot hand", r"\brobot(?:ic)? hand\b|\bprosthe\w+ (?:hand|arm)\b|\bbionic hand\b", "system"),
    ("a CNC machine", r"\bcnc\b(?: (?:machine|router|mill))?|\blaser (?:cutter|engraver)\b", "system"),
    ("a 3D printer", r"(?<=^ )(?:(?:i (?:want|need|would like)|build|make|design)(?: me)? )?(?:a |my own |an? \w+ )3-?d[- ]printer\b", "system"),
    ("a folding table", rf"{FOLDS} (?:[a-z]+ ){{0,3}}(?:tables?|desks?|work ?bench(?:es)?)\b|\b(?:tables?|desks?|work ?bench(?:es)?) {THAT_FOLDS}", "system"),
    ("a folding stool", rf"{FOLDS} (?:[a-z]+ ){{0,3}}stools?\b|\bstools? {THAT_FOLDS}", "system"),
    ("a folding bench", rf"{FOLDS} (?:[a-z]+ ){{0,3}}bench(?:es)?\b|\bbench(?:es)? {THAT_FOLDS}", "system"),
    ("a folding shelf", rf"{FOLDS} (?:[a-z]+ ){{0,3}}(?:shel(?:f|ves)|shelving|racks?)\b|\b(?:shel(?:f|ves)|racks?) {THAT_FOLDS}", "system"),
    ("a picnic table with benches", r"\bpicnic (?:table|bench)(?:es|s)?\b", "system"),
    ("a table that goes up and down", r"height[- ]adjustable (?:\w+ )?(?:desk|table)\b|(?:sit[- ](?:to[- ])?stand|electric standing) desk\b|"
        r"\b(?:desk|table)\b[^.]{0,30}\b(?:goes|moves|slides|drives) up\b", "system"),
    ("a telescope", r"\btelescope\b", "system"),
    ("a rocket", r"\brocket\b", "system"),
]  # fmt: skip
FOR_IT = r"\b(?:for|on|in|of|under|at|to|from|inside|near|behind|my|his|her|our|your|their)\s+(?:(?:my|the|a|an|our|your)\s+)?(?:\w+\s+)?$"
PART_OF_IT = r" (?:light|lamp|alarm|lock|sensor|monitor|charger|horn|tracker|display|thermometer|stand|dock|battery|shelf)\b"


def _beyond(t: str) -> tuple[str, str] | None:
    """The kind of machine, when we can't build that kind. A bilge alarm for a boat isn't a boat."""
    for name, rx, vehicle in BEYOND:
        for m in re.finditer(rx, t):
            if not re.search(FOR_IT, t[: m.start()]) and not re.match(PART_OF_IT, t[m.end() :]):
                return name, vehicle
    return None


STOP_AT = (
    "that which who whose where when if so and or but for with without to in on at of from by as under over below above inside outside near next behind around "
    "using like a an the my our up it is are has have can could should must will made around between per every while than"
).split()
ASKS = (
    r"(?:(?:please|can you|could you|i'd like|i would like|i want|i need|we want|we need|let's|let me|help me|build|make|design|create|invent|draw|give|to|me|"
    r"us|of my own|my own) )*"
)
DOING = set(  # a goal without "a" that starts with one of these says what to do, and names no thing
    "count measure track keep show play record watch detect warn tell remind send feed water turn open close move lift light heat cool dim sort find monitor "
    "log check automate control stop start switch press push pull drive fly follow carry hold know get see hear say print cut".split()
)
VAGUE = set("machine system device gadget controller station thing project robot kit setup unit mount opener maker assembly".split())


def subject(t: str) -> tuple[str, str, str] | None:
    """What a goal is about: "a small stirling engine for school" gives ("a stirling engine", "engine", " for school"). None when no thing is named."""
    m = re.match(rf"\s*({ASKS})((?:a|an|the|my|our|some|one|two|three|four|\d+) )?", t)
    words, end, at = [], m.end() if m else 0, 0
    if size := re.match(r"(?:(?:m\d+(?:x\d+)?|nema ?\d+|\d+(?:[.,]\d+)?[ -]?(?:v|volts?|ma?h?|ah|w|kw|mm|cm|kg|g|l|inch|in|rpm)) )+", t[end:]):
        end += size.end()  # "a 12 V pump" is a pump
    for w in re.finditer(r" ?([a-z][a-z'’-]*)", t[end:]):
        if w.start() != at or w[1] in STOP_AT or len(words) == 6:
            break
        words.append(w[1])
        at = w.end()
    if not words or not (m and m[2]) and (words[0] in DOING or m and m[1] and len(words) < 2):  # "make me coffee" is no thing
        return None
    core = next((w for w in reversed(words) if w not in VAGUE), "")
    name = " ".join(words[-3:])
    many = re.search(r"[^su]s$", name)
    return name if many else f"{'an' if name[0] in 'aeiou' else 'a'} {name}", core, t[end + at :]


def _nothing(c: dict, said: list[str]) -> None:
    """A limit of 0 is a slip or a joke. Nothing would ever fit it."""
    for k, what in (("max_budget_usd", "price"), ("max_footprint_mm", "size"), ("max_mass_g", "weight"), ("min_reach_mm", "reach")):
        if k in c and c[k] <= 0:
            del c[k]
            said.append(f"Nothing has a {what} of 0, so we left that limit out.")


LIFTS = r"deliver\w*|cargo|parcels?|packages?|heavy|transport\w*|bring\w*|payload|load|carr(?:y|ies|ying)|lift\w*|picks? up"
WET = rf"{NUM} ?(?:l|lit(?:er|re)s?)\b"
FAR, PACE = rf"{NUM} ?(km|kilomet\w+|miles?|mi)\b(?! ?/| ?per| ?an)", 10.0  # m/s it flies from one place to another


RACES = r"\bfpv\b|\bfree[- ]?styl\w*|\brac(?:e|es|ing|er)\b"
PROPS = rf"{NUM} ?-?(?:inch(?:es)?|in\b|\"|\u2033|'')"
ACTION = {155.0: r"\bgo-?pro\b(?: hero)?(?: ?\d+)?", 100.0: r"\baction ?cam(?:era)?\b"}  # g


def _racer(t: str, c: dict, fleet: int) -> RequirementsSpec | None:
    """A drone that is flown through goggles, on open propellers from 5 inch. Smaller ones are kits with guards."""
    size = re.search(PROPS, t)
    named = size and re.match(r"(?: (?!and|with|for)[a-z]+){0,3} (?:drone|quad|copter|props?\b|propeller)", t[size.end() :])
    if not re.search(RACES, t) and not (named and 4.5 <= _f(size[1]) <= 8.5):
        return None
    if re.search(r"duct|guard|whoop|cage|safe around|near people|\bsmall|\bmicro\b|\bmini\b|\btiny\b|palm|swarm|autonom|waypoint", t):
        return None
    inch, minutes, extra = _f(size[1]) if size else 0.0, c.get("min_flight_time_min", 0.0), c.get("payload_mass_g", 0.0)
    if 0 < inch < 4.5 or minutes > 25 or extra > 400 or c.get("max_mass_g", 1000) < 450 or c.get("max_footprint_mm", 1000) < 250:
        return None
    far, race = re.search(r"\blong[- ]range\b|\bcruis\w+", t), re.search(r"\brac(?:e|es|ing|er)\b", t)
    said, own = [], {}
    if inch:
        own["inch"] = 5.0 if inch < 5.6 else 7.0 if inch < 7.5 else 8.0
        if abs(own["inch"] - inch) > 0.4:
            said.append(f"We can't draw one with propellers of {inch:g} inch yet, so it gets {own['inch']:g} inch.")
    elif far or minutes > 12:
        own["inch"] = 7.0
        said.append("It gets propellers of 7 inch, because they fly longer on the same battery.")
    else:
        said.append("You didn't say how large. It gets propellers of 5 inch, the usual size.")
    if "min_thrust_to_weight" in c:
        own["punch"] = c["min_thrust_to_weight"]
    elif race:
        own["punch"] = 8.0
        said.append("For racing it gets 8 times its weight in thrust.")
    elif far or minutes > 8:
        own["punch"] = 3.0
        said.append("To fly long it gets 3 times its weight in thrust. That is enough for calm flying, not for tricks.")
    if minutes or far:
        own["minutes"] = minutes or 15.0
    elif race:
        own["minutes"] = 4.0
    if not minutes:
        said.append(f"You didn't say how long it flies. We count on {own.get('minutes', 6):g} minutes in hover. Flown hard, it is less than half of that.")
    if not extra and (cam := next(((g, m) for g, rx in ACTION.items() if (m := re.search(rx, t))), None)):
        extra = cam[0]
        said.append(f"We count {extra:g} g for the {cam[1][0].strip()}.")
    if extra:
        own["extra"] = extra
    if far:
        said.append("Out of your sight a drone needs a permit almost everywhere, and a radio that reaches that far. Neither is planned here.")
    if re.search(r"\bgps\b|return[- ](?:to[- ])?home|\brth\b", t):
        said.append("It has no GPS, so it can't fly home by itself.")
    if "min_speed_mps" in c:
        said.append("How fast it flies isn't worked out for a drone like this.")
    keep = {k: v for k, v in c.items() if k in ("max_budget_usd", "max_mass_g", "max_footprint_mm", "payload_mass_g", "min_flight_time_min")}
    lacks = {k: rx for k, rx in LACKS.items() if k != "Live video"}  # it has that
    used = [
        RACES, PROPS, FLIES, LIFTS, AIMS["cost"], *ACTION.values(), r"long[- ]range|cruis\w+|thrust[- ]to[- ]weight|twr|goggles?|outdoors?|outside|hover\w*",
        r"\bfast\b|tricks?|\bquick\b|camera|\bdji\b|video", *(rx for words in (TAGS, LOCALIZATION, COMMS, LACKS) for rx in words.values()),
    ]  # fmt: skip
    return RequirementsSpec(
        vehicle_type="object", environment="outdoor", constraints=Constraints(**keep), fleet_size=min(fleet, 500), assumptions_made=said,
        object=Wish(ready="fpv_drone", own=own), missing=[k for k, rx in lacks.items() if re.search(rx, t)], unread=leftover(t, used, acts=False),
    )  # fmt: skip


def _lifter(t: str, c: dict, fleet: int) -> RequirementsSpec | None:
    """A drone that carries more, or stays up longer, than a small kit can. Its parts are chosen for the load and the time."""
    guards = c.get("prop_guards_required") and re.search(r"duct|guard|whoop|cage|safe around|near people", t)
    if guards or re.search(r"\bsmall|\bmicro\b|\bmini\b|\btiny\b|palm", t):
        return None
    r, said = ready.get("lift_drone"), []
    wish, _, _, used = ready.read(r, t)
    own, trip = wish.own, None
    if "payload_mass_g" in c:
        own["kg"] = c["payload_mass_g"] / 1000
    elif "kg" in own and ("max_mass_g" in c or not re.search(LIFTS, t)):
        del own["kg"]  # what it may weigh itself
    elif "kg" not in own and (m := re.search(WET, t)):
        own["kg"] = _f(m[1])
        said.append(f"We count {own['kg']:g} kg for {m[0].strip()}, the weight of water. Its tank comes on top.")
    if "min_flight_time_min" in c:
        own["minutes"] = c["min_flight_time_min"]
    elif m := (trip := re.search(FAR, t)):
        far, back = _f(m[1]) * (1.609 if m[2].startswith("mi") else 1), 1 if re.search(r"one[- ]way", t) else 2
        own["minutes"] = round(back * far * 1000 / PACE / 60 + 2, 1)
        way = "There" if back == 1 else "There and back"
        said.append(f"We count on {PACE:g} m/s. {way} it takes {own['minutes']:.0f} minutes, with two for going up and down.")
        said.append("Out of your sight a drone needs a permit almost everywhere, and a radio that reaches that far. Neither is planned here.")
    if own.get("kg", 0) < 0.15 and own.get("minutes", 0) < 25 and not trip:
        return None
    if "kg" not in own:
        own["kg"] = 0.2
        said.append("You named no load, so it carries 200 g, such as a small camera.")
    if "minutes" not in own:
        said.append("You didn't say how long it flies. We count on 15 minutes.")
    if m := re.search(r"hexa\w*|octo\w*|(?:6|six|8|eight)[- ](?:rotors?|arms?|motors?)", t):
        said.append(f'It gets four motors. We can\'t draw one for "{m[0]}" yet.')
    if "min_speed_mps" in c:
        said.append("How fast it flies isn't worked out for a drone like this.")
    keep = {k: v for k, v in c.items() if k in ("max_budget_usd", "max_mass_g", "max_footprint_mm", "payload_mass_g", "min_flight_time_min")}
    if "long" in own:
        keep.pop("max_footprint_mm", None)  # those were the sizes of its load
    used += [LIFTS, WET, FAR, FLIES, r"hexa\w*|octo\w*|one[- ]way|outdoors?|outside|survey\w*|autonom\w*|hover\w*|camera",
        *(rx for words in (TAGS, LOCALIZATION, COMMS, LACKS) for rx in words.values())]
    return RequirementsSpec(
        vehicle_type="object", environment="outdoor", constraints=Constraints(**keep), fleet_size=min(fleet, 500), assumptions_made=said, object=wish,
        missing=[name for name, rx in LACKS.items() if re.search(rx, t)], unread=leftover(t, used, acts=False),
    )  # fmt: skip


# Which sizes to pick where the user leaves them open. "As light as possible" is no lamp
AS = r"(?: (?:as|that)(?: is)? possible| as (?:it|you) (?:can|goes))"
AIMS = {
    "cost": rf"(?:as )?(?:cheap(?:ly)?|inexpensive(?:ly)?){AS}|(?:the )?(?:cheapest|least expensive)(?: possible)?|"
            rf"for as little money{AS}?|\b(?:low[- ]cost|inexpensive|cheap)\b",
    "light": rf"(?:as )?light(?:weight)?{AS}|(?:the )?lightest(?: possible)?|\blight-?weight\b|"
             rf"(?:(?:with|using|from) )?(?:as little|the least|minimal|a minimum of) (?:plastic|material|wood|filament|steel|weight){AS}?",
}


def _object(t: str) -> RequirementsSpec | None:
    """A thing to print or saw, if that is all it is: a plant pot that waters itself is a machine."""
    t, best = ready.plain(t), "balanced"
    for aim, rx in AIMS.items():
        if re.search(rx, t):
            t, best = re.sub(rx, " ", t), aim
    t = re.sub(r"\s+", " ", t)
    if not (hit := ready.pick(t)):
        return None
    r, at = hit
    rest = ready.rest(r, t)
    if any(re.search(rx, rest) for rx in (FLIES, ARMS, WINGS, DRIVES)) or set(found(rest)) - {"weight", "distance", *found(at[0])}:
        return None
    own = _own_weight(t, at.end())
    wish, many, said, used = ready.read(r, t.replace(own[1], " " * len(own[1]), 1) if own else t, at.start())
    used += [rf"\b{re.escape(w.lower())}" for w in re.findall(r"\w{4,}", r.thing.name)]  # a pot "with a saucer" has one
    c: dict = {}
    if m := re.search(rf"(?:\$|usd ?|€){NUM}", t) or re.search(rf"{NUM} ?(?:usd|dollars|bucks|€|eur)", t):
        c["max_budget_usd"] = _f(m[1])
        if "€" in m[0] or "eur" in m[0]:
            said.append("Prices here are in dollars. We read your euro amount as dollars.")
    if own:
        c["max_mass_g"] = own[0]
        used.append(re.escape(own[1].strip()))
    elif "kg" not in wish.own and (m := _heaviest(t)):
        c["max_mass_g"] = m
    if best != "balanced" and r.id != "lift_drone" and not any(s.tune for s in r.thing.sizes):
        said.append("Nothing here can be left out without changing what it does. Smaller sizes make it cheaper and lighter.")
    read = [m.span() for rx in used for m in re.finditer(rx, t)]
    over = [m[0].strip() for m in re.finditer(rf"(?<![\d.,x×]){NUM} ?(?:kg|kilos?|lbs?|mm|cm|m|inch(?:es)?)\b(?! ?[x×])", t)
            if not any(a <= m.start() < b for a, b in read)]
    if "max_mass_g" in c:
        over = [x for x in over if not re.search(r"k|lb", x)]
    _nothing(c, said)
    return RequirementsSpec(
        vehicle_type="object", environment="outdoor" if re.search(ready.WEATHER, t) else "indoor", constraints=Constraints(**c), fleet_size=many,
        assumptions_made=said, object=wish, optimize=best, unread=[*leftover(ready.ASIDE.sub(lambda m: " ; " * bool(m), t), used, acts=False), *over],
    )  # fmt: skip


def _kind(t: str) -> str:
    """"system" for everything that doesn't drive, fly or reach."""
    if any(re.search(rx, t) for rx in (FLIES, ARMS, WINGS, DRIVES)):
        return ""
    return "" if re.search(MAYBE, t) and not found(t) else "system"


WORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "twelve": 12, "both": 2}
SPAN = {"s": 1 / 60, "sec": 1 / 60, "min": 1, "h": 60, "hour": 60, "hr": 60, "day": 1440, "week": 10080, "month": 43200, "year": 525600}
FEELS = {  # what people say instead of a sensor: (function, comparison)
    r"\bdry\b|thirsty|dries out": ("soil", "below"), r"\bhot(?:ter)?\b|\bwarmer\b|too warm|overheat": ("temperature", "above"),
        r"\bcold(?:er)?\b|freez|\bfrost": ("temperature", "below"), r"\bdegrees\b|\d ?°": ("temperature", "above"),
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
    "heater": 600, "music": 600}
NOT_YET = {"A memory card": r"\bsd card|memory card",
    "Saving photos and films": r"(?:tak|sav|stor|record|send)\w* (?:me )?(?:a |the )?(?:photo|picture|video|snapshot|film)|"
        r"time ?lapse",
    "Recognizing what a camera sees": r"recogni[sz]|(?:face|license plate|object|person) (?:detect|scan)|identif|"
        r"follows? (?:faces?|people|balls?)|sort\w*[^.]{0,40}\b(?:camera|vision)|computer vision",
    "Understanding whole sentences": r"voice (?:command|control|assistant)|speech recognition|talk to|chat ?bot",
    "Recording sound": r"record\w* (?:sound|audio|voice|call)|"
        r"intercom|voice (?:message|memo)",
    "Bluetooth sound": r"bluetooth (?:speaker|audio|sound|music|head)",
    "Wind": r"\bwind\b(?! (?:up|a|the|my)\b)(?: ?(?:speed|direction))?|\banemometer",
    "Rain": r"\brain(?:s|ing|fall|y)?\b(?! ?(?:barrel|water|tank|coat|boot|proof))(?: gauge)?",
    "Water on the floor": r"(?<!gas )\bleak(?:s|ing|age)?\b(?! gas)(?: (?:detector|sensor|alarm))?|\bflood(?:s|ed|ing)?\b",
    "Messages to your phone": r"\b(?:messages?|notifications?|texts?|e-?mails?|alerts?)\b[^.,]{0,15}\b(?:my|your|the) phone|\bnotif(?:y|ies)\b(?: me)?|"
        r"(?:texts?|e-?mails?) me|\bsms\b|\btelegram\b|\bwhats ?app\b"}  # fmt: skip
LIDS, LEVERS = r"lid|flap|hatch|cover|door|window", r"arm|lever|boom|crank"
PAIRS = [("soil", "pump"), ("soil", "valve"), ("keypad", "lock"), ("card", "lock"), ("finger", "lock"), ("co", "speaker"), ("co", "buzzer"), ("gas", "speaker"),
    ("dust", "buzzer"), ("dust", "speaker"),
    ("gas", "buzzer"), ("gas", "fan"), ("gas", "push"), ("co", "fan"), ("co", "push"), ("button", "music"), ("remote", "music"), ("remote", "lights"),
    ("remote", "fan"), ("word", "music"), ("word", "lights"),
    ("presence", "lights"), ("presence", "fan"), ("loud", "buzzer"), ("loud", "lights"), ("motion", "lights"), ("motion", "buzzer"),
    ("door", "buzzer"), ("button", "buzzer"),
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
        lead = r"(?:weigh\w*|lift\w*|hold\w*|carr\w*|rais\w*) (?:(?:about|up to|around|an?) )*"
        thing = rf" (?:\w+ )?(?:{LIDS}|{LEVERS}|load|weight|camera|plate)"
        for unit, scale in ((r"kg\b(?![ ·*-]?cm)", 1), (r"g(?:rams?)?\b", 0.001)):
            if re.search(r"\blift|\brais", t) or not re.search(r"\bdoor|\bgate|turntable|\bspin|rotat", t):  # those turn level, so nothing pulls on the shaft
                take("kg", rf"{lead}{NUM} ?{unit}", scale)
                take("kg", rf"{NUM} ?{unit}{thing}", scale)
        if "kg" in out:
            half = 0.5 if re.search(rf"\b(?:{LIDS})\b", t) and not re.search(rf"\b(?:{LEVERS})\b", t) else 1.0  # a lid's weight sits in its middle
            for unit, scale in ((r"cm\b", 1), (r"mm\b", 0.1)):
                take("cm", rf"{NUM} ?{unit}(?: away)? (?:from|away|out|radius)", scale)
                take("cm", rf"{NUM} ?{unit}[ -](?:long|deep|wide|high|tall|{LIDS}|{LEVERS})", scale * half)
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
    units = r"(?!(?:v|volts?|kg|g|a|amps?|w|watts?|mm|cm|m|min\w*|hours?|days?|sec\w*|ppm|ml|percent|degrees|°|°?[cf]|leds?|and|or|with|at|over|every)\b)"
    n = 1
    for m in re.finditer(DOES[k].rx, t):
        if m[0] == "db" or m[0].startswith("°"):
            continue
        if before := re.search(rf"(?:^|\s)(\d+|{'|'.join(WORDS)})\s+(?:{units}[a-z-]+\s+){{0,2}}$", t[: m.start()]):
            n = max(n, int(before[1]) if before[1].isdigit() else WORDS[before[1]])
    return min(64, n)


def _threshold(k: str, cond: str) -> tuple[str, float | None, bool]:
    """above or below, the number, and whether the user gave it."""
    way = "above" if re.search(OVER, cond) else "below" if re.search(UNDER, cond) else next((w for rx, (f, w) in FEELS.items() if f == k and re.search(rx,
        cond)), USUAL.get(k, "above"))
    cond = re.sub(r"\bco ?2\b|\bpm ?(?:2[.,]5|10|1)\b", "", cond)  # the number in a name isn't the limit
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


def _clauses(part: str) -> list[str]:
    """"open the window when it's hot and water when it's dry" is two rules, "when it's dark and someone comes" is one with two conditions."""
    start = r"\b(?:when(?:ever)?|if|once|as soon as|keeps?|every \d|at \d|above \d|below \d|over \d|under \d)"
    for m in re.finditer(r",? and (?:then |also )?", part):
        left, right = part[: m.start()], part[m.end() :]
        if re.search(start, left) and re.search(start, right) and not re.match(start, right) and _can(left) and _can(right):
            return [*_clauses(left), *_clauses(right)]
    return [part]


def _system(t: str, beyond: str | None = None) -> RequirementsSpec:
    t = re.sub(r"(\d) ?([cf])\b(?! ?(?:cells?\b|batter|rate|rating))", r"\1 °\2", t)  # most people don't type the sign
    plain, t = t, re.sub(r"\bat (?:sunrise|dawn|first light)\b", "when it gets light", re.sub(r"\bat (?:sunset|dusk|nightfall)\b", "when it gets dark", t))
    said: list[str] = []
    ask: list[str] = []
    c: dict = {}
    does = found(t)
    rules: list[Rule] = []

    for part in re.split(r"[.;!?](?!\d)|\n|, and (?=when|if)| and (?=when |if )", t):
        for clause in _clauses(part):
            rules += _rules(clause, does, said)
    if not rules and re.search(r"\bthermostat", t) and not _can(t):
        does.append("relay")
        rules = [_thermostat(does, t, said)]
    if not rules:
        rules = _obvious([k for k in does if k != "buzzer" or "speaker" not in does], said, bool(re.search(r"thermostat|heat|boiler|radiator", t)))
    for r in rules:  # "when it gets dark" names no sensor, but it needs one
        for k in (r.when, r.then, *(a.when for a in r.also)):
            if k in DOES and k not in does:
                does.append(k)
    drop: set[str] = set()
    if {"probe", "temperature"} <= set(does) and not re.search(r"\bair\b|\broom\b|weather", t) or {"hot", "temperature"} <= set(does):
        drop.add("temperature")
        rules = [r.model_copy(update={"when": "hot" if "hot" in does else "probe"}) if r.when == "temperature" else r for r in rules]
    if "relay" in does and _needs("relay", t).get("volts", 0) > 60:
        drop |= {"heater", "pump", "fan", "lights", "spin"}  # that is the thing on the mains, not one we add
    if {"servo", "spin"} <= set(does) and not re.search(DOES["servo"].rx.replace(FEEDS, ""), t):
        drop.add("servo")  # the feeder turns a wheel
    if {"speaker", "buzzer"} <= set(does) and not re.search(r"buzz|beep", t):
        drop.add("buzzer")
    does = [k for k in does if k not in drop]
    rules = [r.model_copy(update={"also": [a for a in r.also if a.when not in drop]}) for r in rules if r.then not in drop and r.when not in drop]
    rules = list({(r.when, r.is_, r.value, r.then, str(r.also)): r for r in rules}.values())
    if "screen" in does and {"color_screen", "paper"} & set(does):
        does.remove("screen")
    if {"music", "speaker"} <= set(does) and not re.search(r"\btones?\b|melody|beep|siren|alarm", t):
        does.remove("speaker")
        rules = [r for r in rules if r.then != "speaker"]
    if {"music", "knob"} <= set(does) and not any(r.when == "knob" for r in rules):
        rules.append(Rule(when="knob", is_="sets", then="music"))
    heard = {k for r in rules for k in (r.when, *(a.when for a in r.also))}
    if "weight" in does and "weight" not in heard and {"servo", "spin", "step", "push"} & set(does) and not re.search(
        r"\bscale\b|load cell|how heavy|measur|\bweighs? (?:the|my|it|what|each)|weighing", t):
        does.remove("weight")  # it says how heavy the thing is
    if "door" in does and "door" not in heard and {"servo", "spin", "push"} & set(does) and not re.search(
        r"sensor|contact|reed|alarm|(?:is|left) open|warn", t):
        does.remove("door")  # it is what moves
    if {"door", "lock"} <= set(does) and not re.search(r"door (?:is )?(?:open|sensor|contact|alarm)", t):
        does.remove("door")

    if m := re.search(rf"(?:\$|usd ?|€){NUM}", t) or re.search(rf"{NUM} ?(?:usd|dollars|bucks|€|eur)", t):
        c["max_budget_usd"] = _f(m[1])
        if "€" in m[0] or "eur" in m[0]:
            said.append("Prices here are in dollars. We read your euro amount as dollars.")
    if (m := _heaviest(t)) and not {"weight", "servo", "spin", "step", "push"} & set(does):
        c["max_mass_g"] = m
    if m := re.search(rf"{LESS}{NUM} ?(mm|cm)\b(?: (?:wide|across|big|long|in size))", t):
        c["max_footprint_mm"] = _mm(m[1], m[2])
    if m := re.search(rf"(?:last|run|work|battery|surviv)\w*[^.;]{{0,30}}?(?:{MORE}|for )?(?:{NUM}|\b(a|one|two|three|six)) ?(hours?|days?|weeks?|months?|"
        rf"years?)\b", t):
        c["min_flight_time_min"] = _minutes(m[1] or str(WORDS[m[2]]), m[3])

    power = "solar" if re.search(r"\bsolar", t) else "battery" if re.search(r"batter(?:y|ies)|\blipo\b|portable|off[- ]grid|cordless|no (?:outlet|socket|plug)",
        t) and not re.search(r"battery monitor", t) else "any"
    if power == "any" and re.search(r"\busb\b|plug(?:ged|s)? in(?:to)?|wall (?:plug|socket|adapter)|power adapter", t):
        power = "plug"
    every = None
    if m := re.search(rf"(?:measur|report|log|send|check|read|updat|record)\w*[^.;]{{0,40}}?every {NUM}? ?(min|h)\w*", t):
        every = _minutes(m[1] or "1", m[2])
    elif power in ("battery", "solar") and does and not any(k in does for k in ("screen", "color_screen", "button", "motion", "door", "keypad", "knob",
        "joystick",
        "position", "presence", "card", "finger", "remote", "word", "camera", "music", "loud", "co", "gas")) and not {
            k for k in does if k in CAN_DO} - {r.then for r in rules}:  # what you switch yourself has to be reachable
        timers = {r.value for r in rules if r.when == "every" and r.value}
        every = min(timers) if len(timers) == 1 and 2 <= min(timers) <= 1440 and all(r.when == "every" for r in rules) else 30.0
        said.append(f"On a battery it sleeps and wakes up every {f'{every / 60:g} hours' if every >= 120 else f'{every:g} minutes'}, so it lasts.")

    outside = re.search(r"outdoor|outside|garden|field\b|farm|balcony|greenhouse|\broof|chicken|mailbox|letterbox", t)
    if power == "solar":
        outside = True  # that is where the sun is
    inside = re.search(r"indoor|inside|office|\broom|house\b|kitchen|bedroom|class ?room", t)
    missing = [name for name, rx in NOT_YET.items() if re.search(rx, t)]
    if "music" in does:
        said.append("It plays MP3 streams from the network, such as internet radio. Spotify only works through Home Assistant.")
    if "word" in does:
        said.append("It listens for one fixed phrase, “okay nabu”.")
    if "Messages to your phone" in missing:
        said.append("It reports to Home Assistant, which can send your phone a message. It doesn't do that by itself.")
    said = list(dict.fromkeys(said))
    if not does:
        said.append("We found nothing in there to measure, show, move or switch. Pick it below.")
    for k, why in (("soil", "one sensor stands for all plants in the same soil"), ("servo", "how strong it must be"), ("spin",
        "how strong and how fast it must be"), ("push", "how hard and how far it must push")):
        if k in does and k != "soil" and not _needs(k, t):
            ask.append(f"{DOES[k].label}: {why}? We took the smallest.")
    _nothing(c, said)
    if "max_budget_usd" not in c:
        ask.append("What is the most it may cost? No limit is set.")
    return RequirementsSpec(
        vehicle_type="system", environment="mixed" if inside and outside else "outdoor" if outside else "indoor", constraints=Constraints(**c),
        optimize="cost" if re.search(r"cheap|lowest cost|low[- ]cost|affordable", t) else "endurance"
            if re.search(r"as long as possible|long(?:est)? battery", t) else "balanced",
        functions=[Function(does=k, qty=_qty(k, t), needs=_needs(k, t)) for k in does], rules=rules, missing=missing, power=power,
        report_every_min=every, beyond=beyond,
        unread=leftover(plain, [*(d.rx for d in DOES.values()), *FEELS, *NOT_YET.values(), *PARTS_OF_DAY,
            OVER, UNDER, STOP, AROUND, *(rx for _, rx, _ in BEYOND)],
            acts=any(k in CAN_DO or k == "door" for k in does)),
        assumptions_made=said, clarifying_questions=ask[:3],
    )  # type: ignore[arg-type]  # fmt: skip


FEEDS = r"\bfeed(?:er|s|ing)?\b|"
AROUND = (  # what else is read out of a sentence about a system
    r"batter(?:y|ies)|\blipo\b|portable|cordless|\bsolar(?: power(?:ed)?)?|\busb(?:-c)?\b|plug(?:s|ged)?|outlet|socket|adapter|\bmains\b|"
        r"power(?:ed|s)?|\blasts?\b|surviv\w*|"
    r"measur\w*|report\w*|logs?\b|send\w*|checks?\b|reads?\b|updat\w*|record\w*|monitor\w*|detect\w*|warn\w*|alert\w*|remind\w*|sounds?\b|"
        r"rings?\b|plays?\b|greenhouse|chicken|"
    r"mailbox|letterbox|water\w*|plants?|tomato\w*|flowers?|herbs?|soil|wi-?fi|home assistant|thermostat|heat\w*|cool\w*|\bair\b|\bred\b|"
        r"\bgreen\b|\bblue\b|colou?r\w*|boilers?\b|radiators?\b|terrarium|"
    r"\b(?:too|gets?|is|very) (?:high|low)\b|\b(?:closed|empty|shut)\b|weigh\w*|lift\w*|hold\w*|hang\w*|servos?|strong|force|travel|stroke|"
        r"eggs?|\btags?\b|except|unless"
)


def _can(text: str) -> list[str]:
    return [k for k in found(text) if k in CAN_DO]


def _hears(text: str) -> str | None:
    return next((k for k in found(text) if DOES[k].group in ("sense", "input")), None) or next((f for rx, (f, _) in FEELS.items() if re.search(rx, text)), None)


def _secs(text: str) -> float | None:
    m = re.search(rf"for (?:{NUM}|a|one) ?(sec|s\b|min|h)\w*", text)
    return round(_minutes(m[1] or "1", m[2]) * 60, 1) if m else None


PARTS_OF_DAY = {  # hours, ours
    r"at night|by night|(?:during|in) the night|overnight": ("night", 22, 6), r"by day\b|daytime|(?:during|in) the day": ("day", 8, 20),
    r"in the morning|mornings": ("morning", 6, 12), r"in the evening|evenings": ("evening", 18, 23), r"in the afternoon": ("afternoon", 12, 18),
}  # fmt: skip
ONLY = (
    r",? ?\b(?:but |and )?(only (?:if|when|while|at|by|in|between|during|from|after|before)|"
    r"unless|(?:except|not) (?:when|if|at|between|during|in|after|before|while))\b"
)


def _hour(h: str, m: str | None, half: str | None) -> float:
    return round((int(h) % 12 + (12 if half == "pm" else 0) if half else int(h)) + int(m or 0) / 60, 4)


def _too(text: str, does: list[str], said: list[str], turned: bool = False) -> Also | None:
    """A condition besides the first one. `turned`: it was introduced with "unless"."""
    if a := _span(text, does, said, turned):
        return a
    k = _hears(text)
    if k is None:
        return None
    if DOES[k].usual is None:
        no = bool(re.search(r"\bno(?:body|t|r)?\b|\bno one|n't\b|\bclosed\b|\bempty\b|\baway\b", text))
        return Also(when=k, is_="off" if no != turned else "on") if k in ON_OFF else None
    way, value, given = _threshold(k, text)
    if not given and not any(re.search(rx, text) for rx in FEELS):
        return None
    if not given and value is not None:
        said.append(f"{DOES[k].label}: we start with {value:g}{' ' + DOES[k].unit if DOES[k].unit else ''} as the limit.")
    return Also(when=k, is_=("below" if way == "above" else "above") if turned else way, value=value)  # type: ignore[arg-type]


def _span(text: str, does: list[str], said: list[str], turned: bool = False) -> Also | None:
    """A part of the day."""
    t = r"(\d{1,2})(?::(\d\d))? ?(am|pm|o'clock)?"
    span: tuple[float, float] | None = None
    if m := re.search(rf"\b(?:between|from) {t} ?(?:and|to|until|till|-|–) ?{t}", text):
        span = _hour(m[1], m[2], m[3] or (m[6] if m[6] == "am" else None)), _hour(m[4], m[5], m[6])
    elif m := re.search(rf"\bafter {t}(?! ?(?:min|sec|h\b|hour|day))", text):
        span = _hour(m[1], m[2], m[3]), 24
    elif m := re.search(rf"\b(?:before|until) {t}(?! ?(?:min|sec|h\b|hour|day))", text):
        span = 0, _hour(m[1], m[2], m[3])
    elif not ("light" in does and "night" in text):
        for rx, (name, a, b) in PARTS_OF_DAY.items():
            if re.search(rx, text):
                said.append(f"We read the {name} as {a}:00 to {b}:00.")
                span = a, b
                break
    if span and all(0 <= x <= 24 for x in span):
        return Also(when="clock", value=span[1] % 24 if turned else span[0], until=(span[0] or 24) if turned else span[1])
    return None


def _rules(part: str, does: list[str], said: list[str]) -> list[Rule]:
    """The rules one sentence states: "when ... , ...", "... when ...", "... at 8:00", "... every 4 hours"."""
    out: list[Rule] = []
    for m in re.finditer(ONLY, part):  # "..., but only at night". In "water only when it's dry" it is the first condition instead
        rest = part[m.end() :]
        more = re.search(r"\b(?:when(?:ever)?|if)\b", rest)  # "only at night, when ..."
        ends = more.start() if more and "," in rest[: more.start()] else len(rest)
        first = _rules(f"{part[: m.start()]}{', ' + rest[ends:] if ends < len(rest) else ''}", does, said)
        if first and (a := _too(m[1].split(" ")[-1] + rest[:ends], does, said, not m[1].startswith("only"))):
            return [r.model_copy(update={"also": [a]}) if a.when != r.when else r for r in first]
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
        pieces = [p for p in re.split(r"\band\b|\bwhile\b", cond) if _hears(p) or any(re.search(rx, p) for rx in PARTS_OF_DAY)]
        heard: list[str] = []
        both = [(p, a) for p in pieces if (a := _too(p, does, heard))] if len(pieces) > 1 else []
        extra: list[Also] = []
        if len({a.when for _, a in both}) > 1:  # what happens comes first, what has to be true meanwhile second
            both.sort(key=lambda x: (x[1].when == "clock", x[1].when not in ON_OFF or x[1].is_ == "off"))
            cond, extra = both[0][0], [a for _, a in both[1:]]
            said += heard
        elif m := re.search(
                r"\b(?:between|from|after|before) \d{1,2}(?::\d\d| ?(?:am|pm|o'clock)\b|(?= (?:and|to|until) \d{1,2} ?(?:am|pm|o'clock|:))).*", cond):
            extra = [a] if (a := _span(m[0], does, said)) else []
            cond = cond[: m.start()] if _hears(cond[: m.start()]) else cond
        when = _hears(cond)
        if when and DOES[when].usual is not None and (m := re.search(rf"\bbetween {NUM}(.*?)\band {NUM}(.*)", cond)):  # "between 20 and 30 degrees"
            low, high = (_threshold(when, f"{way} {n}{m[4] or m[2]}")[1] for way, n in (("above", m[1]), ("below", m[3])))
            cond = f"{cond[: m.start()]} above {m[1]}{m[4] or m[2]}"
            if low is not None and high is not None and low < high:
                extra.append(Also(when=when, is_="below", value=high))
        if not extra and when in ON_OFF and (a := _span(cond, does, said)):  # "when someone comes at night"
            extra = [a]
        targets = _can(act) or [k for k in _can(part) if k != when]
        if when:
            for then in targets:
                if DOES[when].usual is None:
                    out.append(Rule(when=when, then=then, seconds=secs or HOLD.get(then, 5), also=extra))
                    continue
                way, value, given = _threshold(when, cond)
                if re.search(STOP, act):
                    way = "below" if way == "above" else "above"
                unit = DOES[when].unit
                if not given and value is not None:
                    said.append(f"{DOES[when].label}: we start with {value:g}{' ' + unit if unit else ''} as the limit.")
                out.append(Rule(when=when, is_=way, value=value, then=then, seconds=secs or (HOLD[then] if then in ("pump", "buzzer", "speaker", "lock")
                    else None), also=extra))  # type: ignore[arg-type]
        return out
    acts = [k for k in _can(part)]
    if long := _part_of_day(part, acts, said):
        return long
    hears = next((k for k in found(part) if DOES[k].group in ("sense", "input") and DOES[k].usual is not None), None)
    if hears is None and re.search(r"\bdegrees\b|\d ?°", part):
        hears = "temperature"
    if hears and acts and (m := re.search(rf"\b(?:keep|hold|maintain)s?\b[^.;]*?(?:\bat (?:about |around )?{NUM}|\b{NUM} ?(?:°|"
        rf"degrees))", part)):  # a thermostat
        value = _threshold(hears, part[m.start(1 if m[1] else 2) :])[1]
        return [Rule(when=hears, is_="below" if k in ("heater", "pump", "relay") else "above", value=value, then=k, seconds=secs
            or (HOLD[k] if k == "pump" else None)) for k in acts]
    if hears and acts and (m := re.search(rf"(?:{OVER}|{UNDER}) ?{NUM}", part)):
        way, value, _ = _threshold(hears, part[m.start() :])
        return [Rule(when=hears, is_=way, value=value, then=k, seconds=secs or (HOLD[k] if k in ("pump", "buzzer", "speaker", "lock") else None))
            for k in acts]  # type: ignore[arg-type]
    if acts and re.search(r"\b(?:a|every|each|per) day\b|\bdaily\b", part) and (
        m := re.search(r"\bat (\d{1,2}(?:(?:, ?| and |, and )\d{1,2})*)\b(?! ?(?:[:.]\d|am\b|pm\b|o'clock|cm|mm|m\b|%|°|deg|rpm|"
            r"percent))", part)):  # "at 8 and 18"
        hours = [int(n) for n in re.findall(r"\d+", m[1])]
        out += [Rule(when="clock", is_="on", value=n, then=k, seconds=secs or HOLD.get(k, 5)) for n in hours if n < 24 for k in acts]
        if out:
            return out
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


def _part_of_day(part: str, acts: list[str], said: list[str]) -> list[Rule]:
    """"A plant light from 7 to 19", "lights on at 7 and off at 23:00", "a grow light 16 hours a day"."""
    acts = [k for k in acts if k in ("lights", "fan", "heater", "relay")]  # what may run for hours
    if not acts:
        return []
    t, ends = r"(\d{1,2})(?::(\d\d))? ?(am|pm|o'clock)?", r"(?=[ ,.;]*(?:$|(?:in|on|every|each|and|daily|at)\b))"
    if (m := re.search(rf"\b(?:from|between|runs?|on) {t} ?(?:to|and|until|till|-|–) ?{t}{ends}", part)
            or re.search(rf"\bon at {t}\b[^.;\d]{{0,20}}\boff at {t}{ends}", part)):  # fmt: skip
        start, end = _hour(m[1], m[2], m[3]), _hour(m[4], m[5], m[6])
        late = m[6] == "pm" or not m[6] and end <= 12 and re.search(r"\b(?:evening|afternoon)\b", part)
        if late and not m[3] and start < 12 and start < end - 12 * (end > 12):  # "from 7 to 10 pm"
            start += 12
        end += 12 if late and not m[6] and end < 12 else 0
        if start > 24 or end > 24 or start == end:
            return []
        hours = (end - start) % 24
    elif (m := re.search(rf"{NUM} ?h(?:ours?|rs?)? ?(?:a|per|each|every|/) ?day\b", part)) and 0 < _f(m[1]) < 24:
        start, hours = 7.0, _f(m[1])
        said.append("You didn't say when it starts. We took 7:00.")
    else:
        return []
    said.append("After a power cut it stays off until it starts again the next day.")
    return [Rule(when="clock", value=start % 24, then=k, seconds=round(hours * 3600)) for k in acts]


def _thermostat(does: list[str], t: str, said: list[str]) -> Rule:
    """A thermostat switches something, also when nobody says what."""
    k = next((k for k in ("hot", "probe") if k in does), "temperature")
    cold = re.search(r"\bfridge|freezer|\bcool|\bair ?con|\bkegerator", t)
    given = re.search(rf"{NUM} ?(?:°|degrees\b)", t)
    usual = -18.0 if "freezer" in t else 5.0 if "fridge" in t else 20.0 if k == "temperature" else DOES[k].usual
    value = _threshold(k, t[given.start() :])[1] if given else usual
    way = "above" if cold else "below"
    said.append(f"It closes a switch for low voltage when it is {way} {value:g} °C." + ("" if given else " That number is our guess.")
        + " Use it only where the thermostat wires carry low voltage. For mains buy a finished, certified switch.")
    return Rule(when=k, is_=way, value=value, then="relay")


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
