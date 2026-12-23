"""Which language models are there on this computer, and how to call them.

    claude-code          your own Claude Code, with the account it is signed in to       claude-code:opus picks a model
    codex                your own Codex, with the account it is signed in to             codex:gpt-6-luna picks a model
    deepseek:...         an API key in DEEPSEEK_API_KEY; the same for anthropic, openai, google and openrouter
    ollama:...           a model that runs on this computer

For the first two we start the program you installed and read what it prints. Bonkbuild never asks for that login, never
reads it and never passes it on. A goal or a shop page may hold anything, so the model gets no tools: it can only write text.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from .doing import running

WAIT = 1500  # seconds for one answer. A whole drawing can take more than 10 minutes


@dataclass(frozen=True)
class Choice:
    id: str
    label: str
    to: str  # who gets to read what we send
    key: str = ""  # the environment variable with the API key
    program: str = ""
    login: str = ""  # what to run when it isn't signed in
    needs: str = "openai"  # the package Pydantic AI calls it with


CHOICES = [
    Choice("claude-code", "Claude, with your plan", "Anthropic, through your own Claude Code", program="claude", login="claude auth login"),
    Choice("codex", "ChatGPT, with your plan", "OpenAI, through your own Codex", program="codex", login="codex login"),
    Choice("deepseek:deepseek-v4-pro", "DeepSeek, with a key", "DeepSeek", key="DEEPSEEK_API_KEY"),
    Choice("anthropic:claude-sonnet-5-5", "Claude, with a key", "Anthropic", key="ANTHROPIC_API_KEY", needs="anthropic"),
    Choice("openai:gpt-6.2-sol", "OpenAI, with a key", "OpenAI", key="OPENAI_API_KEY"),
    Choice("google:gemini-3.8-flash", "Gemini, with a key", "Google", key="GOOGLE_API_KEY", needs="google.genai"),
    Choice("openrouter:deepseek/deepseek-v4-pro", "OpenRouter, with a key", "OpenRouter", key="OPENROUTER_API_KEY"),
]
PROGRAMS = {c.id: c for c in CHOICES if c.program}
WEB = "+web"  # after a name: it may search and read the web, and still do nothing else
OLLAMA = "http://127.0.0.1:11434/v1"
# An API key in the environment would win over the plan you are signed in with, and be billed.
KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY")
# What Codex could otherwise do on this computer. Without a shell and without these it can only answer.
CODEX_OFF = ("shell_tool", "unified_exec", "view_image", "multi_agent", "multi_agent_v2", "apps", "plugins")


def _env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in KEYS}


def _run(args: Sequence[str], text: str = "", wait: float = 20, cwd: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(args), input=text, capture_output=True, encoding="utf-8", errors="replace", timeout=wait, env=_env(), cwd=cwd)


# ----------------------------------------------------------------------- what is there


def _signed_in(c: Choice) -> str:
    """Empty when it can be used, otherwise what to do about it."""
    path = shutil.which(c.program)
    if not path:
        return f"The program `{c.program}` isn't on this computer."
    try:
        r = _run([path, "auth", "status"] if c.program == "claude" else [path, "login", "status"])
    except (OSError, subprocess.TimeoutExpired):
        return f"The program `{c.program}` doesn't answer."
    return "" if r.returncode == 0 else f"Not signed in. Run `{c.login}` in a terminal."


def _state(c: Choice) -> str:
    if c.program:
        return _signed_in(c)
    try:
        there = find_spec(c.needs)
    except ModuleNotFoundError:
        there = None
    if not there:
        return "Needs a package that isn't installed: pip install 'bonkbuild[agents]'"
    return "" if os.environ.get(c.key) else "Needs an API key."


def _ollama() -> list[str]:
    url = os.environ.get("OLLAMA_BASE_URL", OLLAMA).rstrip("/").removesuffix("/v1")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=1) as r:
            return [str(m["name"]) for m in json.load(r)["models"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def here() -> list[dict[str, Any]]:
    """Every choice, and for each what is still missing. Says that a key is set, never what it is."""
    with ThreadPoolExecutor() as pool:
        local, states = pool.submit(_ollama), list(pool.map(_state, CHOICES))
    out = [{"id": c.id, "label": c.label, "to": c.to, "key": c.key, "lacks": s, "web": online(c.id) is not None} for c, s in zip(CHOICES, states, strict=True)]
    out += [{"id": f"ollama:{n}", "label": f"{n}, on this computer", "to": "", "key": "", "lacks": ""} for n in local.result()]
    named = os.environ.get("BONKBUILD_MODEL")
    if named and named not in {x["id"] for x in out}:
        out.insert(0, {"id": named, "label": named, "to": named.partition(":")[0], "key": "", "lacks": ""})
    if not find_spec("pydantic_ai"):
        out = [x | {"key": "", "lacks": "Needs a package that isn't installed: pip install 'bonkbuild[agents]'"} for x in out]
    return out


def default(fallback: str) -> str:
    """BONKBUILD_MODEL, or `fallback` when its key is set, or else the first one that is ready here."""
    if named := os.environ.get("BONKBUILD_MODEL"):
        return named
    if os.environ.get("ANTHROPIC_API_KEY"):
        return fallback
    return next((x["id"] for x in here() if not x["lacks"]), fallback)


def remember(id: str, key: str) -> None:
    """Keeps an API key in this program's memory until it stops. It is never written to a file."""
    c = next((c for c in CHOICES if c.id == id and c.key), None)
    if c is None:
        raise ValueError("That one doesn't take a key.")
    if not re.fullmatch(r"[\x21-\x7e]{8,400}", key):
        raise ValueError("That doesn't look like an API key.")
    os.environ[c.key] = key


# ------------------------------------------------------------------------- asking them


def is_program(name: Any) -> bool:
    return isinstance(name, str) and name.removesuffix(WEB).partition(":")[0] in PROGRAMS


def known(name: str) -> bool:
    """For the page, which may only name what we offered it."""
    return name == os.environ.get("BONKBUILD_MODEL") or name in {c.id for c in CHOICES} or name.startswith("ollama:")


def reader(name: str) -> str:
    """Who reads what is sent to this model, in words."""
    if c := next((c for c in CHOICES if c.id == name or (c.program and is_program(name) and name.startswith(c.id))), None):
        return c.to
    return "a model on this computer" if name.startswith("ollama:") else name


def connect(name: Any) -> Any:
    """What Pydantic AI should use for this name."""
    if isinstance(name, str) and name.startswith("ollama:"):
        os.environ.setdefault("OLLAMA_BASE_URL", OLLAMA)
    if not is_program(name):
        return name
    from pydantic_ai.messages import BinaryContent, ModelResponse, RetryPromptPart, TextPart, UserPromptPart
    from pydantic_ai.models.function import FunctionModel

    program, _, model = name.removesuffix(WEB).partition(":")
    if name.endswith(WEB):
        model += WEB
    ask = {"claude-code": _claude, "codex": _codex}[program]

    def reply(messages: list[Any], info: Any) -> ModelResponse:
        words, pictures = [], []
        for part in (p for m in messages for p in m.parts):
            if isinstance(part, UserPromptPart):
                for x in [part.content] if isinstance(part.content, str) else part.content:
                    pictures.append((x.data, x.media_type)) if isinstance(x, BinaryContent) else words.append(str(x))
            elif isinstance(part, TextPart):
                words.append(f"Your last answer was:\n{part.content}")
            elif isinstance(part, RetryPromptPart):
                words.append(part.model_response())
        return ModelResponse(parts=[TextPart(ask("\n\n".join(words), info.instructions or "", pictures, model))])

    return FunctionModel(reply, model_name=name)


def online(name: Any) -> str | None:
    """The same model with web search, when it can search. Only Claude Code can, with your plan."""
    from .agents import model_name

    name = name or model_name()
    return f"{name}{WEB}" if isinstance(name, str) and name.partition(":")[0] == "claude-code" else None


def _find(id: str) -> str:
    c = PROGRAMS[id]
    if path := shutil.which(c.program):
        return path
    raise RuntimeError(f"{c.label}: the program `{c.program}` isn't on this computer.")


def _ask(args: list[str], text: str, cwd: str, who: str) -> subprocess.CompletedProcess[str]:
    pipe = subprocess.PIPE
    with subprocess.Popen(args, stdin=pipe, stdout=pipe, stderr=pipe, encoding="utf-8", errors="replace", env=_env(), cwd=cwd) as p, running(p):
        try:
            out, err = p.communicate(text, WAIT)
        except subprocess.TimeoutExpired as e:
            p.kill()
            raise RuntimeError(f"{who} gave no answer in {WAIT // 60} minutes.") from e
    return subprocess.CompletedProcess(args, p.returncode, out, err)


def _claude(text: str, rules: str, pictures: list[tuple[bytes, str]], model: str) -> str:
    content = [{"type": "image", "source": {"type": "base64", "media_type": kind, "data": base64.b64encode(data).decode()}} for data, kind in pictures]
    line = json.dumps({"type": "user", "message": {"role": "user", "content": [*content, {"type": "text", "text": text}]}})
    tools = ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch"] if model.endswith(WEB) else ["--tools", ""]
    args = [_find("claude-code"), "-p", "--model", model.removesuffix(WEB) or "sonnet", *tools, "--safe-mode", "--strict-mcp-config",
        "--no-session-persistence", "--system-prompt", rules, "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    with tempfile.TemporaryDirectory() as empty:
        r = _ask(args, line + "\n", empty, "Claude Code")
    for out in reversed(r.stdout.splitlines()):
        try:
            end = json.loads(out)
        except ValueError:
            continue
        if isinstance(end, dict) and end.get("type") == "result":
            said = str(end.get("result") or "")
            if end.get("is_error") or not said:
                raise RuntimeError(f"Claude Code says: {said or end.get('subtype')}")
            return said
    raise RuntimeError(f"Claude Code says: {_last(r.stderr or r.stdout)}")


@cache
def _codex_features(path: str) -> frozenset[str]:
    return frozenset(line.split()[0] for line in _run([path, "features", "list"]).stdout.splitlines() if line.strip())


def _codex(text: str, rules: str, pictures: list[tuple[bytes, str]], model: str) -> str:
    path = _find("codex")
    has = _codex_features(path)
    if "shell_tool" not in has:  # then we couldn't take its shell away
        raise RuntimeError("This version of Codex can't be used here. Update it and try again.")
    with tempfile.TemporaryDirectory() as t:
        own, empty, answer = Path(t), Path(t) / "empty", Path(t) / "answer.txt"
        empty.mkdir()
        (own / "rules.md").write_text(rules or "Answer the user.", encoding="utf-8")
        args = [path, "exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--sandbox", "read-only", "--color", "never",
            "-C", str(empty), "-o", str(answer), "-c", 'web_search="disabled"', "-c", "agents.enabled=false", "-c", "skills.include_instructions=false",
            "-c", f"model_instructions_file={json.dumps(str(own / 'rules.md'))}",
            *(x for f in CODEX_OFF if f in has for x in ("--disable", f)), *(("-m", model) if model else ())]
        for i, (data, kind) in enumerate(pictures):
            file = own / f"picture{i}.{kind.partition('/')[2]}"
            file.write_bytes(data)
            args += ["-i", str(file)]
        r = _ask([*args, "-"], text, str(empty), "Codex")
        said = answer.read_text(encoding="utf-8").strip() if answer.is_file() else ""
    if r.returncode or not said:
        raise RuntimeError(f"Codex says: {_last(r.stderr + r.stdout)}")
    return said


def why(e: Exception) -> str:
    """What a provider answered, without the wrapping around it."""
    body = getattr(e, "body", None)
    inner = body.get("error", body) if isinstance(body, dict) else body
    said = inner.get("message") if isinstance(inner, dict) else inner
    return f"{str(said)[:300]} ({getattr(e, 'status_code', 'no answer')})" if said else str(e)[:400]


def _last(text: str) -> str:
    """The last thing a program complained about, without its colors."""
    lines = [x.strip() for x in re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines() if x.strip()]
    errors = [x.partition(":")[2].strip() for x in lines if x.lower().startswith("error:")]
    return (errors or lines or ["nothing"])[-1][:300]
