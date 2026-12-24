"""A goal that is a part you can buy: a ball bearing, an M8 bolt, a water pump. Nobody has to make those."""

from __future__ import annotations

from typing import Any

from ..functions import found
from ..intake import subject
from .find import TWO, fits, kinds, rated, shown, tokens

NOT_ALONE = {"other", "board", "bracket"}  # "a chess board" is no circuit board


def part(goal: str) -> tuple[str, str]:
    """The kind of part a goal is, and the word for it. Two empty ones when it is something else. Looks at no list, so it costs nothing."""
    it = subject(f" {goal.lower()} ")
    kind = next(iter(kinds(it[0])), "") if it and not found(it[2]) else ""  # words after it that say what it must do make it more than a part
    return (kind, it[1]) if it and kind and kind not in NOT_ALONE else ("", "")


def ready_made(goal: str, limit: int = 3) -> list[dict[str, Any]]:
    """What is for sale of the kind that the goal is. The standards link to the table their numbers are from, and that is no shop."""
    kind, word = part(goal)
    if not kind:
        return []
    got = [(i, fit, says) for i, fit, says in rated(goal, kind, 40) if "github.com" not in i.url and fits(fit, says)]
    if kind in TWO:  # an amplifier is no speaker
        got = [x for x in got if set(tokens(word)) & set(tokens(x[0].name))]
    return [shown(*x) for x in got][:limit]
