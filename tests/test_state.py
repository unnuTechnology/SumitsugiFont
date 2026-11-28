from __future__ import annotations

from fontmgever.config import load_config
from fontmgever.state import changed_sources, state_from_releases
from fontmgever.upstream import Asset, Release


class FakeClient:
    def release(self, repo: str, ref: str = "latest") -> Release:
        if repo.endswith("/base"):
            return Release("example/base", "1.028", "1.028", "2026-01-01T00:00:00Z",
                           {"base.ttf": Asset("base.ttf", "https://example.invalid/b", 123, "abc")})
        return Release("example/donor", "v4.1", "v4.1", "2026-01-01T00:00:00Z",
                       {"donor.ttf": Asset("donor.ttf", "https://example.invalid/d", 456, "def")})


def test_state_from_releases_does_not_need_archives(config_file):
    cfg = load_config(config_file)
    state = state_from_releases(cfg, FakeClient())
    assert state["sources"]["cjk"]["tag"] == "1.028"
    assert state["sources"]["latin"]["sha256"] == "def"


def test_changed_sources():
    old = {"sources": {"a": {"tag": "1"}, "b": {"tag": "2"}}}
    new = {"sources": {"a": {"tag": "1"}, "b": {"tag": "3"}}}
    assert changed_sources(old, new) == ["b"]
    assert changed_sources({}, new) == ["a", "b"]
