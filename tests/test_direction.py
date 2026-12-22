"""Design direction: words and pictures in, a small set of decisions out."""

import pytest

pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")
from PIL import ImageDraw  # noqa: E402

from bonkbuild.design import direction as D  # noqa: E402


def test_words_decide_and_say_why():
    d = D.from_words("faceted, black with orange, hex vents")
    assert (d.form, d.vents) == ("faceted", "hex")
    assert d.because


def test_a_picture_gives_its_colours(tmp_path):
    img = Image.new("RGB", (300, 200), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle((60, 50, 240, 150), fill=(20, 24, 30))
    draw.rectangle((100, 90, 140, 110), fill=(250, 100, 10))
    img.save(tmp_path / "ref.png")
    d = D.from_picture(tmp_path / "ref.png")
    body, accent = (tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) for c in (d.body, d.accent))
    assert max(body) < 60
    assert accent[0] > 200 and accent[2] < 80


def test_a_logo_becomes_outlines(tmp_path):
    img = Image.new("RGB", (200, 200), "white")
    ImageDraw.Draw(img).ellipse((20, 20, 180, 180), outline="black", width=30)
    img.save(tmp_path / "logo.png")
    loops = D.trace(tmp_path / "logo.png")
    assert len(loops) == 2  # outside and hole
    assert all(-0.5 <= v <= 0.5 for loop in loops for p in loop for v in p)
