import pytest

from bonkbuild.db import default_db
from bonkbuild.intake import parse_goal
from bonkbuild.solver import solve

GOALS = {
    "swarm": "i want to build the best small research drone platform indoor swarm research",
    "spec": "I want an indoor swarm drone: ducted, under 120 mm, more than 7 min flight, under $150 per unit, optical flow + ToF, ESP-NOW mesh, ROS 2 friendly, fleet of 5-10",
    "whoop": "cheapest drone esp-now",
    "x500": "outdoor quad gps ros2 no guards",
    "rover": "Rover that maps my office with a lidar, 2 hours, under $250, wifi",
    "tracks": "cheapest tracked rover",
    "arm": "Robot arm that can lift 40 g",
    "wing": "A plane that flies 45 minutes over a field",
}


@pytest.fixture(scope="session")
def db():
    return default_db()


@pytest.fixture(scope="session")
def solved():
    cache = {}

    def get(name):
        if name not in cache:
            cache[name] = solve(parse_goal(GOALS[name]))
        return cache[name]

    return get
