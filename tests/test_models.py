"""The programs and keys on this computer, with stand-ins for `claude` and `codex` that write down how they were called."""

import json
import os
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

pytest.importorskip("pydantic_ai")
if sys.platform == "win32":
    pytest.skip("the stand-ins are scripts", allow_module_level=True)

from bonkbuild import agents, models
from bonkbuild.cli import main
from bonkbuild.server import Handler

DOOR = {"vehicle_type": "system", "functions": [{"does": "door"}, {"does": "buzzer"}], "rules": [{"when": "door", "then": "buzzer"}]}
FAKE = '''#!{python}
import json, os, sys
a, here = sys.argv[1:], os.path.dirname(os.path.abspath(__file__))
plan = json.load(open(os.path.join(here, "plan.json"), encoding="utf-8"))
if a[:2] in (["auth", "status"], ["login", "status"]): sys.exit(0 if plan["in"] else 1)
if a[:2] == ["features", "list"]: print("\\n".join(f + "  stable  true" for f in plan["features"])); sys.exit()
rules = open(next(x for x in a if x.startswith("model_instructions_file=")).split("=", 1)[1].strip('"'), encoding="utf-8").read() if a[0] == "exec" else ""
n = len(os.listdir(os.path.join(here, "calls")))
json.dump({{"args": a, "text": sys.stdin.read(), "rules": rules, "env": sorted(os.environ), "cwd": os.listdir(".")}}, open(os.path.join(here, "calls", str(n)), "w", encoding="utf-8"))
said = plan["says"][min(n, len(plan["says"]) - 1)]
if plan["limit"]: print("ERROR: You’ve hit your usage limit." if a[0] == "exec" else json.dumps({{"type": "result", "is_error": True, "result": "You’ve hit your usage limit."}})); sys.exit(1)
if a[0] == "exec": open(a[a.index("-o") + 1], "w", encoding="utf-8").write(said)
else: print(json.dumps({{"type": "system"}})); print(json.dumps({{"type": "result", "is_error": False, "result": said}}))
'''


@pytest.fixture
def programs(tmp_path, monkeypatch):
    """Call it to say what the two programs answer; then `.calls()` tells how they were called."""
    (tmp_path / "calls").mkdir()
    for name in ("claude", "codex"):
        (tmp_path / name).write_text(FAKE.format(python=sys.executable), encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    for k in ("BONKBUILD_MODEL", "OLLAMA_BASE_URL", *(c.key for c in models.CHOICES if c.key)):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(models, "OLLAMA", "http://127.0.0.1:9/v1")
    models._codex_features.cache_clear()

    def plan(*says, limit=False, signed_in=True, features=(*models.CODEX_OFF, "hooks")):
        words = [x if isinstance(x, str) else json.dumps(x) for x in says] or [""]
        (tmp_path / "plan.json").write_text(json.dumps({"says": words, "limit": limit, "in": signed_in, "features": features}), encoding="utf-8")

    plan.calls = lambda: [json.loads(p.read_text(encoding="utf-8")) for p in sorted((tmp_path / "calls").iterdir())]
    plan()
    return plan


@pytest.mark.parametrize("name", ["claude-code", "codex"])
def test_a_plan_reads_a_goal_without_tools_or_keys(programs, name, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "billed")
    monkeypatch.setenv("OPENAI_API_KEY", "billed")
    programs(f"```json\n{json.dumps(DOOR)}\n```")
    assert [f.does for f in agents.intake("Beep when the door opens", name).functions] == ["door", "buzzer"]
    (call,) = programs.calls()
    a = call["args"]
    assert "Beep when the door opens" in call["text"] and call["cwd"] == [] and not {"ANTHROPIC_API_KEY", "OPENAI_API_KEY"} & {*call["env"]}
    if name == "codex":
        assert {"--ephemeral", "--ignore-user-config", "--ignore-rules"} <= {*a} and a[a.index("--sandbox") + 1] == "read-only"
        assert {a[i + 1] for i, x in enumerate(a) if x == "--disable"} == {*models.CODEX_OFF} and "vehicle_type" in call["rules"]
    else:
        assert a[a.index("--tools") + 1] == "" and {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= {*a}
        assert "vehicle_type" in a[a.index("--system-prompt") + 1]


@pytest.mark.parametrize("name", ["claude-code:opus", "codex:gpt-6-luna"])
def test_the_second_try_hears_what_was_wrong(programs, name):
    programs(DOOR | {"functions": [{"does": "door"}, {"does": "beep"}]}, DOOR)
    assert [f.does for f in agents.intake("Beep when the door opens", name).functions] == ["door", "buzzer"]
    first, second = programs.calls()
    assert name.partition(":")[2] in first["args"] and "`beep` in functions is not one of the ids" in second["text"] and "Your last answer was" in second["text"]


@pytest.mark.parametrize("name", ["claude-code", "codex"])
def test_a_used_up_plan_says_so(programs, name, capsys):
    programs(limit=True)
    with pytest.raises(RuntimeError, match="hit your usage limit"):
        agents.intake("Beep when the door opens", name)
    assert main(["build", "Beep when the door opens", "--model", name]) == 2
    err = capsys.readouterr().err
    assert "through your own" in err and "usage limit" in err


@pytest.mark.parametrize("name", ["claude-code", "codex"])
def test_a_picture_goes_along(programs, name, tmp_path):
    programs({"form": "soft", "vents": "hex", "because": []})
    (tmp_path / "p.png").write_bytes(b"\x89PNG")
    assert agents.look("", tmp_path / "p.png", name).vents == "hex"
    (call,) = programs.calls()
    assert "-i" in call["args"] if name == "codex" else json.loads(call["text"])["message"]["content"][0]["type"] == "image"


def test_codex_is_left_alone_when_its_shell_cant_be_taken_away(programs):
    programs(DOOR, features=["hooks"])
    with pytest.raises(RuntimeError, match="Update it"):
        agents.intake("Beep when the door opens", "codex")
    assert programs.calls() == []


def test_what_is_ready(programs, monkeypatch, capsys):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret-123")
    lacks = {x["id"]: x["lacks"] for x in models.here()}
    assert lacks["claude-code"] == lacks["codex"] == lacks["deepseek:deepseek-v4-pro"] == "" and "key" in lacks["openai:gpt-6.2-sol"]
    assert "sk-secret" not in str(models.here())
    assert agents.model_name() == "claude-code", "without a key the plan is used"
    programs(signed_in=False)
    assert "codex login" in {x["id"]: x["lacks"] for x in models.here()}["codex"] and agents.model_name() == "deepseek:deepseek-v4-pro"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert agents.model_name() == agents.DEFAULT_MODEL
    monkeypatch.setenv("BONKBUILD_MODEL", "groq:some-model")
    assert agents.model_name() == "groq:some-model"
    assert main(["models"]) == 0 and "* groq:some-model" in capsys.readouterr().out


@pytest.fixture
def post():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def send(**body):
        req = urllib.request.Request(f"http://127.0.0.1:{s.server_port}/api", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    yield send
    s.shutdown()
    s.server_close()


def test_the_page_reads_and_explains(programs, post):
    programs(DOOR, "It beeps while the door is open.", "It beeps 777 times.")
    spec = post(op="read", goal="Beep when the door opens", model="claude-code")["spec"]
    built = post(op="solve", spec=spec)
    this = {"op": "explain", "spec": built["spec"], "key": built["builds"][0]["key"], "model": "claude-code"}
    assert post(**this)["text"] == "It beeps while the door is open."
    assert "isn't in the build" in post(**this)["error"]
    programs(limit=True)
    assert "usage limit" in post(op="read", goal="Beep", model="codex")["error"]
    n = len(programs.calls())
    assert "on the list" in post(op="read", goal="Beep", model="https://evil.example")["error"] and len(programs.calls()) == n


def test_the_page_can_hand_over_a_key(programs, post, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")  # so that monkeypatch puts it back
    assert not post(op="key", model="deepseek:deepseek-v4-pro", key="two words")["ok"] and not post(op="key", model="codex", key="sk-123456789")["ok"]
    r = post(op="key", model="deepseek:deepseek-v4-pro", key=" sk-123456789 ")
    assert {x["id"]: x["lacks"] for x in r["models"]}["deepseek:deepseek-v4-pro"] == "" and "sk-123456789" not in str(r)
    assert os.environ["DEEPSEEK_API_KEY"] == "sk-123456789"
