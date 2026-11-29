"""Build one combo / style variant / weight of the fused family."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from .config import ComboCfg, Config, FreezeCfg
from .errors import FontMgeverError
from .fontio import (
    cmap_codepoints,
    font_upem,
    load_font,
    save_font,
    scale_to_upem,
    strip_hints,
    subset_font,
)
from .freeze import FreezeReport, apply_freeze, feature_tags
from .hint import hint_file
from .merge import (
    apply_vertical_metrics,
    detect_oversized_cjk_head,
    ensure_minimum_line_height,
    merge_files,
)
from .naming import apply_naming
from .ranges import RangeSet
from .variants import apply_variant, mono_advance, resolve_family, variant_label
from .verify import Verification, verify_font

PUNCTUATION_BLOCK = RangeSet(((0x2000, 0x206F),))


@dataclass
class HintingResult:
    hinting: str  # unhinted | hinted
    path: Path
    verification: Verification


@dataclass
class BuildResult:
    combo: str
    variant: str
    style: str
    hintings: list[HintingResult] = field(default_factory=list)
    freeze: FreezeReport = field(default_factory=FreezeReport)
    donor_codepoints: int = 0
    base_codepoints: int = 0
    glyphs: int = 0
    family: str = ""
    postscript: str = ""

    def as_info(self, cfg: Config, source_tags: dict[str, str]) -> dict:
        return {
            "project": cfg.project.id,
            "combo": self.combo,
            "variant": self.variant,
            "variant_label": variant_label(self.variant),
            "style": self.style,
            "family": self.family,
            "postscript": self.postscript,
            "config_sha256": cfg.sha256,
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "sources": source_tags,
            "freeze": self.freeze.as_dict(),
            "glyphs": self.glyphs,
            "codepoints": {"donor": self.donor_codepoints, "base": self.base_codepoints},
            "hintings": {
                result.hinting: {
                    "file": result.path.name,
                    "size": result.path.stat().st_size,
                    "verification": result.verification.as_dict(),
                }
                for result in self.hintings
            },
        }


def _effective_donor_ranges(cfg: Config) -> RangeSet:
    if cfg.ui.quote_source == "base":
        return cfg.merge.donor_ranges.subtract(PUNCTUATION_BLOCK)
    return cfg.merge.donor_ranges


def build_weight(
    cfg: Config,
    combo: ComboCfg,
    variant: str,
    style: str,
    base_path: Path,
    donor_path: Path,
    *,
    work_dir: Path,
    dist_dir: Path,
    hinting_variants: tuple[str, ...],
    source_tags: dict[str, str] | None = None,
) -> BuildResult:
    source_tags = source_tags or {}
    base_src, donor_src = cfg.combo_sources(combo)
    style_dir = work_dir / f"{combo.id}__{variant}" / style
    style_dir.mkdir(parents=True, exist_ok=True)

    base = load_font(base_path)
    donor = load_font(donor_path)
    if base_src.strip_hints:
        strip_hints(base)
    if donor_src.strip_hints:
        strip_hints(donor)

    upem = int(cfg.merge.upem or font_upem(base))
    scale_to_upem(base, upem)
    scale_to_upem(donor, upem)
    cjk_line_box = detect_oversized_cjk_head(base)

    freeze_report = FreezeReport()
    donor_freeze = cfg.freeze.get(donor_src.id, FreezeCfg())
    freeze_report.actions.extend(
        apply_freeze(donor, donor_freeze, tnum=cfg.ui.tnum, tnum_exclude=cfg.ui.tnum_exclude).actions
    )
    if base_src.id in cfg.freeze:
        freeze_report.actions.extend(apply_freeze(base, cfg.freeze[base_src.id]).actions)
    # Tags the base itself still carries (e.g. Shanggu has its own calt/dlig)
    # remain in the merged GSUB even when the override feature was promoted
    # away; verification must not blame the override for them.
    base_feature_tags = set(feature_tags(base))

    donor_ranges = _effective_donor_ranges(cfg)
    donor_cps = donor_ranges.filter(cmap_codepoints(donor))
    if not donor_cps:
        raise FontMgeverError(
            f"donor {donor_path.name} has no codepoints inside merge.donor_ranges; check the range list"
        )
    base_cps = cmap_codepoints(base) - donor_cps - cfg.merge.drop_base_ranges.filter(cmap_codepoints(base))

    subset_font(donor, donor_cps, keep_hints=False)
    subset_font(base, base_cps, keep_hints=False)
    donor_prepared = save_font(donor, style_dir / "donor.ttf")
    base_prepared = save_font(base, style_dir / "base.ttf")

    merged_path = style_dir / "merged.ttf"
    merged = merge_files(base_prepared, donor_prepared, merged_path, cfg.merge.drop_tables)

    apply_vertical_metrics(merged, cfg, cjk_line_box)
    apply_variant(merged, cfg, variant)
    ensure_minimum_line_height(merged, variant)
    family_cfg = resolve_family(cfg, combo, variant)
    naming_cfg = replace(cfg, family=family_cfg)
    expected = apply_naming(merged, naming_cfg, style, build_comment=f"config {cfg.sha256[:12]}")
    merged["OS/2"].achVendID = family_cfg.vendor_id[:4].ljust(4)
    merged["OS/2"].fsType = 0
    merged["OS/2"].version = max(int(merged["OS/2"].version), 4)
    merged["head"].fontRevision = float(family_cfg.version)

    family = family_cfg.names["en_US"]["family"]
    ps_name = expected["postscript"]
    mono_target = None
    mono_ranges = None
    if variant in {"mono", "ui-mono"}:
        mono_ranges = cfg.mono.ranges if cfg.mono.ranges is not None else cfg.merge.donor_ranges
        mono_target = mono_advance(merged, cfg, mono_ranges)

    result = BuildResult(
        combo=combo.id,
        variant=variant,
        style=style,
        freeze=freeze_report,
        donor_codepoints=len(donor_cps),
        base_codepoints=len(base_cps),
        glyphs=len(merged.getGlyphOrder()),
        family=family,
        postscript=ps_name,
    )

    if "unhinted" in hinting_variants:
        unhinted_path = dist_dir / "ttf" / f"{ps_name}.ttf"
        save_font(merged, unhinted_path)
        verification = verify_font(
            unhinted_path,
            cfg,
            style,
            expected_family=family,
            expected_postscript=ps_name,
            hinting="unhinted",
            freeze_cfg=donor_freeze,
            ignore_frozen_tags=base_feature_tags,
            expected_upem=upem,
            mono_target=mono_target,
            mono_ranges=mono_ranges,
        )
        result.hintings.append(HintingResult("unhinted", unhinted_path, verification))

    if "hinted" in hinting_variants:
        hinted_path = dist_dir / "ttf-hinted" / f"{ps_name}.ttf"
        hint_file(
            unhinted_path if "unhinted" in hinting_variants else _save_temp(merged, style_dir),
            hinted_path,
            cfg.output.hint_args,
        )
        verification = verify_font(
            hinted_path,
            cfg,
            style,
            expected_family=family,
            expected_postscript=ps_name,
            hinting="hinted",
            freeze_cfg=donor_freeze,
            ignore_frozen_tags=base_feature_tags,
            expected_upem=upem,
            mono_target=mono_target,
            mono_ranges=mono_ranges,
        )
        result.hintings.append(HintingResult("hinted", hinted_path, verification))

    return result


def _save_temp(font, style_dir: Path) -> Path:
    return save_font(font, style_dir / "unhinted.ttf")


def write_build_info(result: BuildResult, cfg: Config, dist_dir: Path, source_tags: dict[str, str]) -> Path:
    info = result.as_info(cfg, source_tags)
    path = dist_dir / "verify" / f"{result.combo}__{result.variant}__{result.style}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
