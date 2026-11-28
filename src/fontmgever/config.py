"""Typed, validated view of a ``*.toml`` font-fusion config.

The config is intentionally declarative: nothing here knows how to download,
merge or hint.  It only answers "what should be built, from what, with which
switches".  That keeps a single config file portable between fonts.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ConfigError
from .ranges import RangeSet, parse_range

# Canonical weight names -> OS/2 usWeightClass.
WEIGHT_CLASSES: dict[str, int] = {
    "Thin": 100,
    "ExtraLight": 200,
    "UltraLight": 200,
    "Light": 300,
    "Regular": 400,
    "Normal": 400,
    "Book": 400,
    "Medium": 500,
    "SemiBold": 600,
    "DemiBold": 600,
    "Bold": 700,
    "ExtraBold": 800,
    "UltraBold": 800,
    "Heavy": 900,
    "Black": 900,
}

DEFAULT_STYLE_CANDIDATES = (
    "Thin",
    "ExtraLight",
    "Light",
    "Regular",
    "Medium",
    "SemiBold",
    "Bold",
    "ExtraBold",
    "Heavy",
)

# Supported style variants: id -> (family name suffix, PostScript suffix, note label).
STYLE_VARIANTS: dict[str, tuple[str, str, str]] = {
    "default": ("", "", "Default"),
    "ui": (" UI", "UI", "UI"),
    "mono": (" Mono", "Mono", "Mono"),
    "ui-mono": (" UI Mono", "UIMono", "UI Mono"),
}

DEFAULT_UI_QUOTE_RANGES = RangeSet(
    (
        (0x0022, 0x0022),
        (0x0027, 0x0027),
        (0x00AB, 0x00BB),
        (0x2018, 0x201F),
        (0x2039, 0x203A),
    )
)

# Licenses the template can actually package.  Adding a license means adding
# its nameID 13 text, canonical URL and the license file bundled into releases.
LICENSE_MAP: dict[str, dict[str, str]] = {
    "OFL-1.1": {
        "text": "This Font Software is licensed under the SIL Open Font License, Version 1.1.",
        "url": "https://scripts.sil.org/OFL",
        "file": "assets/OFL.txt",
    },
}

_PLACEHOLDER_RE = re.compile(r"^\[.*\]$")
_TEMPLATE_FIELD_RE = re.compile(r"\{(\w+)\}")
_COMBO_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _collect_placeholders(node: Any, path: str = "") -> list[tuple[str, str]]:
    """Find template placeholders such as ``[填写 CJK 上游 owner/repo]``."""

    if isinstance(node, dict):
        found: list[tuple[str, str]] = []
        for key, value in node.items():
            child = f"{path}.{key}" if path else str(key)
            found.extend(_collect_placeholders(value, child))
        return found
    if isinstance(node, list):
        found = []
        for index, value in enumerate(node):
            found.extend(_collect_placeholders(value, f"{path}[{index}]"))
        return found
    if isinstance(node, str) and _PLACEHOLDER_RE.match(node.strip()):
        return [(path, node)]
    return []


@dataclass(frozen=True)
class ProjectCfg:
    id: str
    name: str
    description: str = ""
    license: str = "OFL-1.1"


@dataclass(frozen=True)
class OutputCfg:
    dir: str = "dist"
    hinting: str = "both"  # none | hint | both
    hint_args: tuple[str, ...] = ("--no-info",)
    variants: tuple[str, ...] = ("default",)  # style variants built for every combo
    keep_intermediate: bool = False

    @property
    def hinting_variants(self) -> tuple[str, ...]:
        if self.hinting == "none":
            return ("unhinted",)
        if self.hinting == "hint":
            return ("hinted",)
        if self.hinting == "both":
            return ("unhinted", "hinted")
        raise ConfigError(f"output.hinting must be one of none|hint|both, not {self.hinting!r}")


@dataclass(frozen=True)
class FamilyCfg:
    name: str
    postscript_prefix: str
    version: str = "1.000"
    weights: tuple[str, ...] | None = None  # None -> auto-detect from upstream
    style_candidates: tuple[str, ...] = DEFAULT_STYLE_CANDIDATES
    vendor_id: str = "FUSN"
    designer: str = ""
    copyright: str = ""
    license_url: str = ""
    names: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    weight_classes: Mapping[str, int] = field(default_factory=dict)

    def weight_class(self, style: str) -> int:
        if style in self.weight_classes:
            return self.weight_classes[style]
        if style in WEIGHT_CLASSES:
            return WEIGHT_CLASSES[style]
        raise ConfigError(f"no OS/2 weight class configured for style {style!r}")


@dataclass(frozen=True)
class SourceCfg:
    id: str
    role: str  # base | donor
    repo: str
    asset: str
    release: str = "latest"
    archive: str = "auto"  # auto | zip | 7z | raw
    member: str = ""
    weight_map: Mapping[str, str] = field(default_factory=dict)
    strip_hints: bool = True
    label: str = ""

    def member_for(self, style: str) -> str:
        return self.member.format(style=self.weight_map.get(style, style))


@dataclass(frozen=True)
class MergeCfg:
    donor_ranges: RangeSet
    drop_tables: tuple[str, ...] = ("DSIG",)
    upem: int | None = None
    drop_base_ranges: RangeSet = field(default_factory=lambda: RangeSet(()))


@dataclass(frozen=True)
class FreezeCfg:
    tags: tuple[str, ...] = ()
    single: str = "bake"  # bake | promote | drop | keep
    contextual: str = "promote"  # promote | drop | keep
    promote_as: str = "rlig"
    drop: tuple[str, ...] = ()
    exclude: Mapping[str, RangeSet] = field(default_factory=dict)


@dataclass(frozen=True)
class UiCfg:
    """Sarasa-UI-style typographic defaults, applied to the merged font."""

    tnum: bool = True
    tnum_exclude: RangeSet = field(default_factory=lambda: RangeSet(((0x002D, 0x002D),)))
    # "latin" pulls quotes/punctuation from the donor (half-width, Sarasa UI).
    # "base" keeps the CJK punctuation (full-width, Sarasa Gothic).
    quote_source: str = "latin"
    # UI style variant: trim both side bearings of these quotes and tighten line spacing.
    quote_ranges: RangeSet = DEFAULT_UI_QUOTE_RANGES
    quote_margin: int = 20
    line_gap: int = -50


@dataclass(frozen=True)
class MonoCfg:
    """Mono style variant: force non-CJK advances to ``ratio * CJK advance``."""

    ranges: RangeSet | None = None  # None -> merge.donor_ranges
    ratio: float = 0.5
    cjk_reference: str = "U+4E2D"
    fit: str = "center"  # center | scale


@dataclass(frozen=True)
class ComboCfg:
    id: str
    base: str
    override: str
    name: str
    postscript_prefix: str
    variants: tuple[str, ...]
    names: Mapping[str, Mapping[str, str]] = field(default_factory=dict)


@dataclass(frozen=True)
class MetricsCfg:
    ascender: int | None = None
    descender: int | None = None
    line_gap: int | None = None
    typo_ascender: int | None = None
    typo_descender: int | None = None
    typo_line_gap: int | None = None
    win_ascent: int | None = None
    win_descent: int | None = None


@dataclass(frozen=True)
class VerifyCfg:
    required_chars: tuple[str, ...] = ("A", "a", "0", "中", "あ", "한", "→", "…", "—")
    min_glyphs: int = 1000
    max_size_mb: float = 80.0


@dataclass(frozen=True)
class Config:
    path: Path
    sha256: str
    project: ProjectCfg
    output: OutputCfg
    family: FamilyCfg
    sources: Mapping[str, SourceCfg]
    combos: tuple[ComboCfg, ...]
    merge: MergeCfg
    freeze: Mapping[str, FreezeCfg]
    ui: UiCfg
    mono: MonoCfg
    metrics: MetricsCfg
    verify: VerifyCfg

    def source(self, role: str) -> SourceCfg:
        matches = [s for s in self.sources.values() if s.role == role]
        if len(matches) != 1:
            raise ConfigError(f"expected exactly one source with role={role!r}, found {len(matches)}")
        return matches[0]

    def combo(self, combo_id: str) -> ComboCfg:
        for combo in self.combos:
            if combo.id == combo_id:
                return combo
        raise ConfigError(f"unknown combo {combo_id!r}")

    def combo_sources(self, combo: ComboCfg) -> tuple[SourceCfg, SourceCfg]:
        return self.sources[combo.base], self.sources[combo.override]


def _req(table: Mapping[str, Any], key: str, where: str) -> Any:
    if key not in table:
        raise ConfigError(f"missing required key {key!r} in [{where}]")
    return table[key]


def _str_tuple(value: Any, where: str) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
        return tuple(value)
    raise ConfigError(f"[{where}] must be a string or an array of strings")


def _parse_rangeset(value: Any, where: str) -> RangeSet:
    if value is None:
        return RangeSet(())
    try:
        return RangeSet.parse(_str_tuple(value, where))
    except ValueError as exc:
        raise ConfigError(f"[{where}] {exc}") from exc


def _parse_variants(value: Any, where: str) -> tuple[str, ...]:
    variants = _str_tuple(value, where)
    unknown = [variant for variant in variants if variant not in STYLE_VARIANTS]
    if unknown:
        known = ", ".join(STYLE_VARIANTS)
        raise ConfigError(f"[{where}] unknown style variant(s) {unknown}; choose from: {known}")
    if not variants:
        raise ConfigError(f"[{where}] must list at least one style variant")
    return variants


def _parse_freeze(raw: Mapping[str, Any], where: str) -> FreezeCfg:
    tags = _str_tuple(raw.get("tags", []), where)
    for tag in tags + _str_tuple(raw.get("drop", []), where):
        if len(tag) != 4:
            raise ConfigError(f"[{where}] OpenType feature tags must be 4 characters, got {tag!r}")
    for key in ("single", "contextual"):
        value = raw.get(key, "bake" if key == "single" else "promote")
        if value not in {"bake", "promote", "drop", "keep"}:
            raise ConfigError(f"[{where}.{key}] must be bake|promote|drop|keep")
    promote_as = raw.get("promote_as", "rlig")
    if len(promote_as) != 4:
        raise ConfigError(f"[{where}.promote_as] must be a 4 character feature tag")
    exclude = {
        tag: _parse_rangeset(specs, f"{where}.exclude.{tag}") for tag, specs in raw.get("exclude", {}).items()
    }
    return FreezeCfg(
        tags=tags,
        single=raw.get("single", "bake"),
        contextual=raw.get("contextual", "promote"),
        promote_as=promote_as,
        drop=_str_tuple(raw.get("drop", []), where),
        exclude=exclude,
    )


def _has_template_fields(template: str) -> bool:
    return bool(_TEMPLATE_FIELD_RE.search(template))


def _render_template(template: str, fields: Mapping[str, str], where: str) -> str:
    try:
        return template.format_map(fields)
    except KeyError as exc:
        raise ConfigError(f"[{where}] unknown template field {exc.args[0]!r}; available: {', '.join(sorted(fields))}") from None
    except ValueError as exc:  # unbalanced braces
        raise ConfigError(f"[{where}] invalid template {template!r}: {exc}") from exc


def _sanitize_identifier(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value)


def _camel(value: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[^A-Za-z0-9]+", value) if part)


def _resolve_combo_names(
    global_names: Mapping[str, Mapping[str, str]],
    combo_names: Mapping[str, Any],
    fields: Mapping[str, str],
    where: str,
    auto_suffix: str | None = None,
) -> dict[str, dict[str, str]]:
    merged: dict[str, Any] = {locale: dict(values) for locale, values in global_names.items()}
    for locale, values in combo_names.items():
        if not isinstance(values, dict) or "family" not in values:
            raise ConfigError(f"[{where}.names.{locale}] must define family")
        merged[locale] = {**merged.get(locale, {}), **values}
    resolved: dict[str, dict[str, str]] = {}
    for locale, values in merged.items():
        if "family" not in values:
            raise ConfigError(f"[family.names.{locale}] must define family")
        resolved[locale] = {}
        for key, value in values.items():
            rendered = _render_template(str(value), fields, f"{where}.names.{locale}")
            if auto_suffix and key == "family" and not _has_template_fields(str(value)):
                rendered = f"{rendered} {auto_suffix}"
            resolved[locale][str(key)] = rendered
    return resolved


def _build_combos(
    raw_combos: Any,
    sources: Mapping[str, SourceCfg],
    family: FamilyCfg,
    default_variants: tuple[str, ...],
) -> tuple[ComboCfg, ...]:
    bases = [source for source in sources.values() if source.role == "base"]
    donors = [source for source in sources.values() if source.role == "donor"]

    auto = raw_combos is None
    if auto:
        pairs = [(base.id, donor.id) for base in bases for donor in donors]
        rows: list[dict[str, Any]] = [{} for _ in pairs]
    else:
        if not isinstance(raw_combos, list) or not raw_combos:
            raise ConfigError("[[combos]] must define at least one combination")
        rows = []
        pairs = []
        for row in raw_combos:
            if not isinstance(row, dict):
                raise ConfigError("[[combos]] entries must be tables")
            base = _req(row, "base", "combos")
            override = _req(row, "override", "combos")
            if base not in sources or sources[base].role != "base":
                raise ConfigError(f"[combos].base {base!r} must reference a role=\"base\" source")
            if override not in sources or sources[override].role != "donor":
                raise ConfigError(f"[combos].override {override!r} must reference a role=\"override\"/\"donor\" source")
            rows.append(row)
            pairs.append((base, override))

    if not pairs:
        raise ConfigError("no combo can be built: define at least one base source and one override source")

    combos: list[ComboCfg] = []
    seen_ids: set[str] = set()
    seen_prefixes: set[str] = set()
    seen_family_names: dict[str, set[str]] = {}
    multi = len(pairs) > 1

    for row, (base_id, override_id) in zip(rows, pairs):
        where = f"combos[{base_id}->{override_id}]"
        base = sources[base_id]
        donor = sources[override_id]
        fields = {
            "base": base.label or base.id,
            "override": donor.label or donor.id,
            "base_id": base.id,
            "override_id": donor.id,
            "name": "",
            "variant": "",
        }

        combo_id = str(row.get("id") or f"{base_id}--{override_id}")
        if not _COMBO_ID_RE.match(combo_id):
            raise ConfigError(f"[{where}] id {combo_id!r} may only contain letters, digits, '.', '-' and '_'")
        if combo_id in seen_ids:
            raise ConfigError(f"duplicate combo id {combo_id!r}")
        seen_ids.add(combo_id)
        fields["name"] = combo_id

        name_template = str(row.get("name") or family.name)
        name = _render_template(name_template, fields, where)
        if auto and multi and not _has_template_fields(name_template):
            name = f"{name} {fields['base']} × {fields['override']}"

        prefix_template = str(row.get("postscript_prefix") or family.postscript_prefix)
        prefix = _render_template(prefix_template, fields, where)
        if auto and multi and not _has_template_fields(prefix_template):
            prefix = f"{prefix}{_camel(base.id)}{_camel(donor.id)}"
        prefix = _sanitize_identifier(prefix)
        if not prefix:
            raise ConfigError(f"[{where}] postscript_prefix {prefix_template!r} is empty after sanitising")
        if prefix in seen_prefixes:
            raise ConfigError(f"duplicate postscript_prefix {prefix!r}; give each combo a distinct one")
        seen_prefixes.add(prefix)
        fields["name"] = name

        variants = _parse_variants(row.get("variants", default_variants), f"{where}.variants")
        auto_suffix = f"{fields['base']} × {fields['override']}" if auto and multi else None
        names = _resolve_combo_names(family.names, row.get("names", {}), fields, where, auto_suffix)
        combo = ComboCfg(
            id=combo_id,
            base=base_id,
            override=override_id,
            name=name,
            postscript_prefix=prefix,
            variants=variants,
            names=names,
        )
        for locale, values in names.items():
            seen_family_names.setdefault(locale, set())
            family_name = values["family"]
            if family_name in seen_family_names[locale]:
                raise ConfigError(
                    f"duplicate {locale} family name {family_name!r} across combos; "
                    "use {name}/{base}/{override} placeholders in family.names"
                )
            seen_family_names[locale].add(family_name)
        combos.append(combo)

    return tuple(combos)


def load_config(path: str | Path) -> Config:
    path = Path(path)
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise ConfigError(f"cannot read config {path}: {exc}") from exc
    try:
        data = tomllib.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot parse {path}: {exc}") from exc

    schema_version = data.get("schema_version", 2)
    if schema_version != 2:
        raise ConfigError(f"unsupported schema_version {schema_version!r}; this build supports 2")

    project_raw = data.get("project", {})
    if not isinstance(project_raw, dict):
        raise ConfigError("[project] must be a table")
    license_id = str(project_raw.get("license", "OFL-1.1"))
    if license_id not in LICENSE_MAP:
        supported = ", ".join(sorted(LICENSE_MAP))
        raise ConfigError(f"[project.license] {license_id!r} is not supported; choose one of: {supported}")
    project = ProjectCfg(
        id=_req(project_raw, "id", "project"),
        name=_req(project_raw, "name", "project"),
        description=project_raw.get("description", ""),
        license=license_id,
    )

    output_raw = data.get("output", {})
    output = OutputCfg(
        dir=output_raw.get("dir", "dist"),
        hinting=output_raw.get("hinting", "both"),
        hint_args=_str_tuple(output_raw.get("hint_args", ["--no-info"]), "output.hint_args"),
        variants=_parse_variants(output_raw.get("variants", ["default"]), "output.variants"),
        keep_intermediate=bool(output_raw.get("keep_intermediate", False)),
    )
    _ = output.hinting_variants  # validate early

    fam_raw = _req(data, "family", "root")
    names_raw = fam_raw.get("names", {})
    if "en_US" not in names_raw:
        names_raw = {"en_US": {"family": fam_raw.get("name", project.name)}, **names_raw}
    names: dict[str, dict[str, str]] = {}
    for locale, values in names_raw.items():
        if not isinstance(values, dict) or "family" not in values:
            raise ConfigError(f"[family.names.{locale}] must define family")
        names[locale] = {str(k): str(v) for k, v in values.items()}
    weight_classes = {str(k): int(v) for k, v in fam_raw.get("weight_classes", {}).items()}
    weights_raw = fam_raw.get("weights", "auto")
    weights: tuple[str, ...] | None
    if isinstance(weights_raw, str) and weights_raw == "auto":
        weights = None
    else:
        weights = _str_tuple(weights_raw, "family.weights")
        for style in weights:
            if style not in WEIGHT_CLASSES and style not in weight_classes:
                raise ConfigError(f"[family.weights] unknown weight {style!r}")
    family = FamilyCfg(
        name=_req(fam_raw, "name", "family"),
        postscript_prefix=_req(fam_raw, "postscript_prefix", "family"),
        version=str(fam_raw.get("version", "1.000")),
        weights=weights,
        style_candidates=_str_tuple(fam_raw.get("style_candidates", list(DEFAULT_STYLE_CANDIDATES)), "family.style_candidates"),
        vendor_id=str(fam_raw.get("vendor_id", "FUSN")),
        designer=str(fam_raw.get("designer", "")),
        copyright=str(fam_raw.get("copyright", "")),
        license_url=str(fam_raw.get("license_url", "")) or LICENSE_MAP[license_id]["url"],
        names=names,
        weight_classes=weight_classes,
    )

    source_rows = data.get("sources")
    if not isinstance(source_rows, list) or not source_rows:
        raise ConfigError("[[sources]] must define at least one source")
    sources: dict[str, SourceCfg] = {}
    for row in source_rows:
        sid = _req(row, "id", "sources")
        if sid in sources:
            raise ConfigError(f"duplicate source id {sid!r}")
        role = str(row.get("role", "donor"))
        if role == "override":
            role = "donor"
        if role not in {"base", "donor"}:
            raise ConfigError(f"[sources.{sid}] role must be base|override")
        archive = row.get("archive", "auto")
        if archive not in {"auto", "zip", "7z", "raw"}:
            raise ConfigError(f"[sources.{sid}] archive must be auto|zip|7z|raw")
        sources[sid] = SourceCfg(
            id=sid,
            role=role,
            repo=_req(row, "repo", f"sources.{sid}"),
            asset=_req(row, "asset", f"sources.{sid}"),
            release=str(row.get("release", "latest")),
            archive=archive,
            member=str(row.get("member", "")),
            weight_map={str(k): str(v) for k, v in row.get("weight_map", {}).items()},
            strip_hints=bool(row.get("strip_hints", True)),
            label=str(row.get("label", "")),
        )
    if not any(source.role == "base" for source in sources.values()):
        raise ConfigError("at least one source must have role = 'base'")
    if not any(source.role == "donor" for source in sources.values()):
        raise ConfigError("at least one source must have role = 'override'")

    merge_raw = data.get("merge", {})
    if "base" in merge_raw or "donor" in merge_raw:
        raise ConfigError("[merge].base / [merge].donor are no longer supported; assign base/override in [[combos]]")
    donor_ranges = _parse_rangeset(merge_raw.get("donor_ranges"), "merge.donor_ranges")
    if not donor_ranges:
        raise ConfigError("[merge] donor_ranges is required (codepoints taken from the override font)")
    merge = MergeCfg(
        donor_ranges=donor_ranges,
        drop_tables=_str_tuple(merge_raw.get("drop_tables", ["DSIG"]), "merge.drop_tables"),
        upem=merge_raw.get("upem"),
        drop_base_ranges=_parse_rangeset(merge_raw.get("drop_base_ranges"), "merge.drop_base_ranges"),
    )

    freeze: dict[str, FreezeCfg] = {}
    for sid, raw in data.get("freeze", {}).items():
        if sid not in sources:
            raise ConfigError(f"[freeze.{sid}] references unknown source")
        freeze[sid] = _parse_freeze(raw, f"freeze.{sid}")

    ui_raw = data.get("ui", {})
    ui = UiCfg(
        tnum=bool(ui_raw.get("tnum", True)),
        tnum_exclude=_parse_rangeset(ui_raw.get("tnum_exclude", ["U+002D"]), "ui.tnum_exclude"),
        quote_source=ui_raw.get("quote_source", "latin"),
        quote_ranges=_parse_rangeset(ui_raw.get("quote_ranges", DEFAULT_UI_QUOTE_RANGES.as_specs()), "ui.quote_ranges"),
        quote_margin=int(ui_raw.get("quote_margin", 20)),
        line_gap=int(ui_raw.get("line_gap", -50)),
    )
    if ui.quote_source not in {"latin", "base"}:
        raise ConfigError("[ui].quote_source must be latin|base")
    if ui.quote_margin < 0:
        raise ConfigError("[ui].quote_margin must be >= 0")

    mono_raw = data.get("mono", {})
    fit = mono_raw.get("fit", "center")
    if fit not in {"center", "scale"}:
        raise ConfigError("[mono].fit must be center|scale")
    ratio = float(mono_raw.get("ratio", 0.5))
    if not 0 < ratio <= 1:
        raise ConfigError("[mono].ratio must be in (0, 1]")
    cjk_reference = str(mono_raw.get("cjk_reference", "U+4E2D"))
    try:
        parse_range(cjk_reference)
    except ValueError as exc:
        raise ConfigError(f"[mono].cjk_reference {cjk_reference!r}: {exc}") from exc
    mono = MonoCfg(
        ranges=_parse_rangeset(mono_raw.get("ranges"), "mono.ranges") if "ranges" in mono_raw else None,
        ratio=ratio,
        cjk_reference=cjk_reference,
        fit=fit,
    )

    metrics_raw = data.get("metrics", {})
    metrics = MetricsCfg(**{k: metrics_raw.get(k) for k in MetricsCfg.__dataclass_fields__})  # type: ignore[arg-type]

    verify_raw = data.get("verify", {})
    verify = VerifyCfg(
        required_chars=_str_tuple(verify_raw.get("required_chars", list(VerifyCfg.required_chars)), "verify.required_chars"),
        min_glyphs=int(verify_raw.get("min_glyphs", 1000)),
        max_size_mb=float(verify_raw.get("max_size_mb", 80.0)),
    )

    placeholders = _collect_placeholders(data)
    if placeholders:
        lines = "\n".join(f"  {path} = {value}" for path, value in placeholders)
        raise ConfigError(
            "配置里还有未填充的占位符，请先替换成真实值：\n"
            f"{lines}\n"
            "参见 docs/quickstart.md 的「2. 填充配置」。"
        )

    combos = _build_combos(data.get("combos"), sources, family, output.variants)

    return Config(
        path=path,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        project=project,
        output=output,
        family=family,
        sources=sources,
        combos=combos,
        merge=merge,
        freeze=freeze,
        ui=ui,
        mono=mono,
        metrics=metrics,
        verify=verify,
    )


def resolve_weights(
    cfg: Config,
    available: Mapping[str, set[str]],
    combo: ComboCfg | None = None,
) -> tuple[str, ...]:
    """Return the canonical weights present in the combo's base and override.

    ``available`` maps source id -> set of canonical styles that actually exist
    upstream (as archive members). ``family.weights`` overrides detection.
    """

    if cfg.family.weights is not None:
        return cfg.family.weights
    if combo is not None:
        source_ids = (combo.base, combo.override)
    else:
        source_ids = tuple(cfg.sources)
    picked: list[str] = []
    for style in cfg.family.style_candidates:
        if all(style in available.get(sid, set()) for sid in source_ids):
            picked.append(style)
    if not picked:
        raise ConfigError("no weight exists in every source; check member patterns in [[sources]]")
    return tuple(picked)
