"""Design direction: words, a reference picture and a mark become a few concrete choices.

The choices steer shape, vents and color. They can't touch a mounting hole, a clearance or a wall: shape.py owns those, so no
picture can make a part that doesn't fit. Without a language model a picture gives its colors and nothing else; reading a
form language out of a photo takes one (agents.look).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from ..schemas import Strict

Hex = Annotated[str, Field(pattern=r"^#[0-9a-f]{6}$")]
Loop = list[tuple[float, float]]
MAX_IMAGE = 12_000_000


class Direction(Strict):
    form: Literal["soft", "crisp", "faceted"] = Field("soft", description="soft: big radii. crisp: tight edges, small chamfers. faceted: flat planes.")
    vents: Literal["slots", "hex", "round", "none"] = "slots"
    body: Hex = "#2b2d33"
    accent: Hex = "#ffb92e"
    mark: list[Loop] = Field([], description="outline of a logo in a unit square, sunk into the top of the part")
    because: list[str] = Field([], description="where each choice came from, in plain words")


FORMS = {
    "soft": "soft|round(?:ed)?|friendly|organic|smooth|pebble|bubbly|cute|curv(?:y|ed)",
    "crisp": "crisp|sharp|minimal(?:ist)?|clean|precise|technical|industrial|boxy|square",
    "faceted": "facet(?:ed)?|low[- ]?poly|angular|stealth|geometric|cyberpunk|origami",
}
VENTS = {
    "none": r"no (?:vents|holes|slots)|closed|sealed", "hex": "hex(?:agon(?:al|s)?)?|honeycomb",
    "round": "(?:round|circular) (?:vents|holes)|perforated|dots?|speaker", "slots": "slots?|slits?|louvers?|louvres?|gills?",
}  # fmt: skip
COLORS = {
    "black": "#1d1e21", "white": "#eeeeea", "grey": "#7d8087", "gray": "#7d8087", "red": "#c8322b", "orange": "#f07a1a",
    "yellow": "#f6c21c", "green": "#2f9e55", "blue": "#2f6fd0", "navy": "#1f2f57", "purple": "#7a4fc0", "pink": "#ea6fa3",
    "teal": "#1f9a96", "olive": "#6a6f3a", "sand": "#cdb68c",
}  # fmt: skip


def from_words(text: str, base: Direction | None = None) -> Direction:
    d = (base or Direction()).model_copy(deep=True)
    t = text.lower()
    for value, pattern in VENTS.items():
        if m := re.search(rf"\b(?:{pattern})\b", t):
            d.vents = value  # type: ignore[assignment]
            d.because.append(f"Vents: “{m[0]}”")
            t = t.replace(m[0], " ")  # "round holes" says nothing about the body
            break
    for value, pattern in FORMS.items():
        if m := re.search(rf"\b(?:{pattern})\b", t):
            d.form = value  # type: ignore[assignment]
            d.because.append(f"Shape: “{m[0]}”")
            break
    named = [(m.start(), m[1]) for m in re.finditer(rf"\b({'|'.join(COLORS)})\b", t)]
    accent = re.search(rf"\b({'|'.join(COLORS)})\s+(?:accents?|details?|highlights?)", t)
    if accent:
        d.accent = COLORS[accent[1]]
        d.because.append(f"Accent: “{accent[0]}”")
    if body := next((c for at, c in named if not accent or at != accent.start(1)), None):
        d.body = COLORS[body]
        d.because.append(f"Color: “{body}”")
    return d


def _open(path: Path, size: int):
    from PIL import Image

    if path.stat().st_size > MAX_IMAGE:
        raise ValueError(f"{path.name} is over {MAX_IMAGE // 1_000_000} MB")
    im = Image.open(path)
    if im.width * im.height > 60_000_000:
        raise ValueError(f"{path.name} is too large")
    im.thumbnail((size, size))
    return im


def colors(path: Path) -> tuple[str, str]:
    """(body, accent) of the thing in a picture: its most common color once the backdrop is gone, and its liveliest one."""
    import colorsys

    im = _open(path, 160).convert("RGB")
    q = im.quantize(12, kmeans=3)
    pal = q.getpalette() or []
    px, (w, h) = q.load(), q.size
    count, edge = [0] * 12, [0] * 12
    for y in range(h):
        for x in range(w):
            count[px[x, y]] += 1
            if x in (0, w - 1) or y in (0, h - 1):
                edge[px[x, y]] += 1
    rgb = [tuple(pal[i * 3 : i * 3 + 3]) for i in range(len(pal) // 3)]
    hsv = [colorsys.rgb_to_hsv(*(c / 255 for c in v)) for v in rgb]
    border = 2 * (w + h) - 4
    near = {i for i in range(len(rgb)) if edge[i] > 0.12 * border}  # backdrop: whatever runs along the frame

    def apart(i: int, j: int) -> int:
        return sum(abs(a - b) for a, b in zip(rgb[i], rgb[j], strict=True))

    there = [i for i in range(len(rgb)) if count[i]]
    thing = [i for i in there if i not in near and all(apart(i, j) > 45 for j in near)] or there
    body = max(thing, key=lambda i: count[i])

    def blur(i: int) -> bool:
        """Lies between two more common colors: the soft edge where they meet."""
        more = [j for j in there if count[j] > count[i]]
        return any(abs(apart(i, j) + apart(i, k) - apart(j, k)) < 30 for j in more for k in more if j < k and apart(j, k) > 90)

    seen = [i for i in thing if count[i] > 0.004 * w * h and apart(i, body) > 90 and not blur(i)]
    backdrop = [i for i in near if apart(i, body) > 90]
    if seen:
        accent = rgb[max(seen, key=lambda i: hsv[i][1] * hsv[i][2])]
    elif backdrop:
        accent = rgb[max(backdrop, key=lambda i: count[i])]
    else:  # one color only
        accent = (238, 238, 234) if sum(rgb[body]) < 380 else (29, 30, 33)
    return tuple("#{:02x}{:02x}{:02x}".format(*c) for c in (rgb[body], accent))  # type: ignore[return-value]


def from_picture(path: Path, base: Direction | None = None) -> Direction:
    d = (base or Direction()).model_copy(deep=True)
    d.body, d.accent = colors(path)
    d.because.append("Colors: from the picture")
    return d


def read(words: str = "", picture: Path | None = None, mark: Path | None = None, *, llm: bool = False, model: object = None) -> Direction:
    """Everything the user gave us, in one place. Words come last, so they win."""
    d, unread = Direction(), ""
    if picture:
        d = from_picture(picture, d)
        if llm:
            from ..agents import look

            seen = look(words, picture, model)
            d.form, d.vents = seen.form, seen.vents
            d.because += seen.because
        else:
            unread = "Shape: not read from the picture, because that takes a language model"
    d = from_words(words, d)
    if unread and not any(x.startswith("Shape:") for x in d.because):
        d.because.append(unread)
    if mark:
        d.mark = trace(mark)
        d.because.append("Mark: outlines of the logo")
    return d


# ---------------------------------------------------------------------------- marks


def trace(path: Path, size: int = 96) -> list[Loop]:
    """Outlines of a logo, scaled into a unit square centred on 0. Dark on light, light on dark or cut out all work."""
    from PIL import Image

    im = _open(path, size).convert("RGBA")
    w, h = im.size
    alpha = im.getchannel("A")
    if alpha.getextrema()[0] < 128:  # a cut-out logo: its shape is its transparency
        on = [[alpha.getpixel((x, y)) >= 128 for x in range(w)] for y in range(h)]
    else:
        g = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("L")
        lo, hi = g.getextrema()
        if hi - lo < 60:
            raise ValueError(f"{path.name} has too little contrast to trace")
        cut = (lo + hi) / 2
        rim = [g.getpixel((x, y)) for x in range(w) for y in (0, h - 1)] + [g.getpixel((x, y)) for y in range(h) for x in (0, w - 1)]
        light_backdrop = sum(v > cut for v in rim) * 2 > len(rim)
        on = [[(g.getpixel((x, y)) <= cut) == light_backdrop for x in range(w)] for y in range(h)]
    loops = [_simplify(p, 0.9) for p in _outlines(on, w, h)]
    loops = [p for p in loops if len(p) >= 3 and abs(_area(p)) > 0.0012 * w * h]
    if not loops:
        raise ValueError(f"nothing to trace in {path.name}")
    if len(loops) > 40:
        raise ValueError(f"{path.name} has {len(loops)} separate shapes. A mark this small needs a simpler logo.")
    xs, ys = [x for p in loops for x, _ in p], [y for p in loops for _, y in p]
    k = max(max(xs) - min(xs), max(ys) - min(ys))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return [[(round((x - cx) / k, 4), round((cy - y) / k, 4)) for x, y in p] for p in loops]


def _outlines(on: list[list[bool]], w: int, h: int) -> list[Loop]:
    """Walk the pixel edges with the shape always on the same side. Outer loops and holes come out with opposite turns."""

    def at(x: int, y: int) -> bool:
        return 0 <= x < w and 0 <= y < h and on[y][x]

    step: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for y in range(h):
        for x in range(w):
            if on[y][x]:
                for side, a, b in ((at(x, y - 1), (x, y), (x + 1, y)), (at(x + 1, y), (x + 1, y), (x + 1, y + 1)),
                                   (at(x, y + 1), (x + 1, y + 1), (x, y + 1)), (at(x - 1, y), (x, y + 1), (x, y))):  # fmt: skip
                    if not side:
                        step.setdefault(a, []).append(b)
    loops = []
    while step:
        start = next(iter(step))
        loop, p, came = [start], start, (0, 0)
        while True:
            outs = step[p]
            # Where two pixels touch at a corner, turn towards our own pixel so loops never cross.
            q = outs[0] if len(outs) == 1 else min(outs, key=lambda n: -(came[0] * (n[1] - p[1]) - came[1] * (n[0] - p[0])))
            outs.remove(q)
            if not outs:
                del step[p]
            came = (q[0] - p[0], q[1] - p[1])
            p = q
            if p == start:
                break
            loop.append(p)
        loops.append(loop)
    return loops


def _area(p: Loop) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1], strict=True)) / 2


def _simplify(p: Loop, tol: float) -> Loop:
    """Douglas-Peucker on a closed loop, split at its two farthest points."""
    if len(p) < 4:
        return p
    far = max(range(len(p)), key=lambda i: (p[i][0] - p[0][0]) ** 2 + (p[i][1] - p[0][1]) ** 2)

    def rdp(q: Loop) -> Loop:
        (x0, y0), (x1, y1) = q[0], q[-1]
        n = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 or 1
        d = [abs((x1 - x0) * (y0 - y) - (x0 - x) * (y1 - y0)) / n for x, y in q]
        i = max(range(len(q)), key=d.__getitem__)
        return rdp(q[: i + 1])[:-1] + rdp(q[i:]) if d[i] > tol else [q[0], q[-1]]

    return rdp(p[: far + 1])[:-1] + rdp(p[far:] + p[:1])[:-1]
