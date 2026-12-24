"""The four jobs a language model does here: read a goal, explain a result, read a datasheet, read a picture.

None of them can put a number into a build. The first fills a schema the solver judges, the second is thrown away if
it writes a number the build doesn't contain, the third must quote its source for every value, the fourth picks from a
short list of design choices.

There is no agent for simulation files, boards or firmware. Pins and inertia have to be exact, so code writes them.

Which model does them: see models.py. `bonkbuild models` lists what is ready on this computer.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from . import doing, models
from .db import default_db
from .schemas import SPEC_MODELS, Constraints, RequirementsSpec, Rule, VerifiedBuild

DEFAULT_MODEL = "anthropic:claude-sonnet-5-5"
PROMPTS = Path(__file__).with_name("prompts")


class Unusable(RuntimeError):
    """The model answered, but never with something we can use."""


def model_name() -> str:
    return models.default(DEFAULT_MODEL)


def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def _agent(name: str, output: Any, model: Any, extra: str = "", retries: int = 2):
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
    try:
        from pydantic_ai import Agent, NativeOutput, PromptedOutput
    except ImportError as e:
        raise RuntimeError("The language model parts need: pip install 'bonkbuild[agents]'") from e
    model = model or model_name()
    if output is not str and (model.startswith("ollama:") if isinstance(model, str) else getattr(model, "system", "") == "ollama"):
        output = NativeOutput(output)  # small models slip on a big form. This way Ollama only lets them write what fits it
    elif output is not str and models.is_program(model):
        output = PromptedOutput(output)  # they print text, so the form goes into the instructions
    return Agent(models.connect(model), output_type=output, instructions=prompt(name) + extra, retries=retries, name=name)


# --------------------------------------------------------------------------- the page

OPS = {"models", "key", "read", "change", "explain", "look", "doing", "stop"}


def handle(req: dict[str, Any]) -> dict[str, Any]:
    """What the local server adds to api.handle(): the page can choose who reads a goal and who explains a build."""
    op, name = req["op"], str(req.get("model", ""))
    if op == "key":
        models.remember(name, str(req.get("key", "")).strip())
    if op in ("models", "key"):
        return {"models": models.here()}
    id = str(req.get("id", ""))[:40]
    if op == "stop":
        doing.stop(id)
    if op in ("doing", "stop"):
        return doing.look(id)
    if not models.known(name):
        raise ValueError("Choose one of the models on the list.")
    from .api import MAX_GOAL

    try:
        if op == "read":
            goal = str(req.get("goal", "")).strip()
            if not goal:
                raise ValueError("Say what the machine should do.")
            with doing.job(id):
                doing.say("Reading your goal")
                return {"spec": intake(goal[:MAX_GOAL], name).model_dump(mode="json")}
        if op == "change":
            words = str(req.get("words", "")).strip()
            if not words:
                raise ValueError("Say what should be different.")
            with doing.job(id):
                goal, spec = str(req.get("goal", ""))[:MAX_GOAL], RequirementsSpec.model_validate(req["spec"])
                return {"spec": change(goal, words[:MAX_GOAL], spec, name).model_dump(mode="json")}
        if op == "look":
            from .library.find import shown
            from .library.scout import scout

            words = str(req.get("q", "")).strip()[:200]
            return {"items": [shown(i) for i in scout([words], name)] if words else []}
        from .solver import rebuild

        db = default_db()
        text = audit(rebuild(RequirementsSpec.model_validate(req["spec"]), list(req["key"]), db), name)
    except RuntimeError as e:
        raise RuntimeError(models.why(e)) from e
    if text is None:
        raise RuntimeError("It wrote a number that isn't in the build, so we threw its text away. Try again.")
    return {"text": text}


# ------------------------------------------------------------------------- 1. intake


_SCALES = (1, 1000, 0.001, 10, 0.1, 100, 0.01, 60, 1 / 60, 1440, 10080, 43200, 0.5, 5, 0.05, 453.6, 0.4536, 25.4, 2.54)  # units, and the middle of a lid
_POWER = r"batter|cell|plug|socket|outlet|\busb|adapter|mains|wall|solar|\bsun|portable|cordless|wireless"


def mend(spec: RequirementsSpec, goal: str) -> RequirementsSpec:
    """Takes out what nobody asked for: amounts that aren't in the goal, and what only the user can know. Units may change, numbers may not appear."""
    from .functions import DOES
    from .intake import WORDS, _beyond, parse_goal
    from .vehicles.system import rule_ok

    low, plain = goal.lower(), parse_goal(goal)
    said = [float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", low)]
    said += [float(n) for w, n in WORDS.items() if w != "a" and re.search(rf"\b{w}\b", low)]
    known = {v for x in (plain.constraints.model_dump(), *(f.needs for f in plain.functions)) for v in x.values() if isinstance(v, (int, float))}

    def heard(v: Any) -> bool:
        return not isinstance(v, (int, float)) or isinstance(v, bool) or v in known or any(abs(v - s * k) <= 0.01 * abs(v) for s in said for k in _SCALES)

    s = spec.model_copy(deep=True)
    sure = _beyond(f" {low} ")  # not what the plain reader only takes for something new
    s.beyond, s.unread = s.beyond or (sure[0] if sure else None), []
    s.constraints = Constraints(**{k: v for k, v in s.constraints.model_dump(exclude_defaults=True).items() if heard(v)})
    if s.vehicle_type == "object":
        return _object(s, plain)
    s.object = None
    if s.vehicle_type != "system":
        return s
    # what else a constraint can say is about flying and driving
    s.constraints = Constraints(**{k: getattr(s.constraints, k) for k in ("max_budget_usd", "max_footprint_mm", "max_mass_g", "min_flight_time_min")})
    if s.constraints.min_flight_time_min is None:  # models take the name literally and leave it out for what doesn't fly
        s.constraints.min_flight_time_min = plain.constraints.min_flight_time_min
    s.own_parts = []
    for f in s.functions:
        f.qty = f.qty if f.qty == 1 or heard(f.qty) else next((x.qty for x in plain.functions if x.does == f.does), 1)
        f.needs = {k: v for k, v in f.needs.items() if f.does in DOES and k in DOES[f.does].needs and heard(v)}
    for r in s.rules:
        r.also = [a for a in r.also if not (a.when == r.when == "clock")]
    have = {f.does for f in s.functions}
    s.rules = [r for r in s.rules if r.then not in have or r.then not in DOES or not rule_ok(s, r) or r.when not in have]  # the others may only need a word
    if s.power != plain.power and not re.search(_POWER, low):
        s.power = "any"
    if s.report_every_min and not heard(s.report_every_min):
        s.report_every_min = plain.report_every_min
    return s


def _object(s: RequirementsSpec, plain: RequirementsSpec) -> RequirementsSpec:
    """A ready thing with sizes it really has, or none, and then it gets drawn."""
    from .things.ready import all_ready

    s.beyond, s.functions, s.rules, s.missing, s.own_parts, s.mission_tags = None, [], [], [], [], []
    s.constraints = Constraints(**{k: getattr(s.constraints, k) for k in ("max_budget_usd", "max_footprint_mm", "max_mass_g")})
    r = all_ready().get(s.object.ready or "") if s.object else None
    if not r:
        s.object = None
        return s
    can = {z.id for z in r.thing.sizes if not z.result}
    s.object = s.object.model_copy(update={"drawn": None, "own": {k: v for k, v in s.object.own.items() if k in can}})
    if plain.object and plain.object.ready == s.object.ready:  # what the plain reader found with its unit is right
        s.object.own = s.object.own | plain.object.own
    return s


def _lost(spec: RequirementsSpec, plain: RequirementsSpec) -> list[Rule]:
    """Rules the keyword reader found and the model dropped, though what they are about is still there."""
    have, does = {r.then for r in spec.rules}, {f.does for f in spec.functions}
    return [r for r in plain.rules if r.then not in have and r.then in does and (r.when in does or r.when in ("clock", "every"))]


def _against(spec: RequirementsSpec) -> list[tuple[Rule, Rule]]:
    """Pairs of rules that move or run one thing both above and below a limit. A warning may have two reasons, a window can't."""
    acts = ("push", "servo", "valve", "pump", "heater", "fan", "lock", "spin", "step")
    return [(a, b) for i, a in enumerate(spec.rules) for b in spec.rules[i + 1 :]
        if a.then == b.then and a.then in acts and a.when == b.when and {a.is_, b.is_} == {"above", "below"} and not (a.also or b.also)]


WORN = re.compile(r"\b(wrist|wear\w*|worn|pocket|necklace|glove|helmet|insole|earring|headband|on my (?:arm|leg|finger|chest|belt|jacket))\b", re.I)


def problems(spec: RequirementsSpec, plain: RequirementsSpec, goal: str = "") -> list[str]:
    """What a second try can put right: ids that don't exist, and things called missing that we have."""
    from .functions import DOES, found, label
    from .intake import NOT_YET
    from .vehicles.system import rule_ok

    if spec.vehicle_type != "system":
        return []
    if m := WORN.search(goal):  # a system is a box on a shelf with modules in it
        return [f"It says \"{m[0]}\", so its shape and size matter. That makes it an `object`, not a `system`. Leave `functions` and `rules` empty."]
    out = []
    for f in spec.functions:
        if f.does not in DOES:
            near = found(f.does.replace("_", " ")) or [k for k, d in DOES.items() if f.does in d.label.lower()]
            out.append(f"`{f.does}` in functions is not one of the ids." + (f" You may mean {' or '.join(f'`{k}`' for k in near[:3])}." if near else ""))
    out += [f"The rule {r.when} -> {r.then}: {why}." for r in spec.rules if (why := rule_ok(spec, r))]
    out += [f"Two rules run {a.then}: {a.when} {a.is_} {a.value:g} and {b.is_} {b.value:g}. It goes back by itself when its rule stops being true, so keep "
        "only the rule that says when it starts." for a, b in _against(spec) if a.value is not None and b.value is not None]
    have = {f.does for f in spec.functions}
    for m in spec.missing:
        if any(re.search(rx, m.lower()) for rx in NOT_YET.values()) or m in NOT_YET:
            continue
        if len(m) > 40:
            out.append(f"`{m}` in missing is a sentence. Give the short name of a thing, or leave it out.")
        elif known := [k for k in found(m.lower()) if k not in have]:
            out.append(f"`{m}` isn't missing, there is an id for it: {', '.join(f'`{k}` ({label(spec, k)})' for k in known)}.")
    out += [f"You left out the rule {r.model_dump_json(by_alias=True, exclude_defaults=True)}. Put it in `rules`, corrected if it misreads the goal."
        for r in _lost(spec, plain)]
    return out


def _settle(spec: RequirementsSpec, plain: RequirementsSpec) -> RequirementsSpec:
    """After the last try: what still has no id is told to the user as missing, rules that can't work are left out, and lost ones come back."""
    from .functions import DOES, found
    from .intake import NOT_YET
    from .vehicles.system import rule_ok

    s = spec.model_copy(deep=True)
    odd = [f.does.replace("own:", "").replace("_", " ") for f in s.functions if f.does not in DOES]
    s.functions = [f for f in s.functions if f.does in DOES]
    s.rules = [r for r in s.rules if not rule_ok(s, r)]
    s.rules += [r for r in _lost(s, plain) if not rule_ok(s, r)]
    first = {(r.when, r.is_, r.then) for r in plain.rules}
    for a, b in _against(s):
        drop = a if (b.when, b.is_, b.then) in first else b
        s.rules = [r for r in s.rules if r is not drop]
    s.missing = [m for m in s.missing if len(m) <= 40 and (m in NOT_YET or not {*found(m.lower())} & {f.does for f in s.functions})]
    s.missing += [o[0].upper() + o[1:] for o in odd if o]
    return s


def intake(goal: str, model: Any = None) -> RequirementsSpec:
    from .functions import catalogue
    from .intake import parse_goal

    c, amount = catalogue(), lambda d: "".join(f", needs.{n['id']} in {n['unit'] or 'pieces'} ({n['label'][0].lower() + n['label'][1:]})" for n in d["needs"])
    ids = "\n".join(f"- `{d['id']}`: {d['label']}" + (f", rules compare {d['unit'] or 'a number'}" if d["usual"] is not None else "") + amount(d)
        for d in c["does"] + c["timers"])
    from .things.ready import all_ready

    things = "\n".join(
        f"- `{r.id}`: {r.thing.name}. {r.thing.about} Sizes: "
        + ", ".join(f"{z.id} ({z.label}{f', {z.unit}' if z.unit else ''})" for z in r.thing.sizes if not z.result)
        for r in all_ready().values()
    )
    agent = _agent("intake", RequirementsSpec, model, f"\n\nWhat a system can do. Use these ids only:\n{ids}\n\nReady things for `object.ready`:\n{things}\n")

    from pydantic_ai import ModelRetry, RunContext

    plain = parse_goal(goal)

    @agent.output_validator
    def check(ctx: RunContext[None], spec: RequirementsSpec) -> RequirementsSpec:
        spec = mend(spec, goal)
        if (bad := problems(spec, plain, goal)) and ctx.retry < ctx.max_retries:
            raise ModelRetry("Correct this and answer again:\n" + "\n".join(f"- {b}" for b in bad))
        return _settle(spec, plain) if spec.vehicle_type == "system" else spec

    draft = plain.model_dump_json(exclude_defaults=True, by_alias=True)
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    try:
        spec = agent.run_sync(f"The goal:\n{goal}\n\nWhat a simple keyword reader made of it:\n{draft}").output
    except UnexpectedModelBehavior as e:
        raise Unusable(str(e)) from e
    from .intake import _beyond

    if spec.vehicle_type != "object" and (_beyond(f" {goal.lower()} ") or spec.vehicle_type == "system" and not spec.functions):
        # nothing we have ready is or does it, so it is drawn new, with parts that are looked for
        spec = _object(spec.model_copy(update={"vehicle_type": "object"}), plain)
    if spec.vehicle_type == "object" and not spec.object:
        from .invent import draw
        from .things.model import Wish

        spec.object = draw(goal, plain.object.model_copy(update={"ready": None, "own": {}}) if plain.object else Wish(), model, spec)
        from .things.tune import tune

        doing.say("Looking for better sizes")
        spec = tune(spec, say=doing.say)
    return spec


def change(goal: str, words: str, spec: RequirementsSpec, model: Any = None) -> RequirementsSpec:
    """A thing that is there already, with what the user wants different. A new limit for its price, weight or size counts from now on."""
    from .intake import parse_goal
    from .invent import change as redraw
    from .things.tune import tune

    if not spec.object:
        raise ValueError("Only things that are printed, sawn or new can be changed like this. Change the goal instead.")
    now = {k: v for k in ("max_budget_usd", "max_footprint_mm", "max_mass_g") if (v := getattr(parse_goal(words).constraints, k)) is not None}
    spec = spec.model_copy(update={"assumptions_made": [], "constraints": spec.constraints.model_copy(update=now)})
    spec.object = redraw(goal, words, spec.object, model, spec)
    doing.say("Looking for better sizes")
    return tune(spec, say=doing.say)


# ------------------------------------------------------------------------ 2. auditor

_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")


def _numbers(text: str) -> set[str]:
    out = set()
    for n in _NUMBER.findall(text):
        n = n.replace(",", "")
        out.add(n.rstrip("0").rstrip(".") if "." in n else n)
    return out


def invented_numbers(text: str, source: str) -> list[str]:
    """Numbers in `text` that never occur in `source`. List markers don't count."""
    text = re.sub(r"(?m)^\s*\d+[.)]\s", "", text)
    return sorted(_numbers(text) - _numbers(re.sub(r"(?<=\d)(?=[A-Za-z])|(?<=[A-Za-z_])(?=\d)", " ", source)))


def audit(build: VerifiedBuild, model: Any = None) -> str | None:
    """A plain-language explanation, or None if the model couldn't stick to the build's numbers."""
    all_of_it = build.model_dump(mode="json", by_alias=True, exclude={"solids", "spec"})
    asked = build.spec.model_dump(mode="json", by_alias=True, exclude_defaults=True)  # a lamp has no thrust, so its limit isn't mentioned
    watch = [f"{c.label}: {c.detail}" for c in build.checks if c.status == "WARN"]
    data = json.dumps({"warnings": watch, "spec": asked} | all_of_it, ensure_ascii=False)
    text = _agent("auditor", str, model).run_sync(data).output
    return None if invented_numbers(text, data) else text


# --------------------------------------------------------------------- 3. maintainer


class Fact(BaseModel):
    field: str
    value: float | str | bool | list[float] | list[int] | list[str]
    quote: str = Field(description="exact text from the source")


class ExtractedPart(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_]{3,60}$")
    category: str
    name: str
    manufacturer: str
    facts: list[Fact]
    missing_fields: list[str] = []


def extract(text: str, model: Any = None) -> ExtractedPart:
    fields = "\n".join(f"- {c}: {', '.join(m.model_fields) or 'none'}" for c, m in SPEC_MODELS.items())
    return _agent("maintainer", ExtractedPart, model, f"\n\nCategories and their `specs` fields:\n{fields}\n").run_sync(text).output


# ----------------------------------------------------------------------- 4. designer


class Look(BaseModel):
    form: Literal["soft", "crisp", "faceted"]
    vents: Literal["slots", "hex", "round", "none"]
    because: list[str] = Field(max_length=2)


def look(words: str, picture: Path | None = None, model: Any = None) -> Look:
    """Form language from words and a reference picture. Colours are measured in design/direction.py, not guessed here."""
    agent, ask = _agent("designer", Look, model), [words.strip() or "No words were given. Go by the picture."]
    if picture:
        import mimetypes

        from pydantic_ai import BinaryContent

        kind = mimetypes.guess_type(picture.name)[0] or ""
        if kind not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
            raise ValueError(f"{picture.name}: use a PNG, JPEG, WebP or GIF")
        ask.append(BinaryContent(data=picture.read_bytes(), media_type=kind))
    return agent.run_sync(ask).output
