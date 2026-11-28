"""Release packaging: 7z archives, checksums and release notes."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import py7zr

from .config import STYLE_VARIANTS, ComboCfg, Config
from .variants import variant_label


@dataclass(frozen=True)
class PackageArchive:
    name: str
    combo: str
    variant: str
    hinting: str  # unhinted | hinted
    size: int
    sha256: str


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sevenzip(path: Path, entries: list[tuple[Path, str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with py7zr.SevenZipFile(path, "w") as archive:
        for source, arcname in entries:
            archive.write(source, arcname)
    return path


def collect_build_info(dist_dir: Path, cfg: Config) -> dict:
    rows = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((dist_dir / "verify").glob("*.json"))]
    if not rows:
        raise FileNotFoundError(f"no build info under {dist_dir / 'verify'}")
    sources: dict[str, str] = {}
    for row in rows:
        sources.update(row.get("sources", {}))

    combos = []
    for combo in cfg.combos:
        combo_rows = [row for row in rows if row.get("combo") == combo.id]
        if not combo_rows:
            continue
        variants = []
        for variant in combo.variants:
            variant_rows = sorted(
                (row for row in combo_rows if row.get("variant") == variant),
                key=lambda row: cfg.family.weight_class(row["style"]),
            )
            if not variant_rows:
                continue
            variants.append(
                {
                    "id": variant,
                    "label": variant_label(variant),
                    "styles": {
                        row["style"]: {
                            "family": row.get("family"),
                            "postscript": row.get("postscript"),
                            "glyphs": int(row.get("glyphs", 0)),
                            "codepoints": row.get("codepoints", {}),
                            "hintings": row.get("hintings", {}),
                        }
                        for row in variant_rows
                    },
                }
            )
        combos.append(
            {
                "id": combo.id,
                "name": combo.name,
                "postscript_prefix": combo.postscript_prefix,
                "base": combo.base,
                "override": combo.override,
                "variants": variants,
            }
        )

    return {
        "project": cfg.project.id,
        "name": cfg.project.name,
        "description": cfg.project.description,
        "version": cfg.family.version,
        "license": cfg.project.license,
        "config_sha256": cfg.sha256,
        "sources": sources,
        "combos": combos,
    }


def package_archive(
    cfg: Config,
    dist_dir: Path,
    combo: ComboCfg,
    variant: str,
    hinting: str,
    ttf_paths: list[Path],
    info: dict,
    license_path: Path,
) -> PackageArchive:
    _, ps_suffix, _ = STYLE_VARIANTS[variant]
    name = f"{combo.postscript_prefix}{ps_suffix}-{cfg.family.version}-{hinting.title()}.7z"
    out = dist_dir / name
    entries: list[tuple[Path, str]] = [(license_path, "OFL.txt")]
    for path in sorted(ttf_paths):
        entries.append((path, f"ttf/{path.name}"))

    variant_info = next(
        (item for item in info["combos"] if item["id"] == combo.id), None
    )
    variant_info = next(
        (item for item in variant_info["variants"] if item["id"] == variant), None
    ) if variant_info else None
    archive_info = {
        **{key: value for key, value in info.items() if key != "combos"},
        "combo": {
            "id": combo.id,
            "name": combo.name,
            "postscript_prefix": combo.postscript_prefix,
            "base": combo.base,
            "override": combo.override,
        },
        "variant": {
            "id": variant,
            "label": variant_label(variant),
            **(
                {
                    "styles": {
                        style: {**data, "hintings": {hinting: data["hintings"].get(hinting, {})}}
                        for style, data in variant_info["styles"].items()
                    }
                }
                if variant_info
                else {}
            ),
        },
    }
    info_path = dist_dir / f"build-info-{combo.id}__{variant}__{hinting}.json"
    info_path.write_text(json.dumps(archive_info, indent=2, ensure_ascii=False), encoding="utf-8")
    entries.append((info_path, "build-info.json"))
    _sevenzip(out, entries)
    return PackageArchive(
        name=name,
        combo=combo.id,
        variant=variant,
        hinting=hinting,
        size=out.stat().st_size,
        sha256=_sha256(out),
    )


def _fmt_size(num_bytes: int) -> str:
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


def _fmt_int(value: int) -> str:
    return f"{value:,}"


def _hinting_label(cfg: Config) -> str:
    return {
        "none": "`none`（仅 Unhinted）",
        "hint": "`hint`（仅 Hinted）",
        "both": "`both`（Unhinted + Hinted）",
    }.get(cfg.output.hinting, f"`{cfg.output.hinting}`")


def release_notes(cfg: Config, info: dict, archives: list[PackageArchive]) -> str:
    archive_rows = []
    for archive in sorted(archives, key=lambda item: (item.combo, item.variant, item.hinting)):
        archive_rows.append(
            f"| `{archive.name}` | `{archive.combo}` | {variant_label(archive.variant)} | "
            f"{archive.hinting.title()} | {_fmt_size(archive.size)} | `{archive.sha256}` |"
        )

    combo_rows = []
    for combo in info["combos"]:
        variants = ", ".join(variant["label"] for variant in combo["variants"]) or "—"
        combo_rows.append(
            f"| `{combo['id']}` | {combo['name']} | `{combo['base']}` | `{combo['override']}` | {variants} |"
        )

    source_rows = []
    for sid, source in sorted(cfg.sources.items()):
        tag = info["sources"].get(sid, "?")
        role = "override" if source.role == "donor" else source.role
        source_rows.append(f"| `{sid}` | {role} | `{source.repo}` | `{tag}` | `{source.asset}` |")

    hinting_ids = []
    for combo in info["combos"]:
        for variant in combo["variants"]:
            for style in variant["styles"].values():
                for hinting in style["hintings"]:
                    if hinting not in hinting_ids:
                        hinting_ids.append(hinting)
    hinting_headers = "".join(f" {hinting.title()} |" for hinting in hinting_ids)
    hinting_rules = "".join(" ---: |" for _ in hinting_ids)
    style_rows = []
    checks: list[dict] = []
    for combo in info["combos"]:
        for variant in combo["variants"]:
            for style, data in variant["styles"].items():
                sizes = []
                for hinting in hinting_ids:
                    entry = data["hintings"].get(hinting)
                    sizes.append(_fmt_size(int(entry["size"])) if entry else "—")
                    if entry:
                        checks.extend(entry.get("verification", {}).get("checks", []))
                ok = all(bool(entry.get("verification", {}).get("ok")) for entry in data["hintings"].values())
                style_rows.append(
                    f"| `{combo['id']}` | {variant['label']} | {style} | {_fmt_int(data['glyphs'])} | "
                    + " | ".join(sizes)
                    + f" | {'✅' if ok else '❌'} |"
                )
    passed = sum(1 for check in checks if check.get("ok"))

    first_style = None
    for combo in info["combos"]:
        for variant in combo["variants"]:
            if variant["styles"]:
                first_style = next(iter(variant["styles"].values()))
                break
        if first_style:
            break
    codepoints = first_style["codepoints"] if first_style else {"donor": 0, "base": 0}
    description = f"{cfg.project.description}\n\n" if cfg.project.description else ""

    return f"""# {cfg.project.name} {cfg.family.version}

{description}本 Release 由 **FontMgever** 自动构建，发布资产如下。

## 发布资产

| 文件 | 组合 | 变体 | Hinting | 大小 | SHA-256 |
| --- | --- | --- | --- | ---: | --- |
{chr(10).join(archive_rows)}

## 组合套装

| 组合 | 家族名 | Base | Override | 构建变体 |
| --- | --- | --- | --- | --- |
{chr(10).join(combo_rows)}

## 上游来源

| 源 | 角色 | 仓库 | 版本 | 资产 |
| --- | --- | --- | --- | --- |
{chr(10).join(source_rows)}

## 字重与校验

| 组合 | 变体 | 字重 | 字形数 |{hinting_headers} 校验 |
| --- | --- | --- | ---: |{hinting_rules} :---: |
{chr(10).join(style_rows)}

## 构建信息

| 项目 | 值 |
| --- | --- |
| 流水线 | `fontmgever {__import__("fontmgever").__version__}` |
| Hinting | {_hinting_label(cfg)} |
| 配置文件 | `{cfg.path.name}` |
| 配置 SHA-256 | `{cfg.sha256}` |
| 码位切分（每字重） | donor {_fmt_int(codepoints.get("donor", 0))} / base {_fmt_int(codepoints.get("base", 0))} |
| 校验结果 | {passed}/{len(checks)} 项通过 |

## 使用

1. 在「发布资产」中选择需要的组合、风格变体（Default / UI / Mono）与 Hinting 版本。
2. 解压后得到 `ttf/*.ttf`、`OFL.txt` 与 `build-info.json`。
3. 安装前可对照上表核对 SHA-256：`sha256sum <文件名>`。
4. 同一家族安装新版本前，请先移除旧版本，避免应用识别到重复家族名。

---

<sub>Generated by FontMgever</sub>
"""


def write_checksums(dist_dir: Path) -> dict[str, str]:
    sums: dict[str, str] = {}
    for path in sorted(dist_dir.glob("*.7z")):
        sums[path.name] = _sha256(path)
    lines = [f"{digest}  {name}" for name, digest in sums.items()]
    (dist_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return sums
