"""The build order: nothing forgotten, nothing dangerous too early."""

import pytest

from bonkbuild.report import markdown
from bonkbuild.steps import steps

from .conftest import GOALS

EVERY = [g for g in GOALS if g != "spec"]


@pytest.mark.parametrize("goal", EVERY)
def test_every_part_and_every_wire_has_its_step(goal, solved):
    for b in solved(goal)[:4]:
        order = steps(b)
        assert {x.part_id for x in b.bom if not x.shared} <= {p for s in order for p in s.parts}
        assert sorted(n.model_dump_json() for s in order for n in s.wires) == sorted(n.model_dump_json() for n in b.nets)
        assert all(s.parts and s.text.endswith(".") and ". ." not in s.text and "  " not in s.text for s in order)


def test_what_can_hurt_comes_last(solved):
    names = [s.title for s in steps(solved("swarm")[0])]
    assert names[-1] == "Put the props on" and names.index("Power it up without props") == len(names) - 3
    rover = steps(solved("rover")[0])
    power = next(s for s in rover if s.title == "Wire the power")
    assert {n.net for n in power.wires} == {"VBAT", "GND"}, "the regulator is measured before anything hangs on it"


def test_the_report_has_the_build_order(solved):
    text = markdown(solved("rover")[0])
    assert "## Build order" in text and "1. **Solder the encoders to the motors.**" in text


def test_a_printed_frame_is_printed_first(solved):
    from bonkbuild.solver import solve

    spec = solved("spec")[0].spec.model_copy(deep=True)
    spec.constraints.can_print, spec.constraints.max_budget_usd = True, 170
    b = next(b for b in solve(spec) if b.name.startswith("Printed"))
    assert steps(b)[0].title == "Print the frame"
