"""Snappy labels and variable binding for the shared Fluent editors."""

from functools import partial

from pylizlib.qtfw.ui.forms import (
    DefinitionsDialog as FluentDefinitionsDialog,
)
from pylizlib.qtfw.ui.forms import (
    FormDialog,
)
from pylizlib.qtfw.ui.forms import (
    ValidationMessage as ValidationMessage,
)
from pylizlib.qtfw.ui.forms import (
    field as field,
)
from pylizlib.qtfw.ui.forms import (
    paragraph as paragraph,
)
from pylizlib.qtfw.ui.forms import (
    path_picker as fluent_path_picker,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import LineEdit

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Variable


class ScriptDialog(FormDialog):
    def __init__(self, title: str, parent: QWidget):
        super().__init__(title, parent, translate=tr)


DefinitionsDialog = partial(FluentDefinitionsDialog, translate=tr)
path_picker = partial(fluent_path_picker, translate=tr)


class VariableEditor(ScriptDialog):
    def __init__(self, parent: QWidget, variable: Variable | None = None):
        super().__init__(tr("Script variable"), parent)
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
