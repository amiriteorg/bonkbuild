"""From a wish to a build, like solver.py for machines from the parts list: judge it, and if it fails find the smallest size to change."""

from __future__ import annotations

from collections.abc import Iterable
from math import ceil, floor, log, log10
from typing import Any

from .. import proof
from ..looks.kit import Pen, circle, euler, on, rpy
from ..schemas import Check, MadePart, Relaxation, RequirementsSpec, Shown, ShownPiece, ShownSize, VerifiedBuild
from .circuit import look as look_at
from .judge import FLOW, METAL, STUFF, Work, grams, usd, used, work
from .model import Aim, Better, Piece, Rotor, Size, Tuned, Wish
from .moves import Place
from .ready import thing_of
from .sums import say

LOOK = {"white": "pla_white", "black": "satin", "gray": "grey", "metal": "alu", "glass": "glass", "green": "mask_green", "blue": "blue", "orange": "orange",
        "red": "red"}  # fmt: skip
PROCESS = {"print": "3D print", "cut": "saw", "saw": "saw", "board": "circuit board"}
TRIES = 40  # how many changed things are judged to find what to change
NEVER = "INFEASIBLE"
UNTRIED = {
    "what": "A language model drew this for you. Code checked the sizes, the weight and what it carries, but nobody has made one.",
    "test": "Look at every piece in 3D and in the drawing first. Then make the cheapest piece and try how it fits before you make the rest.",
    "kind": "unproven",
}


def key(wish: Wish) -> list[str]:
    return ["thing", wish.ready or "drawn"]


def solve(spec: RequirementsSpec) -> VerifiedBuild:
    if spec.object and spec.object.better:  # chosen for other sizes than these
        spec = spec.model_copy(update={"object": spec.object.model_copy(update={"better": None})})
    if not spec.object or not (spec.object.drawn or spec.object.ready):
        return VerifiedBuild(status=NEVER, name="Nothing to make yet", vehicle_type="object", spec=spec, summary="Say what you want to make.")
    try:
        b = judge(spec)
    except ValueError as e:  # a size the user set can make a shape impossible
        return VerifiedBuild(status=NEVER, name=thing_of(spec.object).name, vehicle_type="object", spec=spec, summary=f"This can't be drawn: {e}.",
                             relaxations=_back(spec))
    if b.status == NEVER and spec.object.ready:
        b = _fits(spec, b) or b
    if b.status == NEVER:
        b.relaxations = _changes(spec, b)
    elif spec.object.ready and spec.optimize in ("cost", "light"):
        from .tune import tune

        b = judge(tune(b.spec, 30))
    return b


def _fits(spec: RequirementsSpec, b: VerifiedBuild) -> VerifiedBuild | None:
    """The same ready thing with the nearest sizes that do what was asked. Only sizes change that decide nothing but strength, and that the user left open."""
    assert spec.object
    free = {s.id for s in thing_of(spec.object).sizes if s.tune and s.id not in spec.object.own}
    if not free or any(c.id.startswith("range_") for c in b.checks) or not (found := _changes(spec, b, 1, free)):
        return None
    sizes = {k: v for k, v in found[0].changes["object"]["own"].items() if k in free}
    before, after = b.physics["auw_g"], judge(_with(spec, sizes)).physics["auw_g"]
    aim = Aim(value="all_grams", label="Weight", unit="g", why="The usual sizes don't do what you asked for. These are the nearest ones that do.")
    tuned = Tuned(before=before, after=after, tries=0, sizes=[_say(b, s, sizes[s.id]) for s in thing_of(spec.object).sizes if s.id in sizes])
    wish = spec.object.model_copy(update={"better": Better(sizes=sizes, aim=aim, tuned=tuned)})
    then = judge(spec.model_copy(update={"object": wish}))
    return then if then.status == "FEASIBLE" else None


def judge(spec: RequirementsSpec) -> VerifiedBuild:
    wish = spec.object
    assert wish
    w = work(wish)
    checks = [*_range(w, wish), *_limits(spec, w), *_unmet(w), *_gaps(w), *w.checks, *_electric(w)]
    ok = not any(c.status == "FAIL" for c in checks)
    t, n = w.totals, spec.fleet_size
    physics = {"cost_usd": round(t["usd"], 2), "fleet_usd": round(t["usd"] * n, 2), "auw_g": round(t["grams"], 1), "long_mm": round(t["long"], 1),
               "wide_mm": round(t["wide"], 1), "high_mm": round(t["high"], 1), "print_h": round(t["hours"], 1)}  # fmt: skip
    size = " × ".join(f"{t[k]:.0f}" for k in ("long", "wide", "high"))
    return VerifiedBuild(
        status="FEASIBLE" if ok else NEVER, name=w.thing.name, key=key(wish), vehicle_type="object", spec=spec, physics=physics, checks=checks,
        summary=f"{size} mm, {weight(t['grams'])}, {about(w)} ${t['usd']:.2f}", thing=_shown(w, wish), made=_made(w), searched=0,
        warnings=[f"{c.label}: {c.detail}" for c in checks if c.status in ("WARN", "UNKNOWN")],
    )  # fmt: skip


def _unmet(w: Work) -> list[Check]:
    return [Check(id=f"ask_{a.id}", group="mission", status="WARN" if a.expert else "FAIL",
                  label=a.words[:60] if a.expert else f"You asked for “{a.words[:60]}”", requirement=None if a.expert else f"ask:{a.id}",
                  detail=f"This design doesn't {'settle' if a.expert else 'do'} that. {a.how}".strip())
            for a in w.thing.asks if a.unmet]  # fmt: skip


def _electric(w: Work) -> list[Check]:
    """The circuit and the program. What was looked up or compiled only counts when this computer did it."""
    from ..program import board_name, files, wrong
    from ..study import seen

    t, out = w.thing, []
    if not t.circuit:
        return out
    out += look_at(t.circuit).checks
    yes, no = seen(t.circuit, t.sources)
    if yes:
        out.append(Check(id="pinout", group="electrical", label="Pin names", status="PASS", detail=f"They are on the maker's own page for {_and(yes)}."))
    if no:
        out.append(Check(id="pinout_open", group="electrical", label="Pin names", status="WARN",
                         detail=f"Compare them with the data sheet before you connect anything: {_and(no)}. We couldn't look them up there."))  # fmt: skip
    if t.circuit.controller and not t.program:
        out.append(Check(id="program", group="electrical", label="Program", status="WARN", detail="There is a controller, but no program for it yet."))
    if t.program:
        name = board_name(t.circuit)
        if bad := wrong(t.circuit, t.program):
            out.append(Check(id="program", group="electrical", label="Program", status="FAIL", detail=bad[0]))
        elif done := proof.get("program", files(t.circuit, t.program)):
            out.append(Check(id="program", group="electrical", label="Program", status="PASS",
                             detail=f"It compiles for the {name} and uses every wire of the circuit. {done[1]} It hasn't run on a real one."))  # fmt: skip
        else:
            out.append(Check(id="program", group="electrical", label="Program", status="WARN", detail=f"Nobody has compiled it for the {name} here."))
    return out


def _and(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0]


def _range(w: Work, wish: Wish) -> list[Check]:
    """A size that was asked for and that this drawing can't have. It is drawn with the nearest one."""
    out = []
    for s in w.thing.sizes:
        want, got = wish.own.get(s.id), w.numbers[s.id]
        if want is None or s.result or abs(want - got) <= (0.5 if s.whole else 1e-6):
            continue
        unit = f" {s.unit}" if s.unit else ""
        out.append(Check(id=f"range_{s.id}", group="mission", label=s.label, status="FAIL", value=round(want, 3), limit=got, unit=s.unit,
                         detail=f"You asked for {want:g}{unit}. This design goes {'up' if want > got else 'down'} to {got:g}{unit}, so it is drawn with that."))
    return out


def weight(g: float) -> str:
    return f"{g / 1000:.1f} kg" if g >= 1000 else f"{g:.0f} g"


def _without(w: Work, what: str) -> list[str]:
    """Bought parts nobody has a price or a weight for. They count as 0."""
    return [m.piece.label for m in w.made if m.piece.make in ("buy", "board") and getattr(m.piece, what) is None]


def about(w: Work) -> str:
    return "at least" if _without(w, "usd") else "about"


def _gaps(w: Work) -> list[Check]:
    says = [f"We don't know the {name} of the {', '.join(who)}, so the total leaves {'it' if len(who) == 1 else 'them'} out."
            for name, what in (("price", "usd"), ("weight", "grams")) if (who := _without(w, what))]  # fmt: skip
    return [Check(id="gaps", group="mission", label="Missing numbers", status="WARN", detail=" ".join(says))] if says else []


def _limits(spec: RequirementsSpec, w: Work) -> list[Check]:
    c, t, out = spec.constraints, w.totals, []
    for id, label, now, most, unit in (
        ("budget", "Cost", t["usd"], c.max_budget_usd, "$"), ("mass", "Weight", t["grams"], c.max_mass_g, "g"),
        ("footprint", "Size", max(t["long"], t["wide"]), c.max_footprint_mm, "mm"),
    ):  # fmt: skip
        if most:
            say = (lambda v: f"${v:.2f}") if unit == "$" else (lambda v, u=unit: f"{v:.0f} {u}")
            tail = " Without screws, glue and shipping." if unit == "$" else ""
            gap = _without(w, "usd" if unit == "$" else "grams") if unit != "mm" else []
            out.append(Check(id=id, group="mission", label=label, status="FAIL" if now > most * 1.001 else "WARN" if gap else "PASS",
                             detail=f"{say(now)} of the {say(most)} you allow{', and some of it is missing' * bool(gap)}.{tail}",
                             value=round(now, 2), limit=most, unit=unit,
                             requirement={"budget": "max_budget_usd", "mass": "max_mass_g", "footprint": "max_footprint_mm"}[id]))  # fmt: skip
    return out


def material(p: Piece) -> str:
    return {"buy": "bought", "board": "circuit board"}.get(p.make) or STUFF[p.material].name


def _shown(w: Work, wish: Wish) -> Shown:
    t, known = w.thing, w.numbers
    out = Shown(
        new=t.new, drawn=wish.drawn is not None, about=t.about,
        sizes=[ShownSize(id=s.id, label=s.label, value=round(known[s.id], 2), min=s.min, max=s.max, unit=s.unit, whole=s.whole, why=s.why,
                         result=s.result, set=s.id in wish.own, follows=isinstance(s.value, str) and s.id not in wish.own,
                         picked=_picked(wish, s)) for s in t.sizes if not s.hide],
        pieces=[ShownPiece(id=m.piece.id, label=m.piece.label, make=m.piece.make, material=material(m.piece), n=len(m.placed),
                           size=tuple(round(v, 1) for v in m.size), grams=round(grams(m, known), 1), usd=round(usd(m, known), 2),
                           hours=round(used(m) / FLOW / 3600, 2) if m.piece.make == "print" else 0, note=m.piece.note, url=m.piece.url,
                           apart=m.piece.apart) for m in w.made],
        buy=[{"name": b.name, "n": max(0, ceil(_num(b.n, known) - 1e-9)), "why": b.why} for b in t.buy if _num(b.n, known) > 0],
        open=[UNTRIED] * (wish.drawn is not None)
        + [o.model_dump(exclude={"when"}) for o in t.open if o.when is None or _num(o.when, known)], plan=[s.model_dump() for s in t.plan],
        concept=t.concept.model_dump(exclude={"sources"}) if t.concept else None, asks=_asks(w), sources=_sources(w), circuit=_circuit(w), program=_program(w),
        saves=bool(wish.ready) and any(s.tune for s in t.sizes),
        tuned=t.tuned.model_dump() | {"label": t.aim.label, "unit": t.aim.unit, "why": t.aim.why, "most": t.aim.most} if t.tuned and t.aim else None,
    )  # fmt: skip
    return Shown.model_validate(_told(out.model_dump(), w.words))


def _told(x: Any, words: dict[str, float]) -> Any:
    """Every text with its sums worked out."""
    if isinstance(x, str):
        return say(x, words) if "{" in x else x
    if isinstance(x, dict):
        return {k: _told(v, words) for k, v in x.items()}
    return [_told(v, words) for v in x] if isinstance(x, list | tuple) else x


def _picked(wish: Wish, s: Size) -> str:
    """What the usual size was, when the program took another."""
    if wish.drawn or not wish.better or s.id in wish.own or s.id not in wish.better.sizes:
        return ""
    usual = next(x.value for x in thing_of(wish.model_copy(update={"better": None})).sizes if x.id == s.id)
    if usual == s.value:
        return ""
    return (f"Usually {usual:g}{' ' * bool(s.unit)}{s.unit}. " if isinstance(usual, (int, float)) else "") + wish.better.aim.why


def _asks(w: Work) -> list[dict[str, Any]]:
    t = w.thing
    goals = {g.label.lower(): c for what, gs in (("move", t.moves), ("goal", t.goals)) for i, g in enumerate(gs) for c in w.checks if c.id == f"{what}_{i}"}

    def state(a: Any) -> str:
        if a.unmet or (g := goals.get(a.by.lower())) and g.status == "FAIL":
            return "unmet"
        if a.by.lower() in goals or a.by in w.numbers:
            return "met"
        if a.by == "aim":
            return "aim"
        return "open" if a.by == "open" or a.code and not t.program or not (a.by or a.code) else "code" if a.code else "part"

    def how(a: Any) -> str:
        return a.how or (goals[a.by.lower()].detail if a.by.lower() in goals else "")

    return [{"words": a.words.rstrip(" .,;:"), "how": how(a), "state": state(a), "expert": a.expert} for a in t.asks]


def _sources(w: Work) -> list[dict[str, Any]]:
    t = w.thing
    use = [(s.source, s.label) for s in [*t.sizes, *t.goals, *(t.circuit.devices if t.circuit else [])] if s.source]
    use += [(id, "Why it is built like this") for id in (t.concept.sources if t.concept else [])]
    out = []
    for s in t.sources:
        done = proof.get("source", [s.quote, s.url])
        out.append(s.model_dump(exclude={"id"}) | {"uses": list(dict.fromkeys(label for id, label in use if id == s.id)), "found": done[0] if done else ""})
    return out


def _circuit(w: Work) -> dict[str, Any] | None:
    if not (c := w.thing.circuit):
        return None
    from ..library import get

    found, label = look_at(c), {d.id: d.label for d in c.devices}
    devices = []
    for d in c.devices:
        i = get(d.part) if d.part else None
        devices.append({"label": d.label, "value": d.value, "does": d.does, "url": i.url if i and i.url.startswith("https://") else ""})
    wires = [{"id": n.wire.id, "kind": n.kind, "note": n.wire.note, "pins": [f"{label[d.id]}, {p.name}" for d, p in n.pins]} for n in found.nets]
    return {"devices": devices, "wires": wires, "notes": c.notes}


def _program(w: Work) -> dict[str, Any] | None:
    from ..program import board_name

    c, p = w.thing.circuit, w.thing.program
    return {"board": board_name(c), "libs": p.libs, "use": p.use, "lines": p.main.count("\n") + 1} if p and c else None


def _num(v: Any, known: dict[str, float]) -> float:
    from .sums import value

    return value(v, known)


def _made(w: Work) -> list[MadePart]:
    return [MadePart(id=m.piece.id, label=m.piece.label, process=PROCESS[m.piece.make], material=material(m.piece), mass_g=round(grams(m, w.numbers), 1),
                     how=[m.piece.note] if m.piece.note else []) for m in w.made if m.piece.make in PROCESS]  # fmt: skip


# ----------------------------------------------------------------------------------- what to change


def _far(b: VerifiedBuild) -> tuple[int, float]:
    bad = [c for c in b.checks if c.status == "FAIL"]
    return len(bad), sum(0.5 if c.value is None or c.limit is None else abs(c.value - c.limit) / (abs(c.limit) or 100) for c in bad)


def _nice(v: float, whole: bool) -> float:
    return float(round(v)) if whole else float(f"{v:.2g}" if abs(v) < 10 else f"{v:.3g}" if abs(v) < 100 else f"{v / 5:.0f}") * (1 if abs(v) < 100 else 5)


def _steps(s: Size, now: float, up: bool) -> list[float]:
    """Values to try, the nearest first."""
    if s.only:
        some = sorted((v for v in s.only if (v > now) == up), key=lambda v: abs(v - now))
    elif s.whole:
        some = [now + d * (1 if up else -1) for d in (1, 2, 3, 5, 8)]
    else:
        some = [now * f for f in ((1.1, 1.25, 1.5, 2, 3, 5) if up else (0.9, 0.8, 0.65, 0.5, 0.33, 0.2, 0.1))]
    lo, hi = s.min if s.min is not None else 0, s.max if s.max is not None else 1e5
    out = []
    for v in some:
        v = min(max(v if s.only else _nice(v, s.whole), lo), hi)
        if v != now and v not in out:
            out.append(v)
    return out


def _changes(spec: RequirementsSpec, b: VerifiedBuild, limit: int = 4, among: set[str] | None = None) -> list[Relaxation]:
    """Sizes that make it work when only they change. If there is none, up to three that do it together. With `among`, only these."""
    assert spec.object
    tries = TRIES if sum(len(m.mesh[1]) for m in work(spec.object).made) < 1500 else TRIES // 3
    own: dict[str, float] = {}
    said: dict[str, str] = {}
    asked: dict[str, float] = {}  # what the drawing can't have at all
    now = b
    if far := [c for c in b.checks if c.id.startswith("range_")]:
        own = {c.id.removeprefix("range_"): c.limit for c in far if c.limit is not None}
        asked = {c.id.removeprefix("range_"): c.value for c in far if c.value is not None}
        said = {c.id.removeprefix("range_"): f"{c.label}: {c.limit:g} instead of {c.value:g} {c.unit}".strip() for c in far}
        now = judge(_with(spec, own))
        if now.status == "FEASIBLE":
            return [Relaxation(changes={"object": now.spec.object.model_dump(mode="json")}, text=" and ".join(said.values()), build_name=b.name)]
    for _ in range(3):
        if found := _single(now.spec, now, [tries], among=among):
            if own:
                found, limit = found[:1], 1
            break
        if not (better := _single(now.spec, now, [tries], partly=True, among=among)):
            return _allow(b) if among is None else []
        _, s, v, then = min(better, key=lambda x: (_far(x[3])[0], x[0]))
        own[s.id] = v
        said[s.id] = _say(now, s, v, asked.get(s.id))
        now = then
    else:
        return _allow(b) if among is None else []
    out = []
    for _, s, v, then in found[:limit]:
        text = " and ".join((said | {s.id: _say(now, s, v, asked.get(s.id))}).values())
        out.append(Relaxation(changes={"object": _with(spec, own | {s.id: v}).object.model_dump(mode="json")}, text=text, build_name=then.name))
    return out + _allow(b) if among is None else out


def _back(spec: RequirementsSpec, limit: int = 4) -> list[Relaxation]:
    """For what can't be drawn: each size the user set, as near to what they set as it still works. If one isn't enough, all of them."""
    assert spec.object
    own, sizes = spec.object.own, {s.id: s for s in thing_of(spec.object).sizes}

    def works(sizes_: dict[str, float]) -> VerifiedBuild | None:
        try:
            b = judge(spec.model_copy(update={"object": spec.object.model_copy(update={"own": sizes_})}))
        except ValueError:
            return None
        return b if b.status == "FEASIBLE" else None

    def change(b: VerifiedBuild, ids: Iterable[str]) -> Relaxation:
        assert b.spec.object
        text = " and ".join(_say(b, sizes[i], own[i], back=True) for i in ids)
        return Relaxation(changes={"object": b.spec.object.model_dump(mode="json")}, text=text, build_name=b.name)

    out = []
    for i, wanted in own.items():
        if i not in sizes or not (b := works({k: v for k, v in own.items() if k != i})) or not b.thing:
            continue
        fine = next(x.value for x in b.thing.sizes if x.id == i)
        far = wanted
        for _ in range(5):
            v = _nice((fine + far) / 2, sizes[i].whole)
            if sizes[i].only or v in (fine, far):
                break
            if then := works(own | {i: v}):
                b, fine = then, v
            else:
                far = v
        out.append((abs(log(max(fine, 0.01) / max(wanted, 0.01))), change(b, [i])))
    if not out and len(own) > 1 and (b := works({})):
        return [change(b, [i for i in own if i in sizes])]
    return [r for _, r in sorted(out, key=lambda x: x[0])[:limit]]


def _allow(b: VerifiedBuild) -> list[Relaxation]:
    """The limit itself, when nothing else is wrong."""
    bad = [c for c in b.checks if c.status == "FAIL"]
    if (wish := b.spec.object) and wish.drawn and bad and all((c.requirement or "").startswith("ask:") for c in bad):
        gone = {(c.requirement or "")[4:] for c in bad}
        less = wish.model_copy(update={"drawn": wish.drawn.model_copy(update={"asks": [a for a in wish.drawn.asks if a.id not in gone]})})
        text = "Do without " + _and([f"“{a.words}”" for a in wish.drawn.asks if a.id in gone])
        return [Relaxation(changes={"object": less.model_dump(mode="json")}, text=text, build_name=b.name)]
    say = {"max_budget_usd": "Spend up to ${:.2f} on it", "max_mass_g": "Allow {:g} g", "max_footprint_mm": "Allow {:g} mm"}
    if len(bad) != 1 or bad[0].requirement not in say or not bad[0].value:
        return []
    step = 10 ** (floor(log10(bad[0].value)) - 1)
    v = float(f"{ceil(bad[0].value / step) * step:.6g}")
    return [Relaxation(changes={bad[0].requirement: v}, text=say[bad[0].requirement].format(v), build_name=b.name)]


def _say(b: VerifiedBuild, s: Size, v: float, asked: float | None = None, back: bool = False) -> str:
    """A change in words: to `v` from what was `asked` or `b` has, or `back` from `v` to what `b` has."""
    assert b.thing
    now = next(x.value for x in b.thing.sizes if x.id == s.id) if asked is None else asked
    if back:
        now, v = v, now
    if s.whole and (s.min, s.max) == (0, 1):
        return f"{s.label}: {'on' if v else 'off'}"
    unit = f" {s.unit}" if s.unit else ""
    return f"{s.label}: {v:g}{unit} instead of {now:g}{unit}"


def _with(spec: RequirementsSpec, sizes: dict[str, float]) -> RequirementsSpec:
    assert spec.object
    return spec.model_copy(update={"object": spec.object.model_copy(update={"own": spec.object.own | sizes})})


def _single(spec: RequirementsSpec, b: VerifiedBuild, left: list[int], partly: bool = False,
            among: set[str] | None = None) -> list[tuple[float, Size, float, VerifiedBuild]]:  # fmt: skip
    assert spec.object and b.thing
    out, start = [], _far(b)
    now = {x.id: x.value for x in b.thing.sizes}
    for s in [s for s in thing_of(spec.object).sizes if not s.result and not s.hide and (among is None or s.id in among)]:
        for up in (True, False):
            best, last = start, now[s.id]
            for v in _steps(s, now[s.id], up):
                if left[0] <= 0:
                    break
                left[0] -= 1
                try:
                    then = judge(_with(spec, {s.id: v}))
                except ValueError:
                    break
                far = _far(then)
                if then.status == "FEASIBLE" or partly and far[0] < start[0]:
                    for _ in range(3):  # not further than it has to be
                        between = _nice((last + v) / 2, s.whole)
                        if s.only or between in (last, v):
                            break
                        near = judge(_with(spec, {s.id: between}))
                        if near.status == then.status and _far(near)[0] <= far[0]:
                            v, then = between, near
                        else:
                            last = between
                    out.append((abs(log(max(v, 0.01) / max(now[s.id], 0.01))), s, v, then))
                    break
                if far >= best:  # wrong way, or it makes no difference
                    break
                best, last = far, v
    return sorted(out, key=lambda x: x[0])


# ------------------------------------------------------------------------------------------- for the page


def scene(b: VerifiedBuild) -> dict[str, Any]:
    from ..looks import Scene

    assert b.spec.object
    w, sc = work(b.spec.object), Scene()
    lift = _layers(w)
    turns = {r.piece: r for r in w.thing.air.rotors} if w.thing.air else {}
    moves = [{"label": q.label, "loop": q.loop, "unit": q.unit, "far": [round(far, 1) for far, _ in q.shown], "items": {}} for q in w.moves]
    for m in w.made:
        p, v = m.piece, m.mesh[0]
        mid = [(max(q[i] for q in v) + min(q[i] for q in v)) / 2 for i in range(3)]  # drawn around its middle, so that taking it apart moves it the right way
        pen = Pen()
        pen.shapes.append({"k": "tri", "m": paint(p), "v": [round(q[i] - mid[i], 2) for q in v for i in range(3)], "f": [i for t in m.mesh[1] for i in t]})
        for i, (_, (x, y, z, rx, ry, rz)) in enumerate(m.placed):
            turn = rpy(rx, ry, rz)
            at = [c + sum(turn[r][q] * mid[q] for q in range(3)) for r, c in enumerate((x, y, z))]
            label = p.label + (f" {i + 1}" if len(m.placed) > 1 else "")
            way = -1 if i % 2 == 0 else 1  # neighbours turn against each other
            blades = _blades(turns[p.id], w.numbers, m.size, way) if p.id in turns else None
            sc.add(p.id, label, blades or pen, at, euler(turn), key=f"{p.id} {way}" if blades else p.id, src="" if p.make == "buy" else "made")
            if p.id in lift:
                sc.items[-1]["lift"] = lift[p.id]
            for q, out in zip(w.moves, moves, strict=True):
                if (p.id, i) in q.off:
                    out.setdefault("off", []).append(len(sc.items) - 1)
                if (p.id, i) in q.shown[0][1]:
                    out["items"][len(sc.items) - 1] = [_pose(now[p.id, i], mid) for _, now in q.shown]
    sc.view = [0.62, -0.72, 0.5]
    return sc.out() | ({"moves": moves} if moves else {})


def _blades(r: Rotor, known: dict[str, float], size: tuple[float, float, float], way: int) -> Pen | None:
    """A propeller is worked out as the disc it sweeps, and shown as what it is."""
    from ..looks import air

    d, thin = _num(r.d, known), min(range(3), key=lambda i: size[i])
    if thin == 1:
        return None
    pen = air.prop(d, _num(r.pitch, known), round(_num(r.blades, known)), way, "carbon", hub=max(6.0, d * 0.05), hub_h=max(3.0, d * 0.016),
                   wide=d * 0.09, thick=max(1.0, d * 0.006), slots=False)  # fmt: skip
    pen.ext(circle(d), 0.6, "clear", holes=[circle(d - 0.012 * d)])  # how far they reach
    return pen if thin == 2 else Pen().put(pen, (0, 0, 0, 0, 90, 0))


def _pose(p: Place, mid: list[float]) -> list[float]:
    """Where the middle of a piece is, and how it is turned, as a quaternion x, y, z, w."""
    (m, at), t = p, p[0][0][0] + p[0][1][1] + p[0][2][2]
    if t > 0:
        s = 2 * (t + 1) ** 0.5
        q = [(m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, s / 4]
    else:
        i = max(range(3), key=lambda i: m[i][i])
        j, k = (i + 1) % 3, (i + 2) % 3
        s = 2 * max(0.0, 1 + m[i][i] - m[j][j] - m[k][k]) ** 0.5
        q = [0.0, 0.0, 0.0, (m[k][j] - m[j][k]) / s]
        q[i], q[j], q[k] = s / 4, (m[j][i] + m[i][j]) / s, (m[k][i] + m[i][k]) / s
    return [round(a + b, 2) for a, b in zip(on(m, tuple(mid)), at, strict=True)] + [round(v, 5) for v in q]


def _layers(w: Work) -> dict[str, float]:
    """When pieces lie inside another one, taking it apart lifts them out, layer by layer. In mm."""
    if not any(m.piece.inside for m in w.made):
        return {}
    box: dict[str, list[float]] = {}
    for id, _, (v, _) in w.placed:
        now = [min(p[i] for p in v) for i in range(3)] + [max(p[i] for p in v) for i in range(3)]
        old = box.get(id, now)
        box[id] = [min(a, b) for a, b in zip(old[:3], now[:3], strict=True)] + [max(a, b) for a, b in zip(old[3:], now[3:], strict=True)]
    homes = {m.piece.inside for m in w.made}
    level: dict[str, int] = {}
    for id in sorted(box, key=lambda k: (k not in homes, box[k][2] + box[k][5])):
        a = box[id]
        under = [level[k] for k in level if all(box[k][i] < a[i + 3] - 0.1 and a[i] < box[k][i + 3] - 0.1 for i in (0, 1))]
        level[id] = max(under, default=-1) + 1
    step = 0.3 * max(w.totals["long"], w.totals["wide"])
    return {id: round(n * step, 1) for id, n in level.items()}


def paint(p: Piece) -> str:
    if p.look:
        return LOOK[p.look]
    return {"board": "mask_green", "buy": "grey"}.get(p.make) or STUFF[p.material].color


def steps(b: VerifiedBuild) -> list[dict[str, Any]]:
    """Making the pieces, then putting them together."""
    assert b.thing and b.spec.object
    out = []
    for p in b.thing.pieces:
        each = f"{p.n} times. " if p.n > 1 else ""
        size = " × ".join(f"{v:g}" for v in p.size)
        if p.make == "print":
            long = f"about {_hours(p.hours * p.n)}{' in all' if p.n > 1 else ''}"
            out.append((f"Print the {_low(p.label)}", f"{each}{p.material}, {size} mm, {long}. {p.note}", [p.id]))
        elif p.make == "board":
            out.append((f"Have the {_low(p.label)} made", f"{each}{size} mm. {p.note}", [p.id]))
        elif p.make == "buy" and p.usd != 0:  # what costs nothing is the user's own
            out.append((f"Get the {_low(p.label)}", f"{each}{p.note}", [p.id]))
    black = {STUFF["carbon"].name}
    if sawn := [p for p in b.thing.pieces if p.make == "saw"]:
        text = "The saw list is in the files. " + " ".join(f"{p.label}: {p.n} × {max(p.size):g} mm." for p in sawn)
        text += " Take the burr off with a file. Metal shops saw it for you if you bring the list." if {p.material for p in sawn} - black else ""
        text += " Carbon dust is bad for your lungs: saw it wet with a fine blade, and wear a mask." if black & {p.material for p in sawn} else ""
        out.append(("Saw the tubes and bars to length", text + "".join(f" {p.label}: {p.note}" for p in sawn if p.note), [p.id for p in sawn]))
    metal = {STUFF[k].name for k in METAL} | black
    if plates := [p for p in b.thing.pieces if p.make == "cut" and p.material in metal]:
        of = {p.material for p in plates}
        text = "Send the .dxf files to a laser cutter. " if of - black else ""
        text += "Send those of carbon to somebody who mills them. " if of & black else ""
        text += " ".join(f"{p.label}: {p.n} × {p.size[2]:g} mm {p.material.lower()}." for p in plates)
        title = "Have the plates cut" if of & black else "Have the metal plates cut"
        out.append((title, text + "".join(f" {p.label}: {p.note}" for p in plates if p.note), [p.id for p in plates]))
    if cut := [p for p in b.thing.pieces if p.make == "cut" and p.material not in metal]:
        text = "The cutting plan is in the files. " + " ".join(f"{p.label}: {p.n} × {p.size[0]:g} × {p.size[1]:g} mm." for p in cut)
        out.append(("Cut the boards", text + "".join(f" {p.label}: {p.note}" for p in cut if p.note), [p.id for p in cut]))
    w = work(b.spec.object)
    for line in w.thing.steps:
        line = say(line, w.words)
        title, _, text = line.partition(". ")
        out.append((title.rstrip("."), text, [p.id for p in b.thing.pieces if p.label.lower() in line.lower()]))
    return [{"title": t, "text": x.strip(), "parts": ids, "wires": []} for t, x, ids in out]


def _low(label: str) -> str:
    """As it stands inside a sentence. GPS stays GPS, and 5 V stays 5 V."""
    first, _, rest = label.partition(" ")
    return label if any(c.isupper() for c in first[1:]) or len(first) < 2 else f"{first.lower()} {rest}".strip()


def _hours(h: float) -> str:
    return f"{h:.0f} hours" if h >= 2.5 else f"{h * 60:.0f} minutes" if h < 1.4 else f"{h:.1f} hours"
