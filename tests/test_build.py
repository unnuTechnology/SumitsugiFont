from __future__ import annotations

from pathlib import Path

from fontTools.ttLib import TTFont

from fontmgever.build import build_weight
from fontmgever.config import load_config


def test_build_weight_end_to_end(config_file, base_font, donor_font, tmp_path: Path):
    cfg = load_config(config_file)
    result = build_weight(
        cfg,
        cfg.combos[0],
        "default",
        "Regular",
        base_font,
        donor_font,
        work_dir=tmp_path / "work",
        dist_dir=tmp_path / "dist",
        hinting_variants=("unhinted",),
        source_tags={"cjk": "test", "latin": "test"},
    )
    assert len(result.hintings) == 1
    font = TTFont(str(result.hintings[0].path))

    # 1. The merged font uses the base UPEM, with donor outlines rescaled.
    assert font["head"].unitsPerEm == 1000

    # 2. CJK from the base, Latin/punctuation from the donor.
    cmap = font.getBestCmap()
    assert cmap[0x4E2D] == "uni4E2D"
    assert 0x41 in cmap
    assert font["hmtx"].metrics[cmap[0x41]][0] < 500  # 700/2048*1000 = 341
    assert font["hmtx"].metrics[cmap[0x201C]][0] < 500  # half-width quote from donor

    # 3. Frozen single substitutions are baked into cmap, and the feature is gone.
    from fontmgever.freeze import feature_tags

    tags = set(feature_tags(font))
    assert "cv10" not in tags
    assert "ss03" not in tags
    assert "tnum" not in tags
    assert "rlig" in tags  # promoted calt
    assert "dlig" not in tags

    # 4. Tabular figures: all ASCII digit advances are identical (600/2048*1000).
    widths = {font["hmtx"].metrics[cmap[0x30 + i]][0] for i in range(10)}
    assert widths == {293}

    # 5. Naming, vertical metrics and weight class.
    assert font["name"].getName(16, 3, 1, 0x409).toUnicode() == "Test Fused"
    assert font["name"].getName(6, 3, 1, 0x409).toUnicode() == "TestFused-Regular"
    assert font["name"].getName(10, 3, 1, 0x409).toUnicode() == "Synthetic test fusion"
    assert font["OS/2"].usWeightClass == 400
    assert font["OS/2"].fsSelection & 0x80
    assert font["hhea"].ascent == 880
    assert font["hhea"].descent == -120

    # 6. The base has vertical metrics but the donor does not; they are dropped
    #    instead of making fontTools' merger fail.
    assert "vhea" not in font
    assert "vmtx" not in font

    # 7. Verification report exists and passed.
    assert result.hintings[0].verification.ok


def test_oversized_cjk_head_is_clamped_like_dream_han(config_file, base_font, donor_font, tmp_path: Path):
    from fontmgever.merge import CjkLineBox, detect_oversized_cjk_head

    # Simulate a Source Han / Shanggu base: 1.45 em head box, 1.16/0.288 win box.
    source = TTFont(str(base_font))
    source["head"].yMax = 1160
    source["head"].yMin = -288
    source["hhea"].ascent = 1160
    source["hhea"].descent = -288
    source["OS/2"].usWinAscent = 1160
    source["OS/2"].usWinDescent = 288
    tall_base = tmp_path / "tall-cjk.ttf"
    source.save(str(tall_base))
    assert detect_oversized_cjk_head(TTFont(str(tall_base))) == CjkLineBox(1160, 288)

    cfg = load_config(config_file)
    result = build_weight(
        cfg,
        cfg.combos[0],
        "default",
        "Regular",
        tall_base,
        donor_font,
        work_dir=tmp_path / "work-tall",
        dist_dir=tmp_path / "dist-tall",
        hinting_variants=("unhinted",),
        source_tags={"cjk": "test", "latin": "test"},
    )
    font = TTFont(str(result.hintings[0].path))
    # Dream Han fix for Adobe line height: head == typographic line box.
    assert font["head"].yMax == 880
    assert font["head"].yMin == -120
    # Windows/Office keep the base's designed win box rather than outlier glyphs.
    assert font["OS/2"].usWinAscent == 1160
    assert font["OS/2"].usWinDescent == 288


def test_line_height_keeps_ui_latin_inside_and_mono_adds_margin(base_font):
    from fontmgever.merge import ensure_minimum_line_height

    def prepared() -> TTFont:
        font = TTFont(str(base_font))
        glyph = font["glyf"]["A"]
        for index, (x, y) in enumerate(glyph.coordinates):
            # Simulate an Inter-like Latin A: descender -216, cap height 762.
            glyph.coordinates[index] = (x, -216 if y == 0 else 762)
        glyph.recalcBounds(font["glyf"])
        font["hhea"].lineGap = -50
        font["OS/2"].sTypoLineGap = -50
        return font

    ui = prepared()
    ensure_minimum_line_height(ui, "ui")
    # 978 ink height - (880 - -120) = 28 units of extra gap.
    assert ui["hhea"].lineGap == -22
    assert ui["OS/2"].sTypoLineGap == -22

    mono = prepared()
    ensure_minimum_line_height(mono, "mono")
    # Mono keeps 20 units (2% UPEM) of breathing room beyond the same ink box.
    assert mono["hhea"].lineGap == -2
    assert mono["OS/2"].sTypoLineGap == -2
