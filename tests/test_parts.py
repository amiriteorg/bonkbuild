import re

import pytest
import yaml

from bonkbuild.db import default_dir, load_dir
from bonkbuild.maintain_part import plain, quoted


def test_every_part_loads_and_names_its_sources(db):
    assert len(db) >= 58
    for p in db.parts.values():
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.price_checked), p.id
        assert any("price_usd" in s.fields for s in p.sources) or "price_usd" in p.assumed or p.price_usd is None, p.id
        backed = {f for s in p.sources for f in s.fields} | {k.removeprefix("specs.") for k in p.assumed} | set(p.missing_fields)
        assert "mass_g" in backed or p.mass_g is None, f"{p.id} has a mass nobody vouches for"


def test_broken_files_are_refused(tmp_path):
    src = yaml.safe_load((default_dir() / "prop" / "gemfan_1811_3b.yaml").read_text(encoding="utf-8"))
    folder = tmp_path / "prop"
    folder.mkdir()
    for change, message in [({"mass": 3}, "mass"), ({"category": "wheel"}, "unknown category"), ({"specs": {"blades": 3}}, "diameter_mm")]:
        (folder / "gemfan_1811_3b.yaml").write_text(yaml.safe_dump(src | change), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            load_dir(tmp_path)


def test_quotes_match_whole_numbers_only():
    page = plain("<body><b>Price</b> $14.95 <span>Weight:</span>0.6 g, 163 × 149 mm</body>")
    assert quoted("$14.95", page) and quoted("0.6g", page) and quoted("163x149 mm", page)
    assert not quoted("4.95", page) and not quoted("$14.9", page) and not quoted("63 × 149", page)
    assert quoted("Price ... 0.6 g", page) and not quoted("Price ... 0.7 g", page) and not quoted("...", page)
