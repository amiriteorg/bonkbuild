"""Sums such as `w / 2 - 3`. They come from shared links and from language models, so only arithmetic gets through."""

from __future__ import annotations

import ast
import math
import operator
import re
from collections.abc import Callable, Mapping

LONGEST = 200
BIGGEST = 100_000.0
OPS: dict[type, Callable] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Mod: operator.mod,
    ast.Pow: lambda a, b: float(a) ** b,
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq,
}  # fmt: skip
CALLS: dict[str, Callable] = {
    "min": min, "max": max, "abs": abs, "ceil": math.ceil, "floor": math.floor, "round": round, "sqrt": math.sqrt,
    "sin": lambda a: math.sin(math.radians(a)), "cos": lambda a: math.cos(math.radians(a)), "tan": lambda a: math.tan(math.radians(a)),
    "atan": lambda a: math.degrees(math.atan(a)), "log10": math.log10,
    "asin": lambda a: math.degrees(math.asin(a)), "acos": lambda a: math.degrees(math.acos(a)), "atan2": lambda y, x: math.degrees(math.atan2(y, x)),
}  # fmt: skip


def names(text: str | float) -> set[str]:
    """What a sum refers to."""
    if not isinstance(text, str):
        return set()
    try:
        tree = ast.parse(text.replace("^", "**"), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - set(CALLS)


def say(text: str, known: Mapping[str, float]) -> str:
    """`Wood screw 4 × {t + 27} mm` with its number in it. Braces that hold no sum of known names stay as they are."""

    def one(m: re.Match[str]) -> str:
        if not (of := names(m[1])) or not of <= set(known):
            return m[0]
        try:
            v = value(m[1], known)
        except ValueError:
            return m[0]
        return f"{v:.0f}" if abs(v) >= 1000 else f"{v:.4g}" if m[1].isidentifier() else f"{v:.3g}"

    return re.sub(r"\{([^{}]+)\}", one, text)


def value(text: str | float, known: Mapping[str, float]) -> float:
    if isinstance(text, (int, float)):
        out = float(text)
    else:
        if len(text) > LONGEST:
            raise ValueError(f"this sum is too long: {text[:40]}…")
        try:
            out = float(_go(ast.parse(text.replace("^", "**"), mode="eval").body, known))
        except (SyntaxError, RecursionError, MemoryError) as e:
            raise ValueError(f"`{text}` isn't a sum") from e
        except ZeroDivisionError as e:
            raise ValueError(f"`{text}` divides by zero") from e
        except (OverflowError, TypeError) as e:
            raise ValueError(f"`{text}` can't be worked out") from e
    if not math.isfinite(out) or abs(out) > BIGGEST:
        raise ValueError(f"`{text}` comes to {out:g}, which is too big")
    return out


def _go(n: ast.AST, known: Mapping[str, float]) -> float:
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
        return n.value
    if isinstance(n, ast.Name):
        if n.id not in known:
            wet = n.id in ("all_draft", "all_deck", "all_gm", "all_drag", "all_lift")
            late = " here: it is only known in the `value` of a goal, after everything is drawn" if n.id.startswith("all_") else ""
            flies = n.id in ("all_hover", "all_cruise", "all_spare", "all_stall")
            needs = "water" if wet else "air" if flies else "ground" if n.id in ("all_drive", "all_fast", "all_climb") else "heat" if n.id == "all_warm" else ""
            raise ValueError(f"nothing is called `{n.id}`" + late + (f", and only when `{needs}` is filled in" if needs else ""))
        return known[n.id]
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
        return -_go(n.operand, known)
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        return OPS[type(n.op)](_go(n.left, known), _go(n.right, known))
    if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in OPS:
        return float(OPS[type(n.ops[0])](_go(n.left, known), _go(n.comparators[0], known)))
    if isinstance(n, ast.IfExp):
        return _go(n.body if _go(n.test, known) else n.orelse, known)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in CALLS and not n.keywords and 1 <= len(n.args) <= 8:
        args = [_go(a, known) for a in n.args]
        try:
            return CALLS[n.func.id](*args)
        except ValueError as e:
            raise ValueError(f"there is no {n.func.id} of {', '.join(f'{a:g}' for a in args)}") from e
    raise ValueError("a sum may use + - * / % ^, brackets, comparisons and " + ", ".join(CALLS))
