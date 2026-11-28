"""Error types used across the pipeline."""

from __future__ import annotations


class FontMgeverError(Exception):
    """Base error for expected, actionable failures."""


class ConfigError(FontMgeverError):
    """The TOML config is invalid or incomplete."""


class UpstreamError(FontMgeverError):
    """GitHub release lookup failed."""


class FetchError(FontMgeverError):
    """Downloading or unpacking an upstream artifact failed."""


class FontError(FontMgeverError):
    """A font file is unusable for the requested operation."""


class FreezeError(FontMgeverError):
    """A requested feature could not be baked or promoted."""


class HintError(FontMgeverError):
    """Hinting was requested but could not be performed."""


class VerifyError(FontMgeverError):
    """One or more post-build checks failed."""
