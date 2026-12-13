"""Exercise transaction recovery using disposable profiles and real processes."""

import subprocess
import sys
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_journal import PendingTransactionError
from snappy.model.script_management.definition_store import (
    DefinitionChange,
    DefinitionKey,
    DefinitionKind,
    DefinitionStore,
    DefinitionUnavailableError,
    LocalEnvironment,
    RevisionConflict,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
ENVIRONMENT = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="root")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("run", "Run", command_id="cmd")),
)


def bundle():
    return tuple(DefinitionChange(resource, None) for resource in (VAR, CMD, SCRIPT))


def test_save_related_resources_together(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    results = store.save_many(bundle())
    snapshot = store.snapshot()
    assert tuple(record.definition for record in results) == (VAR, CMD, SCRIPT)
    assert snapshot.definitions == {record.key: record for record in results}
    assert snapshot.unavailable == () and snapshot.recovery == ()
    assert list(store.transaction_dir.glob("*.json")) == []


def test_conflict_after_preview_publishes_nothing(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    original = store.save(VAR, expected_revision=None)
    store.save(replace(VAR, value="concurrent"), expected_revision=original.revision)
    with pytest.raises(RevisionConflict):
        store.save_many(
            (
                DefinitionChange(replace(VAR, value="draft"), original.revision),
                DefinitionChange(CMD, None),
            )
        )
    assert store.get(original.key).definition.value == "concurrent"
    assert store.get(DefinitionKey(DefinitionKind.COMMAND, CMD.id)) is None
    assert list(store.transaction_dir.glob("*.json")) == []


def test_update_command_and_disable_automation_in_one_commit(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    auto = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_INSTALLED)
    script = replace(SCRIPT, nodes=(auto, SCRIPT.nodes[1]), automatic_enabled=True)
    variable, command, existing_script = store.save_many(
        tuple(DefinitionChange(r, None) for r in (VAR, CMD, script))
    )
    extra = replace(VAR, key="EXTRA")
    updated = replace(CMD, variables=("ROOT", "EXTRA"))
    disabled = replace(script, automatic_enabled=False)
    store.save_many(
        (
            DefinitionChange(extra, None),
            DefinitionChange(updated, command.revision),
            DefinitionChange(disabled, existing_script.revision),
        ),
        expected_dependencies={variable.key: variable.revision},
    )
    snapshot = store.snapshot()
    assert snapshot.definitions[command.key].definition == updated
    assert snapshot.definitions[existing_script.key].definition == disabled
    assert snapshot.definitions[variable.key] == variable


def test_preparation_failure_is_rolled_back_on_read(tmp_path, monkeypatch):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    original_write = AtomicFile.write_bytes

    def fail_stage(path, data, **kwargs):
        if path.suffix == ".data":
            raise OSError("injected staging failure")
        return original_write(path, data, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AtomicFile, "write_bytes", fail_stage)
        with pytest.raises(PendingTransactionError):
            store.save_many(bundle())
    assert store.snapshot().definitions == {}
    assert list(store.transaction_dir.glob("*.json")) == []


def test_publish_failure_is_completed_on_next_read(tmp_path, monkeypatch):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    original_write = AtomicFile.write_bytes

    def fail_destination(path, data, **kwargs):
        if path.parent == store.definitions_dir / "commands":
            raise OSError("injected publication failure")
        return original_write(path, data, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AtomicFile, "write_bytes", fail_destination)
        with pytest.raises(PendingTransactionError):
            store.save_many(bundle())
    assert len(store.snapshot().definitions) == 3
    assert len(store.snapshot().definitions) == 3  # Recovery is idempotent.
    assert list(store.transaction_dir.glob("*.json")) == []


# The child pauses after a durable state transition or the first publication.
# The parent kills it, so no finally blocks or application cleanup can run.
CHILD = r"""
import json, sys, time
from pathlib import Path
from datetime import UTC, datetime
from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    DefinitionStore, DefinitionChange, LocalEnvironment)
root, phase, ready = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
store = DefinitionStore(root, environment=LocalEnvironment(frozenset({("sh", "/bin/sh")}), {}))
now = datetime(2026, 1, 1, tzinfo=UTC)
var = d.Variable("ROOT", d.VariableType.STRING, "Ada", now, now, value="root")
cmd = d.Command("cmd", "Prepare", "Ada", now, now, "echo hi", "sh", "/bin/sh", ("ROOT",))
script = d.Script("job", "Job", "Ada", now, now, (
    d.ManualTrigger("play", "Play"), d.RunCommand("run", "Run", command_id="cmd")))
original = AtomicFile.write_bytes
def write(path, data, **kwargs):
    result = original(path, data, **kwargs)
    marker = path.parent == store.transaction_dir and path.suffix == ".json"
    state = json.loads(data)["state"] if marker else ""
    first = path.parent == store.definitions_dir / "variables" and path.suffix == ".json"
    if state == phase or (phase == "first_file" and first):
        ready.write_text("ready")
        while True: time.sleep(1)
    return result
AtomicFile.write_bytes = write
store.save_many(tuple(DefinitionChange(item, None) for item in (var, cmd, script)))
"""


def paused_child(root: Path, phase: str):
    ready = root / "child-ready"
    process = subprocess.Popen(
        [sys.executable, "-c", CHILD, str(root), phase, str(ready)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + 10
    while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.02)
    if not ready.exists():
        process.kill()
        _, errors = process.communicate(timeout=5)
        pytest.fail(f"Child did not reach transaction stage: {errors.decode(errors='replace')}")
    return process


def kill_child(process):
    process.kill()
    process.communicate(timeout=5)


@pytest.mark.parametrize(
    "phase,expected_count", [("preparing", 0), ("commit", 3), ("first_file", 3)]
)
def test_process_termination_recovers_whole_transaction(tmp_path, phase, expected_count):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    process = paused_child(tmp_path, phase)
    kill_child(process)
    snapshot = DefinitionStore(tmp_path, environment=ENVIRONMENT).snapshot()
    assert len(snapshot.definitions) == expected_count
    assert not snapshot.recovery
    assert len(store.snapshot().definitions) == expected_count
    assert list(store.transaction_dir.glob("*.json")) == []


def test_reader_waits_until_incomplete_transaction_is_recovered(tmp_path):
    store = DefinitionStore(tmp_path, lock_timeout=5, environment=ENVIRONMENT)
    process = paused_child(tmp_path, "first_file")
    done = threading.Event()
    values = []

    def read():
        try:
            values.append(store.snapshot())
        finally:
            done.set()

    thread = threading.Thread(target=read)
    thread.start()
    try:
        assert not done.wait(0.1)
    finally:
        kill_child(process)
    assert done.wait(5)
    thread.join()
    assert len(values[0].definitions) == 3


def test_ambiguous_staging_blocks_only_affected_resources(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    independent = store.save(replace(VAR, key="OTHER"), expected_revision=None)
    process = paused_child(tmp_path, "commit")
    kill_child(process)
    stage = next(store.transaction_dir.glob("*.0.data"))
    saved = stage.read_bytes()
    stage.write_bytes(b"corrupt")
    snapshot = store.snapshot()
    assert independent.key in snapshot.definitions
    assert len(snapshot.recovery) == 1
    assert stage in snapshot.recovery[0].material and stage.exists()
    with pytest.raises(DefinitionUnavailableError):
        store.get(DefinitionKey(DefinitionKind.VARIABLE, "ROOT"))
    other = store.save(replace(VAR, key="MORE"), expected_revision=None)
    assert store.get(other.key) == other
    stage.write_bytes(saved)
    restored = store.snapshot()
    assert len(restored.definitions) == 5
    assert not restored.recovery


def test_corrupt_manifest_keeps_material_and_blocks_affected_resources(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    independent = store.save(replace(VAR, key="OTHER"), expected_revision=None)
    process = paused_child(tmp_path, "commit")
    kill_child(process)
    manifest = next(store.transaction_dir.glob("*.json"))
    original = manifest.read_bytes()
    manifest.write_bytes(b"not json")
    snapshot = store.snapshot()
    assert independent.key in snapshot.definitions
    assert snapshot.recovery[0].reason == "unreadable_manifest"
    assert manifest.exists()
    manifest.write_bytes(original)
    assert len(store.snapshot().definitions) == 4


def test_pending_script_protects_unchanged_dependencies(tmp_path, monkeypatch):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    variable = store.save(VAR, expected_revision=None)
    command = store.save(
        CMD, expected_revision=None, expected_dependencies={variable.key: variable.revision}
    )
    original_write = AtomicFile.write_bytes

    def fail_script(path, data, **kwargs):
        if path.parent == store.definitions_dir / "scripts":
            raise OSError("injected publication failure")
        return original_write(path, data, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AtomicFile, "write_bytes", fail_script)
        with pytest.raises(PendingTransactionError):
            store.save(
                SCRIPT,
                expected_revision=None,
                expected_dependencies={
                    variable.key: variable.revision,
                    command.key: command.revision,
                },
            )

    stage = next(store.transaction_dir.glob("*.0.data"))
    staged_bytes = stage.read_bytes()
    stage.write_bytes(b"corrupt")
    snapshot = store.snapshot()
    assert variable.key not in snapshot.definitions
    assert command.key not in snapshot.definitions
    with pytest.raises(DefinitionUnavailableError):
        store.save(replace(VAR, value="changed"), expected_revision=variable.revision)
    stage.write_bytes(staged_bytes)
    assert len(store.snapshot().definitions) == 3


CONFLICT_CHILD = r"""
import sys, time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import DefinitionStore, RevisionConflict
root, ready, go, result = map(Path, sys.argv[1:5])
revision, value = sys.argv[5:7]
store = DefinitionStore(root)
ready.write_text("ready")
while not go.exists(): time.sleep(0.01)
now = datetime(2026, 1, 1, tzinfo=UTC)
var = d.Variable("ROOT", d.VariableType.STRING, "Ada", now, now, value=value)
try:
    store.save(var, expected_revision=revision)
    result.write_text("saved")
except RevisionConflict:
    result.write_text("conflict")
"""


def test_two_processes_race_on_the_same_revision(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    original = store.save(VAR, expected_revision=None)
    go = tmp_path / "go"
    processes = []
    for index in range(2):
        args = [
            sys.executable,
            "-c",
            CONFLICT_CHILD,
            str(tmp_path),
            str(tmp_path / f"ready-{index}"),
            str(go),
            str(tmp_path / f"result-{index}"),
            original.revision,
            f"value-{index}",
        ]
        processes.append(subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not all(
            (tmp_path / f"ready-{i}").exists() for i in range(2)
        ):
            if any(process.poll() is not None for process in processes):
                break
            time.sleep(0.02)
        assert all((tmp_path / f"ready-{i}").exists() for i in range(2))
        go.write_text("go")
        for process in processes:
            stdout, stderr = process.communicate(timeout=10)
            assert process.returncode == 0, (stdout, stderr)
        assert sorted((tmp_path / f"result-{i}").read_text() for i in range(2)) == [
            "conflict",
            "saved",
        ]
        assert store.get(original.key).definition.value in ("value-0", "value-1")
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=5)


def test_unconfirmed_directory_flush_remains_recoverable(tmp_path, monkeypatch):
    from pylizlib.core.os.filesystem.atomic import FileDurabilityError

    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    original_write = AtomicFile.write_bytes
    raised = False

    def fail_after_publish(path, data, **kwargs):
        nonlocal raised
        result = original_write(path, data, **kwargs)
        if not raised and path.parent == store.definitions_dir / "variables":
            raised = True
            raise FileDurabilityError(path, OSError("injected sync failure"))
        return result

    with monkeypatch.context() as patch:
        patch.setattr(AtomicFile, "write_bytes", fail_after_publish)
        with pytest.raises(PendingTransactionError):
            store.save_many(bundle())
    assert len(store.snapshot().definitions) == 3


def test_changed_dependency_after_preview_is_a_conflict(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    variable, command, script = store.save_many(bundle())
    changed_command = replace(CMD, text="echo changed")
    store.save(
        changed_command,
        expected_revision=command.revision,
        expected_dependencies={variable.key: variable.revision},
    )
    with pytest.raises(RevisionConflict) as exc:
        store.save(
            replace(SCRIPT, notes="draft"),
            expected_revision=script.revision,
            expected_dependencies={command.key: command.revision, variable.key: variable.revision},
        )
    assert exc.value.key == command.key
    assert store.get(script.key) == script


def test_unchanged_dependencies_require_a_preview_revision(tmp_path):
    from snappy.model.script_management.definition_store import DependencyRevisionRequired

    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    variable = store.save(VAR, expected_revision=None)
    with pytest.raises(DependencyRevisionRequired) as exc:
        store.save(CMD, expected_revision=None)
    assert exc.value.key == variable.key
    assert store.get(DefinitionKey(DefinitionKind.COMMAND, CMD.id)) is None


def test_partial_publication_retains_previous_and_staged_copies(tmp_path, monkeypatch):
    from snappy.model.script_management.serialization import deserialize_resource

    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    variable, command, script = store.save_many(bundle())
    new_var = replace(VAR, value="new value")
    new_script = replace(SCRIPT, notes="new notes")
    write = AtomicFile.write_bytes

    def fail_script(path, data, **kwargs):
        if path.parent == store.definitions_dir / "scripts":
            raise OSError("injected publication failure")
        return write(path, data, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AtomicFile, "write_bytes", fail_script)
        with pytest.raises(PendingTransactionError):
            store.save_many(
                (
                    DefinitionChange(new_var, variable.revision),
                    DefinitionChange(new_script, script.revision),
                ),
                expected_dependencies={command.key: command.revision},
            )
    stage = next(store.transaction_dir.glob("*.1.data"))
    content = stage.read_bytes()
    stage.write_bytes(b"corrupt")
    snapshot = store.snapshot()
    old_copy = AtomicFile.previous_path(store._path(variable.key))
    assert deserialize_resource(old_copy.read_bytes()) == VAR
    assert old_copy in snapshot.recovery[0].material
    with pytest.raises(DefinitionUnavailableError):
        store.get(variable.key)
    stage.write_bytes(content)
    recovered = store.snapshot()
    assert recovered.definitions[variable.key].definition == new_var
    assert recovered.definitions[script.key].definition == new_script


def test_unidentified_journal_preserves_material_and_blocks_reads(tmp_path):
    from snappy.model.script_management.definition_journal import UnidentifiedJournalError

    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    store.save(VAR, expected_revision=None)
    manifest = store.transaction_dir / (("a" * 32) + ".json")
    manifest.write_bytes(b"corrupt")
    with pytest.raises(UnidentifiedJournalError):
        store.snapshot()
    assert manifest.read_bytes() == b"corrupt"
