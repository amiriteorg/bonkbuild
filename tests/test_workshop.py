"""The design stage behind the page: a design from upload to signature, over HTTP."""

import base64
import io
import json
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer

import pytest

pytest.importorskip("build123d")
from PIL import Image  # noqa: E402

from bonkbuild import workshop  # noqa: E402
from bonkbuild.design import firmware, kicad, sitl, slicer  # noqa: E402
from bonkbuild.server import Handler  # noqa: E402


@pytest.fixture
def post(monkeypatch, tmp_path):
    for m in (kicad, slicer, sitl, firmware):
        monkeypatch.setattr(m, "find", lambda: None)
    monkeypatch.setattr(workshop, "OUT", tmp_path / "designs")
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def send(op, **body):
        req = urllib.request.Request(f"{send.url}/api", json.dumps({"op": op, **body}).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    send.url = f"http://127.0.0.1:{s.server_port}"
    yield send
    s.shutdown()
    s.server_close()


def _picture(color):
    buf = io.BytesIO()
    Image.new("RGB", (60, 60), color).save(buf, "PNG")
    return {"name": "../../look.PNG", "data": base64.b64encode(buf.getvalue()).decode()}


def _finish(post, job):
    for _ in range(600):
        r = post("progress", job=job)
        if r["done"] or r["failed"]:
            return r
        time.sleep(0.1)
    raise AssertionError("never finished")


def _get(post, path):
    with urllib.request.urlopen(f"{post.url}/designs/{path}") as r:
        return r.read()


def test_a_design_from_upload_to_files(post, solved, tmp_path):
    b = solved("swarm")[0]
    this = {"spec": b.spec.model_dump(mode="json"), "key": b.key}
    w = post("workshop", **this)
    assert w["covers"] and "KiCad" in w["missing"]

    job = post("design", **this, look="faceted, hex vents", image=_picture("#205fc8"))["job"]
    busy = post("design", **this)
    assert not busy["ok"] and "still running" in busy["error"]
    r = _finish(post, job)
    assert r["done"], r["failed"]
    assert r["state"] == "designed" and r["colors"]["board"] == "Blue" and {"canopy", "Canopy"} & {x for i in r["model"]["items"] for x in (i["part"], i["label"])}
    assert (tmp_path / "designs" / job / "qa.json").exists() and not list(tmp_path.glob("look*"))

    z = zipfile.ZipFile(io.BytesIO(_get(post, f"{job}.zip")))
    assert {f"{job}/QA.md", f"{job}/print/canopy.step", f"{job}/model/machine.step"} <= set(z.namelist())
    assert _get(post, f"{job}/print/canopy.step").startswith(b"ISO-10303")
    (tmp_path / "designs" / job / "local.h").write_text("password", encoding="utf-8")
    for bad in (f"{job}/local.h", f"{job}/../{job}/qa.json", f"{job}/%2e%2e/{job}/qa.json", job, "nothing.zip"):
        with pytest.raises(urllib.error.HTTPError, match="404"):
            _get(post, bad)

    assert "can't sign" in post("sign", job=job, by="Ada")["error"]
    assert "who" in post("measure", job=job, test="short", value="5000", by="")["error"]
    r = post("measure", job=job, test="short", value="5", by="Ada")
    assert r["state"] == "failed" and r["bench"][0]["result"] == "fail"


def test_what_it_refuses(post, solved):
    arm = solved("arm")[0]
    this = {"spec": arm.spec.model_dump(mode="json"), "key": arm.key}
    assert post("workshop", **this)["covers"] is False
    r = _finish(post, post("design", **this)["job"])
    assert "nothing to design" in r["failed"].lower()
    assert "PNG" in post("design", **this, image={"name": "x.svg", "data": ""})["error"]
    assert not post("design", **this, image={"name": "x.png", "data": "????"})["ok"]
    assert _finish(post, post("design", **this)["job"])["failed"], "an earlier refusal must not leave the workshop locked"
    assert "restarted" in post("progress", job="gone")["error"]
