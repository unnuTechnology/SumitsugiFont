"""Command line interface.

    fontmgever doctor
    fontmgever plan    --config configs/font-fusion.toml
    fontmgever check-upstream --config configs/font-fusion.toml
    fontmgever build   --config configs/font-fusion.toml --weights Regular
    fontmgever package --config configs/font-fusion.toml
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__
from .build import build_weight, write_build_info
from .config import LICENSE_MAP, Config, FreezeCfg, load_config, resolve_weights
from .errors import FontMgeverError
from .fetch import materialize
from .hint import ttfautohint_path
from .package import (
    collect_build_info,
    package_archive,
    release_notes,
    write_checksums,
)
from .state import (
    changed_sources,
    load_state,
    state_from_releases,
    style_availability,
    tags_from_materials,
    write_state,
)
from .upstream import GitHubClient
from .variants import variant_label

LOG = logging.getLogger("fontmgever")


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)-7s %(message)s",
        stream=sys.stderr,
    )
    logging.getLogger("fontTools").setLevel(logging.DEBUG if verbose else logging.WARNING)


def _csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def cmd_doctor(args: argparse.Namespace) -> int:
    info = {
        "fontmgever": __version__,
        "python": sys.version.split()[0],
        "fonttools": _module_version("fontTools"),
        "py7zr": _module_version("py7zr"),
        "ttfautohint": ttfautohint_path(),
        "github_token": bool(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")),
    }
    print(json.dumps(info, indent=2))
    if not info["ttfautohint"]:
        LOG.warning("ttfautohint not found: hinted variants will fail until it is installed")
    return 0


def _module_version(name: str) -> str | None:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(name)
    except PackageNotFoundError:
        try:
            module = __import__(name)
        except ImportError:
            return None
        value = getattr(module, "__version__", None)
        return str(value) if value is not None else None


def _select_combos(cfg: Config, requested: str | None):
    if not requested:
        return list(cfg.combos)
    wanted = _csv(requested)
    known = {combo.id: combo for combo in cfg.combos}
    unknown = [combo_id for combo_id in wanted if combo_id not in known]
    if unknown:
        raise FontMgeverError(f"unknown combo(s) {unknown}; available: {sorted(known)}")
    return [known[combo_id] for combo_id in wanted]


def _select_variants(combo, requested: str | None) -> list[str]:
    if not requested:
        return list(combo.variants)
    wanted = _csv(requested)
    unknown = [variant for variant in wanted if variant not in combo.variants]
    if unknown:
        raise FontMgeverError(
            f"combo {combo.id!r} does not build variant(s) {unknown}; available: {list(combo.variants)}"
        )
    return wanted


def _select_weights(available: list[str], requested: str | None) -> list[str]:
    if not requested:
        return available
    wanted = _csv(requested)
    unknown = [weight for weight in wanted if weight not in available]
    if unknown:
        raise FontMgeverError(f"weights not available in every source: {unknown}; available: {available}")
    return wanted


def cmd_plan(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    client = GitHubClient()
    materials = materialize(cfg, client, Path(args.cache))
    available = style_availability(cfg, materials)

    combos = []
    matrix = []
    for combo in cfg.combos:
        weights = resolve_weights(cfg, available, combo)
        combos.append(
            {
                "id": combo.id,
                "name": combo.name,
                "family": combo.names["en_US"]["family"],
                "postscript_prefix": combo.postscript_prefix,
                "base": combo.base,
                "override": combo.override,
                "variants": [
                    {"id": variant, "label": variant_label(variant)} for variant in combo.variants
                ],
                "weights": list(weights),
            }
        )
        for variant in combo.variants:
            for weight in weights:
                matrix.append({"combo": combo.id, "variant": variant, "weight": weight})

    summary = {
        "project": cfg.project.id,
        "name": cfg.project.name,
        "version": cfg.family.version,
        "hinting_variants": list(cfg.output.hinting_variants),
        "combos": combos,
        "matrix": matrix,
        "sources": {
            sid: {
                "role": material.source.role,
                "repo": material.source.repo,
                "tag": material.release.tag,
                "asset": material.asset.name,
                "asset_pattern": material.source.asset,
                "files": len(material.members),
            }
            for sid, material in materials.items()
        },
        "donor_ranges": cfg.merge.donor_ranges.as_specs(),
        "freeze": {sid: {"tags": list(f.tags), "drop": list(f.drop)} for sid, f in cfg.freeze.items()},
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_check_upstream(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    state_path = Path(args.state)
    client = GitHubClient()
    state = state_from_releases(cfg, client)
    changes = changed_sources(load_state(state_path), state)
    changed = bool(changes)
    if changed or args.always_write:
        write_state(state_path, state)
    output = {
        "changed": changed,
        "sources": changes,
        "tags": {sid: row["tag"] for sid, row in state["sources"].items()},
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as fh:
            fh.write(f"changed={'true' if changed else 'false'}\n")
            fh.write(f"tags={json.dumps(output['tags'])}\n")
            fh.write(f"changed_sources={','.join(changes)}\n")
    LOG.info("upstream changed: %s", ", ".join(changes) if changes else "no")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    if args.freeze:
        cfg = _with_extra_freeze(cfg, _csv(args.freeze))
    hintings = cfg.output.hinting_variants if args.hinting == "config" else (args.hinting,)
    if "hinted" in hintings and not ttfautohint_path():
        raise FontMgeverError("hinted output requested but ttfautohint is not on PATH (try `fontmgever doctor`)")

    if (args.base or args.donor) and len(cfg.combos) != 1:
        raise FontMgeverError("--base/--donor are only supported for a single-combo config; use [[combos]]")
    if bool(args.base) != bool(args.donor):
        raise FontMgeverError("--base and --donor must be used together")

    cache = Path(args.cache)
    dist_dir = Path(args.dist)
    work_dir = Path(args.work)
    source_tags: dict[str, str] = {}
    combos = _select_combos(cfg, args.combo)

    materials = None
    available: dict[str, set[str]] = {}
    if not (args.base and args.donor):
        materials = materialize(cfg, GitHubClient(), cache)
        available = style_availability(cfg, materials)
        source_tags = tags_from_materials(materials)

    results = []
    for combo in combos:
        variants = _select_variants(combo, args.variant)
        weights = resolve_weights(cfg, available, combo) if materials is not None else list(cfg.family.weights or ("Regular",))
        weights = _select_weights(list(weights), args.weights)
        for style in weights:
            if args.base and args.donor:
                base_path, donor_path = Path(args.base), Path(args.donor)
            else:
                assert materials is not None
                base_path = materials[combo.base].file_for(style, cache / "extracted" / combo.base / materials[combo.base].release.tag)
                donor_path = materials[combo.override].file_for(
                    style, cache / "extracted" / combo.override / materials[combo.override].release.tag
                )
            for variant in variants:
                LOG.info(
                    "building %s / %s / %s from %s + %s",
                    combo.id,
                    variant_label(variant),
                    style,
                    base_path.name,
                    donor_path.name,
                )
                result = build_weight(
                    cfg,
                    combo,
                    variant,
                    style,
                    base_path,
                    donor_path,
                    work_dir=work_dir,
                    dist_dir=dist_dir,
                    hinting_variants=hintings,
                    source_tags=source_tags,
                )
                write_build_info(result, cfg, dist_dir, source_tags)
                for hinting in result.hintings:
                    LOG.info(
                        "  %-8s %s (%.1f MB)",
                        hinting.hinting,
                        hinting.path,
                        hinting.path.stat().st_size / 1048576,
                    )
                results.append(result)

    summary = {
        "built": [f"{result.combo}/{result.variant}/{result.style}" for result in results],
        "dist": str(dist_dir),
        "sources": source_tags,
    }
    if args.package:
        summary["packages"] = _package(cfg, dist_dir)
    if not cfg.output.keep_intermediate and not args.keep_work:
        shutil.rmtree(work_dir, ignore_errors=True)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def _with_extra_freeze(cfg: Config, tags: list[str]) -> Config:
    freeze = dict(cfg.freeze)
    for sid, source in cfg.sources.items():
        if source.role != "donor":
            continue
        current = freeze.get(sid, FreezeCfg())
        merged_tags = tuple(dict.fromkeys((*current.tags, *tags)))
        remaining_drop = tuple(tag for tag in current.drop if tag not in tags)
        freeze[sid] = replace(current, tags=merged_tags, drop=remaining_drop)
    return replace(cfg, freeze=freeze)


def _package(cfg: Config, dist_dir: Path) -> list[str]:
    license_path = Path(LICENSE_MAP[cfg.project.license]["file"])
    if not license_path.exists():
        raise FontMgeverError(f"missing {license_path}; it is bundled into every release archive")
    info = collect_build_info(dist_dir, cfg)
    archives = []
    for combo in cfg.combos:
        combo_info = next((item for item in info["combos"] if item["id"] == combo.id), None)
        if combo_info is None:
            continue
        for variant_info in combo_info["variants"]:
            for hinting in cfg.output.hinting_variants:
                folder = "ttf" if hinting == "unhinted" else "ttf-hinted"
                files = []
                for data in variant_info["styles"].values():
                    entry = data["hintings"].get(hinting)
                    if entry:
                        files.append(dist_dir / folder / entry["file"])
                if not files:
                    continue
                archives.append(
                    package_archive(cfg, dist_dir, combo, variant_info["id"], hinting, files, info, license_path)
                )
    write_checksums(dist_dir)
    notes = release_notes(cfg, info, archives)
    (dist_dir / "release-notes.md").write_text(notes, encoding="utf-8")
    return [archive.name for archive in archives]


def cmd_package(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    packages = _package(cfg, Path(args.dist))
    print(json.dumps({"packages": packages, "dist": args.dist}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fontmgever", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"fontmgever {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser, config_required: bool = True) -> None:
        p.add_argument("--config", required=config_required, help="path to the TOML config")
        p.add_argument("--cache", default=".cache", help="download/extract cache (default: .cache)")

    p = sub.add_parser("doctor", help="check external tools and versions")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("plan", help="resolve upstream releases and print the build plan")
    common(p)
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("check-upstream", help="compare upstream releases with the stored state")
    common(p)
    p.add_argument("--state", default="state/upstream.json")
    p.add_argument("--always-write", action="store_true")
    p.set_defaults(func=cmd_check_upstream)

    p = sub.add_parser("build", help="download, fuse, freeze, apply variants, hint and verify")
    common(p)
    p.add_argument("--weights", help="comma separated subset, e.g. 'Regular,Bold'")
    p.add_argument("--combo", help="comma separated combo ids (default: all combos)")
    p.add_argument("--variant", help="comma separated style variants: default,ui,mono,ui-mono (default: combo setting)")
    p.add_argument("--hinting", choices=["config", "unhinted", "hinted"], default="config")
    p.add_argument("--freeze", help="comma separated extra feature tags to freeze on every override, e.g. 'calt,dlig'")
    p.add_argument("--dist", default="dist")
    p.add_argument("--work", default="work")
    p.add_argument("--base", help="use a local base font instead of a release (single-combo config only)")
    p.add_argument("--donor", help="use a local override font instead of a release (single-combo config only)")
    p.add_argument("--package", action="store_true", help="also build release 7z archives")
    p.add_argument("--keep-work", action="store_true")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("package", help="archive already-built TTFs as 7z and write release notes")
    common(p)
    p.add_argument("--dist", default="dist")
    p.set_defaults(func=cmd_package)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    try:
        return int(args.func(args))
    except FontMgeverError as exc:
        LOG.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        LOG.error("interrupted")
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
