"""Manage definition dialogs and automation switches."""

from dataclasses import replace
from datetime import datetime, timezone

from snappy.application.i18n import tr
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import (
    DefinitionKey,
    DefinitionKind,
)
from snappy.view.scripts.definitions.manager import DefinitionManagerDialog


class DefinitionsController:
    def __init__(self, *, store, view, submit, refresh, exchange):
        self.store = store
        self.view = view
        self.submit = submit
        self.refresh = refresh
        self.exchange = exchange

    def manage(self, kind):
        self.submit(
            lambda: DefinitionDraft(self.store), lambda draft: self._show_manager(draft, kind)
        )

    def _show_manager(self, draft, kind):
        manager = DefinitionManagerDialog(self.view, draft, kind, publish_immediately=True)
        manager.published.connect(self.refresh)
        manager.export_requested.connect(lambda key: self.exchange.export_definition(key, manager))
        manager.import_requested.connect(lambda: self.exchange.import_definition(manager))
        manager.exec()

    def set_enabled(self, script_id, enabled):
        """Publish the single automatic-start switch without stopping active runs."""

        def save():
            if not enabled:
                self.store.disable_automation(script_id)
                return
            draft = DefinitionDraft(self.store)
            key = DefinitionKey(DefinitionKind.SCRIPT, script_id)
            record = draft.base.definitions.get(key)
            if record is None:
                raise ValueError(tr("The script is no longer available."))
            draft.put(
                replace(
                    record.definition,
                    automatic_enabled=enabled,
                    modified_at=datetime.now(timezone.utc),
                )
            )
            draft.save()

        self.view.set_automatic_pending(script_id)
        self.submit(save, lambda _: None, finally_call=self.refresh)
