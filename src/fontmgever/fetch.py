"""Download upstream release assets and pull a single font out of an archive.

Everything is cached under ``.cache/`` and keyed by repo + tag + asset name, so
a matrix job that only needs one weight still benefits from ``actions/cache``
and repeated local builds do not re-download 40 MB archives.
"""

from __future__ import annotations

import fnmatch
import hashlib
import shutil
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .config import Config, SourceCfg
from .errors import FetchError
from .upstream import Asset, GitHubClient, Release


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(asset: Asset, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if (
        dest.exists()
        and dest.stat().st_size == asset.size
        and asset.size > 0
        and (not asset.sha256 or _sha256(dest) == asset.sha256)
    ):
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(asset.url, headers={"User-Agent": "fontmgever/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as fh:
            shutil.copyfileobj(resp, fh, length=1 << 20)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise FetchError(f"download failed: {asset.url}: {exc}") from exc
    if asset.size and tmp.stat().st_size != asset.size:
        tmp.unlink(missing_ok=True)
        raise FetchError(f"size mismatch for {asset.url}: expected {asset.size}, got {tmp.stat().st_size}")
    if asset.sha256 and _sha256(tmp) != asset.sha256:
        tmp.unlink(missing_ok=True)
        raise FetchError(f"sha256 mismatch for {asset.url}")
    tmp.replace(dest)
    return dest


def archive_kind(source: SourceCfg, asset_name: str | None = None) -> str:
    if source.archive != "auto":
        return source.archive
    lower = (asset_name or source.asset).lower()
    if lower.endswith(".7z"):
        return "7z"
    if lower.endswith(".zip"):
        return "zip"
    return "raw"


def list_members(path: Path, kind: str) -> list[str]:
    if kind == "zip":
        with zipfile.ZipFile(path) as zf:
            return [n for n in zf.namelist() if not n.endswith("/")]
    if kind == "7z":
        try:
            import py7zr
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise FetchError("reading .7z requires py7zr (pip install py7zr)") from exc
        with py7zr.SevenZipFile(path) as zf:
            return [n for n in zf.getnames() if not n.endswith("/")]
    if kind == "raw":
        return [path.name]
    raise FetchError(f"unsupported archive kind {kind!r}")


def _matches(member: str, pattern: str) -> bool:
    member = member.replace("\\", "/")
    if "/" not in pattern:
        return fnmatch.fnmatchcase(PurePosixPath(member).name, pattern)
    return fnmatch.fnmatchcase(member, pattern)


def match_member(members: list[str], pattern: str) -> str | None:
    exact = [m for m in members if m.replace("\\", "/") == pattern]
    if exact:
        return exact[0]
    hits = [m for m in members if _matches(m, pattern)]
    if not hits:
        return None
    if len(hits) > 1:
        shown = "\n  ".join(sorted(hits)[:12])
        raise FetchError(f"member pattern {pattern!r} is ambiguous ({len(hits)} matches):\n  {shown}")
    return hits[0]


def extract_member(archive: Path, kind: str, member: str, dest_dir: Path) -> Path:
    if kind == "raw":
        return archive
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / PurePosixPath(member.replace("\\", "/")).name
    if out.exists() and out.stat().st_size > 0:
        return out
    if kind == "zip":
        with zipfile.ZipFile(archive) as zf, zf.open(member) as src, out.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=1 << 20)
        return out
    if kind == "7z":
        import py7zr

        with py7zr.SevenZipFile(archive) as zf:
            zf.extract(path=dest_dir, targets=[member])
        extracted = dest_dir / member
        if not extracted.exists():
            # Some archives normalise separators; fall back to the basename.
            extracted = dest_dir / PurePosixPath(member).name
        if not extracted.exists():
            raise FetchError(f"7z extraction of {member!r} produced no file")
        if extracted != out:
            shutil.move(str(extracted), str(out))
        return out
    raise FetchError(f"unsupported archive kind {kind!r}")


@dataclass
class SourceMaterial:
    """A downloaded release plus the list of files inside its asset."""

    source: SourceCfg
    release: Release
    asset: Asset
    archive: Path
    kind: str
    members: list[str]

    def styles(self, candidates: tuple[str, ...]) -> set[str]:
        found: set[str] = set()
        for style in candidates:
            pattern = self.source.member_for(style)
            try:
                if match_member(self.members, pattern):
                    found.add(style)
            except FetchError:
                found.add(style)  # ambiguous is still "present"; resolve later
        return found

    def file_for(self, style: str, dest_dir: Path) -> Path:
        if self.kind == "raw":
            return self.archive
        pattern = self.source.member_for(style)
        member = match_member(self.members, pattern)
        if member is None:
            ttf_like = [m for m in self.members if m.lower().endswith((".ttf", ".otf", ".otc"))][:15]
            hint = ("\n  archive font files:\n  " + "\n  ".join(ttf_like)) if ttf_like else ""
            raise FetchError(
                f"{self.source.repo}@{self.release.tag}: no member matches {pattern!r} "
                f"for style {style!r}{hint}"
            )
        return extract_member(self.archive, self.kind, member, dest_dir)


def materialize(cfg: Config, client: GitHubClient, cache_dir: Path = Path(".cache")) -> dict[str, SourceMaterial]:
    """Ensure every source's release asset is present and inspect its members."""

    materials: dict[str, SourceMaterial] = {}
    for sid, source in cfg.sources.items():
        release = client.release(source.repo, source.release)
        asset = release.resolve_asset(source.asset)
        archive = download(asset, cache_dir / "downloads" / source.repo.replace("/", "_") / release.tag / asset.name)
        kind = archive_kind(source, asset.name)
        members = list_members(archive, kind)
        materials[sid] = SourceMaterial(
            source=source, release=release, asset=asset, archive=archive, kind=kind, members=members
        )
    return materials
