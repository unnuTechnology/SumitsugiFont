from __future__ import annotations

from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont

from fontmgever.fontio import cmap_codepoints, load_font, strip_hints, subset_font


def _cff_font(path: Path) -> Path:
    fb = FontBuilder(1000, isTTF=False)
    order = [".notdef", "A"]
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({0x41: "A"})
    charstrings = {}
    for name in order:
        pen = T2CharStringPen(600 if name == "A" else 500, None)
        pen.moveTo((0, 0))
        pen.lineTo((0, 700))
        pen.lineTo((500, 700))
        pen.lineTo((500, 0))
        pen.closePath()
        charstrings[name] = pen.getCharString()
    fb.setupCFF("TestCFF", {}, charstrings, {})
    fb.setupHorizontalMetrics({name: (600 if name == "A" else 500, 0) for name in order})
    fb.setupHorizontalHeader(ascent=880, descent=-120)
    fb.setupNameTable({"familyName": "CFF Test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.save(str(path))
    return path


def test_cff_is_converted_to_quadratic(tmp_path: Path):
    src = _cff_font(tmp_path / "cff.otf")
    font = load_font(src)
    assert "CFF " not in font
    assert "glyf" in font
    assert font.sfntVersion == "\x00\x01\x00\x00"
    assert font["glyf"]["A"].numberOfContours == 1


def test_subset_keeps_layout_and_drops_others(tmp_path: Path):
    src = _cff_font(tmp_path / "cff.otf")
    font = load_font(src)
    strip_hints(font)
    subset_font(font, {0x41}, keep_hints=False)
    assert cmap_codepoints(font) == {0x41}
    saved = tmp_path / "subset.ttf"
    font.save(str(saved))
    assert TTFont(str(saved)).getBestCmap() == {0x41: "A"}


def test_cff_conversion_can_be_saved(tmp_path: Path):
    src = _cff_font(tmp_path / "cff.otf")
    font = load_font(src)
    out = tmp_path / "converted.ttf"
    font.save(str(out))
    saved = TTFont(str(out))
    assert saved.sfntVersion == "\x00\x01\x00\x00"
    assert saved.getBestCmap() == {0x41: "A"}
