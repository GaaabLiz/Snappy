"""Create and manage script variables."""

from pylizlib.qtfw.ui.forms import DefinitionsDialog, FormDialog
from PySide6.QtWidgets import QWidget
from qfluentwidgets import LineEdit

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Variable


class VariableEditor(FormDialog):
    def __init__(self, parent: QWidget, variable: Variable | None = None):
        super().__init__(tr("Script variable"), parent, translate=tr)
        self.key = LineEdit(self)
        self.value = LineEdit(self)
        if variable is not None:
            self.key.setText(variable.key)
            self.value.setText(variable.value)
        form = self.form()
        form.addRow(tr("Name"), self.key)
        form.addRow(tr("Value"), self.value)
        self.key.setPlaceholderText("PROJECT_DIR")

    def get_variable(self) -> Variable:
        return Variable(self.key.text().strip(), self.value.text())


class VariablesDialog(DefinitionsDialog[Variable]):
    def __init__(self, parent, items, edit, validate):
        super().__init__(
            tr("Manage variables"),
            parent,
            items,
            lambda item: item.key,
            edit,
            validate,
            translate=tr,
        )
