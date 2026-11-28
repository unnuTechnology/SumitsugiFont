"""Font loading, normalisation, subsetting and saving."""

from __future__ import annotations

import os
from pathlib import Path

from fontTools import subset
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.ttLib.tables import ttProgram

from .errors import FontError


def load_font(path: Path) -> TTFont:
    try:
        font = TTFont(str(path), lazy=False, recalcBBoxes=False, recalcTimestamp=False)
    except Exception as exc:  # fontTools raises a zoo of exceptions
        raise FontError(f"cannot read font {path}: {exc}") from exc
    if "CFF " in font or "CFF2" in font:
        font = cff_to_ttf(font)
    if font.sfntVersion != "\x00\x01\x00\x00":
        raise FontError(f"{path} is not a TrueType-flavoured font (sfntVersion={font.sfntVersion!r})")
    if "glyf" not in font:
        raise FontError(f"{path} has no glyf table; convert it to TTF first")
    return font


def cff_to_ttf(font: TTFont) -> TTFont:
    """Convert cubic (CFF) outlines to quadratic TrueType outlines.

    Experimental, but enough for static CJK/Latin text fonts.  Curves are
    approximated with ``max_err = 1.0`` font unit, which is below the precision
    of most hinting/rendering pipelines.
    """

    glyph_set = font.getGlyphSet()
    order = font.getGlyphOrder()
    glyf = newTable("glyf")
    glyf.glyphOrder = order
    glyf.glyphs = {}
    for name in order:
        pen = TTGlyphPen(glyph_set)  # ty: ignore[invalid-argument-type]
        glyph = _draw_quadratic(glyph_set, name, pen)
        glyph.recalcBounds(glyf)
        glyf.glyphs[name] = glyph
    font["glyf"] = glyf
    font["loca"] = newTable("loca")
    for tag in ("CFF ", "CFF2", "VORG"):
        if tag in font:
            del font[tag]
    font.sfntVersion = "\x00\x01\x00\x00"
    if "maxp" in font:
        maxp = font["maxp"]
        maxp.tableVersion = 0x00010000
        # maxp.recalc() only fills TrueType outline stats; the bytecode fields
        # must exist before compile() and are all zero for converted CFF fonts.
        maxp.maxZones = 1
        maxp.maxTwilightPoints = 0
        maxp.maxStorage = 0
        maxp.maxFunctionDefs = 0
        maxp.maxInstructionDefs = 0
        maxp.maxStackElements = 0
        maxp.maxSizeOfInstructions = 0
        maxp.recalc(font)
    if "post" in font:
        font["post"].formatType = 3.0
    return font


def _draw_quadratic(glyph_set, name, pen):
    glyph_set[name].draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=True))
    return pen.glyph()


def scale_to_upem(font: TTFont, upem: int) -> TTFont:
    if font["head"].unitsPerEm == upem:
        return font
    scale_upem(font, upem)
    return font


def strip_hints(font: TTFont) -> None:
    """Remove bytecode and hint-only tables so ttfautohint sees clean outlines."""

    if "glyf" in font:
        for glyph in font["glyf"].glyphs.values():
            glyph.program = ttProgram.Program()
            glyph.program.fromBytecode(b"")
    for tag in ("fpgm", "prep", "cvt ", "hdmx", "VDMX", "LTSH", "gasp"):
        if tag in font:
            del font[tag]


def subset_font(font: TTFont, unicodes: set[int], *, keep_hints: bool) -> TTFont:
    options = subset.Options()
    options.layout_features = ["*"]
    options.layout_scripts = ["*"]
    options.name_IDs = list(range(26))
    options.name_languages = ["*"]  # ty: ignore[invalid-assignment]
    options.name_legacy = True
    options.notdef_outline = True
    options.recommended_glyphs = True
    options.glyph_names = True
    options.legacy_kern = True
    options.hinting = keep_hints
    options.recalc_bounds = True
    options.recalc_timestamp = False
    options.prune_unicode_ranges = False
    options.drop_tables = [t for t in options.drop_tables if t != "DSIG"] + ["DSIG"]
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=unicodes)
    try:
        subsetter.subset(font)
    except Exception as exc:
        raise FontError(f"subsetting failed: {exc}") from exc
    return font


def cmap_codepoints(font: TTFont) -> set[int]:
    return set(font.getBestCmap() or {})


def save_font(font: TTFont, path: Path, source_date_epoch: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    epoch = source_date_epoch if source_date_epoch is not None else int(os.environ.get("SOURCE_DATE_EPOCH", "0") or 0)
    if epoch:
        for tag in ("head",):
            if tag in font:
                font[tag].created = epoch
                font[tag].modified = epoch
    font.recalcBBoxes = False
    font.save(str(path), reorderTables=True)
    return path


def font_upem(font: TTFont) -> int:
    return int(font["head"].unitsPerEm)
