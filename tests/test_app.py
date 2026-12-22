import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from bonkbuild.api import handle, handle_json
from bonkbuild.cli import main
from bonkbuild.server import Handler

from .conftest import GOALS


def test_solve_then_files():
    r = handle({"op": "solve", "goal": GOALS["rover"]})
    f = handle({"op": "files", "spec": r["spec"], "key": r["builds"][0]["key"]})["files"]
    assert {"report.md", "bom.csv", "wiring.svg", "robot.urdf", "robot.mjcf.xml", "pins.h", "verified_build.json"} <= f.keys()
    assert json.loads(f["verified_build.json"])["name"] == r["builds"][0]["name"]


@pytest.mark.parametrize("bad", ["", "[]", "{}", '{"op":"solve","goal":" "}', '{"op":"solve","spec":{"vehicle_type":"boat"}}', '{"op":"files","spec":{"vehicle_type":"rover"},"key":["x"]}'])
def test_bad_requests_answer_politely(bad):
    r = json.loads(handle_json(bad))
    assert r["ok"] is False and r["error"]


@pytest.fixture(scope="module")
def url():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()
    s.server_close()


def post(url, body, **headers):
    req = urllib.request.Request(f"{url}/api", json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def test_server(url):
    assert post(url, {"op": "solve", "goal": GOALS["arm"]})["builds"][0]["status"] == "FEASIBLE"
    for headers in ({"Host": "evil.example"}, {"Content-Type": "text/plain"}):
        with pytest.raises(urllib.error.HTTPError, match="403"):
            post(url, {"op": "solve", "goal": "arm"}, **headers)


def test_cli(tmp_path, capsys):
    assert main(["build", GOALS["rover"], "-o", str(tmp_path / "out")]) == 0
    assert "This can be built" in capsys.readouterr().out
    assert (tmp_path / "out" / "pins.h").exists()
    assert main(["build", GOALS["spec"]]) == 1, "exit code says it isn't feasible"
    assert "Raise the budget" in capsys.readouterr().out
    assert main(["build", "drone", "--without", "nonsense"]) == 2
    assert main(["parts", "list"]) == 0
