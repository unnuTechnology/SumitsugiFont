"""Merge the two prepared fonts and normalise cross-font tables."""

from __future__ import annotations

import logging
from pathlib import Path

from fontTools.merge import Merger, Options
from fontTools.ttLib import TTFont

from .config import Config, MetricsCfg
from .errors import FontError
from .fontio import save_font

LOG = logging.getLogger(__name__)

# Vertical layout tables are optional; CJK bases usually carry them, Latin
# donors usually do not.  fontTools' merger asserts on ``vhea`` when only one
# input has the table, so incomplete sets are dropped before merging.
_VERTICAL_TABLES = {"vhea", "vmtx", "vorg"}


def _table_tags(path: Path) -> set[str]:
    with TTFont(str(path), lazy=True) as font:
        return set(font.keys())


def merge_files(base: Path, donor: Path, out: Path, drop_tables: tuple[str, ...] = ("DSIG",)) -> TTFont:
    present = [_table_tags(base), _table_tags(donor)]
    all_tags = set().union(*present)
    vertical_tags = {tag for tag in all_tags if tag.strip().lower() in _VERTICAL_TABLES}
    incomplete = [tag for tag in vertical_tags if not all(tag in tags for tags in present)]

    # fontTools' merger normalises some table keys to upper case internally, so
    # every drop tag is registered in both spellings.
    tables: list[str] = []
    for tag in (*drop_tables, *incomplete):
        for spelling in (tag, tag.upper(), tag.lower()):
            if spelling not in tables:
                tables.append(spelling)
    if incomplete:
        LOG.info("dropping vertical tables %s: not present in every source", ", ".join(sorted(incomplete)))

    options = Options()
    options.drop_tables = tables
    try:
        font = Merger(options=options).merge([str(base), str(donor)])
    except Exception as exc:
        raise FontError(f"merging {base.name} + {donor.name} failed: {exc}") from exc
    if len(font.getGlyphOrder()) > 0xFFFF:
        raise FontError(
            f"merged font from {base.name} + {donor.name} has {len(font.getGlyphOrder())} glyphs, "
            "above the 65535 limit of standard TrueType; use a smaller per-region CJK base "
            "(e.g. Google Fonts Noto Sans SC) or drop codepoints via merge.drop_base_ranges"
        )
    save_font(font, out)
    return font


def _glyph_extents(font: TTFont) -> tuple[int, int]:
    y_max = 0
    y_min = 0
    glyf = font["glyf"]
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours == 0:
            continue
        y_max = max(y_max, glyph.yMax)
        y_min = min(y_min, glyph.yMin)
    return y_max, y_min


def apply_vertical_metrics(font: TTFont, cfg: Config) -> None:
    upem = font["head"].unitsPerEm
    y_max, y_min = _glyph_extents(font)
    metrics: MetricsCfg = cfg.metrics

    ascender = metrics.ascender if metrics.ascender is not None else int(upem * 0.88)
    descender = metrics.descender if metrics.descender is not None else -int(upem * 0.12)
    line_gap = metrics.line_gap if metrics.line_gap is not None else 0
    typo_asc = metrics.typo_ascender if metrics.typo_ascender is not None else ascender
    typo_desc = metrics.typo_descender if metrics.typo_descender is not None else descender
    typo_gap = metrics.typo_line_gap if metrics.typo_line_gap is not None else line_gap
    win_asc = metrics.win_ascent if metrics.win_ascent is not None else max(y_max, ascender)
    win_desc = metrics.win_descent if metrics.win_descent is not None else max(-y_min, -descender)

    hhea = font["hhea"]
    hhea.ascent = ascender
    hhea.descent = descender
    hhea.lineGap = line_gap

    os2 = font["OS/2"]
    os2.sTypoAscender = typo_asc
    os2.sTypoDescender = typo_desc
    os2.sTypoLineGap = typo_gap
    os2.usWinAscent = win_asc
    os2.usWinDescent = win_desc
    os2.xAvgCharWidth = _average_width(font)

    font["head"].yMax = max(y_max, win_asc)
    font["head"].yMin = min(y_min, -win_desc)


def _average_width(font: TTFont) -> int:
    hmtx = font["hmtx"]
    widths = [width for width, _lsb in hmtx.metrics.values() if width > 0]
    if not widths:
        return 0
    return round(sum(widths) / len(widths))
