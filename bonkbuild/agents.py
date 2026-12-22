"""The four jobs a language model does here: read a goal, explain a result, read a datasheet, read a picture.

None of them can put a number into a build. The first fills a schema the solver judges, the second is thrown away if
it writes a number the build doesn't contain, the third must quote its source for every value, the fourth picks from a
short list of design choices.

There is no agent for simulation files, boards or firmware. Pins and inertia have to be exact, so code writes them.

    BONKBUILD_MODEL=anthropic:claude-sonnet-5-5   (default)
    BONKBUILD_MODEL=openai:...  google-gla:...  ollama:...   anything Pydantic AI knows
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from .schemas import SPEC_MODELS, RequirementsSpec, VerifiedBuild

DEFAULT_MODEL = "anthropic:claude-sonnet-5-5"
PROMPTS = Path(__file__).with_name("prompts")


def model_name() -> str:
    return os.environ.get("BONKBUILD_MODEL", DEFAULT_MODEL)


def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def _agent(name: str, output: Any, model: Any, extra: str = ""):
    try:
        from pydantic_ai import Agent
    except ImportError as e:
        raise RuntimeError("The language model parts need: pip install 'bonkbuild[agents]'") from e
    return Agent(model or model_name(), output_type=output, instructions=prompt(name) + extra, retries=2, name=name)


# ------------------------------------------------------------------------- 1. intake


def intake(goal: str, model: Any = None) -> RequirementsSpec:
    from .functions import catalogue

    c, amount = catalogue(), lambda d: "".join(f", needs.{n['id']} in {n['unit'] or 'pieces'}" for n in d["needs"])
    ids = "\n".join(f"- `{d['id']}`: {d['label']}" + (f", rules compare {d['unit'] or 'a number'}" if d["usual"] is not None else "") + amount(d)
        for d in c["does"] + c["timers"])
    return _agent("intake", RequirementsSpec, model, f"\n\nWhat a system can do. Use these ids only:\n{ids}\n").run_sync(goal).output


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
    data = build.model_dump_json(exclude={"solids"})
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
