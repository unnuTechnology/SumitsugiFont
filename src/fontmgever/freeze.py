"""OpenType feature freezing.

Three operations are supported, matching what real fusion projects do:

``bake``
    Apply a *single substitution* feature to the cmap and delete the feature
    record.  This is how Sarasa Gothic freezes Inter's ``cv10`` (G with a spur)
    and ``ss03``, and how its UI variant freezes ``tnum``.

``promote``
    Keep the lookups but re-register them under an always-on feature tag
    (``rlig`` by default) and remove the original record.  This is the only
    honest way to "freeze" contextual or ligature features such as ``calt`` or
    ``dlig``: their substitutions depend on a character sequence and cannot be
    represented in a cmap.

``drop``
    Remove the feature records entirely (lookups are pruned later by the
    subsetter), so applications cannot enable them.

The functions operate on a loaded ``TTFont`` and never touch outlines.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.otTables import Feature, FeatureRecord

from .config import FreezeCfg
from .errors import FreezeError
from .ranges import RangeSet


@dataclass
class FreezeAction:
    tag: str
    strategy: str
    lookups: int = 0
    changed: int = 0
    promoted_as: str | None = None


@dataclass
class FreezeReport:
    actions: list[FreezeAction] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "actions": [
                {
                    "tag": a.tag,
                    "strategy": a.strategy,
                    "lookups": a.lookups,
                    "changed": a.changed,
                    "promoted_as": a.promoted_as,
                }
                for a in self.actions
            ]
        }


def _gsub(font: TTFont):
    if "GSUB" not in font:
        return None
    table = font["GSUB"].table
    if not getattr(table, "FeatureList", None):
        return None
    return table


def feature_tags(font: TTFont) -> list[str]:
    table = _gsub(font)
    if table is None:
        return []
    return sorted({r.FeatureTag for r in table.FeatureList.FeatureRecord})


def _lookup_indices(table, tag: str) -> list[int]:
    indices: list[int] = []
    for record in table.FeatureList.FeatureRecord:
        if record.FeatureTag != tag:
            continue
        for index in record.Feature.LookupListIndex or []:
            if index not in indices:
                indices.append(index)
    return indices


def _single_mapping(lookup) -> dict[str, str] | None:
    """Return the glyph mapping of a type-1 (possibly extension) lookup."""

    subtables = getattr(lookup, "SubTable", [])
    mapping: dict[str, str] = {}
    for subtable in subtables:
        target = subtable
        if getattr(lookup, "LookupType", None) == 7:
            target = getattr(subtable, "ExtSubTable", None)
            if target is None or getattr(target, "LookupType", None) != 1:
                return None
        if getattr(target, "LookupType", 1) != 1:
            return None
        sub_map = getattr(target, "mapping", None)
        if sub_map is None:
            return None
        mapping.update(sub_map)
    return mapping


def _is_single_substitution(lookup) -> bool:
    return _single_mapping(lookup) is not None


def _format_tag(tag: str) -> str:
    return repr(tag)


def _iter_langsys(table):
    script_list = getattr(table, "ScriptList", None)
    if script_list is None:
        return
    for script_record in script_list.ScriptRecord:
        script = script_record.Script
        if getattr(script, "DefaultLangSys", None) is not None:
            yield script.DefaultLangSys
        for lang_record in getattr(script, "LangSysRecord", []) or []:
            yield lang_record.LangSys


def _rewrite_feature_list(table, remove: set[str], promote: dict[str, tuple[str, list[int]]]) -> None:
    """Remove feature tags and/or add promoted lookups, then rebuild indices.

    ``promote`` maps removed tag -> (new tag, lookup indices).  Scripts that
    referenced a removed tag are pointed at the promoted tag instead.
    """

    records = list(table.FeatureList.FeatureRecord)
    old_index_to_tag = {i: r.FeatureTag for i, r in enumerate(records)}

    kept: list[FeatureRecord] = []
    added: dict[str, FeatureRecord] = {}
    for record in records:
        tag = record.FeatureTag
        if tag in remove:
            continue
        if tag in promote and promote[tag][0] == tag:
            # Re-registering under the same tag: just extend the lookup list.
            indices = list(record.Feature.LookupListIndex or [])
            for index in promote[tag][1]:
                if index not in indices:
                    indices.append(index)
            record.Feature.LookupListIndex = indices
            record.Feature.LookupCount = len(indices)
        kept.append(record)

    for old_tag, (new_tag, lookups) in promote.items():
        if new_tag == old_tag:
            continue
        record = next((r for r in kept if r.FeatureTag == new_tag), None)
        if record is None:
            record = FeatureRecord()
            record.FeatureTag = new_tag
            record.Feature = Feature()
            record.Feature.FeatureParams = None
            record.Feature.LookupListIndex = []
            record.Feature.LookupCount = 0
            kept.append(record)
        indices = list(record.Feature.LookupListIndex or [])
        for index in lookups:
            if index not in indices:
                indices.append(index)
        record.Feature.LookupListIndex = indices
        record.Feature.LookupCount = len(indices)
        added[new_tag] = record

    kept.sort(key=lambda r: r.FeatureTag)
    new_index_by_tag: dict[str, int] = {}
    for index, record in enumerate(kept):
        new_index_by_tag.setdefault(record.FeatureTag, index)

    # Map old feature index -> new feature index (by tag, not by record).
    old_to_new: dict[int, int] = {}
    for old_index, tag in old_index_to_tag.items():
        if tag in new_index_by_tag and tag not in remove:
            old_to_new[old_index] = new_index_by_tag[tag]
        elif tag in promote:
            old_to_new[old_index] = new_index_by_tag[promote[tag][0]]

    for langsys in _iter_langsys(table):
        new_features: list[int] = []
        for old_index in langsys.FeatureIndex or []:
            new_index = old_to_new.get(old_index)
            if new_index is not None and new_index not in new_features:
                new_features.append(new_index)
        for old_index in list(langsys.FeatureIndex or []):
            tag = old_index_to_tag.get(old_index)
            if tag in promote:
                promoted_index = new_index_by_tag[promote[tag][0]]
                if promoted_index not in new_features:
                    new_features.append(promoted_index)
        langsys.FeatureIndex = new_features
        langsys.FeatureCount = len(new_features)
        req = getattr(langsys, "ReqFeatureIndex", 0xFFFF)
        if req != 0xFFFF:
            mapped = old_to_new.get(req)
            langsys.ReqFeatureIndex = mapped if mapped is not None else 0xFFFF

    table.FeatureList.FeatureRecord = kept
    table.FeatureList.FeatureCount = len(kept)


def remove_features(font: TTFont, tags: list[str]) -> int:
    table = _gsub(font)
    if table is None or not tags:
        return 0
    present = {t for t in tags if _lookup_indices(table, t)}
    if present:
        _rewrite_feature_list(table, present, {})
    return len(present)


def bake_feature(font: TTFont, tag: str, exclude: RangeSet | None = None) -> FreezeAction:
    """Apply a single-substitution feature to the font's cmaps."""

    table = _gsub(font)
    if table is None:
        return FreezeAction(tag=tag, strategy="bake", changed=0)

    indices = _lookup_indices(table, tag)
    if not indices:
        return FreezeAction(tag=tag, strategy="bake", changed=0)

    mappings: dict[str, str] = {}
    for index in indices:
        lookup = table.LookupList.Lookup[index]
        mapping = _single_mapping(lookup)
        if mapping is None:
            raise FreezeError(
                f"feature {_format_tag(tag)} is not a single substitution and cannot be baked; "
                f"set contextual = 'promote' (or 'drop') for this source"
            )
        mappings.update(mapping)

    changed = 0
    for subtable in font["cmap"].tables:
        if not subtable.isUnicode():
            continue
        cmap_dict = getattr(subtable, "cmap", None)
        if not cmap_dict:
            continue
        for codepoint in list(cmap_dict):
            if exclude is not None and codepoint in exclude:
                continue
            glyph = cmap_dict[codepoint]
            target = glyph
            for _ in range(8):  # feature chaining guard
                nxt = mappings.get(target)
                if nxt is None or nxt == target:
                    break
                target = nxt
            if target != glyph:
                cmap_dict[codepoint] = target
                changed += 1

    # Remove the feature even when every codepoint was excluded: freezing means
    # the application must not be able to toggle it back on.
    _rewrite_feature_list(table, {tag}, {})
    return FreezeAction(tag=tag, strategy="bake", lookups=len(indices), changed=changed)


def promote_feature(font: TTFont, tag: str, as_tag: str = "rlig") -> FreezeAction:
    table = _gsub(font)
    if table is None:
        return FreezeAction(tag=tag, strategy="promote", promoted_as=as_tag)
    indices = _lookup_indices(table, tag)
    if not indices:
        return FreezeAction(tag=tag, strategy="promote", lookups=0, promoted_as=as_tag)
    _rewrite_feature_list(table, {tag} if tag != as_tag else set(), {tag: (as_tag, indices)})
    return FreezeAction(tag=tag, strategy="promote", lookups=len(indices), promoted_as=as_tag)


def apply_freeze(font: TTFont, cfg: FreezeCfg, *, tnum: bool = False, tnum_exclude: RangeSet | None = None) -> FreezeReport:
    """Run a freeze plan over a donor font (before merging)."""

    report = FreezeReport()
    if tnum:
        report.actions.append(bake_feature(font, "tnum", tnum_exclude))

    table = _gsub(font)
    for tag in cfg.tags:
        if table is not None and not _lookup_indices(table, tag):
            report.actions.append(FreezeAction(tag=tag, strategy="bake", changed=0))
            continue
        indices = _lookup_indices(table, tag) if table is not None else []
        is_single = all(_is_single_substitution(table.LookupList.Lookup[i]) for i in indices)
        strategy = cfg.single if is_single else cfg.contextual
        if strategy == "keep":
            report.actions.append(FreezeAction(tag=tag, strategy="keep", lookups=len(indices)))
        elif strategy == "drop":
            remove_features(font, [tag])
            report.actions.append(FreezeAction(tag=tag, strategy="drop", lookups=len(indices)))
        elif strategy == "bake":
            if not is_single:
                raise FreezeError(
                    f"feature {_format_tag(tag)} contains contextual/ligature lookups and cannot be baked; "
                    f"use contextual = 'promote'"
                )
            report.actions.append(bake_feature(font, tag, cfg.exclude.get(tag)))
        elif strategy == "promote":
            report.actions.append(promote_feature(font, tag, cfg.promote_as))
        else:  # pragma: no cover - validated by config
            raise FreezeError(f"unknown freeze strategy {strategy!r}")

    for tag in cfg.drop:
        remove_features(font, [tag])
        report.actions.append(FreezeAction(tag=tag, strategy="drop"))
    return report
