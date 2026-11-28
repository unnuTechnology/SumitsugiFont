from __future__ import annotations

from dataclasses import replace

import pytest

from fontmgever.config import load_config, resolve_weights
from fontmgever.errors import ConfigError
from fontmgever.ranges import RangeSet, parse_range


def test_parse_range():
    assert parse_range("U+002D") == (0x2D, 0x2D)
    assert parse_range("U+0000-00FF") == (0, 0xFF)
    with pytest.raises(ValueError):
        parse_range("0x41")


def test_rangeset_contains_and_subtract():
    rs = RangeSet.parse(["U+0000-00FF", "U+2000-206F"])
    assert 0x41 in rs
    assert 0x1FFF not in rs
    rest = rs.subtract(RangeSet.parse(["U+2000-201F"]))
    assert 0x201C not in rest
    assert 0x2020 in rest


def test_load_config(config_file):
    cfg = load_config(config_file)
    assert cfg.project.id == "synthetic"
    combo = cfg.combos[0]
    assert combo.base == "cjk"
    assert combo.override == "latin"
    assert cfg.family.names["zh_CN"]["family"] == "测试合成"
    assert cfg.output.hinting_variants == ("unhinted",)
    assert cfg.output.variants == ("default",)
    assert cfg.freeze["latin"].tags == ("cv10", "ss03", "calt", "dlig")
    assert cfg.family.weight_class("Regular") == 400
    assert cfg.family.license_url == "https://scripts.sil.org/OFL"


def test_resolve_weights_intersection(config_file):
    cfg = load_config(config_file)
    combo = cfg.combos[0]
    weights = resolve_weights(cfg, {"cjk": set(), "latin": set()}, combo)
    assert weights == ("Regular",)
    cfg2 = replace(cfg, family=replace(cfg.family, weights=None))
    with pytest.raises(ConfigError):
        resolve_weights(cfg2, {"cjk": {"Regular"}, "latin": {"Bold"}}, combo)


def test_unsupported_schema_version(tmp_path):
    from conftest import TEST_CONFIG

    path = tmp_path / "schema.toml"
    path.write_text(TEST_CONFIG.replace("schema_version = 2", "schema_version = 3"), encoding="utf-8")
    with pytest.raises(ConfigError, match="schema_version"):
        load_config(path)


def test_unsupported_license(tmp_path):
    from conftest import TEST_CONFIG

    path = tmp_path / "license.toml"
    path.write_text(TEST_CONFIG.replace('license = "OFL-1.1"', 'license = "MIT"'), encoding="utf-8")
    with pytest.raises(ConfigError, match="project.license"):
        load_config(path)


def test_missing_required_key(tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text("[project]\nid='x'\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_source_member_style_mapping(config_file):
    cfg = load_config(config_file)
    base, _override = cfg.combo_sources(cfg.combos[0])
    assert base.member_for("Regular") == "base.ttf"


def test_unfilled_placeholder_is_rejected(tmp_path):
    from conftest import TEST_CONFIG

    text = TEST_CONFIG.replace('family = "Test Fused"', 'family = "[填写英文家族名]"', 1)
    path = tmp_path / "template.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="占位符"):
        load_config(path)


def test_auto_combos_for_multiple_sources(tmp_path):
    from conftest import TEST_CONFIG

    extra_sources = """
[[sources]]
id = "cjk2"
role = "base"
label = "Second CJK"
repo = "example/base2"
asset = "base2.ttf"
archive = "raw"
member = "base2.ttf"

[[sources]]
id = "latin2"
role = "override"
label = "Second Latin"
repo = "example/donor2"
asset = "donor2.ttf"
archive = "raw"
member = "donor2.ttf"
"""
    text = TEST_CONFIG + extra_sources
    path = tmp_path / "multi.toml"
    path.write_text(text, encoding="utf-8")
    cfg = load_config(path)
    assert len(cfg.combos) == 4
    assert {combo.id for combo in cfg.combos} == {
        "cjk--latin",
        "cjk--latin2",
        "cjk2--latin",
        "cjk2--latin2",
    }
    assert len({combo.postscript_prefix for combo in cfg.combos}) == 4


def test_explicit_combo_variants(tmp_path):
    from conftest import TEST_CONFIG

    extra = """
[[combos]]
id = "cjk-latin"
base = "cjk"
override = "latin"
name = "Combo Fused"
postscript_prefix = "ComboFused"
variants = ["default", "ui", "mono"]
"""
    path = tmp_path / "combos.toml"
    path.write_text(TEST_CONFIG + extra, encoding="utf-8")
    cfg = load_config(path)
    assert len(cfg.combos) == 1
    assert cfg.combos[0].variants == ("default", "ui", "mono")
