"""Coordinate preparation and cancellation of manual runs."""

from snappy.application.i18n import tr
from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import (
    DefinitionKey,
    DefinitionKind,
)


class ExecutionController:
    def __init__(self, *, store, service, submit, refresh, show_error):
        self.store = store
        self.service = service
        self.submit = submit
        self.refresh = refresh
        self.show_error = show_error

        self._pending_starts = {}

    def pending(self, script_id=None):
        if script_id is None:
            return bool(self._pending_starts)
        return bool(self._pending_starts.get(script_id))

    def play(self, script_id):
        def prepare():
            snapshot = self.store.snapshot()
            record = snapshot.definitions.get(DefinitionKey(DefinitionKind.SCRIPT, script_id))
            if record is None:
                raise ValueError(tr("The script is no longer available."))
            trigger = next(
                (node for node in record.definition.nodes if isinstance(node, d.ManualTrigger)),
                None,
            )
            if trigger is None:
                raise ValueError(tr("This script has no manual start."))
            from snappy.core.scripts.execution.preparation import prepare_from_snapshot

            return prepare_from_snapshot(snapshot, script_id, trigger.id)

        def start(prepared):
            self.service.start(prepared)
            self.refresh()

        self._pending_starts[script_id] = self._pending_starts.get(script_id, 0) + 1

        def finished_preparing():
            self._pending_starts[script_id] -= 1
            if not self._pending_starts[script_id]:
                del self._pending_starts[script_id]

        try:
            self.submit(prepare, start, finally_call=finished_preparing)
        except Exception:
            finished_preparing()
            raise

    def stop(self, run_id):
        if not self.service.stop(run_id):
            self.show_error(tr("This execution is no longer active."))
        self.refresh()
