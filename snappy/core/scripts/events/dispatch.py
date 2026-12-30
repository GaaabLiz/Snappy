"""Select automatic script runs for one successfully completed application event.

This service is deliberately independent of the legacy event bridge. Phase 7
will connect exactly one bridge to the application; calling this module does
not itself subscribe to events or run work in another client.
"""

import logging
from dataclasses import dataclass

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import DefinitionStore
from snappy.core.scripts.execution.preparation import (
    PreparedExecution,
    prepare_from_snapshot,
)
from snappy.core.scripts.validation import validate_event_context

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DispatchFailure:
    """A matching trigger that could not capture its execution dependencies."""

    script_id: str
    trigger_id: str
    reason: str


@dataclass(frozen=True)
class DispatchBatch:
    """Independent runs and per-trigger preparation failures for one event."""

    runs: tuple[PreparedExecution, ...]
    failures: tuple[DispatchFailure, ...]


def matches_event(trigger: d.AutomaticTrigger, context: d.EventContext) -> bool:
    """Match one trigger; duplication filters the source ID and result tags."""
    if trigger.event != context.event:
        return False
    if (
        trigger.catalogue_scope is d.CatalogueScope.SELECTED
        and trigger.catalogue_id != context.catalogue_id
    ):
        return False
    filtered = (
        context.source if context.event is d.EventType.SNAPSHOT_DUPLICATED else context.snapshot
    )
    filtered_id = (
        context.associated_snapshot_id
        if filtered is None and context.event is d.EventType.BACKUP_DELETED
        else filtered.id
        if filtered is not None
        else ""
    )
    if trigger.snapshot_ids and filtered_id not in trigger.snapshot_ids:
        return False
    if trigger.snapshot_tags and (
        context.snapshot is None
        or not set(trigger.snapshot_tags).intersection(context.snapshot.tags)
    ):
        return False
    return True


def select_event_runs(store: DefinitionStore, context: d.EventContext) -> DispatchBatch:
    """Capture one run per matching enabled trigger from one published snapshot.

    The caller invokes this after the source operation succeeded and after its
    catalogue lock is released. Failure to prepare one matching trigger is
    reported separately and cannot undo the already completed source operation.
    """
    validate_event_context(context)
    snapshot = store.snapshot()
    runs = []
    failures = []
    for record in snapshot.definitions.values():
        script = record.definition
        if not isinstance(script, d.Script) or not script.automatic_enabled:
            continue
        if script.id in context.script_chain:
            continue
        for trigger in script.nodes:
            if not isinstance(trigger, d.AutomaticTrigger) or not matches_event(trigger, context):
                continue
            try:
                runs.append(prepare_from_snapshot(snapshot, script.id, trigger.id, context=context))
            except (ValueError, KeyError) as error:
                failures.append(DispatchFailure(script.id, trigger.id, str(error)))
    return DispatchBatch(tuple(runs), tuple(failures))


def perform_and_publish(operation, publish, *, on_delivery_error=None):
    """Publish a captured event only after the successful source operation returns.

    ``operation`` returns ``(result, context)`` and must capture transient data
    inside its own catalogue access. Returning from it releases that access.
    Delivery failures are reported separately and never undo a successful source
    operation; an exception from the source operation prevents event delivery.
    """
    result, context = operation()
    try:
        validate_event_context(context)
        publish(context)
    except Exception as error:
        logger.exception("Could not deliver a completed script event")
        if on_delivery_error is not None:
            try:
                on_delivery_error(error)
            except Exception:
                logger.exception("Could not report script event delivery failure")
    return result
