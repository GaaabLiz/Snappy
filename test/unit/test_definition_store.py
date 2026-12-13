"""Storage tests use only pytest's disposable data profiles."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    DefinitionKey,
    DefinitionKind,
    DefinitionStore,
    DefinitionUnavailableError,
    DefinitionValidationError,
    LocalEnvironment,
    RevisionConflict,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
ENVIRONMENT = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="secret")
CMD = d.Command("command", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
SCRIPT = d.Script(
    "script",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("start", "Start"), d.RunCommand("run", "Run", command_id="command")),
)


def test_save_and_read_per_resource(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    variable = store.save(VAR, expected_revision=None)
    command = store.save(
        CMD, expected_revision=None, expected_dependencies={variable.key: variable.revision}
    )
    script = store.save(
        SCRIPT,
        expected_revision=None,
        expected_dependencies={variable.key: variable.revision, command.key: command.revision},
    )
    fresh = DefinitionStore(tmp_path, environment=ENVIRONMENT).snapshot()
    assert fresh.definitions == {record.key: record for record in (variable, command, script)}
    assert not fresh.unavailable
    assert store.execution_dir.is_dir() and store.repositories_dir.is_dir()
    assert not store.history_path.exists()
    assert not (store.scripts_dir / "scripts.json").exists()
    assert store.get(variable.key) == variable


def test_revision_conflict_preserves_newer_value(tmp_path):
    first = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    second = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    original = first.save(VAR, expected_revision=None)
    newer = first.save(replace(VAR, value="new"), expected_revision=original.revision)
    with pytest.raises(RevisionConflict) as exc:
        second.save(replace(VAR, value="old draft"), expected_revision=original.revision)
    assert exc.value.key == original.key
    assert exc.value.expected == original.revision and exc.value.actual == newer.revision
    assert first.get(original.key) == newer
    assert "secret" not in str(exc.value)
    with pytest.raises(RevisionConflict):
        first.save(VAR, expected_revision=None)


def test_missing_dependencies_are_rejected_before_publication(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    with pytest.raises(DefinitionValidationError) as exc:
        store.save(SCRIPT, expected_revision=None)
    assert {problem.code for problem in exc.value.problems} == {"missing_command"}
    assert not list((store.definitions_dir / "scripts").glob("*.json"))
    with pytest.raises(DefinitionValidationError):
        store.save(CMD, expected_revision=None)


def test_corrupt_file_blocks_dependents_but_not_independent_resources(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    variable = store.save(VAR, expected_revision=None)
    command = store.save(
        CMD, expected_revision=None, expected_dependencies={variable.key: variable.revision}
    )
    script = store.save(
        SCRIPT,
        expected_revision=None,
        expected_dependencies={variable.key: variable.revision, command.key: command.revision},
    )
    independent = store.save(replace(VAR, key="OTHER", value="independent"), expected_revision=None)
    path = store._path(variable.key)
    path.write_text("{broken", encoding="utf-8")
    snapshot = store.snapshot()
    assert independent.key in snapshot.definitions
    assert command.key not in snapshot.definitions and script.key not in snapshot.definitions
    assert any(
        item.key == command.key and "missing_variable" in item.reason
        for item in snapshot.unavailable
    )
    assert any(
        item.key == script.key and item.reason in ("unavailable_command", "missing_variable")
        for item in snapshot.unavailable
    )
    with pytest.raises(DefinitionUnavailableError):
        store.get(variable.key)
    with pytest.raises(DefinitionUnavailableError):
        store.get(command.key)
    assert path.read_text(encoding="utf-8") == "{broken"


def test_opaque_filename_cannot_escape_and_distinguishes_case(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    one = replace(CMD, id="../Outside", variables=())
    two = replace(CMD, id="../outside", variables=())
    a = store.save(one, expected_revision=None)
    b = store.save(two, expected_revision=None)
    assert store._path(a.key).parent == store.definitions_dir / "commands"
    assert store._path(a.key) != store._path(b.key)
    assert not (tmp_path / "Outside.json").exists()


def test_rejects_linked_data_root(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "linked"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(ValueError):
        DefinitionStore(link)


def test_lock_contention_is_reported(tmp_path):
    store = DefinitionStore(tmp_path, lock_timeout=0, environment=ENVIRONMENT)
    with FileLock(store._lock_path):
        with pytest.raises(FileLockBusyError):
            store.snapshot()


def test_failed_atomic_publication_preserves_previous_data(tmp_path, monkeypatch):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    original = store.save(VAR, expected_revision=None)

    def fail(*args, **kwargs):
        raise OSError("injected write failure")

    monkeypatch.setattr(AtomicFile, "write_bytes", fail)
    with pytest.raises(OSError):
        store.save(replace(VAR, value="draft"), expected_revision=original.revision)
    assert store.get(original.key) == original


def test_get_absent_identity_returns_none(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    assert store.get(DefinitionKey(DefinitionKind.VARIABLE, "MISSING")) is None


def test_replaced_directory_link_is_rejected(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    outside = tmp_path / "outside"
    outside.mkdir()
    directory = store.definitions_dir / "variables"
    directory.rename(tmp_path / "displaced")
    directory.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        store.save(VAR, expected_revision=None)
    assert not list(outside.iterdir())


def test_save_requires_local_environment_for_shell_and_checks_profiles(tmp_path):
    from snappy.model.script_management.definition_store import LocalEnvironmentRequired

    store = DefinitionStore(tmp_path)
    variable = store.save(VAR, expected_revision=None)
    dependencies = {variable.key: variable.revision}
    with pytest.raises(LocalEnvironmentRequired):
        store.save(CMD, expected_revision=None, expected_dependencies=dependencies)
    store.environment = LocalEnvironment(frozenset(), {})
    with pytest.raises(DefinitionValidationError) as exc:
        store.save(CMD, expected_revision=None, expected_dependencies=dependencies)
    assert {problem.code for problem in exc.value.problems} == {"shell_unavailable"}
    store.environment = ENVIRONMENT
    assert (
        store.save(CMD, expected_revision=None, expected_dependencies=dependencies).definition
        == CMD
    )


def test_save_checks_configured_catalogue_and_snapshot(tmp_path):
    from snappy.model.script_management.definition_store import LocalEnvironmentRequired

    trigger = d.AutomaticTrigger(
        "auto",
        "Auto",
        catalogue_scope=d.CatalogueScope.SELECTED,
        catalogue_id="catalogue",
        snapshot_ids=("snapshot",),
    )
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.ini",
        d.AssociationSource.CONFIGURED_SNAPSHOT,
        "catalogue",
        "snapshot",
        "folder",
    )
    script = replace(
        SCRIPT, nodes=(trigger, d.SetIni("edit", "Edit", target=target, section="main", key="key"))
    )
    store = DefinitionStore(tmp_path)
    with pytest.raises(LocalEnvironmentRequired):
        store.save(script, expected_revision=None)
    store.environment = LocalEnvironment(frozenset(), {"catalogue": frozenset()})
    with pytest.raises(DefinitionValidationError) as exc:
        store.save(script, expected_revision=None)
    assert {problem.code for problem in exc.value.problems} == {"missing_snapshot"}
    store.environment = LocalEnvironment(frozenset(), {"catalogue": frozenset({"snapshot"})})
    assert store.save(script, expected_revision=None).definition == script


def test_local_environment_takes_a_stable_copy():
    shell_profiles = {("sh", "/bin/sh")}
    snapshot_ids = {"one"}
    catalogue_map = {"cat": snapshot_ids}
    environment = LocalEnvironment(shell_profiles, catalogue_map)
    shell_profiles.clear()
    snapshot_ids.add("two")
    catalogue_map.clear()
    assert environment.shell_profiles == frozenset({("sh", "/bin/sh")})
    assert environment.catalogues == {"cat": frozenset({"one"})}


def test_unsupported_resource_version_is_preserved_and_isolated(tmp_path):
    import json

    store = DefinitionStore(tmp_path, environment=ENVIRONMENT)
    variable = store.save(VAR, expected_revision=None)
    independent = store.save(replace(VAR, key="OTHER"), expected_revision=None)
    path = store._path(variable.key)
    raw = json.loads(path.read_bytes())
    raw["schema_version"] = 999
    damaged = json.dumps(raw).encode("utf-8")
    path.write_bytes(damaged)
    snapshot = store.snapshot()
    assert independent.key in snapshot.definitions
    assert any(item.filename.endswith(path.name) for item in snapshot.unavailable)
    with pytest.raises(DefinitionUnavailableError):
        store.get(variable.key)
    assert path.read_bytes() == damaged
