"""Reuse the script editor for a repository template with asynchronous saving."""

from datetime import datetime, timezone

from PySide6.QtCore import Signal

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.repository_template_draft import RepositoryTemplateDraft
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.model.script_management.validation import validate_template
from snappy.view.common.dialogs import show_message
from snappy.view.script_editor import ScriptEditor


class RepositoryTemplateEditor(ScriptEditor):
    """Edit an inert shared template; the controller publishes its draft.

    Save emits proposed changes instead of doing filesystem work in the GUI
    thread. The window stays open and retains its draft on failure. A close
    request choosing Save completes only after publication succeeds.
    """

    save_requested = Signal(object)

    def __init__(self, parent, session, *, action_catalogues=()):
        super().__init__(parent, session, shareable=True, action_catalogues=action_catalogues)
        self._saving = False
        self._closing_request = False
        self._close_after_save = False

    def save(self) -> bool:
        if self._saving:
            return False
        if not self.session.dirty:
            return True
        self.session.update(modified_at=datetime.now(timezone.utc))
        try:
            validate_template(self.session.script)
            if not isinstance(self.session.draft, RepositoryTemplateDraft):
                raise TypeError("Repository template drafts are required")
            changes = self.session.draft.proposed_edits(self.session.script)
        except (ValueError, TypeError) as error:
            self._show_save_error(error)
            return False
        self._saving = True
        self._close_after_save = self._closing_request
        self.setEnabled(False)
        self.save_requested.emit(changes)
        return False

    def saved_snapshot(self, snapshot):
        """Replace the saved base only after the transaction succeeded."""
        script = next(
            item.definition
            for item in snapshot.files
            if isinstance(item.definition, d.Script)
            and item.definition.id == self.session.script.id
        )
        self.session = ScriptEditingSession(RepositoryTemplateDraft(snapshot), script)
        self._saving = False
        self.setEnabled(True)
        self._refresh(self.selected_node_index)
        self.saved.emit()
        if self._close_after_save:
            self._close_after_save = False
            self.close()

    def save_failed(self, message):
        """Keep the unsaved draft available when publication fails."""
        self._saving = False
        self._close_after_save = False
        self.setEnabled(True)
        show_message(self, tr("Could not save script"), message)

    def closeEvent(self, event):
        if self._saving:
            event.ignore()
            return
        self._closing_request = True
        try:
            super().closeEvent(event)
        finally:
            self._closing_request = False
