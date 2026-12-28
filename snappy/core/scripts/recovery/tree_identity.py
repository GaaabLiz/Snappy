"""Shared path and identity checks for staged and retained trees."""

from pathlib import Path

from pylizlib.core.os.paths.safety import assert_no_link_components


def _identity(path):
    assert_no_link_components(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return [info.st_dev, info.st_ino]


def _paths(stage, kind, name):
    if not name or "/" in name or "\\" in name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Invalid tree publication entry")
    if kind == "copy":
        return stage / "replacement", stage.parent / name, stage / "previous"
    if kind == "zip":
        return stage / "extracted" / name, stage.parent / name, stage / "previous" / name
    raise ValueError("Invalid tree publication kind")


def _valid_tree_identity(value):
    """Check the two persisted identity fields for a tree publication entry."""
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(part) is int for part in value)
        and value[0] >= 0
        and value[1] > 0
    )


def _verify_stage(stage, record):
    if (
        not stage.is_absolute()
        or ".." in stage.parts
        or not stage.name.startswith(f".snappy-{record['kind']}-")
        or _identity(stage.parent) != record["parent"]
        or _identity(stage) != record["stage_identity"]
    ):
        raise ValueError(f"Tree publication workspace changed: {stage}")
