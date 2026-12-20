"""Resolve one script file target while preserving its access boundary."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as d
from snappy.model.script_management.validation import validate_file_target


@contextmanager
def resolve_file_target(
    target: d.FileTarget,
    working_directory: Path,
    *,
    association_scope: Callable | None = None,
) -> Iterator[Path]:
    """Yield the existing target while its association access scope remains held.

    An association provider is a context manager taking the target and yielding
    the selected local folder. Phase 6 must supply a provider that coordinates
    catalogue access; absent one, snapshot targets fail closed. Local and working
    directory targets never require catalogue access. Publication must happen
    inside this context, so a provider can retain its lock through the edit.
    """
    validate_file_target(target)
    if target.location is d.FileLocation.LOCAL:
        candidate = Path(target.path)
        if not candidate.is_absolute():
            raise ValueError("The local target must be absolute on this system")
        yield _checked_file(candidate)
        return
    if target.location is d.FileLocation.WORKING_DIRECTORY:
        yield _within(working_directory, target.path)
        return
    if target.location is not d.FileLocation.SNAPSHOT_FOLDER or association_scope is None:
        raise ValueError("A coordinated snapshot association is required")
    with association_scope(target) as folder:
        yield _within(folder, target.path)


def _checked_file(path: Path) -> Path:
    assert_no_link_components(path)
    if not path.is_file():
        raise ValueError("The target must be an existing regular file")
    return path


def _within(root: Path, relative: str) -> Path:
    root = Path(root)
    if not root.is_absolute():
        raise ValueError("The target folder must be absolute")
    assert_no_link_components(root)
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The target folder must be a directory")
    candidate = _checked_file(root.joinpath(*relative.split("/")))
    if not candidate.resolve(strict=True).is_relative_to(root):
        raise ValueError("The target escapes its folder")
    return candidate
