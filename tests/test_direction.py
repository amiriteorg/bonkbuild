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


def test_a_one_color_thing_still_gets_an_accent_you_can_see(tmp_path):
    img = Image.new("RGB", (600, 400), "#1f2f57")
    ImageDraw.Draw(img).rectangle((60, 60, 260, 340), fill="#f07a1a")
    img.save(tmp_path / "ref.png")
    d = D.from_picture(tmp_path / "ref.png")
    body, accent = (tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) for c in (d.body, d.accent))
    assert sum(abs(a - b) for a, b in zip(body, accent, strict=True)) > 90, (d.body, d.accent)
    assert accent[2] > accent[0], f"{d.accent} is where orange blurs into navy, not a color of the picture"
    Image.new("RGB", (60, 60), "white").save(tmp_path / "blank.png")
    assert D.from_picture(tmp_path / "blank.png").accent != D.from_picture(tmp_path / "blank.png").body


def test_reading_everything_together(tmp_path):
    Image.new("RGB", (60, 60), "#205fc8").save(tmp_path / "ref.png")
    d = D.read("crisp", tmp_path / "ref.png")
    assert d.form == "crisp" and not any("not read" in x for x in d.because), "words already gave the shape"
    assert any("not read" in x for x in D.read("", tmp_path / "ref.png").because)


def test_a_model_may_only_pick_from_the_list(tmp_path):
    models = pytest.importorskip("pydantic_ai.models.function")
    from pydantic_ai import BinaryContent
    from pydantic_ai.messages import ModelResponse, ToolCallPart

    seen = []

    def reply(messages, info):
        seen.append(messages)
        form = "gothic" if len(seen) == 1 else "faceted"
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"form": form, "vents": "hex", "because": ["Flat planes meet at angles."]})])

    Image.new("RGB", (60, 60), "#205fc8").save(tmp_path / "ref.png")
    d = D.read("round vents", tmp_path / "ref.png", llm=True, model=models.FunctionModel(reply))
    assert len(seen) == 2, "a word that isn't on the list goes back to the model"
    assert any(isinstance(c, BinaryContent) for c in seen[0][0].parts[-1].content), "the picture itself is sent"
    assert (d.form, d.vents) == ("faceted", "round"), "words win over the picture"
