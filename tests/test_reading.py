"""Goals the way strangers type them. What we can't build or didn't use has to be said, never dropped."""

import pytest

from bonkbuild.intake import parse_goal
from bonkbuild.report import verdict
from bonkbuild.solver import solve


@pytest.mark.parametrize(
    ("goal", "kind", "vehicle"),
    [
        ("A boat that measures water temperature", "a boat", "system"),
        ("a small submarine with a camera", "an underwater machine", "system"),
        ("A hexapod robot", "a walking robot", "system"),
        ("a robot dog that follows me", "a walking robot", "system"),
        ("A self balancing robot", "a balancing robot", "rover"),
        ("A robot vacuum", "a robot vacuum", "rover"),
        ("lawn mower robot", "a robot mower", "rover"),
        ("A ball launcher for my dog", "a launcher", "system"),
        ("an electric skateboard", "an electric vehicle to ride", "system"),
        ("a helicopter with a camera", "a helicopter", "multirotor"),
        ("A tricopter with a tilting tail motor that films while flying", "a tricopter", "multirotor"),
        ("a hexacopter for filming", "a drone with six motors", "multirotor"),
        ("a foldable quadcopter that fits in a jacket pocket", "a folding drone", "multirotor"),
        ("a VTOL plane that takes off straight up", "a plane that takes off straight up", "fixed_wing"),
        ("a glider with 2 m wingspan", "a glider", "fixed_wing"),
        ("a blimp with a camera", "an airship", "system"),
        ("a robot bird", "a machine that flaps its wings", "system"),
        ("a drone that lands on water", "a drone that also drives or swims", "multirotor"),
        ("a mars rover with six wheels", "a rover with six wheels", "rover"),
        ("a mecanum wheel robot", "a robot that drives sideways", "rover"),
        ("a robot hand", "a robot hand", "system"),
    ],
)
def test_a_machine_we_cant_build_is_never_called_buildable(goal, kind, vehicle):
    s = parse_goal(goal)
    assert (s.beyond, s.vehicle_type) == (kind, vehicle)
    assert not verdict(solve(s)[0]).startswith("This can be built") and kind in verdict(solve(s)[0])


@pytest.mark.parametrize(
    "goal", ["a bilge alarm for my boat", "a thermometer in the boat", "a light for my helicopter shelf", "charger monitor for an electric bike", "a drone", "a desk arm",
             "a stand for my glider", "a drone to fly indoors", "a hexacopter that carries 5 kg", "a wall mount for my folding drone"]
)
def test_what_it_is_for_isnt_what_it_is(goal):
    assert parse_goal(goal).beyond is None


@pytest.mark.parametrize(
    "goal",
    [
        "A small tank robot with tracks and a camera", "A line following robot for school under $100", "A robot that avoids obstacles and I can drive from my phone",
        "a robot car", "a robot that drives around my office",
    ],
)  # fmt: skip
def test_robots_that_drive_are_rovers(goal):
    assert parse_goal(goal).vehicle_type == "rover"


@pytest.mark.parametrize("goal", ["a water tank with a level sensor", "a robot face with two eyes", "my car's garage door sensor", "a fish tank thermometer"])
def test_and_other_things_arent(goal):
    assert parse_goal(goal).vehicle_type == "system"


@pytest.mark.parametrize(
    ("goal", "missing"),
    [
        ("A line following robot under $100", ["Following a line"]),
        ("A rover that avoids obstacles", ["Avoiding obstacles by itself"]),
        ("Weather station with wind, rain and temperature", ["Wind", "Rain"]),
        ("A water leak detector under my sink", ["Water on the floor"]),
        ("A tiny FPV racing drone", ["Live video"]),
        ("A pan tilt camera that follows faces", ["Recognizing what a camera sees"]),
        ("A robot arm that sorts coloured blocks with a camera", ["Recognizing what a camera sees"]),
        ("A motion alarm that sends a message to my phone", ["Messages to your phone"]),
    ],
)
def test_known_gaps_are_named(goal, missing):
    s = parse_goal(goal)
    assert s.missing == missing
    if s.functions or s.vehicle_type != "system":
        assert missing[0][1:] in verdict(solve(s)[0])


@pytest.mark.parametrize(
    ("goal", "rules"),
    [
        (
            "A greenhouse that opens a window when it is above 28 degrees and waters when dry",
            [("temperature", "above", 28, "push"), ("soil", "below", 35, "pump")],
        ),
        ("turn on the fan when it is above 26 degrees and beep when the door opens", [("temperature", "above", 26, "fan"), ("door", "on", None, "buzzer")]),
        ("Automatic cat feeder that turns a wheel twice a day at 8 and 18", [("clock", "on", 8, "spin"), ("clock", "on", 18, "spin")]),
        ("feed the fish every day at 7 and 19", [("clock", "on", 7, "servo"), ("clock", "on", 19, "servo")]),
        ("A curtain opener that opens at sunrise", [("light", "above", 50, "spin")]),
        (
            "An egg incubator that keeps 37.5 degrees and turns the eggs every 4 hours",
            [("temperature", "below", 37.5, "heater"), ("every", "on", 240, "servo")],
        ),
        ("A wine cellar monitor that alerts me above 16 degrees", [("temperature", "above", 16, "buzzer")]),
        ("Turn the lights on at sunset", [("light", "below", 50, "lights")]),
    ],
)
def test_rules_people_say(goal, rules):
    s = parse_goal(goal)
    assert [(r.when, r.is_, r.value, r.then) for r in s.rules] == rules and not any(r.also for r in s.rules)


def test_numbers_that_arent_hours_stay_out():
    assert not parse_goal("a feeder with a wheel at 8 and 18 cm").rules


@pytest.mark.parametrize(
    ("goal", "words"),
    [
        ("Tiny FPV racing drone 3 inch, fast", ["racing", "3 inch"]),
        ("FPV racing drone 5 inch, fast", []),
        ("a drone that waters my plants", ["waters", "plants"]),
        ("a box that opens with a riddle and tells the moon phase", ["opens", "riddle", "moon", "phase"]),
        ("A CO2 monitor for my classroom that shows the value on a screen and lights up red above 1200 ppm", []),
        ("Water my tomato plants on the balcony when the soil is dry. It runs on a battery and lasts a month", []),
        ("Rover that maps my office with a lidar, runs 2 hours, under $250, Wi-Fi", []),
    ],
)
def test_words_we_didnt_use_are_listed(goal, words):
    assert parse_goal(goal).unread == words


def test_the_report_lists_them_too():
    from bonkbuild.report import markdown

    assert "Not used from what you wrote: racing, 3 inch." in markdown(solve(parse_goal("Tiny FPV racing drone 3 inch, fast"))[0])


def test_the_examples_and_the_briefs_read_without_leftovers():
    import json
    from pathlib import Path

    from .conftest import GOALS

    mine = [x["goal"] for x in json.loads(Path("web/examples.json").read_text())] + list(GOALS.values())
    assert {g: w for g in mine if (w := parse_goal(g).unread)} == {}


@pytest.mark.parametrize(
    ("goal", "grams"),
    [("Racing drone under 250 grams", 250), ("a quad below 0.5 kg", 500), ("a drone that carries under 200 g", None), ("a scale for up to 5 kg", None), ("a CO2 monitor under 100 g", 100)],
)  # fmt: skip
def test_a_weight_limit_counts(goal, grams):
    s = parse_goal(goal)
    assert s.constraints.max_mass_g == grams


def test_a_machine_over_the_weight_limit_isnt_offered():
    ok = solve(parse_goal("a drone under 250 g, no guards"))
    assert ok[0].status == "FEASIBLE" and all(b.physics["auw_g"] <= 250 for b in ok)
    heavy = solve(parse_goal("a drone under 20 g, no guards"))[0]
    assert heavy.status == "INFEASIBLE" and any(c.id == "mass" and c.status == "FAIL" for c in heavy.checks)
    assert any("max_mass_g" in r.changes for r in heavy.relaxations)


@pytest.mark.parametrize(
    ("goal", "rule"),
    [
        ("Heat my greenhouse below 5 C, on a battery", ("temperature", "below", 5, "heater")),
        ("Heat the greenhouse when it drops under 41F", ("temperature", "below", 5, "heater")),
        ("Cool the server rack above 35 C", ("temperature", "above", 35, "fan")),
        ("Fan on above 30c", ("temperature", "above", 30, "fan")),
    ],
)
def test_degrees_without_the_sign(goal, rule):
    assert rule in [(r.when, r.is_, r.value, r.then) for r in parse_goal(goal).rules]


@pytest.mark.parametrize("goal", ["A cool lamp for my desk", "A buzzer that runs on 2 C cells", "A usb c lamp"])
def test_not_every_c_is_a_temperature(goal):
    assert not {"temperature", "fan"} & {f.does for f in parse_goal(goal).functions}


@pytest.mark.parametrize(
    ("goal", "kind"),
    [
        ("a stirling engine", "a stirling engine"),
        ("Stirling engine for school", "a stirling engine"),
        ("a camera gimbal", "a camera gimbal"),
        ("a chicken coop for 4 hens", "a chicken coop"),
        ("I want a bike rack for 2 bikes", "a bike rack"),
        ("a gearbox 1:20", "a gearbox"),
        ("a standing desk that goes up and down", "a table that goes up and down"),
    ],
)
def test_a_thing_we_dont_know_is_named_and_not_swapped_for_another(goal, kind):
    s = parse_goal(goal)
    assert s.beyond == kind and s.object is None
    assert f"Nobody has drawn {kind} yet" in verdict(solve(s)[0])


@pytest.mark.parametrize(
    "goal", ["a terrarium that waters itself when it is dry", "an aquarium light that turns on at 8", "a cat feeder", "a smart doorbell", "water my plants when they are dry", "a weather station with wifi"]
)
def test_what_says_what_it_does_is_still_built(goal):
    assert parse_goal(goal).beyond is None and solve(parse_goal(goal))[0].status == "FEASIBLE"


@pytest.mark.parametrize(
    ("goal", "id"),
    [
        ("a steel welding table 120 x 80 cm for 200 kg", "steel_table"),
        ("a wall bracket for a 5 kg speaker", "bracket"),
        ("a phone with 7000 mAh battery and e-ink display", "phone"),
        ("a small rack", "wall_shelf"),
        ("a wooden desk", "table"),
        ("a small round wooden table", "round_table"),
    ],
)
def test_the_thing_that_was_asked_for_is_picked(goal, id):
    s = parse_goal(goal)
    assert s.object and s.object.ready == id


@pytest.mark.parametrize("goal", ["a rack for 3 bikes", "a rack for my skis", "a rack to hang my surfboards"])
def test_a_rack_for_bikes_is_no_shelf(goal):
    assert parse_goal(goal).object is None and parse_goal("a rack for spices").object.ready == "wall_shelf"


@pytest.mark.parametrize(("goal", "kind"), [
    ("a remote controlled car", "rover"), ("an rc truck", "rover"), ("a robot car", "rover"), ("a dog ramp for my car", "system"),
    ("a car mount for my phone", "system"), ("a phone holder for my bike", "system"), ("a phone holder for my desk", "object"),
    ("a wall mount for a 3 kg speaker", "object"),
])  # fmt: skip
def test_a_car_can_be_the_thing_or_where_it_goes(goal, kind):
    s = parse_goal(goal)
    assert s.vehicle_type == kind and (kind != "system" or s.beyond)  # what it calls the new thing


def test_a_drone_that_sprays_carries_the_water():
    s = parse_goal("a drone that sprays 2 liters on my crops")
    assert s.object.ready == "lift_drone" and s.object.own["kg"] == 2 and s.missing == ["Spraying"]


@pytest.mark.parametrize(("goal", "start", "hours"), [
    ("a plant light on a timer from 7 to 19", 7, 12), ("turn on the lamp from 7 am to 7 pm", 7, 12), ("lights on at 7 and off at 19", 7, 12),
    ("a lamp from 7 to 10 pm", 19, 3), ("a lamp that is on from 6 to 8 in the evening", 18, 2), ("a fan that runs from 10pm to 6am", 22, 8),
    ("heater on from 5:30 to 7:00 every day", 5.5, 1.5), ("a grow light that is on 16 hours a day", 7, 16),
])  # fmt: skip
def test_what_runs_for_part_of_the_day(goal, start, hours):
    from bonkbuild.report import rule_text

    s = parse_goal(goal)
    (r,) = s.rules
    assert (r.when, r.value, r.seconds) == ("clock", start, hours * 3600) and f"for {hours} hours" in rule_text(s, r)
    assert any("power cut" in x for x in s.assumptions_made)


@pytest.mark.parametrize("goal", ["a servo that moves from 7 to 19 degrees", "a light with 5 to 7 LEDs", "an LED strip from 5 to 7 m long"])
def test_other_numbers_are_no_hours(goal):
    assert not parse_goal(goal).rules


def test_a_plane_that_should_take_off_straight_up_says_it_cant():
    assert parse_goal("a VTOL plane").missing == ["Taking off straight up"]


def test_a_headphone_is_no_phone_and_a_thing_with_knobs_is_no_knob():
    assert parse_goal("a headphone stand").object is None and parse_goal("a phone stand").object.ready == "phone_stand"
    assert parse_goal("a midi controller with 8 knobs").object is None and parse_goal("8 knobs for my oven").object.ready == "knob"
    assert parse_goal("a box with a lid").object.ready == "box"


@pytest.mark.parametrize(("goal", "ready", "own"), [
    ("a bench for two people", "stool", {"l": 1000, "kg": 200}), ("a bench 120 cm long", "stool", {"l": 1200, "kg": 200}),
    ("a table for 8 people", "table", {"l": 2000, "w": 900}), ("a dining table for 6 people 180 cm long", "table", {"l": 1800, "w": 900}),
    ("a standing desk 140 cm wide", "table", {"l": 1400, "h": 1050}), ("a nightstand", "table", {"l": 450, "w": 400, "h": 550}),
    ("a coffee table 100 x 60 cm", "table", {"l": 1000, "w": 600, "h": 450}), ("a step stool for a toddler", "stool", {"h": 220}),
    ("a round coffee table 80 cm across", "round_table", {"d": 800, "h": 450}), ("a round table for 5 people", "round_table", {"d": 1000}),
    ("a birdhouse for starlings", "birdhouse", {"hole": 45, "a": 150, "h": 300}), ("a birdhouse for blue tits", "birdhouse", {"hole": 28}),
    ("a gear with 40 teeth and one with 20 teeth module 1.5", "gear", {"z": 40, "z2": 20, "m": 1.5}), ("a gear with 30 teeth", "gear", {"z": 30}),
    ("a drawer divider 40 x 30 cm with 8 boxes", "divider", {"l": 400, "w": 300, "nx": 4, "ny": 2}),
    ("a hose adapter from 32 mm to 40 mm", "adapter", {"a": 32, "b": 40}), ("a shelf for my garage", "bookshelf", {"per": 60, "d": 400}),
])  # fmt: skip
def test_words_that_say_how_big_it_is(goal, ready, own):
    s = parse_goal(goal)
    assert (s.object.ready, s.object.own, s.unread) == (ready, own, [])


def test_a_number_the_user_gives_counts_more_than_what_is_usual():
    s = parse_goal("a coffee table 90 x 50 cm, 40 cm high")
    assert s.object.own == {"l": 900, "w": 500, "h": 400} and not s.assumptions_made


@pytest.mark.parametrize(("goal", "n"), [("a coat rack with 5 hooks", 5), ("a cable clip for 8 mm cable, 10 pieces", 10), ("a set of 4 wall hooks", 4), ("a hook", 1)])
def test_how_many(goal, n):
    s = parse_goal(goal)
    assert s.fleet_size == n and not s.unread


def test_a_weight_that_fits_nowhere_is_named():
    assert parse_goal("shelves for a garage, 2 m wide, 5 levels, 100 kg each").unread == ["100 kg"]
    assert parse_goal("a bookshelf 80 cm wide from 21 mm plywood").unread == []


def test_a_welding_table_has_no_wooden_top():
    s = parse_goal("a welding table 1200 x 600 that holds 500 kg")
    assert s.object.ready == "steel_table" and any("burns" in x for x in s.assumptions_made)


def test_a_higher_wedge_is_longer():
    assert solve(parse_goal("a door wedge 3 cm high"))[0].status == "FEASIBLE"


@pytest.mark.parametrize(("goal", "z", "m"), [("a gear with 40 teeth module 2", 40, 2), ("a gear, module 0.8, 30 teeth", 30, 0.8), ("a 2 mod gear with 25 teeth", 25, 2)])
def test_the_module_of_a_gear_is_read_on_either_side(goal, z, m):
    s = parse_goal(goal)
    assert (s.object.own["z"], s.object.own["m"]) == (z, m) and not s.unread


@pytest.mark.parametrize("goal", ["une étagère de 80 cm", "ein Bücherregal 80 cm breit", "jeg vil gerne have en bogreol"])
def test_another_language_is_called_that(goal):
    s = parse_goal(goal)
    assert s.beyond is None and s.assumptions_made[0].startswith("This reads like another language")


@pytest.mark.parametrize("goal", ["a bookshelf 80 cm wide", "die grinder stand", "bookshelf", "a drone that carries 1 kg", "an el wire lamp for my desk"])
def test_english_is_not_called_another_language(goal):
    assert not any("another language" in x for x in parse_goal(goal).assumptions_made)


@pytest.mark.parametrize(("goal", "says"), [
    ("a drone and a robot arm", "This is only a robot arm. Ask for a drone"),
    ("a rover with a robot arm", "This is only a robot arm. Ask for a rover"),
    ("a drone that carries 1 kg and a rover", "This is only a"),
])  # fmt: skip
def test_two_machines_at_once_says_which_one_this_is(goal, says):
    assert says in parse_goal(goal).assumptions_made[0]


def test_one_machine_is_one():
    for goal in ("a robot arm", "a drone for indoor flight and mapping", "a small rover with a lidar"):
        assert not any("This is only" in x for x in parse_goal(goal).assumptions_made)


def test_no_guards_is_said_in_words():
    b = solve(parse_goal("an indoor drone that lifts 300 g"))[0]
    assert not any(c.detail == "None." for c in b.checks)


@pytest.mark.parametrize(("goal", "when", "then"), [
    ("a smoke alarm", "dust", "buzzer"), ("a fire alarm", "dust", "buzzer"), ("a plant watering system for my balcony", "soil", "pump"),
    ("a watering system", "soil", "pump"), ("a window opener when it's too hot", "temperature", "push"),
])  # fmt: skip
def test_what_a_name_means_it_has_to_do(goal, when, then):
    assert [(r.when, r.then) for r in parse_goal(goal).rules] == [(when, then)]


def test_a_smoke_alarm_says_that_it_is_none_to_rely_on():
    b = solve(parse_goal("a fire alarm"))[0]
    assert any("certified" in c.detail for c in b.checks if c.id == "safety")


@pytest.mark.parametrize(
    ("goal", "id", "grams", "kg"),
    [
        ("a stool lighter than 1.5 kg", "stool", 1500, None),
        ("a kitchen table that weighs under 3 kg", "table", 3000, None),
        ("a shelf that weighs less than 2 kg", "wall_shelf", 2000, None),
        ("a bench of at most 12 kg for 2 people", "stool", 12000, 200),
        ("a table for 80 kg that weighs at most 9 kg", "table", 9000, 80),
        ("a shelf for 20 kg of books, at most 5 kg", "wall_shelf", 5000, 20),
        ("a stool weighing less than 2 kg that holds 90 kg", "stool", 2000, 90),
        # and what it holds is still what it holds
        ("a shelf for a printer that weighs under 20 kg", "wall_shelf", None, 20),
        ("a stool that holds up to 150 kg", "stool", None, 150),
        ("a shelf for up to 30 kg", "wall_shelf", None, 30),
        ("a shelf for books that weigh less than 15 kg", "wall_shelf", None, 15),
    ],
)
def test_what_it_weighs_is_not_what_it_holds(goal, id, grams, kg):
    s = parse_goal(goal)
    assert s.object.ready == id and s.unread == []
    assert (s.constraints.max_mass_g, s.object.own.get("kg")) == (grams, kg)


@pytest.mark.parametrize(
    ("goal", "kind"),
    [
        ("a folding stool", "a folding stool"),
        ("a table that folds flat", "a folding table"),
        ("a folding camping table that weighs under 3 kg", "a folding table"),
        ("a collapsible workbench", "a folding table"),
        ("a fold-down wall shelf", "a folding shelf"),
        ("a picnic table for 6 people", "a picnic table with benches"),
        ("a wheelchair lift", "a wheelchair lift"),
        ("a car jack", "a car jack"),
        ("a small winch", "a small winch"),
    ],
)
def test_furniture_that_moves_is_not_swapped_for_fixed_furniture(goal, kind):
    s = parse_goal(goal)
    assert s.beyond == kind and s.object is None
    assert f"Nobody has drawn {kind} yet" in verdict(solve(s)[0])


@pytest.mark.parametrize(("goal", "id"), [("a table for folding laundry", "table"), ("a laundry folding table", "table"), ("a shelf for my folding chairs", "wall_shelf")])
def test_a_place_to_fold_does_not_fold(goal, id):
    assert parse_goal(goal).object.ready == id


@pytest.mark.parametrize(
    ("goal", "kind"),
    [
        ("a dog house for a labrador", "a dog house"),
        ("a loft bed for my son", "a loft bed"),
        ("a metal detector", "a metal detector"),
        ("a picture frame for a 30 x 40 cm photo", "a picture frame"),
        ("a photo frame", "a photo frame"),
    ],
)
def test_what_does_nothing_by_itself_still_has_a_name(goal, kind):
    """Its last word is one that we know from other goals, so nothing seemed to be left over, and the answer was an empty machine."""
    s = parse_goal(goal)
    assert s.beyond == kind and not s.functions


def test_a_hook_for_each_coat_and_a_stand_for_a_screen():
    assert parse_goal("a coat rack for 6 coats").fleet_size == 6 and parse_goal("a coat rack for 6 coats").unread == []
    assert parse_goal("a stand for my 27 inch monitor 12 cm high").object.ready == "laptop_stand"


def test_a_front_wheel_in_a_rack_does_not_turn():
    s = parse_goal("A steel rack for four bicycles that stands in the yard and holds each bike by its front wheel")
    assert not s.functions and s.beyond == "a steel rack"
