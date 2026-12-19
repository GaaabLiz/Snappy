from PySide6.QtCore import QEvent, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentWindow, MessageBox, Theme, qconfig, setTheme, setThemeColor

from snappy.application.app import RESOURCE_ID_LOGO, AppSettings, app, app_settings
from snappy.application.i18n import tr


class DashboardView(FluentWindow):
    """
    Main dashboard view for the Snappy application.
    Inherits from FluentWindow to provide a fluent design interface.
    """

    f5_pressed = Signal()
    stop_cli_requested = Signal()

    def __init__(self):
        """
        Initialize the dashboard view, setting up the window properties and shortcuts.
        """
        super().__init__()
        self.cli_running = lambda: False
        self.scripts_active = lambda: False
        self.close_script_editors = lambda: True
        self._close_pending = False
        self._track_manual_resize = False
        self._manual_resize_pending = False
        self._suppress_resize_after_state_change = False
        self._save_window_size_timer = QTimer(self)
        self._save_window_size_timer.setSingleShot(True)
        self._save_window_size_timer.setInterval(400)
        self._save_window_size_timer.timeout.connect(self._save_manual_window_size)
        self._state_resize_suppression_timer = QTimer(self)
        self._state_resize_suppression_timer.setSingleShot(True)
        self._state_resize_suppression_timer.setInterval(250)
        self._state_resize_suppression_timer.timeout.connect(self._clear_state_resize_suppression)
        self.__init_window()
        self._track_manual_resize = True
        self.__init_shortcuts()
        qconfig.themeChanged.connect(self._apply_theme)
        QApplication.styleHints().colorSchemeChanged.connect(self._on_system_theme_changed)

    def __init_window(self):
        """
        Set up the window's dimensions, icon, title, and theme settings based on system preferences.
        """
        self.resize(
            app_settings.get(AppSettings.window_width),
            app_settings.get(AppSettings.window_height),
        )
        self.setWindowIcon(QIcon(RESOURCE_ID_LOGO))
        self.setWindowTitle(app.name)
        setThemeColor(qconfig.get(qconfig.themeColor), save=False)
        setTheme(qconfig.get(qconfig.themeMode), save=False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self._track_manual_resize:
            return

        if self._suppress_resize_after_state_change:
            self._suppress_resize_after_state_change = False
            self._state_resize_suppression_timer.stop()
            return

        if self.isMaximized() or self.isFullScreen() or self.isMinimized():
            self._cancel_pending_window_size_save()
            return

        if QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            self._manual_resize_pending = True
            self._save_window_size_timer.start()

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange:
            self._cancel_pending_window_size_save()
            self._suppress_resize_after_state_change = True
            self._state_resize_suppression_timer.start()
        super().changeEvent(e)

    def _cancel_pending_window_size_save(self):
        self._manual_resize_pending = False
        self._save_window_size_timer.stop()

    def _clear_state_resize_suppression(self):
        self._suppress_resize_after_state_change = False

    def _save_manual_window_size(self):
        if not self._manual_resize_pending:
            return
        self._manual_resize_pending = False
        if self.isMaximized() or self.isFullScreen() or self.isMinimized():
            return

        size = self.size()
        width = size.width()
        height = size.height()
        if width == app_settings.get(AppSettings.window_width) and height == app_settings.get(
            AppSettings.window_height
        ):
            return

        app_settings.set(AppSettings.window_width, width, save=False)
        app_settings.set(AppSettings.window_height, height, save=False)
        app_settings.save()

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
        self._save_manual_window_size()

        def block_active_scripts():
            if not self.scripts_active():
                return False
            e.ignore()
            box = MessageBox(
                tr("Scripts running"),
                tr("Stop all active script executions before closing Snappy."),
                self,
            )
            box.yesButton.setText(tr("OK"))
            box.cancelButton.hide()
            box.exec()
            return True

        if block_active_scripts():
            return
        if not self.close_script_editors():
            e.ignore()
            return
        # An automatic execution can start while an editor prompt is open.
        if block_active_scripts():
            return
        if self._close_pending:
            e.ignore()
            return
        if not self.cli_running():
            super().closeEvent(e)
            return
        e.ignore()
        box = MessageBox(
            tr("Script running"),
            tr("Close Snappy and stop the script?"),
            self,
        )
        box.yesButton.setText(tr("Close and stop script"))
        box.cancelButton.setText(tr("Cancel and wait"))
        if box.exec():
            if self.cli_running():
                self._close_pending = True
                self.stop_cli_requested.emit()
            else:
                self.close()

    @Slot()
    def finish_pending_close(self):
        if self._close_pending:
            self._close_pending = False
            self.close()
