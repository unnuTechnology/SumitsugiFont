from __future__ import annotations

from pathlib import Path

from fontTools.ttLib import TTFont

from fontmgever.build import build_weight
from fontmgever.config import load_config


def _build(config_file, base_font, donor_font, tmp_path: Path, variant: str):
    cfg = load_config(config_file)
    result = build_weight(
        cfg,
        cfg.combos[0],
        variant,
        "Regular",
        base_font,
        donor_font,
        work_dir=tmp_path / f"work-{variant}",
        dist_dir=tmp_path / f"dist-{variant}",
        hinting_variants=("unhinted",),
        source_tags={"cjk": "test", "latin": "test"},
    )
    return cfg, result, TTFont(str(result.hintings[0].path), lazy=False)


def test_ui_variant_trims_quote_margins_and_line_gap(config_file, base_font, donor_font, tmp_path: Path):
    cfg, _, default = _build(config_file, base_font, donor_font, tmp_path, "default")
    _, _, ui = _build(config_file, base_font, donor_font, tmp_path, "ui")

    quote = default.getBestCmap()[0x201C]
    advance, _lsb = default["hmtx"].metrics[quote]
    glyph = default["glyf"][quote]
    glyph.recalcBounds(default["glyf"])
    width = glyph.xMax - glyph.xMin
    margin = min(cfg.ui.quote_margin, max(0, (advance - width) // 2))

    assert ui["hmtx"].metrics[quote][0] == advance - 2 * margin
    assert ui["hhea"].lineGap == default["hhea"].lineGap + cfg.ui.line_gap
    assert ui["OS/2"].sTypoLineGap == default["OS/2"].sTypoLineGap + cfg.ui.line_gap


def test_mono_variant_forces_half_width_latin(config_file, base_font, donor_font, tmp_path: Path):
    cfg, result, mono = _build(config_file, base_font, donor_font, tmp_path, "mono")
    cmap = mono.getBestCmap()
    cjk_advance = mono["hmtx"].metrics[cmap[0x4E2D]][0]
    target = round(cjk_advance * cfg.mono.ratio)

    for codepoint in (0x41, 0x61, 0x30, 0x201C):
        assert mono["hmtx"].metrics[cmap[codepoint]][0] == target
    assert mono["hmtx"].metrics[cmap[0x4E2D]][0] == cjk_advance
    assert mono["post"].isFixedPitch == 1
    assert result.hintings[0].verification.ok


def test_ui_mono_variant_combines_both(config_file, base_font, donor_font, tmp_path: Path):
    cfg, _, default = _build(config_file, base_font, donor_font, tmp_path, "default")
    _, _, combined = _build(config_file, base_font, donor_font, tmp_path, "ui-mono")
    cmap = combined.getBestCmap()
    # Mono advances win after UI trimming, and line spacing is still tightened.
    assert combined["hmtx"].metrics[cmap[0x201C]][0] == round(
        combined["hmtx"].metrics[cmap[0x4E2D]][0] * cfg.mono.ratio
    )
    assert combined["hhea"].lineGap == default["hhea"].lineGap + cfg.ui.line_gap
    assert combined["post"].isFixedPitch == 1


def test_mono_scale_fit_shrinks_overwide_glyph(config_file, base_font):
    from dataclasses import replace

    from fontmgever.variants import apply_mono_variant

    cfg = load_config(config_file)
    font = TTFont(str(base_font))
    scaled = replace(cfg, mono=replace(cfg.mono, fit="scale"))
    apply_mono_variant(font, scaled)

    cmap = font.getBestCmap()
    glyph_name = cmap[0x41]
    glyph = font["glyf"][glyph_name]
    glyph.recalcBounds(font["glyf"])
    target = round(font["hmtx"].metrics[cmap[0x4E2D]][0] * cfg.mono.ratio)
    assert font["hmtx"].metrics[glyph_name][0] == target
    assert glyph.xMax - glyph.xMin <= target
