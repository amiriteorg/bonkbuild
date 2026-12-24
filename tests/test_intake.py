import pytest

from bonkbuild.intake import parse_goal

from .conftest import GOALS


def test_the_full_brief():
    s = parse_goal(GOALS["spec"])
    c = s.constraints
    assert (s.vehicle_type, s.environment, s.fleet_size, s.mission_tags) == ("multirotor", "indoor", 5, ["swarm"])
    assert (c.max_budget_usd, c.max_footprint_mm, c.min_flight_time_min, c.min_thrust_to_weight) == (150, 120, 7, 2.2)
    assert c.prop_guards_required and c.position_hold
    assert c.localization == ["optical_flow", "tof"] and c.comms_protocol == ["esp_now", "ros2_dds"]


def test_nothing_is_invented():
    s = parse_goal(GOALS["swarm"])
    assert s.constraints.max_budget_usd is None and s.constraints.min_flight_time_min is None
    assert any('"small" as 150 mm' in a for a in s.assumptions_made) and any("swarm" in a for a in s.assumptions_made)
    assert len(s.clarifying_questions) <= 3 and any("cost" in q for q in s.clarifying_questions)


@pytest.mark.parametrize(
    ("text", "field", "value"),
    [
        ("drone for $1.5k", "max_budget_usd", 1500),
        ("drone below 200 dollars", "max_budget_usd", 200),
        ("drone max 12 cm wide", "max_footprint_mm", 120),
        ("drone that sees 10 m range, under 90mm", "max_footprint_mm", 90),
        ("fly for half an hour, at least 1 hour", "min_flight_time_min", 60),
        ("quad carrying a 1.2 kg payload", "payload_mass_g", 1200),
        ("arm that picks up 250 g", "payload_mass_g", 250),
        ("arm with 40 cm reach", "min_reach_mm", 400),
        ("rover at 3.6 km/h", "min_speed_mps", 1),
        ("rover that climbs 20 degrees", "max_slope_deg", 20),
        ("rover on tracks", "drive", "tracks"),
        ("small racing drone, thrust to weight of 5", "min_thrust_to_weight", 5),
    ],
)
def test_numbers(text, field, value):
    assert getattr(parse_goal(text).constraints, field) == value


@pytest.mark.parametrize(
    ("text", "vehicle"),
    [("a quad", "multirotor"), ("wheeled robot", "rover"), ("a fixed-wing mapper", "fixed_wing"), ("pick and place gripper", "manipulator")],
)
def test_vehicles(text, vehicle):
    assert parse_goal(text).vehicle_type == vehicle


def test_what_the_user_ruled_out_stays_out():
    assert not parse_goal("indoor drone with no guards").constraints.prop_guards_required


@pytest.mark.parametrize("text", ["", "?", "$", "x" * 5000, "🚁" * 50, "drone $0.0000 0 mm 0 min", "9" * 400 + " mm drone"])
def test_odd_input_is_an_answer_or_a_clean_error(text):
    try:
        parse_goal(text)
    except ValueError:
        pass
