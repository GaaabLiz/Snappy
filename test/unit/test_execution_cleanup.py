import os
import shutil
import stat
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management import execution_cleanup
from snappy.model.script_management.execution_cleanup import clean_expired_directories
from snappy.model.script_management.execution_directory import select_working_directory
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_snapshot import PreparedExecution

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Command", command_id="cmd")),
)


def test_removes_only_expired_managed_and_safe_directories(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    prepared = PreparedExecution(execution, (), ())
    directory = select_working_directory(prepared, root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    denied = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: False
    )
    assert denied.skipped == ((execution.id, "recovery_required"),)
    assert directory.path.exists()
    allowed = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: True
    )
    assert allowed.removed == (execution.id,)
    assert not directory.path.exists()
    assert history.entry(execution.id).managed_directory == 0


def test_custom_and_active_directories_are_preserved(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    custom = tmp_path / "custom"
    custom.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW, working_directory=str(custom))
    lease = history.begin(execution)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    active = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(active, (), ()), root)
    active = replace(active, working_directory=str(directory.path))
    active_lease = history.begin(active, managed_directory=True)
    try:
        report = clean_expired_directories(
            history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: True
        )
        assert not report.removed
        assert custom.exists() and directory.path.exists()
    finally:
        active_lease.close()


def test_changed_marker_and_protected_paths_are_preserved(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    marker = directory.path / ".snappy-execution"
    marker.write_text("wrong")
    report = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: True
    )
    assert report.skipped == ((execution.id, "ValueError"),)
    assert directory.path.exists()
    marker.write_text(execution.id + "\n")
    report = clean_expired_directories(
        history,
        root,
        now=NOW + timedelta(days=31),
        protected=(directory.path / "recovery",),
        recovery_safe=lambda run_id, path: True,
    )
    assert report.skipped == ((execution.id, "ValueError"),)
    assert directory.path.exists()


def test_new_recovery_requirement_blocks_cleanup_after_lock(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    calls = []

    def recovery_safe(run_id, path):
        calls.append(run_id)
        return len(calls) == 1

    report = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=recovery_safe
    )
    assert report.skipped == ((execution.id, "recovery_required"),)
    assert directory.path.exists()


def test_windows_cleanup_uses_path_based_removal_for_plain_tree(tmp_path, monkeypatch):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    (directory.path / "nested").mkdir()
    (directory.path / "nested" / "state").write_text("managed", encoding="utf-8")
    monkeypatch.setattr(execution_cleanup, "_is_windows", lambda: True)
    monkeypatch.setattr(execution_cleanup.shutil.rmtree, "avoids_symlink_attacks", False)

    report = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda *_: True
    )

    assert report.removed == (execution.id,)
    assert not directory.path.exists()


def test_windows_cleanup_keeps_tree_with_reparse_point(tmp_path, monkeypatch):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "keep"
    sentinel.write_text("external data", encoding="utf-8")
    (directory.path / "redirect").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(execution_cleanup, "_is_windows", lambda: True)
    monkeypatch.setattr(execution_cleanup.shutil.rmtree, "avoids_symlink_attacks", False)

    report = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda *_: True
    )

    assert report.removed == ()
    assert report.skipped == ((execution.id, "reparse_point"),)
    assert directory.path.exists()
    assert sentinel.read_text(encoding="utf-8") == "external data"


def test_windows_reparse_attribute_is_detected_without_symlink_mode():
    info = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)

    assert execution_cleanup._is_reparse_point(info)


def test_cleanup_preserves_nested_directory_used_by_another_execution(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    old = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(old, (), ()), root)
    nested = directory.path / "nested"
    nested.mkdir()
    old = replace(old, working_directory=str(directory.path))
    lease = history.begin(old, managed_directory=True)
    lease.finish(replace(old, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))

    # Model an existing execution admitted by an older version of Snappy.
    other_history = ExecutionHistory(history.path)
    active = d.Execution(uuid4().hex, SCRIPT, "play", NOW, working_directory=str(nested))
    other_lease = other_history.begin(active)
    options = dict(now=NOW + timedelta(days=31), recovery_safe=lambda *_: True)
    try:
        report = clean_expired_directories(history, root, **options)
        assert not report.removed
        assert nested.is_dir()
    finally:
        other_lease.finish(replace(active, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    if shutil.rmtree.avoids_symlink_attacks and hasattr(os, "O_DIRECTORY"):
        assert clean_expired_directories(history, root, **options).removed == (old.id,)


@pytest.mark.parametrize(
    "relative", [".", "execution", "execution/previous", "execution/previous/nested"]
)
def test_custom_directory_cannot_overlap_managed_storage(tmp_path, relative):
    root = tmp_path / "execution"
    (root / "previous" / "nested").mkdir(parents=True)
    script = replace(SCRIPT, working_directory=str(tmp_path / relative))
    execution = d.Execution(uuid4().hex, script, "play", NOW)
    with pytest.raises(ValueError, match="overlaps managed execution storage"):
        select_working_directory(PreparedExecution(execution, (), ()), root)
