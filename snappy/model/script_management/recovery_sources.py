"""Scope live source reads to ordinary data and verified recovery exclusions."""

from collections.abc import Iterable
from pathlib import Path

from pylizlib.core.os.filesystem.tree import exclude_source_directories

from snappy.model.script_management.execution_tree_versions import retained_tree_exclusion_entries


def exclude_script_recovery(
    roots: Iterable[str | Path], locks: Path | None, prefixes: tuple[str, ...] = ()
):
    """Exclude registered script stages strictly below the selected live roots."""
    roots = tuple(Path(root).absolute() for root in roots)
    entries = retained_tree_exclusion_entries(locks) if roots and locks is not None else ()
    exact_paths = tuple(
        path
        for path, _device, _inode in entries
        if any(path != root and path.is_relative_to(root) for root in roots)
    )
    return exclude_source_directories(roots, prefixes, exact_paths=exact_paths)
