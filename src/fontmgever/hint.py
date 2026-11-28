"""Optional hinting with ttfautohint.

Why ttfautohint and not Sarasa's approach?  Sarasa Gothic ships its own
CJK-aware hinter (``@chlorophytum/cli``) with one JSON config per weight, which
is a large project of its own.  ttfautohint is the portable, packageable
equivalent for a generic template; it is excellent for Latin and acceptable for
CJK at UI sizes.  Hinting stays optional: the pipeline always emits an unhinted
font and can emit a hinted sibling.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from fontTools.ttLib import TTFont

from .errors import HintError


def ttfautohint_path() -> str | None:
    return shutil.which("ttfautohint")


def hint_file(src: Path, dst: Path, args: tuple[str, ...] = ("--no-info",), timeout: int = 3600) -> Path:
    exe = ttfautohint_path()
    if not exe:
        raise HintError(
            "ttfautohint is not installed. Install it (apt: ttfautohint, brew: ttfautohint, "
            "Windows: https://freetype.org/ttfautohint/) or set output.hinting = 'none'."
        )
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [exe, *args, str(src), str(dst)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise HintError(f"ttfautohint timed out after {timeout}s on {src.name}") from exc
    if proc.returncode != 0 or not dst.exists():
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-12:]
        raise HintError(f"ttfautohint failed ({proc.returncode}) on {src.name}:\n" + "\n".join(tail))
    return dst


def is_hinted(font: TTFont) -> bool:
    if "fpgm" in font or "prep" in font:
        return True
    if "glyf" not in font:
        return False
    for glyph in font["glyf"].glyphs.values():
        program = getattr(glyph, "program", None)
        if program is not None and len(program.getBytecode()) > 0:
            return True
    return False
