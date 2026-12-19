"""Fluent dialog for choosing the definitions and values to share."""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CheckBox, SingleDirectionScrollArea

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.exchange_preparation import VariableSharing, prepare_exchange


class ExchangeOptionsDialog(FormDialog):
    """Review dependency inclusion and explicitly select each variable value.

    All values start unselected. The dialog only prepares data; its caller
    chooses a destination and performs publication after confirmation.
    """

    def __init__(self, parent, resource, commands=(), variables=()):
        super().__init__(tr("Share definition"), parent, translate=tr)
        self.resource, self.commands, self.variables = resource, tuple(commands), tuple(variables)
        self.yesButton.setText(tr("Continue"))
        self.include_dependencies = CheckBox(tr("Include dependencies"), self)
        self.include_dependencies.setVisible(not isinstance(resource, d.Variable))
        self.form().addRow(self.include_dependencies)
        # Histories can contain many entries; keep the confirmation buttons
        # reachable even when the parent window is small.
        self.values_scroll = SingleDirectionScrollArea(self)
        self.values_scroll.setWidgetResizable(True)
        self.values_scroll.enableTransparentBackground()
        self.values_scroll.setMinimumHeight(100)
        self.values_scroll.setMaximumHeight(max(140, parent.height() - 220))
        self.values_widget = QWidget(self.values_scroll)
        self.values_widget.setObjectName("exchangeValues")
        self.values_widget.setStyleSheet("QWidget#exchangeValues { background: transparent; }")
        self.values_layout = QVBoxLayout(self.values_widget)
        self.values_scroll.setWidget(self.values_widget)
        self.form().addRow(self.values_scroll)
        self.checks = {}
        self.include_dependencies.toggled.connect(self._refresh_values)
        self._refresh_values()

    def _refresh_values(self, *_):
        while self.values_layout.count():
            item = self.values_layout.takeAt(0)
            if item is None:
                continue
            child = item.widget()
            if child is not None:
                child.deleteLater()
        self.checks = {}
        try:
            exchange = prepare_exchange(
                self.resource,
                self.commands,
                self.variables,
                include_dependencies=self.include_dependencies.isChecked(),
            )
        except (ValueError, TypeError) as error:
            self.show_error(str(error))
            return
        self.show_error("")
        keys = {item.key for item in exchange.variables}
        if isinstance(self.resource, d.Variable):
            keys.add(self.resource.key)
        variables = {item.key: item for item in self.variables}
        if isinstance(self.resource, d.Variable):
            variables[self.resource.key] = self.resource
        for key in sorted(keys):
            variable = variables[key]
            self.values_layout.addWidget(BodyLabel(key, self.values_widget))
            label = tr("Include current value")
            if variable.value is not None:
                label += f": {variable.value}"
            current = CheckBox(label, self.values_widget)
            current.setEnabled(variable.value is not None)
            self.values_layout.addWidget(current)
            history = []
            for entry in variable.history:
                checkbox = CheckBox(
                    f"{entry.changed_at.isoformat()} — {entry.value}", self.values_widget
                )
                self.values_layout.addWidget(checkbox)
                history.append(checkbox)
            self.checks[key] = (current, history)

    def exchange(self):
        """Return the selected exchange; unselected values stay private."""
        sharing = {
            key: VariableSharing(
                current.isChecked(),
                tuple(index for index, checkbox in enumerate(history) if checkbox.isChecked()),
            )
            for key, (current, history) in self.checks.items()
        }
        return prepare_exchange(
            self.resource,
            self.commands,
            self.variables,
            include_dependencies=self.include_dependencies.isChecked(),
            sharing=sharing,
        )

    def validate(self):
        try:
            self.exchange()
        except (TypeError, ValueError) as error:
            self.show_error(str(error))
            return False
        self.show_error("")
        return True
