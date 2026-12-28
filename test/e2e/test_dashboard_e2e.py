from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


def test_dashboard_f5_refresh(running_dashboard, qtbot):
    """Use the real F5 shortcut and wait for the refreshed dashboard data."""
    dashboard = running_dashboard
    # Window shortcuts require native focus, which can arrive after the initial data load.
    QApplication.setActiveWindow(dashboard.view)
    qtbot.waitUntil(dashboard.view.isActiveWindow, timeout=5000)
    previous_data = dashboard.cached_data

    with qtbot.waitSignal(dashboard.model.signal_on_update_complete, timeout=10000):
        qtbot.keyClick(dashboard.view, Qt.Key.Key_F5)

    assert dashboard.cached_data is not previous_data
