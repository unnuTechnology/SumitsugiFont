"""Build a clean name table for the fused family.

Naming follows the standard RIBBI/typographic split:

* nameID 1/2 hold a legacy family/style pair that Windows font menus can group
  (e.g. legacy family "Family SemiBold", style "Regular").
* nameID 16/17 always hold the typographic family and the real style name, so
  modern applications show one family with nine weights.
"""

from __future__ import annotations

from fontTools.ttLib import TTFont

from .config import LICENSE_MAP, Config

WINDOWS_LANG = {
    "en_US": 0x0409,
    "zh_CN": 0x0804,
    "zh_TW": 0x0404,
    "zh_HK": 0x0C04,
    "ja_JP": 0x0411,
    "ko_KR": 0x0412,
}

MAC_LANG = {"en_US": 0, "zh_CN": 33, "zh_TW": 19, "zh_HK": 19, "ja_JP": 11, "ko_KR": 23}

def _legacy_pair(family: str, style: str) -> tuple[str, str]:
    if style in {"Regular", "Bold", "Italic", "Bold Italic"}:
        return family, style
    return f"{family} {style}", "Regular"


def _set(name_table, name_id: int, value: str, locale: str) -> None:
    if not value:
        return
    win_lang = WINDOWS_LANG.get(locale, 0x0409)
    name_table.setName(value, name_id, 3, 1, win_lang)
    # Mac platform records only support MacRoman; non-Latin names are Windows-only.
    if locale == "en_US":
        try:
            value.encode("mac_roman")
        except UnicodeEncodeError:
            return
        name_table.setName(value, name_id, 1, 0, MAC_LANG.get(locale, 0))


def apply_naming(font: TTFont, cfg: Config, style: str, build_comment: str = "") -> dict[str, str]:
    family_cfg = cfg.family
    version = family_cfg.version
    ps_style = style.replace(" ", "")
    ps_name = f"{family_cfg.postscript_prefix}-{ps_style}"
    weight_class = family_cfg.weight_class(style)

    name_table = font["name"]
    name_table.names = []

    expected: dict[str, str] = {}
    for locale, values in family_cfg.names.items():
        family = values["family"]
        legacy_family, legacy_style = _legacy_pair(family, style)
        full_name = f"{family} {style}".strip()
        records = {
            1: legacy_family,
            2: legacy_style,
            3: f"{version};{family_cfg.vendor_id};{ps_name}",
            4: full_name,
            5: f"Version {version}",
            6: ps_name,
            8: "fontmgever",
            9: family_cfg.designer,
            10: cfg.project.description,
            13: LICENSE_MAP[cfg.project.license]["text"],
            14: family_cfg.license_url,
            16: family,
            17: style,
            21: family,
            22: style,
        }
        if locale == "en_US":
            records[0] = family_cfg.copyright
            expected = {"family": family, "style": style, "full": full_name, "postscript": ps_name}
        for name_id, value in records.items():
            if value:
                _set(name_table, name_id, str(value), locale)

    # nameID 10 is the human-readable description.  Keep it when the project
    # defines one; only fall back to the build comment for projects without a
    # description.  The full config hash still lives in build-info.json.
    if build_comment and not cfg.project.description:
        name_table.setName(build_comment[:200], 10, 3, 1, 0x0409)

    os2 = font["OS/2"]
    os2.usWeightClass = weight_class
    bold = weight_class >= 700
    os2.fsSelection = (os2.fsSelection & ~0x41) | (0x20 if bold else 0x40) | 0x80
    font["head"].macStyle = 0x01 if bold else 0
    font["post"].italicAngle = 0.0
    return expected
