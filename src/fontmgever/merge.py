"""Merge the two prepared fonts and normalise cross-font tables."""

from __future__ import annotations

import logging
from dataclasses import dataclass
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

# Source Han / Noto CJK carry a head bounding box roughly 1.45 em tall while
# their typographic line box is 1.0 em.  Adobe apps use the head box for line
# spacing, so the unmodified bbox looks like enormous leading.  Dream Han CJK
# fixes this by clamping head.yMax/yMin to the hhea ascent/descent.
_CJK_OVERSIZED_HEAD_RATIO = 1.2

# Normal/Mono get a little breathing room beyond the Latin ink box; UI only
# needs to stop clipping, so it uses the exact box.
_LATIN_LETTER_MARGIN_RATIO = 0.02


@dataclass(frozen=True)
class CjkLineBox:
    """Original win metrics of a CJK base with an oversized head bbox."""

    win_ascent: int
    win_descent: int


def detect_oversized_cjk_head(font: TTFont) -> CjkLineBox | None:
    """Return the base's win metrics when its head box is Source-Han-like.

    The test is metric-based rather than name-based: the font must cover CJK
    and its head bbox must be at least 20% taller than one em.  Latin-only
    fonts and CJK fonts with a normal bbox are left untouched.
    """

    cmap = font.getBestCmap() or {}
    if not any(cp in cmap for cp in (0x4E2D, 0x3042, 0xD55C)):
        return None
    head = font["head"]
    upem = int(head.unitsPerEm)
    height = int(head.yMax) - int(head.yMin)
    if height <= int(upem * _CJK_OVERSIZED_HEAD_RATIO):
        return None
    os2 = font["OS/2"]
    hhea = font["hhea"]
    win_ascent = max(int(os2.usWinAscent), int(hhea.ascent))
    win_descent = max(int(os2.usWinDescent), -int(hhea.descent))
    return CjkLineBox(win_ascent=win_ascent, win_descent=win_descent)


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


def _latin_letter_extents(font: TTFont) -> tuple[int, int] | None:
    """Vertical ink extents of A-Z/a-z in the final (post-variant) cmap."""

    cmap = font.getBestCmap() or {}
    glyf = font["glyf"]
    y_min: int | None = None
    y_max: int | None = None
    for codepoint in (*range(0x41, 0x5B), *range(0x61, 0x7B)):
        name = cmap.get(codepoint)
        if name is None:
            continue
        glyph = glyf[name]
        glyph.recalcBounds(glyf)
        if glyph.numberOfContours == 0:
            continue
        y_min = glyph.yMin if y_min is None else min(y_min, glyph.yMin)
        y_max = glyph.yMax if y_max is None else max(y_max, glyph.yMax)
    if y_min is None or y_max is None:
        return None
    return int(y_min), int(y_max)


def ensure_minimum_line_height(font: TTFont, variant: str) -> None:
    """Keep hhea/typo leading from clipping normal Latin letters.

    UI may be tight, but its line box still has to contain A-Z/a-z.  Default
    and Mono add a small margin so descenders are not flush with the edge.
    """

    extents = _latin_letter_extents(font)
    if extents is None:
        return
    y_min, y_max = extents
    upem = int(font["head"].unitsPerEm)
    margin = 0 if variant in {"ui", "ui-mono"} else max(1, round(upem * _LATIN_LETTER_MARGIN_RATIO))
    required = y_max - y_min + margin

    hhea = font["hhea"]
    current = int(hhea.ascent) - int(hhea.descent) + int(hhea.lineGap)
    if current >= required:
        return
    delta = required - current
    hhea.lineGap = int(hhea.lineGap) + delta
    font["OS/2"].sTypoLineGap = int(font["OS/2"].sTypoLineGap) + delta
    LOG.info(
        "raising line gap by %d to fit Latin letters (%d -> %d, variant %s)",
        delta,
        current,
        required,
        variant,
    )


def apply_vertical_metrics(font: TTFont, cfg: Config, cjk_line_box: CjkLineBox | None = None) -> None:
    upem = font["head"].unitsPerEm
    y_max, y_min = _glyph_extents(font)
    metrics: MetricsCfg = cfg.metrics

    ascender = metrics.ascender if metrics.ascender is not None else int(upem * 0.88)
    descender = metrics.descender if metrics.descender is not None else -int(upem * 0.12)
    line_gap = metrics.line_gap if metrics.line_gap is not None else 0
    typo_asc = metrics.typo_ascender if metrics.typo_ascender is not None else ascender
    typo_desc = metrics.typo_descender if metrics.typo_descender is not None else descender
    typo_gap = metrics.typo_line_gap if metrics.typo_line_gap is not None else line_gap
    if metrics.win_ascent is not None:
        win_asc = metrics.win_ascent
    elif cjk_line_box is not None:
        # Keep the base's designed win box instead of growing it to outlier
        # glyphs such as the tall symbols in Source Han.
        win_asc = max(ascender, cjk_line_box.win_ascent)
    else:
        win_asc = max(y_max, ascender)
    if metrics.win_descent is not None:
        win_desc = metrics.win_descent
    elif cjk_line_box is not None:
        win_desc = max(-descender, cjk_line_box.win_descent)
    else:
        win_desc = max(-y_min, -descender)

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

    if cjk_line_box is not None:
        # Dream Han CJK's line-height fix: Adobe derives leading from head's
        # bbox, so clamp it to the typographic ascent/descent rather than the
        # outlier glyph extents.
        LOG.info(
            "clamping oversized CJK head bbox %d..%d to %d..%d (win %d/%d)",
            int(font["head"].yMax),
            int(font["head"].yMin),
            ascender,
            descender,
            win_asc,
            win_desc,
        )
        font["head"].yMax = ascender
        font["head"].yMin = descender
    else:
        font["head"].yMax = max(y_max, win_asc)
        font["head"].yMin = min(y_min, -win_desc)


def _average_width(font: TTFont) -> int:
    hmtx = font["hmtx"]
    widths = [width for width, _lsb in hmtx.metrics.values() if width > 0]
    if not widths:
        return 0
    return round(sum(widths) / len(widths))
