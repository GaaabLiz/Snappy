"""Git operations on managed checkouts use local disposable remotes."""

import pytest
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.git import resolve_git

from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_operations import (
    RepositoryOperationError,
    RepositoryOperations,
    RepositoryPushUncertainError,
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
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git(), lock_timeout=0)
    with FileLock(tmp_path / f".lock-{checkout.identity}"):
        with pytest.raises(FileLockBusyError):
            operations.status()
    with pytest.raises(RepositoryPushUncertainError, match="Push not confirmed"):
        operations.push()
    assert operations.status().content.metadata == REPO


def test_selective_commit_preserves_other_staged_files(tmp_path):
    from snappy.model.script_management.serialization import serialize_resource
    from test.unit.test_script_definitions import VAR

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    variables = checkout.path / "variables"
    variables.mkdir()
    (variables / "root.json").write_bytes(serialize_resource(VAR))
    git("-C", checkout.path, "config", "user.name", "Test")
    git("-C", checkout.path, "config", "user.email", "test@example.invalid")
    git("-C", checkout.path, "add", "variables/root.json")
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    files = {item.path: item.staged for item in operations.status().files}
    assert files == {"repo.json": False, "variables/root.json": True}
    operations.commit(("repo.json",), "Add metadata")
    import subprocess

    staged = (
        subprocess.check_output(
            [str(resolve_git()), "-C", str(checkout.path), "diff", "--cached", "--name-only"]
        )
        .decode()
        .splitlines()
    )
    assert staged == ["variables/root.json"]
    from dataclasses import replace

    (variables / "root.json").write_bytes(serialize_resource(replace(VAR, value="new")))
    with pytest.raises(ValueError, match="partially staged"):
        operations.commit(("variables/root.json",), "Do not overwrite staging")
    (variables / "root.json").write_bytes(serialize_resource(VAR))
    operations.commit(("variables/root.json",), "Commit staged variable")
    with pytest.raises(ValueError, match="outside"):
        operations.commit(("../repo.json",), "Invalid path")


def test_failed_commit_unstages_new_selection(tmp_path):
    import subprocess

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    git("-C", checkout.path, "config", "user.name", "")
    git("-C", checkout.path, "config", "user.email", "")
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    with pytest.raises(RepositoryOperationError):
        operations.commit(("repo.json",), "Fails without identity")
    staged = subprocess.check_output(
        [str(resolve_git()), "-C", str(checkout.path), "diff", "--cached", "--name-only"]
    )
    assert not staged
    assert (checkout.path / "repo.json").exists()


def test_selective_commit_rejects_invalid_resulting_tree(tmp_path):
    import subprocess
    from dataclasses import replace

    from snappy.model.script_management.serialization import serialize_resource

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    git("-C", checkout.path, "config", "user.name", "Test")
    git("-C", checkout.path, "config", "user.email", "test@example.invalid")
    foreign = checkout.path / "foreign.txt"
    foreign.write_text("committed outside Snappy")
    git("-C", checkout.path, "add", "--all")
    git("-C", checkout.path, "commit", "-qm", "invalid tree")
    old_head = subprocess.check_output(
        [str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"]
    )
    foreign.unlink()
    (checkout.path / "repo.json").write_bytes(serialize_resource(replace(REPO, name="Updated")))
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    with pytest.raises(ValueError, match="Invalid file in proposed commit"):
        operations.commit(("repo.json",), "Update only metadata")
    assert (
        subprocess.check_output([str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"])
        == old_head
    )
    assert not subprocess.check_output(
        [str(resolve_git()), "-C", str(checkout.path), "diff", "--cached", "--name-only"]
    )


def test_commit_rejects_git_attributes_even_when_hidden_from_archive(tmp_path):
    from dataclasses import replace

    from snappy.model.script_management.serialization import serialize_resource

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    git("-C", checkout.path, "config", "user.name", "Test")
    git("-C", checkout.path, "config", "user.email", "test@example.invalid")
    attributes = checkout.path / ".gitattributes"
    attributes.write_text(".gitattributes export-ignore\n")
    git("-C", checkout.path, "add", "--all")
    git("-C", checkout.path, "commit", "-qm", "external attributes")
    attributes.unlink()
    (checkout.path / "repo.json").write_bytes(serialize_resource(replace(REPO, name="Updated")))
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    with pytest.raises(ValueError, match="Invalid file in proposed commit"):
        operations.commit(("repo.json",), "Update metadata")


def test_pull_applies_only_valid_clean_fast_forward_updates(tmp_path):
    import subprocess
    from dataclasses import replace

    from snappy.model.script_management.serialization import serialize_resource

    source_root = tmp_path / "source-root"
    source_root.mkdir()
    source = RepositoryCheckout(source_root, resolve_git()).create(REPO)
    git("-C", source.path, "config", "user.name", "Test")
    git("-C", source.path, "config", "user.email", "test@example.invalid")
    git("-C", source.path, "add", "--all")
    git("-C", source.path, "commit", "-qm", "initial")
    root = tmp_path / "managed"
    root.mkdir()
    checkout = RepositoryCheckout(root, resolve_git()).clone(str(source.path))
    operations = RepositoryOperations(root, checkout.identity, resolve_git())
    updated = replace(REPO, name="Updated")
    (source.path / "repo.json").write_bytes(serialize_resource(updated))
    git("-C", source.path, "add", "repo.json")
    git("-C", source.path, "commit", "-qm", "update")
    local = checkout.path / "repo.json"
    local.write_bytes(serialize_resource(replace(REPO, name="Local change")))
    with pytest.raises(RepositoryOperationError, match="local changes"):
        operations.pull()
    assert local.read_bytes() == serialize_resource(replace(REPO, name="Local change"))
    local.write_bytes(serialize_resource(REPO))
    assert operations.pull().content.metadata == updated
    before = subprocess.check_output(
        [str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"]
    )
    (source.path / "foreign.txt").write_text("unsupported")
    git("-C", source.path, "add", "--all")
    git("-C", source.path, "commit", "-qm", "invalid")
    with pytest.raises(ValueError, match="Invalid file in proposed commit"):
        operations.pull()
    assert (
        subprocess.check_output([str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"])
        == before
    )
    assert not (checkout.path / "foreign.txt").exists()
    assert operations.status().content.metadata == updated


def test_pull_preserves_diverged_local_commit(tmp_path):
    import subprocess
    from dataclasses import replace

    from snappy.model.script_management.serialization import serialize_resource

    source_root = tmp_path / "source-root"
    source_root.mkdir()
    source = RepositoryCheckout(source_root, resolve_git()).create(REPO)
    for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid")):
        git("-C", source.path, "config", key, value)
    git("-C", source.path, "add", "--all")
    git("-C", source.path, "commit", "-qm", "initial")
    root = tmp_path / "managed"
    root.mkdir()
    checkout = RepositoryCheckout(root, resolve_git()).clone(str(source.path))
    for key, value in (("user.name", "Test"), ("user.email", "test@example.invalid")):
        git("-C", checkout.path, "config", key, value)
    (checkout.path / "repo.json").write_bytes(serialize_resource(replace(REPO, name="Local")))
    git("-C", checkout.path, "add", "repo.json")
    git("-C", checkout.path, "commit", "-qm", "local")
    local_head = subprocess.check_output(
        [str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"]
    )
    (source.path / "repo.json").write_bytes(serialize_resource(replace(REPO, name="Remote")))
    git("-C", source.path, "add", "repo.json")
    git("-C", source.path, "commit", "-qm", "remote")
    operations = RepositoryOperations(root, checkout.identity, resolve_git())
    with pytest.raises(RepositoryOperationError, match="not a fast-forward"):
        operations.pull()
    assert (
        subprocess.check_output([str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"])
        == local_head
    )
    assert operations.status().content.metadata.name == "Local"


def test_operation_waits_for_other_checkout_owner(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git(), lock_timeout=3)
    started = Event()

    def read():
        started.set()
        return operations.status()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with FileLock(tmp_path / f".lock-{checkout.identity}"):
            future = pool.submit(read)
            assert started.wait(1)
            assert not future.done()
        assert future.result(timeout=5).content.metadata == REPO


def test_removal_requires_matching_preview_and_deletes_only_selected_checkout(tmp_path):
    import shutil
    from dataclasses import replace

    from snappy.model.script_management.serialization import serialize_resource

    if not shutil.rmtree.avoids_symlink_attacks:
        pytest.skip("platform lacks symlink-resistant removal")
    service = RepositoryCheckout(tmp_path, resolve_git())
    target = service.create(REPO)
    other = service.create(REPO)
    git("-C", target.path, "config", "user.name", "Test")
    git("-C", target.path, "config", "user.email", "test@example.invalid")
    git("-C", target.path, "add", "--all")
    git("-C", target.path, "commit", "-qm", "local commit")
    operations = RepositoryOperations(tmp_path, target.identity, resolve_git())
    preview = operations.preview_removal()
    assert preview.local_only_commits == 1
    assert not preview.remote_configured
    assert preview.files == ()
    (target.path / "repo.json").write_bytes(serialize_resource(replace(REPO, name="Changed")))
    with pytest.raises(RepositoryOperationError, match="review removal again"):
        operations.remove_checkout(preview)
    assert target.path.exists()
    revised = operations.preview_removal()
    assert [item.path for item in revised.files] == ["repo.json"]
    operations.remove_checkout(revised)
    assert not target.path.exists()
    assert (other.path / "repo.json").exists()


def test_removal_preview_reports_uncommitted_new_repository(tmp_path):
    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    preview = RepositoryOperations(tmp_path, checkout.identity, resolve_git()).preview_removal()
    assert [item.path for item in preview.files] == ["repo.json"]
    assert preview.local_only_commits == 0


def test_removal_reports_completed_when_directory_sync_fails(tmp_path, monkeypatch):
    import shutil

    from snappy.model.script_management import repository_operations

    if not shutil.rmtree.avoids_symlink_attacks:
        pytest.skip("platform lacks symlink-resistant removal")
    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    preview = operations.preview_removal()

    def fail(_):
        raise OSError("sync failed")

    monkeypatch.setattr(repository_operations, "sync_directory", fail)
    with pytest.raises(RepositoryOperationError, match="was removed"):
        operations.remove_checkout(preview)
    assert not checkout.path.exists()


def test_configure_origin_adds_and_replaces_remote_without_exposing_url(tmp_path):
    import subprocess

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    assert not operations.status().remote_configured
    assert operations.configure_remote("https://user:secret@example.invalid/one").remote_configured
    assert operations.configure_remote("https://user:other@example.invalid/two").remote_configured
    actual = (
        subprocess.check_output(
            [str(resolve_git()), "-C", str(checkout.path), "remote", "get-url", "origin"]
        )
        .decode()
        .strip()
    )
    assert actual.endswith("/two")
    assert "secret" not in repr(operations.status())


def test_failed_commit_keeps_previously_staged_file(tmp_path):
    import subprocess

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    git("-C", checkout.path, "config", "user.name", "")
    git("-C", checkout.path, "config", "user.email", "")
    git("-C", checkout.path, "add", "repo.json")
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    with pytest.raises(RepositoryOperationError):
        operations.commit(("repo.json",), "Fails without identity")
    staged = (
        subprocess.check_output(
            [str(resolve_git()), "-C", str(checkout.path), "diff", "--cached", "--name-only"]
        )
        .decode()
        .splitlines()
    )
    assert staged == ["repo.json"]


def test_rejected_push_keeps_local_commit_and_hides_remote_output(tmp_path):
    import subprocess

    remote = tmp_path / "remote.git"
    git("init", "--quiet", "--bare", remote)
    hook = remote / "hooks" / "pre-receive"
    hook.write_text(
        '#!/bin/sh\ntouch "$(dirname "$0")/invoked"\n'
        "echo 'user:secret@example.invalid' >&2\nexit 1\n"
    )
    hook.chmod(0o755)
    root = tmp_path / "managed"
    root.mkdir()
    checkout = RepositoryCheckout(root, resolve_git()).create(REPO, str(remote))
    git("-C", checkout.path, "config", "user.name", "Test")
    git("-C", checkout.path, "config", "user.email", "test@example.invalid")
    operations = RepositoryOperations(root, checkout.identity, resolve_git())
    operations.commit(("repo.json",), "Initial metadata")
    head = subprocess.check_output(
        [str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"]
    )
    with pytest.raises(RepositoryPushUncertainError) as failure:
        operations.push()
    assert "secret" not in str(failure.value)
    assert (remote / "hooks" / "invoked").exists()
    assert (
        subprocess.check_output([str(resolve_git()), "-C", str(checkout.path), "rev-parse", "HEAD"])
        == head
    )
    assert operations.status().content.metadata == REPO
    result = subprocess.run(
        [str(resolve_git()), "--git-dir", str(remote), "show-ref"],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1 and not result.stdout


def test_first_push_sets_up_tracking_branch(tmp_path):
    import subprocess

    remote = tmp_path / "remote.git"
    git("init", "--quiet", "--bare", remote)
    root = tmp_path / "managed"
    root.mkdir()
    checkout = RepositoryCheckout(root, resolve_git()).create(REPO, str(remote))
    git("-C", checkout.path, "config", "user.name", "Test")
    git("-C", checkout.path, "config", "user.email", "test@example.invalid")
    operations = RepositoryOperations(root, checkout.identity, resolve_git())
    operations.commit(("repo.json",), "Initial metadata")
    operations.push()
    upstream = (
        subprocess.check_output(
            [
                str(resolve_git()),
                "-C",
                str(checkout.path),
                "rev-parse",
                "--abbrev-ref",
                "@{upstream}",
            ]
        )
        .decode()
        .strip()
    )
    assert upstream.startswith("origin/")
    operations.push()


@pytest.mark.parametrize("conflict", [False, True])
def test_synchronize_diverged_definitions_without_overwriting_local_changes(tmp_path, conflict):
    import subprocess
    from dataclasses import replace

    from snappy.model.script_management.repository_edits import repository_resource_path
    from snappy.model.script_management.repository_operations import RepositoryConflictError
    from snappy.model.script_management.serialization import serialize_resource
    from test.unit.test_script_definitions import VAR

    remote = tmp_path / "remote.git"
    git("init", "--bare", "--initial-branch=main", remote)
    root = tmp_path / "managed"
    root.mkdir()
    git_path = resolve_git()
    service = RepositoryCheckout(root, git_path)
    local = service.create(REPO)
    first = RepositoryOperations(root, local.identity, git_path)
    git("-C", local.path, "branch", "-m", "main")
    git("-C", local.path, "config", "user.name", "Test")
    git("-C", local.path, "config", "user.email", "test@example.invalid")
    first.configure_remote(str(remote))
    assert first.synchronize().remote_counts == (0, 0, 0)

    peer = service.clone(str(remote))
    second = RepositoryOperations(root, peer.identity, git_path)
    git("-C", peer.path, "config", "user.name", "Test")
    git("-C", peer.path, "config", "user.email", "test@example.invalid")

    def write_variable(checkout, variable):
        path = checkout.path / repository_resource_path("variables", variable.key)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(serialize_resource(variable))
        return path

    local_path = write_variable(local, VAR)
    peer_variable = replace(VAR, key=VAR.key if conflict else "OTHER", value="peer")
    write_variable(peer, peer_variable)
    assert second.synchronize().remote_counts == (1, 0, 0)
    status = first.overview()
    assert status.remote_counts == (1, 0, 0)
    assert status.ahead_behind == (0, 1)
    assert status.modified

    if conflict:

        def head():
            return subprocess.check_output(
                [str(git_path), "-C", str(local.path), "rev-parse", "HEAD"]
            )

        original = head()
        before = local_path.read_bytes()
        with pytest.raises(RepositoryConflictError):
            first.synchronize()
        assert head() == original
        assert local_path.read_bytes() == before
        assert not (local.path / ".git" / "MERGE_HEAD").exists()
        assert first.overview().modified
    else:
        status = first.synchronize()
        assert status.ahead_behind == (0, 0)
        assert status.remote_counts == (2, 0, 0)
        assert set(status.content.variables) == {VAR, peer_variable}
        assert not status.modified
        assert second.synchronize().content == status.content
