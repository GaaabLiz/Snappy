"""Path syntax shared by local script actions and their editor validation."""

from pathlib import PurePosixPath, PureWindowsPath


def validate_absolute_path(value: str, label: str) -> None:
    if isinstance(value, str) and value and "\x00" not in value:
        for cls in (PurePosixPath, PureWindowsPath):
            path = cls(value)
            if path.is_absolute() and ".." not in path.parts:
                return
    raise ValueError(f"{label} must be an absolute path without parent traversal")


def relative_entry_parts(value: str) -> tuple[str, ...]:
    """Accept Windows and POSIX separators for a path strictly below the source."""
    if isinstance(value, str) and ":" not in value and "\x00" not in value:
        parts = value.replace("\\", "/").split("/")
        if all(part and part == part.rstrip(" .") for part in parts):
            return tuple(parts)
    raise ValueError("Source entry must be a relative path inside the source folder")
