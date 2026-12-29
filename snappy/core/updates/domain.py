from dataclasses import dataclass


class UpdateError(RuntimeError):
    """An update could not be checked, downloaded, or verified."""


@dataclass(frozen=True)
class ReleaseUpdate:
    """One newer release and the exact native asset selected for this platform."""

    version: str
    tag: str
    title: str
    notes: str
    asset_name: str
    download_url: str
    size: int
    sha256: str
