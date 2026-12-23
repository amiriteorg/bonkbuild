"""The cells of a spreadsheet, without another package."""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def rows(data: bytes) -> dict[str, list[dict[str, str]]]:
    """{sheet: [{column letter: text}]}"""
    z = zipfile.ZipFile(io.BytesIO(data))
    if sum(i.file_size for i in z.infolist()) > 200_000_000:
        raise ValueError("this spreadsheet is too big")

    def xml(name: str) -> ElementTree.Element:
        raw = z.read(name)
        if b"<!DOCTYPE" in raw[:2000]:
            raise ValueError("not a plain spreadsheet")
        return ElementTree.fromstring(raw)

    words = ["".join(t.text or "" for t in si.iter(f"{M}t")) for si in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
    names = [s.get("name", "") for s in xml("xl/workbook.xml").iter(f"{M}sheet")]
    out = {}
    for i, name in enumerate(names, 1):
        table = []
        for r in xml(f"xl/worksheets/sheet{i}.xml").iter(f"{M}row"):
            line = {}
            for c in r.iter(f"{M}c"):
                v = c.find(f"{M}v")
                if v is not None and v.text is not None:
                    line[re.sub(r"\d", "", c.get("r", ""))] = words[int(v.text)] if c.get("t") == "s" else v.text
            table.append(line)
        out[name] = table
    return out
