"""Software state captured during one dashboard refresh."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SoftwareData:
    path: Path
    installed: bool
    running: bool
    version: str
    is_service: bool = False
