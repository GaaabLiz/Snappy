"""Read-only details for a shared script variable."""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtWidgets import QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, ListWidget

from snappy.application.i18n import tr
from snappy.domain.script_definitions import Variable, VariableType


class VariableInfoDialog(FormDialog):
    """Show a variable's current definition, ownership, dates, and history."""

    def __init__(self, parent: QWidget, variable: Variable):
        super().__init__(tr("Script variable information"), parent, translate=tr)
        self.widget.setMinimumWidth(620)
        self.yesButton.hide()
        self.cancelButton.setText(tr("Close"))

        form = self.form()
        type_names = {
            VariableType.STRING: tr("String"),
            VariableType.NUMBER: tr("Number"),
            VariableType.PATH: tr("Path"),
        }
        self._add_value(form, tr("Key"), variable.key)
        self._add_value(form, tr("Type"), type_names[variable.type])
        self._add_value(
            form,
            tr("Value"),
            tr("Variable value is not set") if variable.value is None else str(variable.value),
        )
        self._add_value(form, tr("Description"), variable.description or "—", wrap=True)
        self._add_value(form, tr("Author"), variable.author)
        self._add_value(form, tr("Creation date"), self._timestamp(variable.created_at))
        self._add_value(form, tr("Modification date"), self._timestamp(variable.modified_at))

        if variable.history:
            history = ListWidget(self)
            history.setMinimumHeight(min(220, max(84, 36 * len(variable.history))))
            history.setMaximumHeight(220)
            for entry in variable.history:
                history.addItem(f"{entry.value}  ·  {self._timestamp(entry.changed_at)}")
            form.addRow(tr("Previous values"), history)
        else:
            form.addRow(tr("Previous values"), CaptionLabel(tr("No previous values."), self))

    @staticmethod
    def _timestamp(value):
        return value.astimezone().isoformat(timespec="seconds")

    @staticmethod
    def _add_value(form, label: str, value: str, *, wrap: bool = False):
        widget = BodyLabel(value)
        if wrap:
            widget.setWordWrap(True)
        form.addRow(label, widget)
