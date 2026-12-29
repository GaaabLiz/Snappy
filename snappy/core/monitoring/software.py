"""Inspect only executables supplied by the active profile."""

from collections.abc import Callable, Iterable
from pathlib import Path

from snappy.core.monitoring.domain import SoftwareData


def inspect_software(
    executables: Iterable[str | Path],
    *,
    installed: Callable[[Path], bool],
    running: Callable[[Path], bool],
    version: Callable[[Path], str],
) -> list[SoftwareData]:
    return [
        SoftwareData(
            path=path, installed=installed(path), running=running(path), version=version(path)
        )
        for path in map(Path, executables)
    ]
