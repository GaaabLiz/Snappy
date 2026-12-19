"""The sharing dialog defaults to withholding private variable values."""

from dataclasses import replace

from PySide6.QtWidgets import QWidget

from snappy.domain.script_definitions import PreviousValue
from snappy.view.exchange_options import ExchangeOptionsDialog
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


def test_long_variable_history_remains_scrollable(qtbot):
    variable = replace(
        VAR, value="current", history=tuple(PreviousValue(str(i), NOW) for i in range(50))
    )
    parent = QWidget()
    parent.resize(700, 450)
    qtbot.addWidget(parent)
    parent.show()
    dialog = ExchangeOptionsDialog(parent, variable)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.values_scroll.verticalScrollBar().maximum() > 0)
    current, history = dialog.checks[variable.key]
    history[-1].setChecked(True)
    dialog.values_scroll.verticalScrollBar().setValue(
        dialog.values_scroll.verticalScrollBar().maximum()
    )
    assert history[-1].isChecked() and not current.isChecked()
    assert dialog.exchange().resource.history == (variable.history[-1],)
