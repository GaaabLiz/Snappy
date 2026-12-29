"""The sharing dialog defaults to withholding private variable values."""

from dataclasses import replace

from PySide6.QtWidgets import QWidget

from snappy.core.scripts.domain import PreviousValue
from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog
from test.unit.test_script_definitions import CMD, NOW, SCRIPT, VAR


def test_fluent_dialog_shares_only_selected_values(qtbot):
    variable = replace(VAR, value="current", history=(PreviousValue("old", NOW),))
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = ExchangeOptionsDialog(parent, SCRIPT, (CMD,), (variable,))
    qtbot.addWidget(dialog)
    assert dialog.exchange().variables == ()
    dialog.include_dependencies.setChecked(True)
    current, history = dialog.checks["ROOT"]
    assert "current" in current.text() and "old" in history[0].text()
    assert not current.isChecked() and not history[0].isChecked()
    assert dialog.exchange().variables[0].value is None
    history[0].setChecked(True)
    result = dialog.exchange().variables[0]
    assert result.value is None and result.history == variable.history


def test_dialog_reports_missing_dependency(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = ExchangeOptionsDialog(parent, SCRIPT)
    qtbot.addWidget(dialog)
    dialog.include_dependencies.setChecked(True)
    assert not dialog.validate()


def test_variable_export_options_include_entire_history(qtbot):
    variable = replace(
        VAR, value="current", history=tuple(PreviousValue(str(i), NOW) for i in range(50))
    )
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = ExchangeOptionsDialog(parent, variable)
    qtbot.addWidget(dialog)

    result = dialog.exchange().resource
    assert result.value is None and result.history == ()
    dialog.include_history.setChecked(True)
    result = dialog.exchange().resource
    assert result.value is None and result.history == variable.history
    dialog.include_current.setChecked(True)
    dialog.include_history.setChecked(False)
    result = dialog.exchange().resource
    assert result.value == variable.value and result.history == ()
