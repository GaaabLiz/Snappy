from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import DefinitionChange, DefinitionStore
from snappy.core.scripts.events.dispatch import matches_event, select_event_runs

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def event(kind):
    snapshot = d.SnapshotContext("result", "Result", ("ready",))
    if kind is d.EventType.BACKUP_DELETED:
        return d.EventContext(
            kind, "cat", snapshot, backup_id="backup", associated_snapshot_id="result"
        )
    if kind is d.EventType.SNAPSHOT_DUPLICATED:
        return d.EventContext(kind, "cat", snapshot, source=d.SnapshotContext("source", "Source"))
    return d.EventContext(kind, "cat", snapshot)


@pytest.mark.parametrize("kind", list(d.EventType))
def test_selects_each_supported_event(tmp_path, kind):
    trigger = d.AutomaticTrigger("auto", "Auto", event=kind)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (trigger, d.RunCommand("node", "Command", command_id="cmd")),
        automatic_enabled=True,
    )
    command = d.Command("cmd", "Echo", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")
    from snappy.core.scripts.definitions.store import LocalEnvironment

    store = DefinitionStore(
        tmp_path, environment=LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
    )
    store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    result = select_event_runs(store, event(kind))
    assert len(result.runs) == 1
    assert result.runs[0].execution.context == event(kind)
    assert not result.failures


def test_duplicate_filters_source_id_and_result_tags():
    trigger = d.AutomaticTrigger(
        "auto",
        "Auto",
        event=d.EventType.SNAPSHOT_DUPLICATED,
        snapshot_ids=("source",),
        snapshot_tags=("ready",),
    )
    context = event(d.EventType.SNAPSHOT_DUPLICATED)
    assert matches_event(trigger, context)
    assert not matches_event(replace(trigger, snapshot_ids=("result",)), context)
    assert not matches_event(replace(trigger, snapshot_tags=("missing",)), context)


def test_two_matching_triggers_produce_independent_runs(tmp_path):
    from snappy.core.scripts.definitions.store import LocalEnvironment

    trigger = d.AutomaticTrigger("one", "Auto", event=d.EventType.SNAPSHOT_CREATED)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (trigger, replace(trigger, id="two"), d.RunCommand("node", "Command", command_id="cmd")),
        automatic_enabled=True,
    )
    command = d.Command("cmd", "Echo", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")
    store = DefinitionStore(
        tmp_path, environment=LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
    )
    store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    result = select_event_runs(store, event(d.EventType.SNAPSHOT_CREATED))
    assert [run.execution.trigger_id for run in result.runs] == ["one", "two"]
    assert len({run.execution.id for run in result.runs}) == 2


def test_source_failure_never_publishes_and_delivery_failure_is_separate():
    from snappy.core.scripts.events.dispatch import perform_and_publish

    delivered, errors = [], []

    def fail_source():
        raise RuntimeError("source failed")

    with pytest.raises(RuntimeError, match="source failed"):
        perform_and_publish(fail_source, delivered.append)
    assert delivered == []

    def fail_delivery(_context):
        raise RuntimeError("delivery failed")

    value = perform_and_publish(
        lambda: ("saved", event(d.EventType.SNAPSHOT_CREATED)),
        fail_delivery,
        on_delivery_error=errors.append,
    )
    assert value == "saved"
    assert str(errors[0]) == "delivery failed"


def test_delivery_happens_after_source_access_is_released():
    from contextlib import contextmanager

    from snappy.core.scripts.events.dispatch import perform_and_publish

    held, delivered = [], []

    @contextmanager
    def access():
        held.append(True)
        try:
            yield
        finally:
            held.clear()

    def operation():
        with access():
            captured = event(d.EventType.SNAPSHOT_DELETED)
        return "deleted", captured

    def publish(context):
        assert not held
        delivered.append(context)

    assert perform_and_publish(operation, publish) == "deleted"
    assert delivered[0].snapshot.tags == ("ready",)


def test_event_delivery_selects_in_worker_and_starts_on_gui(qtbot, tmp_path):
    import gc
    import threading
    import weakref

    from PySide6.QtCore import QObject

    from snappy.core.scripts.definitions.store import LocalEnvironment
    from snappy.model.scripts.delivery import EventDelivery

    trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (trigger, d.RunCommand("node", "Command", command_id="cmd")),
        automatic_enabled=True,
    )
    command = d.Command("cmd", "Echo", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")
    store = DefinitionStore(
        tmp_path, environment=LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
    )
    store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    main_thread = threading.get_ident()
    observed = []
    original = store.snapshot

    def snapshot():
        observed.append(("selection", threading.get_ident()))
        return original()

    store.snapshot = snapshot

    runs = []

    class Service(QObject):
        def start(self, prepared):
            runs.append(weakref.ref(prepared))
            observed.append(("start", threading.get_ident()))

    service = Service()
    delivery = EventDelivery(store, service)
    accepted = []
    delivery.accepted.connect(lambda *args: accepted.append(args))
    delivery.publish(event(d.EventType.SNAPSHOT_CREATED))
    qtbot.waitUntil(lambda: bool(accepted), timeout=5000)
    assert observed[0][0] == "selection" and observed[0][1] != main_thread
    assert observed[1] == ("start", main_thread)
    assert accepted[0][1:] == ("job", "auto")
    qtbot.waitUntil(lambda: delivery.pending_count() == 0)
    delivery.set_workers(1)
    delivery.pause()
    contexts = []
    for _ in range(30):
        context = event(d.EventType.SNAPSHOT_CREATED)
        contexts.append(weakref.ref(context))
        delivery.publish(context)
    del context
    qtbot.waitUntil(lambda: len(delivery._queued) == 30)
    delivery.resume()
    assert len(delivery._queued) == 29
    qtbot.waitUntil(lambda: delivery.pending_count() == 0, timeout=10000)
    assert delivery.pool.waitForDone(5000)
    assert len(runs) == 31
    gc.collect()
    assert all(ref() is None for ref in contexts + runs)


def test_automatic_admission_waits_for_definition_lock_off_gui(qtbot, tmp_path):
    import threading

    from PySide6.QtCore import QTimer

    from snappy.core.scripts.definitions.store import DefinitionStore
    from snappy.model.scripts.delivery import EventDelivery

    trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (trigger, d.ShowAlert("alert", "Alert", message="Done")),
        automatic_enabled=True,
    )
    store = DefinitionStore(tmp_path)
    store.save(script, expected_revision=None)
    other_store = DefinitionStore(tmp_path)
    lock_held = threading.Event()
    lock_released = threading.Event()

    def hold_definitions_lock():
        with other_store._lock():
            lock_held.set()
            threading.Event().wait(0.7)
            lock_released.set()

    holder = threading.Thread(target=hold_definitions_lock, daemon=True)
    holder.start()
    assert lock_held.wait(1)

    main_thread = threading.get_ident()
    timer_threads = []
    started = []

    class Service:
        def start(self, prepared):
            started.append(threading.get_ident())

    delivery = EventDelivery(store, Service())
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: timer_threads.append(threading.get_ident()))
    timer.start(10)
    delivery.publish(event(d.EventType.SNAPSHOT_CREATED))

    qtbot.waitUntil(lambda: bool(timer_threads), timeout=250)
    assert timer_threads == [main_thread]
    assert not lock_released.is_set()
    assert not started

    qtbot.waitUntil(lambda: delivery.pending_count() == 0, timeout=3000)
    holder.join(2)
    assert lock_released.is_set()
    assert started == [main_thread]
    assert delivery.pool.waitForDone(5000)


def test_missing_dependency_for_one_script_does_not_block_another(tmp_path):
    from snappy.core.scripts.definitions.store import (
        DefinitionKey,
        DefinitionKind,
        DefinitionSnapshot,
        StoredDefinition,
    )

    trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED)
    valid = d.Script(
        "valid",
        "Valid",
        "Ada",
        NOW,
        NOW,
        (trigger, d.RunCommand("node", "Command", command_id="cmd")),
        automatic_enabled=True,
    )
    invalid = replace(
        valid, id="invalid", nodes=(trigger, d.RunCommand("node", "Missing", command_id="missing"))
    )
    command = d.Command("cmd", "Echo", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")
    definitions = {}
    for kind, identifier, resource in (
        (DefinitionKind.SCRIPT, valid.id, valid),
        (DefinitionKind.SCRIPT, invalid.id, invalid),
        (DefinitionKind.COMMAND, command.id, command),
    ):
        key = DefinitionKey(kind, identifier)
        definitions[key] = StoredDefinition(key, resource, "revision")

    class Store:
        def snapshot(self):
            return DefinitionSnapshot(definitions)

    batch = select_event_runs(Store(), event(d.EventType.SNAPSHOT_CREATED))
    assert [run.execution.script.id for run in batch.runs] == ["valid"]
    assert [(item.script_id, item.trigger_id) for item in batch.failures] == [("invalid", "auto")]


def test_deleted_backup_matches_known_snapshot_id_without_unavailable_tags():
    context = d.EventContext(
        d.EventType.BACKUP_DELETED,
        "cat",
        backup_id="backup",
        associated_snapshot_id="missing-snapshot",
    )
    trigger = d.AutomaticTrigger(
        "auto", "Auto", event=d.EventType.BACKUP_DELETED, snapshot_ids=("missing-snapshot",)
    )
    assert matches_event(trigger, context)
    assert not matches_event(replace(trigger, snapshot_ids=("other",)), context)
    assert not matches_event(replace(trigger, snapshot_tags=("tag",)), context)


def test_deleted_backup_prepares_run_without_snapshot_metadata(tmp_path):
    from snappy.core.scripts.definitions.store import LocalEnvironment

    trigger = d.AutomaticTrigger(
        "auto",
        "Auto",
        event=d.EventType.BACKUP_DELETED,
        catalogue_scope=d.CatalogueScope.SELECTED,
        catalogue_id="cat",
        snapshot_ids=("missing-snapshot",),
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (trigger, d.RunCommand("node", "Command", command_id="cmd")),
        automatic_enabled=True,
    )
    command = d.Command("cmd", "Echo", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")
    environment = LocalEnvironment(
        frozenset({("sh", "/bin/sh")}), {"cat": frozenset({"missing-snapshot"})}
    )
    store = DefinitionStore(tmp_path, environment=environment)
    store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    context = d.EventContext(
        d.EventType.BACKUP_DELETED,
        "cat",
        backup_id="backup",
        associated_snapshot_id="missing-snapshot",
    )
    batch = select_event_runs(store, context)
    assert len(batch.runs) == 1
    assert not batch.failures


def test_event_capture_freezes_snapshot_tags_and_installation_paths(tmp_path):
    from types import SimpleNamespace

    from snappy.core.scripts.events.capture import build_event, capture_snapshot

    snapshot = SimpleNamespace(id="snap", name="Original", tags=["one"])
    captured = capture_snapshot(snapshot)
    context = build_event(
        d.EventType.SNAPSHOT_INSTALLED,
        "cat",
        snapshot=captured,
        associations=(("folder", tmp_path),),
    )
    snapshot.name = "Changed"
    snapshot.tags.append("two")
    assert context.snapshot.name == "Original"
    assert context.snapshot.tags == ("one",)
    assert context.associations == (d.Association("folder", str(tmp_path)),)


def test_event_capture_preserves_distinct_duplicate_and_deleted_backup_data():
    from snappy.core.scripts.events.capture import build_event

    source = d.SnapshotContext("source", "Source", ("original",))
    result = d.SnapshotContext("copy", "Copy", ("copy-tag",))
    duplicate = build_event(d.EventType.SNAPSHOT_DUPLICATED, "cat", snapshot=result, source=source)
    assert duplicate.source.id == "source" and duplicate.snapshot.id == "copy"
    removed = build_event(
        d.EventType.BACKUP_DELETED, "cat", backup_id="archive", associated_snapshot_id="gone"
    )
    assert removed.snapshot is None and removed.associated_snapshot_id == "gone"


def test_catalogue_snapshot_identity_is_captured_and_verified():
    from types import SimpleNamespace

    from snappy.core.scripts.events.capture import (
        capture_catalogue_snapshot,
        verify_event_snapshot,
    )

    calls = []

    class Catalogue:
        def snapshot_identity(self, snap_id, *, provision=False):
            calls.append((snap_id, provision))
            return "original"

    catalogue = Catalogue()
    snapshot = SimpleNamespace(id="snap", name="Original", tags=["tag"])
    captured = capture_catalogue_snapshot(catalogue, snapshot)
    context = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", captured)
    assert captured.incarnation_id == "original"
    assert verify_event_snapshot(catalogue, snapshot, context)
    assert calls == [("snap", True), ("snap", False)]
    assert not verify_event_snapshot(
        catalogue, snapshot, replace(context, snapshot=replace(captured, incarnation_id="other"))
    )


def test_disable_automation_with_missing_local_snapshot(tmp_path):
    from snappy.core.scripts.definitions.store import (
        DefinitionKey,
        DefinitionKind,
        LocalEnvironment,
    )

    trigger = d.AutomaticTrigger(
        "auto",
        "Auto",
        event=d.EventType.SNAPSHOT_CREATED,
        catalogue_scope=d.CatalogueScope.SELECTED,
        catalogue_id="cat",
        snapshot_ids=("result",),
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (trigger, d.ShowAlert("alert", "Alert", message="Done")),
        automatic_enabled=True,
    )
    store = DefinitionStore(
        tmp_path, environment=LocalEnvironment(frozenset(), {"cat": {"result"}})
    )
    store.save(script, expected_revision=None)
    store.environment = LocalEnvironment(frozenset(), {"cat": set()})

    store.disable_automation(script.id)

    record = store.get(DefinitionKey(DefinitionKind.SCRIPT, script.id))
    assert record is not None
    assert record.definition == replace(
        script,
        automatic_enabled=False,
        modified_at=record.definition.modified_at,
    )
    assert not select_event_runs(store, event(trigger.event)).runs


@pytest.mark.parametrize("reenable", [False, True])
def test_delivery_discards_selection_after_another_store_disables_automation(
    qtbot,
    tmp_path,
    monkeypatch,
    reenable,
):
    from snappy.core.scripts.definitions.store import DefinitionKey, DefinitionKind
    from snappy.model.scripts import delivery as event_delivery

    trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (trigger, d.ShowAlert("alert", "Alert", message="Done")),
        automatic_enabled=True,
    )
    store = DefinitionStore(tmp_path)
    store.save(script, expected_revision=None)
    other_store = DefinitionStore(tmp_path)

    def select_then_disable(store, context):
        batch = select_event_runs(store, context)
        assert len(batch.runs) == 1
        other_store.disable_automation(script.id)
        if reenable:
            record = other_store.get(DefinitionKey(DefinitionKind.SCRIPT, script.id))
            other_store.save(
                replace(record.definition, automatic_enabled=True),
                expected_revision=record.revision,
            )
        return batch

    monkeypatch.setattr(event_delivery, "select_event_runs", select_then_disable)
    started, failures = [], []

    class Service:
        start = staticmethod(started.append)

    delivery = event_delivery.EventDelivery(store, Service())
    delivery.failed.connect(lambda *args: failures.append(args))
    delivery.publish(event(trigger.event))
    qtbot.waitUntil(lambda: delivery.pending_count() == 0, timeout=5000)
    assert delivery.pool.waitForDone(5000)
    assert not started
    assert not failures


def test_install_event_chain_blocks_reentry_and_allows_independent_runs(tmp_path):
    from snappy.core.scripts.definitions.store import LocalEnvironment

    trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_INSTALLED)
    install = d.InstallSnapshot("install", "Install", catalogue_id="cat", snapshot_id="result")
    first = d.Script("a", "A", "Ada", NOW, NOW, (trigger, install), automatic_enabled=True)
    second = replace(first, id="b", name="B")
    store = DefinitionStore(
        tmp_path, environment=LocalEnvironment(frozenset(), {"cat": frozenset({"result"})})
    )
    store.save_many(tuple(DefinitionChange(script, None) for script in (first, second)))
    context = event(d.EventType.SNAPSHOT_INSTALLED)

    def scripts_for(chain):
        result = select_event_runs(store, replace(context, script_chain=chain))
        return {run.execution.script.id for run in result.runs}

    assert scripts_for(()) == {"a", "b"}
    assert scripts_for(("a",)) == {"b"}
    assert scripts_for(("a", "b")) == set()
    assert scripts_for(()) == {"a", "b"}
