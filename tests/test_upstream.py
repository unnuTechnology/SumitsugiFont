from __future__ import annotations

import pytest

from fontmgever.config import SourceCfg
from fontmgever.errors import UpstreamError
from fontmgever.fetch import archive_kind
from fontmgever.upstream import Asset, Release


def _release(asset_names: list[str]) -> Release:
    assets = {name: Asset(name, f"https://example.invalid/{name}", 1) for name in asset_names}
    return Release("owner/repo", "v1", "v1", "2026-01-01T00:00:00Z", assets)


def test_asset_exact_name_wins_over_regex():
    release = _release(["font-1.0.zip", "font-2.0.zip", "font-1x0.zip"])
    assert release.resolve_asset("font-1.0.zip").name == "font-1.0.zip"


def test_asset_regex_matches_versioned_names():
    release = _release(["Inter-4.2.zip", "Inter-4.2.zip.sha256", "notes.txt"])
    assert release.resolve_asset(r"Inter-\d+\.\d+\.zip").name == "Inter-4.2.zip"
    with pytest.raises(UpstreamError, match="no asset matching"):
        release.resolve_asset("Inter")

    source = SourceCfg(id="latin", role="donor", repo="owner/repo", asset=r"Inter-.*\.zip")
    assert archive_kind(source, "Inter-4.2.zip") == "zip"


def test_asset_regex_conflicts_are_rejected():
    release = _release(["font-v1.zip", "font-v2.zip", "other.zip"])
    with pytest.raises(UpstreamError, match="ambiguous"):
        release.resolve_asset(r"font-v\d+\.zip")
    with pytest.raises(UpstreamError, match="no asset matching"):
        release.resolve_asset(r"font-v9\.zip")
    with pytest.raises(UpstreamError, match="invalid asset regex"):
        release.resolve_asset("[")
