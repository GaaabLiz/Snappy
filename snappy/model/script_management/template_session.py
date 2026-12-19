"""Keep a template draft tied to the repository contents shown to its user."""

from snappy.model.script_management.script_editing import ScriptEditingSession


class TemplateScriptSession(ScriptEditingSession):
    """Check the reviewed checkout before first save, then use an independent copy."""

    def __init__(self, draft, script, repository_edits, reviewed):
        super().__init__(draft, script)
        self.repository_edits = repository_edits
        self.reviewed = reviewed

    def save(self, *, disable_automations=None):
        if self.reviewed is not None:
            current = self.repository_edits.inspect()
            expected = {item.path: item.revision for item in self.reviewed.files}
            actual = {item.path: item.revision for item in current.files}
            if expected != actual:
                raise ValueError("Repository changed after the template was reviewed")
        result = super().save(disable_automations=disable_automations)
        self.reviewed = None
        return result
