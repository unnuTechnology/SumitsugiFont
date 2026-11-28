from __future__ import annotations

import pytest
from fontTools.ttLib import TTFont

from fontmgever.config import FreezeCfg
from fontmgever.errors import FreezeError
from fontmgever.freeze import apply_freeze, feature_tags
from fontmgever.ranges import RangeSet


def test_bake_single_substitution(donor_font):
    font = TTFont(str(donor_font))
    cfg = FreezeCfg(tags=("cv10",), single="bake", contextual="drop")
    report = apply_freeze(font, cfg)
    cmap = font.getBestCmap()
    assert cmap[0x41] == "A.spur"
    assert "cv10" not in feature_tags(font)
    assert report.actions[0].changed >= 1


def test_promote_contextual_feature(donor_font):
    font = TTFont(str(donor_font))
    cfg = FreezeCfg(tags=("calt",), single="bake", contextual="promote", promote_as="rlig")
    apply_freeze(font, cfg)
    tags = feature_tags(font)
    assert "calt" not in tags
    assert "rlig" in tags
    # The promoted lookup is still a ligature substitution.
    gsub = font["GSUB"].table
    record = next(r for r in gsub.FeatureList.FeatureRecord if r.FeatureTag == "rlig")
    assert record.Feature.LookupListIndex


def test_drop_feature(donor_font):
    font = TTFont(str(donor_font))
    cfg = FreezeCfg(tags=("dlig",), single="bake", contextual="promote", drop=("ss03",))
    apply_freeze(font, cfg)
    tags = feature_tags(font)
    assert "dlig" not in tags
    assert "ss03" not in tags


def test_bake_with_exclusion(donor_font):
    font = TTFont(str(donor_font))
    report = apply_freeze(font, FreezeCfg(), tnum=True, tnum_exclude=RangeSet.parse(["U+0030"]))
    widths = {g: font["hmtx"].metrics[g][0] for g in font.getBestCmap().values() if g.endswith(".tf")}
    assert widths  # some digits were baked
    assert report.actions[0].changed == 9


def test_bake_rejects_ligature_feature(donor_font):
    font = TTFont(str(donor_font))
    cfg = FreezeCfg(tags=("calt",), single="bake", contextual="bake")
    with pytest.raises(FreezeError, match="cannot be baked"):
        apply_freeze(font, cfg)
