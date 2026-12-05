from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentWindow, InfoBar, Theme, qconfig, setTheme, setThemeColor

from snappy.application.app import RESOURCE_ID_LOGO, app
from snappy.application.i18n import tr


class DashboardView(FluentWindow):
    """
    Main dashboard view for the Snappy application.
    Inherits from FluentWindow to provide a fluent design interface.
    """

    f5_pressed = Signal()

    def __init__(self):
        """
        Initialize the dashboard view, setting up the window properties and shortcuts.
        """
        super().__init__()
        self.cli_running = lambda: False
        self._close_pending = False
        self.__init_window()
        self.__init_shortcuts()
        qconfig.themeChanged.connect(self._apply_theme)
        QApplication.styleHints().colorSchemeChanged.connect(self._on_system_theme_changed)

    def __init_window(self):
        """
        Set up the window's dimensions, icon, title, and theme settings based on system preferences.
        """
        self.resize(1100, 700)
        self.setWindowIcon(QIcon(RESOURCE_ID_LOGO))
        self.setWindowTitle(app.name)
        setThemeColor(qconfig.get(qconfig.themeColor), save=False)

    @Slot(object)
    def _apply_theme(self, theme: Theme):
        setTheme(theme, save=False)

    @Slot(Qt.ColorScheme)
    def _on_system_theme_changed(self, scheme: Qt.ColorScheme):
        if qconfig.get(qconfig.themeMode) != Theme.AUTO:
            return

        # Update the resolved palette while retaining the saved Auto preference.
        qconfig.theme = {Qt.ColorScheme.Light: Theme.LIGHT, Qt.ColorScheme.Dark: Theme.DARK}.get(
            scheme, Theme.AUTO
        )
        self._apply_theme(Theme.AUTO)

    def __init_shortcuts(self):
        """
        Initialize keyboard shortcuts for the dashboard, such as F5 for refreshing.
        """
        shortcut = QShortcut(QKeySequence("F5"), self)
        shortcut.activated.connect(self.f5_pressed.emit)

    def closeEvent(self, e):
        if not self.cli_running():
            super().closeEvent(e)
            return
        e.ignore()
        if not self._close_pending:
            self._close_pending = True
            InfoBar.info(
                tr("Close queued"),
                tr("Snappy will close when the running script finishes or is stopped."),
                parent=self,
            )

    @Slot()
    def finish_pending_close(self):
        if self._close_pending:
            self._close_pending = False
            self.close()
