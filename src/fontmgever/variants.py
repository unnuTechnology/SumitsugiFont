"""Style variants applied to the merged font.

The template distinguishes two axes:

* ``output.hinting`` — Unhinted / Hinted (ttfautohint) output.
* ``combo.variants`` — Default / UI / Mono / UI+Mono typographic treatments.

Only the second axis lives here.  Variants are pure post-merge transforms: they
change metrics, outlines and spacing, never GSUB/GPOS feature freezing.
"""

from __future__ import annotations

from dataclasses import replace

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from .config import STYLE_VARIANTS, ComboCfg, Config, FamilyCfg
from .ranges import RangeSet, parse_range


def variant_label(variant_id: str) -> str:
    return STYLE_VARIANTS[variant_id][2]


def resolve_family(cfg: Config, combo: ComboCfg, variant_id: str) -> FamilyCfg:
    """Return a FamilyCfg with the combo/variant names baked in."""

    family_suffix = STYLE_VARIANTS[variant_id][0]
    postscript_suffix = STYLE_VARIANTS[variant_id][1]
    names = {
        locale: {**values, "family": f"{values['family']}{family_suffix}"}
        for locale, values in combo.names.items()
    }
    return replace(
        cfg.family,
        name=f"{combo.name}{family_suffix}",
        postscript_prefix=f"{combo.postscript_prefix}{postscript_suffix}",
        names=names,
    )


def mono_advance(font: TTFont, cfg: Config, ranges: RangeSet) -> int:
    """Return the target advance for non-CJK glyphs in the Mono variant."""

    upem = int(font["head"].unitsPerEm)
    cmap = font.getBestCmap() or {}
    low, _high = parse_range(cfg.mono.cjk_reference)
    reference = cmap.get(low)
    cjk_advance = font["hmtx"].metrics[reference][0] if reference is not None else upem
    target = round(cjk_advance * cfg.mono.ratio)
    if target <= 0:
        raise ValueError("mono target advance resolved to 0")
    return target


def _glyph_names(font: TTFont, ranges: RangeSet) -> list[str]:
    cmap = font.getBestCmap() or {}
    names: list[str] = []
    seen: set[str] = set()
    for codepoint in sorted(ranges.filter(set(cmap))):
        name = cmap[codepoint]
        if name not in seen:
            seen.add(name)
            names.append(name)
    return names


def _flatten(font: TTFont, name: str):
    """Return a simple glyph for *name*, decomposing composite components."""

    glyf = font["glyf"]
    glyph = glyf[name]
    if not glyph.isComposite():
        glyph.expand(glyf)
        return glyph
    glyph_set = font.getGlyphSet()
    recording = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(recording)
    pen = TTGlyphPen(None)
    recording.replay(pen)
    flattened = pen.glyph()
    flattened.recalcBounds(glyf)
    return flattened


def _translate(font: TTFont, name: str, dx: int) -> None:
    glyph = _flatten(font, name)
    if glyph.numberOfContours:
        glyph.coordinates.translate((dx, 0))
        glyph.coordinates.toInt()
        glyph.recalcBounds(font["glyf"])
    font["glyf"].glyphs[name] = glyph


def _scale_x(font: TTFont, name: str, scale: float) -> None:
    glyph = _flatten(font, name)
    if glyph.numberOfContours:
        glyph.coordinates.transform((scale, 0, 0, 1, 0, 0))
        glyph.coordinates.toInt()
        glyph.recalcBounds(font["glyf"])
    font["glyf"].glyphs[name] = glyph


def _update_advance_width_max(font: TTFont) -> None:
    widths = [advance for advance, _lsb in font["hmtx"].metrics.values()]
    font["hhea"].advanceWidthMax = max(widths, default=0)


def apply_ui_variant(font: TTFont, cfg: Config) -> None:
    """Trim quote side bearings and tighten line spacing (Sarasa UI style)."""

    glyphs = font["glyf"]
    hmtx = font["hmtx"]
    names = _glyph_names(font, cfg.ui.quote_ranges)
    for name in names:
        advance, _lsb = hmtx.metrics[name]
        glyph = glyphs[name]
        glyph.recalcBounds(glyphs)
        width = glyph.xMax - glyph.xMin
        margin = min(cfg.ui.quote_margin, max(0, (advance - width) // 2))
        if margin <= 0:
            continue
        _translate(font, name, -margin)
        glyph = glyphs[name]
        hmtx.metrics[name] = (advance - 2 * margin, int(glyph.xMin))
    if cfg.ui.quote_margin:
        _update_advance_width_max(font)

    delta = int(cfg.ui.line_gap)
    if delta:
        font["hhea"].lineGap = int(font["hhea"].lineGap) + delta
        font["OS/2"].sTypoLineGap = int(font["OS/2"].sTypoLineGap) + delta


def apply_mono_variant(font: TTFont, cfg: Config) -> None:
    """Force every glyph in the mono ranges to ``ratio * CJK advance``."""

    ranges = cfg.mono.ranges if cfg.mono.ranges is not None else cfg.merge.donor_ranges
    target = mono_advance(font, cfg, ranges)
    glyf = font["glyf"]
    hmtx = font["hmtx"]
    for name in _glyph_names(font, ranges):
        glyph = glyf[name]
        glyph.recalcBounds(glyf)
        width = glyph.xMax - glyph.xMin
        if cfg.mono.fit == "scale" and width > target:
            _scale_x(font, name, target / width)
            glyph = glyf[name]
            glyph.recalcBounds(glyf)
            width = glyph.xMax - glyph.xMin
        dx = round((target - width) / 2 - glyph.xMin)
        if dx:
            _translate(font, name, dx)
            glyph = glyf[name]
        hmtx.metrics[name] = (target, int(glyph.xMin))
    _update_advance_width_max(font)
    if "post" in font:
        font["post"].isFixedPitch = 1


def apply_variant(font: TTFont, cfg: Config, variant_id: str) -> None:
    if variant_id not in STYLE_VARIANTS:
        raise ValueError(f"unknown style variant {variant_id!r}")
    if variant_id in {"ui", "ui-mono"}:
        apply_ui_variant(font, cfg)
    if variant_id in {"mono", "ui-mono"}:
        apply_mono_variant(font, cfg)
