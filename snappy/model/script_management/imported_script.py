"""Keep a file import tied to the exact content the user reviewed."""

from snappy.model.script_management.exchange_file import verify_exchange_preview
from snappy.model.script_management.script_editing import ScriptEditingSession


class ImportedScriptSession(ScriptEditingSession):
    """An editor draft that checks its source again before every publication.

    If the source changes, saving fails while the editor retains the draft;
    reviewing the new file is a separate user action.
    """

    def __init__(self, draft, script, preview):
        super().__init__(draft, script)
        self.preview = preview

    def save(self, *, disable_automations=None):
        if self.preview is not None:
            verify_exchange_preview(self.preview)
        result = super().save(disable_automations=disable_automations)
        # The saved script is now independent of the source file.
        self.preview = None
        return result
