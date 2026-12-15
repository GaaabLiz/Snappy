import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from pylizlib.qtfw.widgets.dialog.about import AboutMessageBox
from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QApplication, QFileDialog
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox

from snappy.application.app import RESOURCE_ID_LOGO, AppSettings, app, app_settings
from snappy.application.i18n import tr
from snappy.application.startup import configure_startup
from snappy.model.dashboard import DashboardModel
from snappy.model.history import ActionCategory, ActionType, clear_action_history, log_action
from snappy.model.setting import SettingModel
from snappy.model.self_updater import AutoUpdateController
from snappy.view.setting import WidgetSettings
from snappy.view.setting_catalogue import CatalogueStorageDialog
from snappy.view.setting_custom import CustomFieldsDialog
from snappy.view.util.confirmation import ConfirmationSection, confirm_operation

if TYPE_CHECKING:
    from pylizlib.core.os.snap.domain import SnapshotBackupCleanupPlan


class SettingController:
    """
    Controller for managing application settings.

    This controller handles interactions on the settings view, allowing the user
    to modify application configurations such as paths, language, theme, and more.
    It orchestrates the SettingModel and WidgetSettings by connecting their signals.
    """

    def __init__(
        self,
        dash_model: DashboardModel,
        *,
        cli_running: Callable[[], bool] | None = None,
        auto_updater: AutoUpdateController | None = None,
    ):
        """
        Initializes the SettingController.

        Args:
            dash_model (DashboardModel): The dashboard model, required to trigger UI updates
                and access the catalogue when settings change.
        """
        self.dash_model = dash_model
        self._cli_running = cli_running or (lambda: False)

        # Instantiate Model and View
        self.model = SettingModel(dash_model)
        self.view = WidgetSettings()
        self.view.save_custom_fields = self.model.save_custom_fields
        self._restart_pending = False
        self._startup_update_in_progress = False
        self.auto_updater = auto_updater

        # Connections: View -> Controller/Model
        self.view.signal_configure_custom_fields.connect(self.__configure_custom_fields)
        self.view.signal_request_update.connect(self.dash_model.update)
        self.view.signal_ask_catalogue_path.connect(self.__ask_catalogue_path)
        self.view.signal_ask_backup_path.connect(self.__ask_backup_path)
        self.view.signal_open_dir_request.connect(self.__open_directory)
        self.view.signal_clear_backups_request.connect(self.__clear_backup_directory)
        self.view.signal_clear_history_request.connect(self.__clear_action_history)
        self.view.signal_clear_mcp_history_request.connect(self.__clear_mcp_history)
        self.view.signal_open_about_dialog_request.connect(self.__open_info_dialog)
        if self.auto_updater is not None:
            self.view.signal_check_updates_request.connect(self.auto_updater.check_now)
            self.auto_updater.notification.connect(self.__show_update_notification)
        self.view.signal_language_changed.connect(self.__on_language_or_theme_changed)
        self.view.signal_theme_changed.connect(self.__on_language_or_theme_changed)
        AppSettings.start_with_system.valueChanged.connect(self.__on_startup_changed)
        AppSettings.app_log_compression.valueChanged.connect(self.__on_logging_settings_changed)
        AppSettings.app_log_retention_days.valueChanged.connect(self.__on_logging_settings_changed)
        AppSettings.ui_scale.valueChanged.connect(self.__on_language_or_theme_changed)

        # Connections: Model -> View/Controller
        self.model.catalogue_path_updated.connect(self.__on_catalogue_path_updated)
        self.model.backup_path_updated.connect(self.__on_backup_path_updated)

    def __show_update_notification(self, title: str, content: str, warning: bool):
        """Display status messages from the background release updater."""
        show_message = InfoBar.warning if warning else InfoBar.info
        show_message(
            title=title,
            content=content,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=10000,
            parent=self.view,
        )

    def __configure_custom_fields(self):
        dialog = CustomFieldsDialog(
            app_settings.get(AppSettings.snap_custom_data),
            self.model.save_custom_fields,
            self.view,
        )
        dialog.exec()

    def __on_catalogue_path_updated(self, directory: str):
        self.view.update_catalogue_path(directory)

    def __on_backup_path_updated(self, directory: str):
        self.view.update_backup_path(directory)

    def __on_logging_settings_changed(self, *_):
        """Explain that log rotation options are applied at the next startup."""
        box = MessageBox(
            tr("Restart required"),
            tr("Log settings will take effect the next time you start the application."),
            parent=self.view,
        )
        box.yesButton.setText(tr("Close"))
        box.cancelButton.hide()
        box.exec()

    def __on_startup_changed(self, enabled: bool):
        """Update the current user's system startup entry when the switch changes."""
        if self._startup_update_in_progress:
            return
        try:
            configure_startup(enabled)
        except Exception as error:
            self._startup_update_in_progress = True
            try:
                app_settings.set(AppSettings.start_with_system, not enabled)
            finally:
                self._startup_update_in_progress = False
            MessageBox(
                tr("Startup integration error"),
                tr("Could not update the startup setting: {error}", error=str(error)),
                parent=self.view,
            ).exec_()

    def __on_language_or_theme_changed(self):
        """
        Handles settings changes that require an application restart.

        If confirmed, it waits for active operations to finish before restarting.
        """
        if self._restart_pending:
            return

        w = MessageBox(
            tr("Restart required"),
            tr("The application needs to restart to apply the changes. Restart now?"),
            parent=self.view,
        )
        if w.exec_():
            self._restart_pending = True
            if self.dash_model.operation_active or self._cli_running():
                InfoBar.info(
                    title=tr("Restart queued"),
                    content=tr("The application will restart when current operations finish."),
                    orient=Qt.Orientation.Horizontal,
                    isClosable=True,
                    position=InfoBarPosition.TOP_RIGHT,
                    duration=5000,
                    parent=self.view,
                )
                QTimer.singleShot(100, self.__restart_when_idle)
                return
            self.__restart_when_idle()

    def __restart_when_idle(self):
        """Waits for current work, then starts a replacement process before quitting."""
        if not self._restart_pending:
            return
        if self.dash_model.operation_active or self._cli_running():
            QTimer.singleShot(100, self.__restart_when_idle)
            return

        args = sys.argv[:]
        if not args:
            self.__show_restart_error(tr("The application entry point is unavailable."))
            return
        try:
            if getattr(sys, "frozen", False):
                environment = QProcessEnvironment.systemEnvironment()
                environment.insert("PYINSTALLER_RESET_ENVIRONMENT", "1")
                process = QProcess()
                process.setProcessEnvironment(environment)
                process.setProgram(sys.executable)
                process.setArguments(args[1:])
                result = process.startDetached()
            else:
                args[0] = os.path.abspath(args[0])
                result = QProcess.startDetached(sys.executable, args)
            started = result[0] if isinstance(result, tuple) else bool(result)
        except Exception as error:
            started = False
            error_detail = str(error)
        else:
            error_detail = tr("Qt did not start the process.")

        if not started:
            self.__show_restart_error(error_detail)
            return

        self.model.log_restart_confirmed()
        self._restart_pending = False
        current_app = QApplication.instance()
        if current_app is not None:
            current_app.quit()

    def __show_restart_error(self, error: str):
        """Leaves the current session running and reports a failed restart."""
        self._restart_pending = False
        MessageBox(
            tr("Error"),
            tr("The new application process could not be started: {error}", error=error),
            parent=self.view,
        ).exec_()

    def __ask_catalogue_path(self):
        """Select and verify a local folder or a mounted shared catalogue."""
        if self.dash_model.operation_active or self._cli_running():
            return
        dialog = CatalogueStorageDialog(
            app_settings.get(AppSettings.catalogue_path),
            bool(app_settings.get(AppSettings.catalogue_remote_enabled)),
            self.view,
        )
        if not dialog.exec():
            return
        directory = dialog.catalogue_path
        remote = dialog.is_remote
        if directory and confirm_operation(
            self.view,
            tr("Configure catalogue storage"),
            tr(
                "Snappy will verify the selection before saving. Remote setup creates or reads its "
                "identity marker."
                if remote
                else "Use this local folder as the catalogue for future operations."
            ),
            tr("Configure"),
            [
                ConfirmationSection(
                    tr("Network share" if remote else "Catalogue folder"),
                    [directory],
                )
            ],
        ):

            def activate(prepared):
                if self._cli_running():
                    InfoBar.warning(
                        title=tr("Scripts running"),
                        content=tr("Stop script executions before changing the catalogue."),
                        orient=Qt.Orientation.Horizontal,
                        isClosable=True,
                        position=InfoBarPosition.TOP_RIGHT,
                        duration=5000,
                        parent=self.view,
                    )
                    return
                try:
                    self.model.apply_catalogue_configuration(prepared)
                except Exception as error:
                    MessageBox(
                        tr("Catalogue setup failed"),
                        tr("The verified selection could not be saved: {error}", error=error),
                        parent=self.view,
                    ).exec_()
                    return
                InfoBar.success(
                    title=tr("Catalogue ready"),
                    content=tr("The catalogue selection has been saved."),
                    orient=Qt.Orientation.Horizontal,
                    isClosable=True,
                    position=InfoBarPosition.TOP_RIGHT,
                    duration=5000,
                    parent=self.view,
                )

            self.dash_model.run_heavy_operation(
                tr("Configure catalogue storage"),
                tr("Checking catalogue access…"),
                lambda: self.model.prepare_catalogue_configuration(directory, remote),
                on_result=activate,
                update_dashboard=False,
                error_msg_title=tr("Catalogue setup failed"),
                error_msg_template=tr("The catalogue could not be configured: {error}"),
            )

    def __ask_backup_path(self):
        """
        Opens a directory selection dialog to choose a new backup path.
        Delegates the logic to the model.
        """
        directory = QFileDialog.getExistingDirectory(None, tr("Select the backup folder"))
        if directory and confirm_operation(
            self.view,
            tr("Select the backup folder"),
            tr("Save future backups here. Existing archives stay in place."),
            tr("Use this folder"),
            [ConfirmationSection(tr("Backup folder"), [directory])],
        ):
            try:
                self.model.set_backup_path(directory)
            except Exception as error:
                MessageBox(
                    tr("Error"),
                    tr("The backup path could not be saved: {error}", error=str(error)),
                    parent=self.view,
                ).exec_()

    def __open_directory(self):
        """
        Opens the application's internal configuration directory in the file explorer.
        """
        path = app.path
        if Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def __clear_backup_directory(self):
        """Read a fixed list of backups in a worker before asking for confirmation."""
        title = tr("Backup folder cleanup")
        error_message = tr("An error occurred while cleaning the backup folder: {error}")

        def confirm(plan: "SnapshotBackupCleanupPlan"):
            if not plan.paths:
                MessageBox(
                    title, tr("There are no managed backups to delete."), parent=self.view
                ).exec_()
                return
            if not confirm_operation(
                self.view,
                title,
                tr("Only the backup archives listed below will be deleted."),
                tr("Delete"),
                [ConfirmationSection(tr("Archives to delete"), plan.paths)],
            ):
                return

            self.dash_model.run_heavy_operation(
                tr("Clean backups"),
                tr("Cleaning backup folder"),
                lambda: self.model.clear_backup_directory(plan),
                success_msg_title=tr("Backups cleaned"),
                success_msg=tr("The confirmed backups were deleted successfully."),
                error_msg_template=error_message,
            )

        self.dash_model.run_heavy_operation(
            title,
            tr("Reading backups..."),
            self.dash_model.snap_catalogue.get_backup_cleanup_plan,
            on_result=confirm,
            error_msg_template=error_message,
            update_dashboard=False,
        )

    def __clear_mcp_history(self):
        """Confirm and clear MCP request metadata while preserving client tokens."""
        title = tr("Clear MCP request history")
        if not confirm_operation(
            self.view,
            title,
            tr("This will permanently delete all requests recorded in the MCP history."),
            tr("Clear history"),
            [ConfirmationSection(tr("Requests to delete"), [tr("All recorded MCP requests")])],
        ):
            return

        controller = self.view.mcp_controller
        if controller is None:
            MessageBox(
                tr("Error"), tr("The MCP request history could not be cleared."), parent=self.view
            ).exec_()
            return
        if not controller.clear_request_history():
            return

        InfoBar.success(
            title=tr("MCP request history cleared"),
            content=tr("All MCP requests have been deleted."),
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=5000,
            parent=self.view,
        )

    def __clear_action_history(self):
        """Confirm and clear the application's recorded action history."""
        title = tr("Clear action history")
        if not confirm_operation(
            self.view,
            title,
            tr("This will permanently delete all actions recorded in the action history."),
            tr("Clear history"),
            [ConfirmationSection(tr("Actions to delete"), [tr("All recorded actions")])],
        ):
            return

        if not clear_action_history():
            MessageBox(
                tr("Error"), tr("The action history could not be cleared."), parent=self.view
            ).exec_()
            return

        log_action(ActionCategory.SETTINGS, ActionType.SETTINGS_ACTION_HISTORY_CLEARED)

        InfoBar.success(
            title=tr("History cleared"),
            content=tr("All actions recorded in the application history have been deleted."),
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=5000,
            parent=self.view,
        )

    def __open_info_dialog(self):
        """
        Opens the 'About' dialog displaying application information and version details.
        """
        w = AboutMessageBox(QIcon(RESOURCE_ID_LOGO), app.name, app.version or "", self.view)
        if hasattr(w, "versionLabel"):
            w.versionLabel.setText(tr("Version {version}", version=app.version or ""))
        if hasattr(w, "yesButton"):
            w.yesButton.setText(tr("Close"))
        if w.exec_():
            pass
