from PySide6.QtWidgets import QWidget

from snappy.view.settings.scripts import ScriptsSettingsTab


def test_settings_show_connected_terminal_and_directory_controls(qtbot):
    parent = QWidget()
    tab = ScriptsSettingsTab(parent)
    qtbot.addWidget(tab)
    assert tab.card_terminal_behavior is not None
    assert tab.card_execution_retention is not None
    assert not hasattr(tab, "card_script_continue_on_error")
    assert not hasattr(tab, "card_script_cancel_grace_period")
    assert not hasattr(tab, "card_script_replacement_size")
