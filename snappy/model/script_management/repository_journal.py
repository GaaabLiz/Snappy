"""Map recoverable definition transactions to one managed Git checkout.

Journal data lives beside checkouts, never inside a Git working tree. Callers
must hold that checkout's native lock while recovering or publishing.
"""

import re
import stat
from pathlib import Path

from pylizlib.core.os.filesystem.durability import sync_directory
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.model.script_management.definition_journal import DefinitionJournal
from snappy.model.script_management.repository_content import _portable_name


class RepositoryRecoveryError(RuntimeError):
    """An interrupted edit cannot be resolved without preserving its journal."""


def repository_journal(root: Path, identity: str, check_root, *, create=False):
    """Return this checkout's journal, or None when no journal exists yet."""
    if not re.fullmatch(r"[0-9a-f]{32}", identity):
        raise ValueError("Invalid local repository identity")
    root = Path(root)
    directory = root / f".transactions-{identity}"
    checkout = root / identity
    check_root()
    assert_no_link_components(directory)
    if not directory.exists():
        if not create:
            return None
        directory.mkdir(mode=0o700)
        sync_directory(root)
    if not stat.S_ISDIR(directory.lstat().st_mode):
        raise ValueError("Repository transaction path is not a directory")

    def path_for(kind, filename):
        if kind == "metadata" and filename == "repo.json":
            return checkout / filename
        if kind not in {"variables", "commands", "scripts"}:
            raise ValueError("Invalid repository resource kind")
        if not filename.endswith(".json") or "/" in filename or "\\" in filename:
            raise ValueError("Invalid repository resource filename")
        _portable_name(filename)
        return checkout / kind / filename

    def check_path(path):
        check_root()
        if not path.is_relative_to(root):
            raise ValueError("Transaction path is outside the repository root")
        assert_no_link_components(path)

    return DefinitionJournal(directory, path_for, check_path, retain_previous=False)


def recover_repository(root: Path, identity: str, check_root):
    """Complete interrupted repository edits or report unresolved recovery."""
    journal = repository_journal(root, identity, check_root)
    if journal is not None and journal.recover():
        raise RepositoryRecoveryError("Repository edits require recovery")
