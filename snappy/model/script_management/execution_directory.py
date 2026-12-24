"""Select an isolated working directory for one script execution."""

import re
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.paths.identity import same_filesystem_entry
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.model.script_management.execution_snapshot import PreparedExecution


@dataclass(frozen=True)
class ExecutionDirectory:
    """The selected path and whether Snappy created it for this run."""

    path: Path
    managed: bool


def working_directories_overlap(first: Path, second: Path) -> bool:
    """Compare directories and their ancestors using native filesystem identity."""
    return any(same_filesystem_entry(parent, second) for parent in (first, *first.parents)) or any(
        same_filesystem_entry(first, parent) for parent in second.parents
    )


def select_working_directory(
    prepared: PreparedExecution, managed_root: Path, *, protected: tuple[Path, ...] = ()
) -> ExecutionDirectory:
    """Create a unique managed directory or validate the user's existing one.

    Protected paths are supplied by the caller, including catalogues and Git
    checkouts. This function does not remove directories or alter custom paths.
    """
    root = Path(managed_root).absolute()
    assert_no_link_components(root)
    if not root.is_dir():
        raise ValueError("Managed execution root must already exist")
    root = root.resolve(strict=True)
    custom = prepared.execution.script.working_directory
    if custom:
        candidate = Path(custom)
        if not candidate.is_absolute():
            raise ValueError("Working directory must be absolute")
        assert_no_link_components(candidate)
        candidate = candidate.resolve(strict=True)
        if not candidate.is_dir():
            raise ValueError("Working directory must be a directory")
    else:
        run_id = prepared.execution.id
        if not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise ValueError("Invalid execution ID")
        candidate = root / run_id
    for item in protected:
        protected_path = Path(item).resolve(strict=False)
        if (
            candidate == protected_path
            or candidate.is_relative_to(protected_path)
            or protected_path.is_relative_to(candidate)
        ):
            raise ValueError("Working directory overlaps a protected location")
    if custom and working_directories_overlap(candidate, root):
        raise ValueError("Custom working directory overlaps managed execution storage")
    if not custom:
        assert_no_link_components(candidate)
        candidate.mkdir(mode=0o700, exist_ok=False)
        marker = candidate / ".snappy-execution"
        AtomicFile.write_bytes(marker, (run_id + "\n").encode("ascii"))
        return ExecutionDirectory(candidate, True)
    return ExecutionDirectory(candidate, False)
