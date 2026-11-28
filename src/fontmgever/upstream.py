"""Minimal GitHub Releases client (stdlib only).

Only the endpoints we need:
    GET /repos/{owner}/{repo}/releases/latest
    GET /repos/{owner}/{repo}/releases/tags/{tag}
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .errors import UpstreamError

API = "https://api.github.com"


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int
    sha256: str | None = None


@dataclass(frozen=True)
class Release:
    repo: str
    tag: str
    name: str
    published_at: str
    assets: dict[str, Asset] = field(default_factory=dict)

    def resolve_asset(self, pattern: str) -> Asset:
        """Resolve an exact asset name first, then fall back to a regex match.

        Regexes use ``re.fullmatch`` so ``Inter-.*\\.zip`` matches whole asset
        names. Exact names always win, which keeps literal asset names (and
        their dots) unambiguous.
        """

        if pattern in self.assets:
            return self.assets[pattern]
        try:
            compiled = re.compile(pattern)
        except re.error as exc:
            raise UpstreamError(f"{self.repo}@{self.tag}: invalid asset regex {pattern!r}: {exc}") from exc
        matches = sorted(name for name in self.assets if compiled.fullmatch(name))
        known = ", ".join(sorted(self.assets)) or "(none)"
        if not matches:
            raise UpstreamError(
                f"{self.repo}@{self.tag} has no asset matching {pattern!r}; available: {known}"
            )
        if len(matches) > 1:
            shown = ", ".join(matches[:12])
            raise UpstreamError(
                f"asset pattern {pattern!r} is ambiguous for {self.repo}@{self.tag} "
                f"({len(matches)} matches): {shown}"
            )
        return self.assets[matches[0]]

    def asset(self, name: str) -> Asset:
        return self.resolve_asset(name)


class GitHubClient:
    def __init__(self, token: str | None = None, timeout: float = 60.0) -> None:
        self.token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        self.timeout = timeout

    def _get(self, path: str) -> dict:
        url = path if path.startswith("http") else f"{API}{path}"
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "fontmgever/0.1 (+https://github.com/)",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:400]
                if exc.code in (403, 429) and "rate limit" in detail.lower():
                    reset = exc.headers.get("X-RateLimit-Reset")
                    hint = f" (resets at {time.strftime('%H:%M:%SZ', time.gmtime(int(reset)))})" if reset else ""
                    raise UpstreamError(f"GitHub API rate limit reached{hint}; set GITHUB_TOKEN") from exc
                if exc.code == 404:
                    raise UpstreamError(f"GitHub returned 404 for {url}") from exc
                last_error = exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
            time.sleep(1.5 * (attempt + 1))
        raise UpstreamError(f"cannot reach GitHub API {url}: {last_error}")

    def release(self, repo: str, ref: str = "latest") -> Release:
        path = f"/repos/{repo}/releases/latest" if ref == "latest" else f"/repos/{repo}/releases/tags/{ref}"
        data = self._get(path)
        assets: dict[str, Asset] = {}
        for item in data.get("assets", []):
            digest = item.get("digest") or ""
            sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else None
            assets[item["name"]] = Asset(
                name=item["name"],
                url=item["browser_download_url"],
                size=int(item.get("size") or 0),
                sha256=sha,
            )
        return Release(
            repo=repo,
            tag=str(data.get("tag_name") or ref),
            name=str(data.get("name") or ""),
            published_at=str(data.get("published_at") or ""),
            assets=assets,
        )
