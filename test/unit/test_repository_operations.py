"""Git operations on managed checkouts use local disposable remotes."""

import pytest
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.git import resolve_git

from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_operations import (
    RepositoryOperationError,
    RepositoryOperations,
)
from test.unit.test_repository_checkout import git
from test.unit.test_script_definitions import REPO


def test_fetch_push_and_status_against_local_remote(tmp_path):
    remote = tmp_path / "remote.git"
    git("init", "--quiet", "--bare", remote)
    root = tmp_path / "managed"
    root.mkdir()
    checkout = RepositoryCheckout(root, resolve_git()).create(REPO, str(remote))
    git("-C", checkout.path, "add", "--all")
    git(
        "-C",
        checkout.path,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "fixture",
    )
    git("-C", checkout.path, "push", "-u", "origin", "HEAD")
    operations = RepositoryOperations(root, checkout.identity, resolve_git())
    assert not operations.status().modified
    assert operations.fetch().content.metadata == REPO
    operations.push()
    (checkout.path / "repo.json").write_bytes((checkout.path / "repo.json").read_bytes() + b"\n")
    assert operations.status().modified


def test_busy_checkout_and_git_failure_are_reported_without_output(tmp_path):
    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    with FileLock(tmp_path / f".lock-{checkout.identity}"):
        with pytest.raises(FileLockBusyError):
            operations.status()
    with pytest.raises(RepositoryOperationError, match="Git could not complete"):
        operations.push()
    assert operations.status().content.metadata == REPO
