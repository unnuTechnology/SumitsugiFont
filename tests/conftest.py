from __future__ import annotations

import os
import pathlib
from pathlib import Path

import pytest
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

if os.name == "nt":  # pragma: no cover - test-environment workaround
    # Some Windows sandboxes/filesystems reject os.mkdir(mode=0o700), which is
    # what pytest's tmp_path uses.  Tests do not depend on directory modes.
    _orig_mkdir = pathlib.Path.mkdir

    def _mkdir(self, mode=0o777, parents=False, exist_ok=False):
        return _orig_mkdir(self, 0o777, parents=parents, exist_ok=exist_ok)

    pathlib.Path.mkdir = _mkdir


def build_font(
    path: Path,
    upem: int,
    widths: dict[str, int],
    cmap: dict[int, str],
    fea: str = "",
    *,
    vertical: bool = False,
) -> Path:
    order = [".notdef", *widths]
    fb = FontBuilder(upem, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    glyf = {}
    for name in order:
        pen = TTGlyphPen(None)
        width = upem // 2 if name == ".notdef" else widths[name]
        if name != ".notdef":
            pen.moveTo((0, 0))
            pen.lineTo((0, int(upem * 0.7)))
            pen.lineTo((int(width * 0.8), int(upem * 0.7)))
            pen.lineTo((int(width * 0.8), 0))
            pen.closePath()
        glyf[name] = pen.glyph()
    fb.setupGlyf(glyf)
    fb.setupHorizontalMetrics({name: (upem // 2 if name == ".notdef" else widths[name], 0) for name in order})
    fb.setupHorizontalHeader(ascent=int(upem * 0.88), descent=-int(upem * 0.12))
    if vertical:
        # CJK bases normally carry vertical metrics; Latin donors normally do not.
        fb.setupVerticalMetrics({name: (upem, 0) for name in order})
        fb.setupVerticalHeader()
    fb.setupNameTable({"familyName": "Synthetic", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    if fea:
        addOpenTypeFeaturesFromString(fb.font, fea)
    fb.save(str(path))
    return path


@pytest.fixture()
def base_font(tmp_path: Path) -> Path:
    widths = {
        "uni4E2D": 1000,
        "uni3042": 1000,
        "uniD55C": 1000,
        "uniFF0C": 1000,
        "uni201C": 1000,
        "A": 640,
        "zero": 560,
    }
    cmap = {0x4E2D: "uni4E2D", 0x3042: "uni3042", 0xD55C: "uniD55C", 0xFF0C: "uniFF0C", 0x201C: "uni201C",
            0x41: "A", 0x30: "zero"}
    return build_font(tmp_path / "base.ttf", 1000, widths, cmap, vertical=True)


@pytest.fixture()
def donor_font(tmp_path: Path) -> Path:
    widths = {
        "A": 700,
        "A.spur": 700,
        "B": 650,
        "A_B": 1300,
        "a": 620,
        "b": 610,
        "a_b": 1200,
        "quote.alt": 300,
        "quotedblleft": 400,
        "arrow": 600,
        "ellipsis": 900,
        "zero": 500,
        "one": 480,
        "two": 520,
        "three": 505,
        "four": 515,
        "five": 490,
        "six": 510,
        "seven": 495,
        "eight": 525,
        "nine": 500,
        "zero.tf": 600,
        "one.tf": 600,
        "two.tf": 600,
        "three.tf": 600,
        "four.tf": 600,
        "five.tf": 600,
        "six.tf": 600,
        "seven.tf": 600,
        "eight.tf": 600,
        "nine.tf": 600,
    }
    cmap = {
        0x41: "A",
        0x42: "B",
        0x61: "a",
        0x62: "b",
        0x201C: "quotedblleft",
        0x2192: "arrow",
        0x2026: "ellipsis",
    }
    for i, digit in enumerate(["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]):
        cmap[0x30 + i] = digit
    fea = """
    feature cv10 { sub A by A.spur; } cv10;
    feature ss03 { sub quotedblleft by quote.alt; } ss03;
    feature calt { sub A B by A_B; } calt;
    feature dlig { sub a b by a_b; } dlig;
    feature tnum {
      sub zero by zero.tf; sub one by one.tf; sub two by two.tf;
      sub three by three.tf; sub four by four.tf; sub five by five.tf;
      sub six by six.tf; sub seven by seven.tf; sub eight by eight.tf;
      sub nine by nine.tf;
    } tnum;
    """
    return build_font(tmp_path / "donor.ttf", 2048, widths, cmap, fea)


TEST_CONFIG = """
schema_version = 2

[project]
id = "synthetic"
name = "Synthetic Fused"
license = "OFL-1.1"
description = "Synthetic test fusion"

[output]
dir = "dist"
hinting = "none"

[family]
name = "Test Fused"
postscript_prefix = "TestFused"
version = "1.000"
weights = ["Regular"]
vendor_id = "TEST"
designer = "tests"

[family.names.en_US]
family = "Test Fused"

[family.names.zh_CN]
family = "测试合成"

[[sources]]
id = "cjk"
role = "base"
repo = "example/base"
asset = "base.ttf"
archive = "raw"
member = "base.ttf"

[[sources]]
id = "latin"
role = "donor"
repo = "example/donor"
asset = "donor.ttf"
archive = "raw"
member = "donor.ttf"

[merge]
donor_ranges = ["U+0000-00FF", "U+2000-206F", "U+2190-21FF"]

[freeze.latin]
tags = ["cv10", "ss03", "calt", "dlig"]
single = "bake"
contextual = "promote"
promote_as = "rlig"
drop = ["ss01"]

[ui]
tnum = true
tnum_exclude = ["U+002D"]

[verify]
required_chars = ["A", "0", "中", "あ", "한", "…"]
min_glyphs = 10
max_size_mb = 50
"""


@pytest.fixture()
def config_file(tmp_path: Path) -> Path:
    path = tmp_path / "test.toml"
    path.write_text(TEST_CONFIG, encoding="utf-8")
    return path
