"""Exercise Git setup using disposable local repositories only."""

import subprocess

import pytest
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.git import resolve_git

from snappy.model.script_management.repository_checkout import (
    RemoteRepositoryHasNoDefaultBranchError,
    RepositoryCheckout,
    RepositorySetupError,
)
from snappy.model.script_management.serialization import serialize_resource
from test.unit.test_script_definitions import REPO, SCRIPT


def git(*args, cwd=None):
    subprocess.run([str(resolve_git()), *map(str, args)], cwd=cwd, check=True, capture_output=True)


def test_create_local_repository_and_optional_origin(tmp_path):
    service = RepositoryCheckout(tmp_path, resolve_git())
    result = service.create(REPO, str(tmp_path / "remote.git"))
    assert result.path == tmp_path / result.identity
    assert result.content.metadata == REPO
    assert (result.path / ".git").is_dir()
    assert (result.path / "repo.json").read_bytes() == serialize_resource(REPO)
    assert sorted(p.name for p in tmp_path.iterdir()) == [".registry.lock", result.identity]


def test_clone_validates_before_publishing(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    git("init", "--quiet", source)
    (source / "repo.json").write_bytes(serialize_resource(REPO))
    (source / "scripts").mkdir()
    (source / "scripts" / "sample.json").write_bytes(serialize_resource(SCRIPT))
    git("-C", source, "add", "--all")
    git(
        "-C",
        source,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "fixture",
    )
    managed = tmp_path / "managed"
    managed.mkdir()
    service = RepositoryCheckout(managed, resolve_git())
    cloned = service.clone(str(source))
    assert cloned.content.scripts == (SCRIPT,)
    assert cloned.content.missing
    (source / "foreign.txt").write_text("foreign")
    git("-C", source, "add", "--all")
    git(
        "-C",
        source,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "foreign",
    )
    with pytest.raises(ValueError):
        service.clone(str(source))
    assert sorted(p.name for p in managed.iterdir()) == [".registry.lock", cloned.identity]
    assert not (cloned.path / "foreign.txt").exists()


def test_clone_rejects_remote_branches_without_default_branch(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    git("init", "--quiet", source)
    (source / "README.md").write_text("remote branch")
    git("-C", source, "add", "--all")
    git(
        "-C",
        source,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "fixture",
    )
    git("-C", source, "branch", "-M", "main")

    remote = tmp_path / "remote.git"
    git("init", "--quiet", "--bare", remote)
    git("-C", source, "push", str(remote), "main")
    git("--git-dir", remote, "symbolic-ref", "HEAD", "refs/heads/missing")

    managed = tmp_path / "managed"
    managed.mkdir()
    service = RepositoryCheckout(managed, resolve_git())
    with pytest.raises(RemoteRepositoryHasNoDefaultBranchError):
        service.clone(str(remote))

    assert sorted(path.name for path in managed.iterdir()) == [".registry.lock"]


def test_failure_and_lock_contention_do_not_publish(tmp_path):
    service = RepositoryCheckout(tmp_path, resolve_git())
    with pytest.raises(RepositorySetupError):
        service.clone(str(tmp_path / "missing"))
    assert [p.name for p in tmp_path.iterdir()] == [".registry.lock"]
    with FileLock(tmp_path / ".registry.lock"):
        with pytest.raises(FileLockBusyError):
            RepositoryCheckout(tmp_path, resolve_git(), lock_timeout=0).create(REPO)


def test_list_reports_invalid_or_busy_checkout_without_hiding_other_repositories(tmp_path):
    service = RepositoryCheckout(tmp_path, resolve_git())
    first = service.create(REPO)
    second = service.create(REPO)
    (first.path / "foreign.txt").write_text("foreign")
    with FileLock(tmp_path / f".lock-{second.identity}"):
        snapshot = service.list_checkouts()
    assert snapshot.ready == ()
    assert {(item.identity, item.reason) for item in snapshot.issues} == {
        (first.identity, "invalid"),
        (second.identity, "busy"),
    }
    snapshot = service.list_checkouts()
    assert [item.identity for item in snapshot.ready] == [second.identity]
    assert [(item.identity, item.reason) for item in snapshot.issues] == [
        (first.identity, "invalid")
    ]


def test_reports_checkout_published_when_directory_flush_fails(tmp_path, monkeypatch):
    from snappy.model.script_management import repository_checkout
    from snappy.model.script_management.repository_checkout import RepositoryPublishedError

    def publish_then_fail(source, destination, *, exclusive):
        source.rename(destination)
        raise OSError("simulated directory flush failure")

    monkeypatch.setattr(repository_checkout, "rename_and_sync", publish_then_fail)
    service = RepositoryCheckout(tmp_path, resolve_git())
    with pytest.raises(RepositoryPublishedError) as failure:
        service.create(REPO)
    assert failure.value.path.is_dir()
    assert [entry.identity for entry in service.list_checkouts().ready] == [failure.value.identity]


def test_disconnect_persists_but_keeps_checkout_files(tmp_path):
    service = RepositoryCheckout(tmp_path, resolve_git())
    checkout = service.create(REPO)
    marker = tmp_path / f".detached-{checkout.identity}"
    assert service.disconnect(checkout.identity) == checkout.path
    assert marker.is_file()
    assert (checkout.path / "repo.json").read_bytes() == serialize_resource(REPO)
    assert RepositoryCheckout(tmp_path, resolve_git()).list_checkouts().ready == ()
    assert (checkout.path / ".git").is_dir()
    from snappy.model.script_management.repository_operations import RepositoryOperations

    with pytest.raises(ValueError, match="disconnected"):
        RepositoryOperations(tmp_path, checkout.identity, resolve_git()).status()
