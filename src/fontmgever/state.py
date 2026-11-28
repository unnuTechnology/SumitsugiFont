"""Upstream state tracking for the scheduled release watcher."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .config import Config
from .fetch import SourceMaterial
from .upstream import GitHubClient


def current_state(materials: dict[str, SourceMaterial]) -> dict:
    return {
        "schema": 1,
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sources": {
            sid: {
                "repo": material.source.repo,
                "tag": material.release.tag,
                "asset": material.source.asset,
                "size": next(
                    (a.size for a in material.release.assets.values() if a.name == material.source.asset), 0
                ),
                "sha256": next(
                    (a.sha256 for a in material.release.assets.values() if a.name == material.source.asset), None
                ),
            }
            for sid, material in materials.items()
        },
    }


def state_from_releases(cfg: Config, client: GitHubClient) -> dict:
    """Metadata-only equivalent of :func:`current_state`.

    The watcher runs hourly; it must not download 70+ MB of font archives just
    to compare a tag and an asset digest.  This resolves the releases via the
    API only.
    """

    sources: dict[str, dict] = {}
    for sid, source in cfg.sources.items():
        release = client.release(source.repo, source.release)
        asset = release.asset(source.asset)
        sources[sid] = {
            "repo": source.repo,
            "tag": release.tag,
            "asset": asset.name,
            "size": asset.size,
            "sha256": asset.sha256,
        }
    return {
        "schema": 1,
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sources": sources,
    }


def load_state(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def changed_sources(previous: dict, current: dict) -> list[str]:
    old = previous.get("sources", {})
    new = current.get("sources", {})
    return sorted(sid for sid in new if old.get(sid) != new.get(sid))


def write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def tags_from_materials(materials: dict[str, SourceMaterial]) -> dict[str, str]:
    return {sid: material.release.tag for sid, material in materials.items()}


def style_availability(cfg: Config, materials: dict[str, SourceMaterial]) -> dict[str, set[str]]:
    return {sid: material.styles(cfg.family.style_candidates) for sid, material in materials.items()}
