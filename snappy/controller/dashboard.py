from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.qt.domain.view import UiWidgetMode
from pylizlib.qtfw.util.ui import UiUtils
from PySide6.QtCore import Qt, QTimer
from qfluentwidgets import FluentIcon, InfoBar, InfoBarPosition, NavigationItemPosition

from snappy.application.app import PATH_SCRIPTS, AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.controller.backup import BackupController
from snappy.controller.catalogue import CatalogueController
from snappy.controller.catalogue_searcher import CatalogueSearcherController
from snappy.controller.help import HelpController
from snappy.controller.history import ActionHistoryController
from snappy.controller.home import HomeController
from snappy.controller.mcp import McpController
from snappy.controller.scripts.controller import ScriptController
from snappy.controller.setting import SettingController
from snappy.controller.updates import AutoUpdateController
from snappy.core.snap import (
    SnapshotCatalogue,
    SnapshotInstallMetadataError,
    SnapshotOperationPhase,
    SnapshotOperationUpdate,
)

if TYPE_CHECKING:
    from snappy.model.dashboard import SnappyData
from snappy.core.history import ActionCategory, ActionType
from snappy.model.catalogue.data import SnappySnapshotData
from snappy.model.catalogue.tasks import operation_status
from snappy.model.dashboard import DashboardModel
from snappy.model.history import log_action
from snappy.model.scripts.shells import shell_profiles
from snappy.view.dashboard import DashboardView


class DashboardController:
    """
    Main controller for the application dashboard.

    This class serves as the central hub of the application, initializing and
    coordinating all other major controllers (Home, Catalogue, Search, Backup, etc.).
    It manages the main navigation interface and coordinates global data updates.
    """

    def __init__(self, catalogue: SnapshotCatalogue | None = None, /):
        """
        Initializes the DashboardController.

        Sets up the main view, model, and all child controllers, and adds their
        respective views as sub-interfaces to the main dashboard navigation.
        """
        super().__init__()

        self.view = DashboardView()
        self.model = DashboardModel(catalogue)
        self.auto_updater = AutoUpdateController()

        self.home = HomeController()
        self.searcher = CatalogueSearcherController(
            self.model.snap_catalogue, self.view, self.model
        )
        self.history = ActionHistoryController()
        self.help = HelpController()
        self.catalogue = CatalogueController(self.model, self.__open_search_page)
        self.backup = BackupController(self.model, self.catalogue.create_manual_backup)
        self.script_controller = ScriptController(
            PATH_SCRIPTS.parent,
            self.model.snap_catalogue,
            shells=shell_profiles(),
            parent=self.view,
        )
        self._setup_script_install_queue()
        self.script_controller.model.service.install_snapshot = self._install_script_snapshot
        self.scripts = self.script_controller.workspace
        self.catalogue.scripts = self.script_controller.model.bridge
        self.catalogue.script_history = self.script_controller.model.history
        self.catalogue.retained_tree_locks = self.script_controller.model.history.locks
        self.backup.scripts = self.script_controller.model.bridge
        self.home.view.set_script_counts(0, 0)
        self.home.view.set_running_scripts(0)
        self.scripts.scripts_changed.connect(self.home.update_script_definitions)
        self.scripts.active_changed.connect(self.home.view.set_running_scripts)
        self.home.view.open_catalogue_requested.connect(
            self.catalogue.view.signal_open_catalogue_folder_requested.emit
        )
        self.home.view.scripts_requested.connect(lambda: self.view.switchTo(self.scripts.view))
        self.home.view.script_history_requested.connect(self.__open_script_history)
        self.view.scripts_active = self.script_controller.has_active_work
        self.view.close_script_editors = self.scripts.close_editors
        self.settings = SettingController(
            self.model,
            cli_running=self.script_controller.has_active_work,
            auto_updater=self.auto_updater,
        )
        self.settings.view.signal_clear_search_history_request.connect(
            self.searcher.clear_search_history
        )
        self.settings.model.custom_fields_saved.connect(self.catalogue.view.reload_data)
        self.mcp = McpController(self.view, install=self._install_mcp_snapshot)
        self.mcp.bind_operation_feedback(
            self.model,
            can_refresh=lambda: (
                not (self.catalogue.installation.active or self._script_install_active)
            ),
        )
        self.settings.view.mcp_controller = self.mcp
        self._operation_views = (
            self.home.view,
            self.catalogue.view,
            self.searcher.view,
            self.history.view,
            self.backup.view,
            self.help.view,
            self.settings.view,
            self.mcp.view,
        )

        self.view.addSubInterface(
            self.home.view, FluentIcon.HOME, self.home.view.window_name, NavigationItemPosition.TOP
        )
        self.view.addSubInterface(
            self.catalogue.view,
            FluentIcon.BOOK_SHELF,
            self.catalogue.view.window_name,
            NavigationItemPosition.TOP,
        )
        self.view.addSubInterface(
            self.searcher.view,
            FluentIcon.SEARCH,
            self.searcher.view.window_name,
            NavigationItemPosition.TOP,
        )
        self.view.addSubInterface(
            self.history.view,
            FluentIcon.HISTORY,
            self.history.view.window_name,
            NavigationItemPosition.TOP,
        )
        self.view.addSubInterface(
            self.backup.view,
            FluentIcon.SAVE,
            self.backup.view.window_name,
            NavigationItemPosition.TOP,
        )
        self.view.addSubInterface(
            self.scripts.view,
            FluentIcon.COMMAND_PROMPT,
            self.scripts.view.window_name,
            NavigationItemPosition.TOP,
        )
        self.view.addSubInterface(
            self.mcp.view, FluentIcon.LINK, self.mcp.view.window_name, NavigationItemPosition.BOTTOM
        )
        self.view.addSubInterface(
            self.help.view,
            FluentIcon.HELP,
            self.help.view.window_name,
            NavigationItemPosition.BOTTOM,
        )
        self.view.addSubInterface(
            self.settings.view,
            FluentIcon.SETTING,
            self.settings.view.window_name,
            NavigationItemPosition.BOTTOM,
        )

        self.cached_data: SnappyData | None = None

    def _setup_script_install_queue(self):
        self._script_install_queue = deque()
        self._script_install_active = False
        self._script_install_timer = QTimer(self.model)
        self._script_install_timer.setInterval(100)
        self._script_install_timer.timeout.connect(self._drain_script_installs)

    def _install_script_snapshot(self, node, on_done, is_active, script_chain=()):
        self._script_install_queue.append((node, on_done, is_active, script_chain))
        if not self._script_install_timer.isActive():
            self._script_install_timer.start()

    def _drain_script_installs(self):
        # Cancel queued requests even while a refresh or an install is active.
        waiting = []
        while self._script_install_queue:
            request = self._script_install_queue.popleft()
            if request[2]():
                waiting.append(request)
            else:
                request[1](None, cancelled=True)
        self._script_install_queue.extend(waiting)
        if not waiting:
            self._script_install_timer.stop()
            return
        if (
            self._script_install_active
            or self.model.operation_active
            or self.catalogue.installation.active
        ):
            return

        node, on_done, is_active, script_chain = self._script_install_queue.popleft()
        if not self._script_install_queue:
            self._script_install_timer.stop()
        self._script_install_active = True

        def complete(error=None, *, cancelled=False):
            self._script_install_active = False
            on_done(error, cancelled=cancelled)

        try:
            self._begin_script_install(node, complete, is_active, script_chain)
        except Exception as error:
            complete(error)

    def _begin_script_install(self, node, on_done, is_active, script_chain):
        catalogue = self.script_controller.model.resolve_catalogue(node.catalogue_id)
        if catalogue is None:
            on_done(ValueError(tr("The selected catalogue is unavailable")))
            return

        self._begin_catalogue_install(catalogue, node.snapshot_id, on_done, is_active, script_chain)

    def _install_mcp_snapshot(self, snapshot_id, on_done, is_active):
        if self._script_install_active or self.catalogue.installation.active:
            on_done(ValueError(tr("Another snapshot installation is already in progress.")))
            return

        def complete(error=None, *, cancelled=False):
            def report():
                on_done(error, cancelled=cancelled)

            installed = not cancelled and (
                error is None or isinstance(error, SnapshotInstallMetadataError)
            )
            if installed and self.model.operation_active:
                # The shared install workflow starts its refresh before calling back.
                self.model.signal_on_update_complete.connect(
                    report, Qt.ConnectionType.SingleShotConnection
                )
            else:
                report()

        self._begin_catalogue_install(self.model.snap_catalogue, snapshot_id, complete, is_active)

    def _begin_catalogue_install(self, catalogue, snapshot_id, on_done, is_active, script_chain=()):
        """Resolve the current snapshot before entering the catalogue menu's install workflow."""

        def lookup():
            snapshot = catalogue.get_by_id(snapshot_id)
            if snapshot is None:
                raise ValueError(tr("The selected snapshot is unavailable"))
            return snapshot

        def install(snapshot):
            if not is_active():
                on_done(None, cancelled=True)
            elif self.model.snap_catalogue is not catalogue:
                on_done(ValueError(tr("The selected catalogue changed while waiting")))
            else:
                try:
                    self.catalogue.install_snapshot(
                        snapshot, on_done=on_done, is_active=is_active, script_chain=script_chain
                    )
                except Exception as error:
                    on_done(error)

        self.model.run_heavy_operation(
            tr("Install snapshot"),
            tr("Checking snapshot…"),
            lookup,
            on_result=install,
            update_dashboard=False,
            on_incomplete=lambda error: on_done(error, cancelled=error is None),
            is_cancelled=lambda: not is_active(),
        )

    def __open_script_history(self):
        self.view.switchTo(self.scripts.view)
        self.scripts.show_history()

    def __handle_data_updated(self, data: SnappyData):
        """
        Handles the event when new dashboard data is loaded.

        Distributes the updated data to the child controllers (Catalogue, Home, Backup, etc.)
        so they can refresh their respective views.

        Args:
            data (SnappyData): The newly updated application data.
        """
        logger.debug("Updated dashboard data received in controller. Updating view...")
        snap_data = SnappySnapshotData(
            snapshot_list=data.snapshots,
            home_statistics=data.home_statistics,
            backup_count=data.backup_count,
            backups=data.backups,
            unreadable_snapshots=data.unreadable_snapshots,
            associated_folder_availability=data.associated_folder_availability,
            installed_copy_paths=data.installed_copy_paths,
        )
        self.cached_data = data
        self.script_controller.model.update_environment(
            self.model.snap_catalogue, shells=shell_profiles(), snapshots=data.snapshots
        )
        self.scripts.refresh()
        self.mcp.update_catalogue(self.model.snap_catalogue, data)
        self.catalogue.update_data(snap_data)
        self.home.update_data(snap_data)
        self.searcher.update_snapshots(data.snapshots)
        self.backup.update_data(data.backups or [], data.snapshots)
        if self.history.view.isVisible():
            self.history.reload()

    def __handle_catalogue_invalidated(self):
        """Clear every view that could still reference the previous catalogue."""
        self.cached_data = None
        self.script_controller.model.update_environment(
            self.model.snap_catalogue, shells=shell_profiles(), snapshots=()
        )
        self.scripts.refresh()
        self.mcp.clear_catalogue()
        empty = SnappySnapshotData(snapshot_list=[])
        self.catalogue.update_data(empty)
        self.home.update_data(empty)
        self.searcher.update_snapshots([], reset_scope=True)
        self.backup.update_data([])

    def __handle_update_started(self, description: str):
        """Show the new operation on every dashboard page."""
        self.__show_operation_feedback(description)
        for view in self._operation_views:
            view.set_state(UiWidgetMode.UPDATING)

    def __handle_update_complete(self):
        """
        Handles the event when a global data refresh completes.

        Restores all child views to a 'DISPLAYING' state.
        """
        for view in self._operation_views:
            view.set_state(UiWidgetMode.DISPLAYING)

    def __open_search_page(self, snapshot=None):
        """
        Opens the search page and optionally scopes the search to a specific snapshot.

        Args:
            snapshot: Optional snapshot to restrict the search context.
        """
        self.searcher.open(snapshot)
        self.view.switchTo(self.searcher.view)

    def __on_f5_pressed(self):
        """
        Handles the manual refresh action triggered by the F5 key.
        """
        self.model.update()

    def __handle_update_already_running(self):
        """Show a brief notice when an update request is rejected as a duplicate."""
        InfoBar.warning(
            title=tr("Operation already in progress"),
            content=tr("Wait for the current operation to finish before starting another."),
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=3500,
            parent=self.view,
        )

    def __handle_heavy_operation_warning(self, title: str, message: str):
        """Show a post-commit warning without implying that the local install failed."""
        InfoBar.warning(
            title=title,
            content=message,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=10000,
            parent=self.view,
        )

    def __connect_signals(self):
        """
        Connects all UI and model signals to their respective handler slots.
        """
        self.view.window_size_changed.connect(self.model.save_window_size)
        self.view.f5_pressed.connect(self.__on_f5_pressed)
        self.model.signal_on_update_started.connect(self.__handle_update_started)
        self.model.signal_on_update_complete.connect(self.__handle_update_complete)
        self.model.signal_on_update_already_running.connect(self.__handle_update_already_running)
        self.model.signal_on_updated_data_available.connect(self.__handle_data_updated)
        self.model.signal_on_catalogue_invalidated.connect(self.__handle_catalogue_invalidated)
        self.settings.model.backup_path_updated.connect(
            lambda _: self.backup.update_data(
                [], self.cached_data.snapshots if self.cached_data else []
            )
        )
        self.model.signal_on_operation_update.connect(self.__handle_operation_update)
        for view in self._operation_views:
            view.update_cancel_requested.connect(self.model.cancel_catalogue_wait)
        self.model.signal_on_heavy_operation_success.connect(UiUtils.show_message)
        self.model.signal_on_heavy_operation_error.connect(UiUtils.show_message)
        self.model.signal_on_heavy_operation_warning.connect(self.__handle_heavy_operation_warning)

    def __handle_operation_update(self, update: SnapshotOperationUpdate):
        """Display the phase received from the catalogue worker."""
        self.__show_operation_feedback(
            operation_status(update),
            update.detail,
            update.progress,
            can_cancel=update.phase == SnapshotOperationPhase.WAITING_FOR_CATALOGUE,
        )

    def __show_operation_feedback(
        self,
        text: str,
        detail: str = "",
        progress: int | None = None,
        *,
        can_cancel: bool = False,
    ):
        for view in self._operation_views:
            view.set_updating_text(text)
            view.set_updating_detail_text(detail)
            view.set_updating_progress(progress)
            view.set_wait_cancel_enabled(can_cancel)

    def start(self):
        """
        Starts the dashboard application flow.

        Shows the main view, establishes signal connections, and initiates the
        first data load for the catalogue, history, and dashboard models.
        """
        self.history.initialize_storage()
        logger.info("Application is starting...")
        log_action(ActionCategory.DASHBOARD, ActionType.DASHBOARD_APPLICATION_STARTED, "")
        startup_pages = {
            "home": self.home.view,
            "catalogue": self.catalogue.view,
            "search": self.searcher.view,
            "history": self.history.view,
            "backup": self.backup.view,
            "scripts": self.scripts.view,
            "mcp": self.mcp.view,
            "help": self.help.view,
            "settings": self.settings.view,
        }
        startup_screen = app_settings.get(AppSettings.startup_screen)
        self.view.switchTo(startup_pages.get(startup_screen, self.catalogue.view))
        self.view.show()
        self.auto_updater.start()
        self.__connect_signals()
        self.model.update()
        self.catalogue.init()
        self.mcp.start()
