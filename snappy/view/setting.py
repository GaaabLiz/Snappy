from typing import cast

from pylizlib.qtfw.widgets.card import MasterListSettingCard
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QInputDialog, QVBoxLayout, QWidget
from qfluentwidgets import (
    FluentIcon,
    MessageBox,
    OptionsSettingCard,
    PushButton,
    PushSettingCard,
    SwitchSettingCard,
    ToolTipFilter,
    ToolTipPosition,
)

from snappy.application.app import PATH_SCRIPTS, AppSettings, app, app_settings
from snappy.application.i18n import tr
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.setting import ComboSettingCard
from snappy.view.setting_custom import _ScriptsShellSettingsCard
from snappy.view.util.setting import SettingGroupManager


class WidgetSettings(SnappyQFrame):
    """
    The main settings view of the application.
    Displays various configuration options grouped by categories such as Snapshots, Backups,
    Favorites, Application, and Information.
    Emits signals when the user interacts with actionable settings (e.g., changing paths).
    """

    signal_open_dir_request = Signal()
    signal_close_and_clear_request = Signal()
    signal_open_about_dialog_request = Signal()
    signal_request_update = Signal()
    signal_ask_catalogue_path = Signal()
    signal_open_tags_dialog = Signal()
    signal_configure_custom_fields = Signal()
    signal_clear_backups_request = Signal()
    signal_clear_history_request = Signal()
    signal_clear_mcp_history_request = Signal()
    signal_ask_backup_path = Signal()
    signal_language_changed = Signal()
    signal_theme_changed = Signal()

    def __init__(self, parent=None):
        """
        Initializes the WidgetSettings view.

        Args:
            parent (QWidget, optional): The parent widget. Defaults to None.
        """
        super().__init__(
            name=tr("Settings"),
            parent=parent,
            subtitle=tr("Configure the application preferences and default behaviors."),
        )
        self.mcp_controller = None
        self.install_label_title()

        # Aggiungo i widgets
        self.__add_groups(self.get_scroll_layout())

        # Installo lo scroll nel layout principale
        self.install_scroll_on(self.master_layout)

    def update_catalogue_path(self, path: str):
        """
        Updates the displayed catalogue path on the UI.

        Args:
            path (str): The new catalogue path.
        """
        self.card_general_catalogue.setContent(self._catalogue_content(path))

    @staticmethod
    def _catalogue_content(path: str) -> str:
        if not app_settings.get(AppSettings.catalogue_remote_enabled):
            return tr("Local folder · {path}", path=path)
        filesystem = app_settings.get(AppSettings.catalogue_remote_filesystem) or tr(
            "Unknown filesystem"
        )
        source = app_settings.get(AppSettings.catalogue_remote_source) or tr("Unknown share")
        catalogue_id = app_settings.get(AppSettings.catalogue_remote_id) or tr("Unknown identity")
        return tr(
            "Remote share · {filesystem} · {source}\n{path}\nUUID {catalogue_id}",
            filesystem=filesystem,
            source=source,
            path=path,
            catalogue_id=catalogue_id,
        )

    def update_backup_path(self, path: str):
        """
        Updates the displayed backup path on the UI.

        Args:
            path (str): The new backup path.
        """
        self.card_backup_path.setContent(path)

    def __install_tooltip(self, widget, text):
        """
        Installs a tooltip with a specified delay and position on a given widget.

        Args:
            widget (QWidget): The widget to apply the tooltip to.
            text (str): The text content of the tooltip.
        """
        widget.setToolTip(text)
        widget.installEventFilter(ToolTipFilter(widget, 2500, ToolTipPosition.TOP))

    def __add_groups(self, layout: QVBoxLayout):
        """Add each settings section to the main layout."""
        self.__add_group_snapshot(layout)
        self.__add_group_backups(layout)
        self.__add_group_search(layout)
        self.__add_group_scripts(layout)
        self.__add_group_mcp(layout)
        self.__add_group_history(layout)
        self.__add_group_favorites(layout)
        self.__add_group_app(layout)
        self.__add_group_info(layout)

    def __add_group_mcp(self, layout: QVBoxLayout):
        group = SettingGroupManager("MCP", self)

        enabled = SwitchSettingCard(
            FluentIcon.LINK,
            tr("Enable MCP server"),
            tr("Allow authenticated clients to read the active catalogue."),
            configItem=AppSettings.mcp_enabled,
        )
        group.add_widget(AppSettings.mcp_enabled, enabled, None)

        port = PushSettingCard(
            tr("Change"),
            FluentIcon.GLOBE,
            tr("MCP port"),
            f"http://127.0.0.1:{app_settings.get(AppSettings.mcp_port)}/mcp",
            self,
        )

        def update_endpoint():
            port.setContent(f"http://127.0.0.1:{app_settings.get(AppSettings.mcp_port)}/mcp")

        def change_port():
            value, accepted = QInputDialog.getInt(
                self,
                tr("MCP port"),
                tr("Local listening port"),
                app_settings.get(AppSettings.mcp_port),
                1024,
                65535,
            )
            if accepted:
                app_settings.set(AppSettings.mcp_port, value)
                update_endpoint()

        update_endpoint()
        port.clicked.connect(change_port)
        group.add_widget(None, port, None)

        add = PushSettingCard(
            tr("Create token"),
            FluentIcon.ADD,
            tr("MCP client access"),
            tr("Create a bearer token for an MCP client. Reusing the name replaces its token."),
            self,
        )

        def add_client():
            if self.mcp_controller is None:
                return
            name, accepted = QInputDialog.getText(self, tr("Create token"), tr("Client name"))
            name = name.strip()[:100]
            if accepted and name:
                if name in self.mcp_controller.clients():
                    box = MessageBox(
                        tr("Replace client token"),
                        tr("The existing token for {name} will stop working.", name=name),
                        self.window(),
                    )
                    if not box.exec():
                        return
                self.mcp_controller.issue_token(name)

        add.clicked.connect(add_client)
        group.add_widget(None, add, None)

        revoke = PushSettingCard(
            tr("Revoke token"),
            FluentIcon.DELETE,
            tr("Revoke MCP access"),
            tr("Disable access for a previously authorized client."),
            self,
        )

        def revoke_client():
            if self.mcp_controller is None:
                return
            clients = self.mcp_controller.clients()
            if not clients:
                MessageBox(
                    tr("Revoke token"), tr("No MCP clients configured."), self.window()
                ).exec()
                return
            name, accepted = QInputDialog.getItem(
                self,
                tr("Revoke token"),
                tr("Client name"),
                clients,
                editable=False,
            )
            if accepted:
                self.mcp_controller.revoke_token(name)

        revoke.clicked.connect(revoke_client)
        group.add_widget(None, revoke, None)

        clear_history = PushSettingCard(
            tr("Clear history"),
            FluentIcon.DELETE,
            tr("MCP request history"),
            tr("Delete all requests recorded in the MCP history."),
            self,
        )
        self.__install_tooltip(
            clear_history,
            tr("Permanently delete all recorded MCP requests."),
        )
        group.add_widget(None, clear_history, self.signal_clear_mcp_history_request)
        group.install_group_on(layout)

    def __add_group_history(self, layout: QVBoxLayout):
        """Build the action-history settings section."""
        group = SettingGroupManager(tr("History"), self)
        self.card_clear_history = PushSettingCard(
            tr("Clear history"),
            FluentIcon.DELETE,
            tr("Clear action history"),
            tr("Delete all actions recorded in the application history."),
            self,
        )
        self.__install_tooltip(
            self.card_clear_history,
            tr("Permanently delete all recorded actions from the application history."),
        )
        group.add_widget(None, self.card_clear_history, self.signal_clear_history_request)
        group.install_group_on(layout)

    def __add_group_snapshot(self, layout: QVBoxLayout):
        """Build and add the settings related to snapshots."""
        group = SettingGroupManager(tr("Snapshots"), self)

        # Percorso del catalogo
        setting_catalogue = AppSettings.catalogue_path
        self.card_general_catalogue = PushSettingCard(
            text=tr("Choose directory"),
            icon=FluentIcon.BOOK_SHELF,
            title=tr("Catalogue path"),
            content=self._catalogue_content(app_settings.get(setting_catalogue)),
        )
        self.__install_tooltip(
            self.card_general_catalogue,
            tr("Select the main catalogue directory for configurations"),
        )
        group.add_widget(
            setting_catalogue, self.card_general_catalogue, self.signal_ask_catalogue_path
        )

        # Tag delle configurazioni
        setting_tags = AppSettings.config_tags
        self.card_fav_tags = MasterListSettingCard(
            config_item=setting_tags,
            item_type=MasterListSettingCard.Type.TEXT,
            card_title=tr("Configuration tags"),
            card_icon=FluentIcon.TAG,
            main_btn=PushButton(tr("Add tag"), self),
            card_content=tr("Add one or more tags to assign to configurations"),
            parent=cast(QWidget, self if setting_tags.enabled else None),
            dialog_title=tr("Add tag"),
            dialog_content=tr("Enter the tag name"),
            dialog_button_yes=tr("Add"),
            dialog_button_no=tr("Cancel"),
            dialog_error=tr("The tag cannot be empty or already existing"),
            deletion_title=tr("Confirm deletion"),
            deletion_content=tr("Are you sure you want to delete this tag?"),
        )
        self.__install_tooltip(
            self.card_fav_tags, tr("Manage the tags available for your configurations")
        )
        group.add_widget(setting_tags, self.card_fav_tags, None)

        # Dati personalizzati degli snapshot
        setting_custom_data = AppSettings.snap_custom_data
        self.card_snap_custom_data = PushSettingCard(
            tr("Configure"),
            FluentIcon.QUICK_NOTE,
            tr("Snapshots - Custom data"),
            tr("Define custom variables to be used within snapshots"),
            self,
        )
        self.__install_tooltip(
            self.card_snap_custom_data,
            tr("Define custom variables to be used within snapshots"),
        )
        group.add_widget(
            setting_custom_data, self.card_snap_custom_data, self.signal_configure_custom_fields
        )

        # Pulizia delle cartelle associate prima dell'installazione
        setting_clear_snap_attached_folders_before_install = (
            AppSettings.clear_snap_attached_folders_before_install
        )
        self.card_clear_snap_attached_folders_before_install = SwitchSettingCard(
            icon=FluentIcon.BASKETBALL,
            title=tr("Clear attached folders before installation"),
            content=tr(
                "Before installing a configuration, clear the local attached folders (on this PC)"
            ),
            configItem=setting_clear_snap_attached_folders_before_install,
        )
        self.__install_tooltip(
            self.card_clear_snap_attached_folders_before_install,
            tr("Automatically clean up local folders attached to a snapshot before installing it"),
        )
        group.add_widget(
            setting_clear_snap_attached_folders_before_install,
            self.card_clear_snap_attached_folders_before_install,
            None,
        )

        # Permessi delle cartelle installate
        setting_permissions = AppSettings.install_with_everyone_full_control
        self.card_install_with_everyone_full_control = SwitchSettingCard(
            icon=FluentIcon.SETTING,
            title=tr("Grant Everyone full control"),
            content=tr(
                "On Windows, grant Everyone full control of installed folders and their contents."
            ),
            configItem=setting_permissions,
        )
        group.add_widget(setting_permissions, self.card_install_with_everyone_full_control, None)

        # Strategia di copia
        self.card_copy_strategy = ComboSettingCard(
            AppSettings.copy_strategy,
            FluentIcon.COPY,
            tr("Copy strategy"),
            tr("Verified copies retry when the source changes during copying."),
            {"standard": tr("Standard"), "verified": tr("Verified")}.__getitem__,
        )
        group.add_widget(None, self.card_copy_strategy, None)

        # Metadati da preservare durante la copia
        self.card_copy_metadata = ComboSettingCard(
            AppSettings.copy_metadata_mode,
            FluentIcon.COPY,
            tr("Metadata to preserve"),
            tr("Extended mode also preserves additional filesystem metadata where supported."),
            {"basic": tr("Basic"), "extended": tr("Extended")}.__getitem__,
        )
        group.add_widget(None, self.card_copy_metadata, None)

        # Compatibilità con gli snapshot precedenti
        self.card_allow_legacy_snapshots = SwitchSettingCard(
            icon=FluentIcon.FOLDER,
            title=tr("Allow legacy snapshots"),
            content=tr("Allow installation of older snapshots that lack an integrity manifest."),
            configItem=AppSettings.allow_legacy_snapshots,
        )
        group.add_widget(AppSettings.allow_legacy_snapshots, self.card_allow_legacy_snapshots, None)

        # Verifica del backup prima di rimuovere le cartelle associate
        setting_verification = AppSettings.verify_backup_before_removal
        self.card_verify_backup_before_removal = SwitchSettingCard(
            icon=FluentIcon.SAVE,
            title=tr("Verify backup before deletion"),
            content=tr(
                "Verify the backup and keep the original folders in hidden recovery folders nearby."
            ),
            configItem=setting_verification,
        )
        group.add_widget(setting_verification, self.card_verify_backup_before_removal, None)

        group.install_group_on(layout)

    def __add_group_scripts(self, layout: QVBoxLayout):
        """Build and add settings for script execution."""
        group = SettingGroupManager(tr("Scripts"), self)

        setting_working_directory = AppSettings.script_default_working_directory
        self.card_script_working_directory = PushSettingCard(
            text=tr("Choose directory"),
            icon=FluentIcon.FOLDER,
            title=tr("Default working directory for new scripts"),
            content=app_settings.get(setting_working_directory) or PATH_SCRIPTS.as_posix(),
        )
        self.__install_tooltip(
            self.card_script_working_directory,
            tr(
                "Used only for new scripts; if unset, commands use the Snappy Scripts folder. "
                "Existing scripts stay unchanged."
            ),
        )
        self.reset_script_working_directory = PushButton(
            tr("Use Snappy Scripts folder"), self.card_script_working_directory
        )
        self.card_script_working_directory.hBoxLayout.insertWidget(
            self.card_script_working_directory.hBoxLayout.count() - 1,
            self.reset_script_working_directory,
        )
        self.card_script_working_directory.hBoxLayout.insertSpacing(
            self.card_script_working_directory.hBoxLayout.count() - 1, 16
        )
        self.reset_script_working_directory.setEnabled(
            bool(app_settings.get(setting_working_directory))
        )
        self.card_script_working_directory.clicked.connect(self.__choose_script_working_directory)
        self.reset_script_working_directory.clicked.connect(
            lambda: app_settings.set(setting_working_directory, "")
        )
        setting_working_directory.valueChanged.connect(self.__show_script_working_directory)
        group.add_widget(setting_working_directory, self.card_script_working_directory, None)

        group.add_widget(AppSettings.script_shells, _ScriptsShellSettingsCard(self), None)

        continue_on_error = AppSettings.script_continue_on_error
        self.card_script_continue_on_error = SwitchSettingCard(
            FluentIcon.COMMAND_PROMPT,
            tr("Continue script after a command fails"),
            tr("Run remaining commands and treat the script as successful."),
            configItem=continue_on_error,
        )
        group.add_widget(continue_on_error, self.card_script_continue_on_error, None)

        self.card_script_cancel_grace_period = ComboSettingCard(
            AppSettings.script_cancel_grace_period_seconds,
            FluentIcon.COMMAND_PROMPT,
            tr("Wait before force-stopping a command"),
            tr(
                "After cancellation, send SIGTERM and wait before forcing command termination "
                "on macOS and Linux."
            ),
            label=lambda seconds: f"{seconds:g} s",
        )
        group.add_widget(None, self.card_script_cancel_grace_period, None)

        replacement_size_card = ComboSettingCard(
            AppSettings.script_replacement_max_file_mib,
            FluentIcon.DOCUMENT,
            tr("Maximum file size for text replacement"),
            tr("Increasing this limit uses more memory and can make replacements take longer."),
            label=lambda size: f"{size} MiB",
        )
        group.add_widget(None, replacement_size_card, None)

        replacement_regex_timeout_card = ComboSettingCard(
            AppSettings.script_replacement_regex_timeout_seconds,
            FluentIcon.SEARCH,
            tr("Regex replacement timeout"),
            tr("Maximum time allowed for a single regex replacement."),
            label=lambda seconds: f"{seconds} s",
        )
        group.add_widget(None, replacement_regex_timeout_card, None)

        retention = AppSettings.script_log_retention_days
        retention_labels = {0: "Forever", 30: "30 days", 90: "90 days", 365: "1 year"}
        retention_card = ComboSettingCard(
            retention,
            FluentIcon.HISTORY,
            tr("Keep script logs"),
            tr("Automatically delete expired console logs and keep execution summaries."),
            label=lambda days: tr(retention_labels[days]),
        )
        group.add_widget(None, retention_card, None)

        notify_success = AppSettings.script_notify_automatic_success
        notification_card = SwitchSettingCard(
            FluentIcon.INFO,
            tr("Notify when automatic scripts succeed"),
            tr("Errors and warnings are always shown."),
            configItem=notify_success,
        )
        group.add_widget(notify_success, notification_card, None)

        font_size_card = ComboSettingCard(
            AppSettings.script_font_size,
            FluentIcon.FONT,
            tr("Script text size"),
            tr("Used in the execution console and shell command editor."),
            label=lambda size: f"{size} pt",
        )
        group.add_widget(None, font_size_card, None)

        group.install_group_on(layout)

    def __choose_script_working_directory(self):
        """Choose the default folder used when creating new scripts."""
        current = (
            app_settings.get(AppSettings.script_default_working_directory)
            or PATH_SCRIPTS.as_posix()
        )
        directory = QFileDialog.getExistingDirectory(
            self, tr("Select the default working directory for new scripts"), current
        )
        if directory:
            app_settings.set(AppSettings.script_default_working_directory, directory)

    def __show_script_working_directory(self, directory: str):
        """Display the configured folder or Snappy's built-in Scripts folder."""
        self.card_script_working_directory.setContent(directory or PATH_SCRIPTS.as_posix())
        self.reset_script_working_directory.setEnabled(bool(directory))

    def __add_group_backups(self, layout: QVBoxLayout):
        """Build and add backup and archive settings to the layout."""
        group = SettingGroupManager(tr("Backups"), self)

        # Percorso dei backup
        setting_backup_path = AppSettings.backup_path
        self.card_backup_path = PushSettingCard(
            text=tr("Choose directory"),
            icon=FluentIcon.SAVE,
            title=tr("Backup path"),
            content=app_settings.get(setting_backup_path),
        )
        self.__install_tooltip(
            self.card_backup_path, tr("Choose the directory where your backups will be saved")
        )
        group.add_widget(setting_backup_path, self.card_backup_path, self.signal_ask_backup_path)

        # Cartella temporanea degli archivi
        setting_archive_temp_directory = AppSettings.archive_temp_directory
        self.card_archive_temp = PushSettingCard(
            text=tr("Choose directory"),
            icon=FluentIcon.FOLDER,
            title=tr("Temporary archive directory"),
            content=app_settings.get(setting_archive_temp_directory) or tr("Automatic location"),
        )
        self.reset_archive_temp = PushButton(tr("Use automatic location"), self.card_archive_temp)
        self.card_archive_temp.hBoxLayout.insertWidget(
            self.card_archive_temp.hBoxLayout.count() - 1, self.reset_archive_temp
        )
        self.card_archive_temp.hBoxLayout.insertSpacing(
            self.card_archive_temp.hBoxLayout.count() - 1, 16
        )
        self.reset_archive_temp.setEnabled(bool(app_settings.get(setting_archive_temp_directory)))
        self.reset_archive_temp.clicked.connect(
            lambda: app_settings.set(setting_archive_temp_directory, "")
        )
        self.card_archive_temp.clicked.connect(self.__choose_archive_temp_directory)
        setting_archive_temp_directory.valueChanged.connect(self.__show_archive_temp_directory)
        group.add_widget(setting_archive_temp_directory, self.card_archive_temp, None)

        # Limite alla dimensione espansa degli archivi
        self.card_archive_size = ComboSettingCard(
            AppSettings.max_archive_gib,
            FluentIcon.SAVE,
            tr("Maximum expanded archive size"),
            tr("Maximum total uncompressed size in a snapshot archive."),
            lambda value: f"{value} GiB",
        )
        group.add_widget(None, self.card_archive_size, None)

        # Limite al numero di elementi negli archivi
        self.card_archive_entries = ComboSettingCard(
            AppSettings.max_archive_entries,
            FluentIcon.SAVE,
            tr("Maximum archive entries"),
            tr("Maximum number of files, folders and metadata entries in a snapshot archive."),
            lambda value: f"{value:,}",
        )
        group.add_widget(None, self.card_archive_entries, None)

        self.card_backup_compression = ComboSettingCard(
            AppSettings.backup_compression_level,
            FluentIcon.SAVE,
            tr("Backup ZIP compression"),
            tr(
                "Choose the tradeoff between backup speed and ZIP size. Already-compressed images "
                "and videos may shrink very little."
            ),
            lambda value: tr(
                {
                    1: "Faster (level 1)",
                    6: "Default (level 6)",
                    9: "More compact (level 9)",
                }[value]
            ),
        )
        group.add_widget(None, self.card_backup_compression, None)

        # Backup prima dell'installazione
        setting_backup_before_install = AppSettings.backup_before_install
        self.card_backup_before_install = SwitchSettingCard(
            icon=FluentIcon.SAVE,
            title=tr("Enable pre-installation backup"),
            content=tr(
                "Back up the contents of existing local destination folders before "
                "installing the snapshot"
            ),
            configItem=setting_backup_before_install,
        )
        self.__install_tooltip(
            self.card_backup_before_install,
            tr("Enable or disable automatic backup before installing a configuration"),
        )
        group.add_widget(setting_backup_before_install, self.card_backup_before_install, None)

        # Backup prima della modifica
        setting_backup_before_edit = AppSettings.backup_before_edit
        self.card_backup_before_edit = SwitchSettingCard(
            icon=FluentIcon.SAVE,
            title=tr("Enable pre-edit backup"),
            content=tr(
                "Back up the current snapshot version stored in the catalogue before "
                "editing or updating it"
            ),
            configItem=setting_backup_before_edit,
        )
        self.__install_tooltip(
            self.card_backup_before_edit,
            tr("Enable or disable automatic backup before editing a configuration"),
        )
        group.add_widget(setting_backup_before_edit, self.card_backup_before_edit, None)

        # Backup prima dell'eliminazione
        setting_backup_before_delete = AppSettings.backup_before_delete
        self.card_backup_before_delete = SwitchSettingCard(
            icon=FluentIcon.SAVE,
            title=tr("Enable pre-deletion backup"),
            content=tr(
                "Back up the current snapshot version stored in the catalogue before deleting it"
            ),
            configItem=setting_backup_before_delete,
        )
        self.__install_tooltip(
            self.card_backup_before_delete,
            tr("Enable or disable automatic backup before deleting a configuration"),
        )
        group.add_widget(setting_backup_before_delete, self.card_backup_before_delete, None)

        setting_backup_delete_to_trash = AppSettings.backup_delete_to_trash
        self.card_backup_delete_to_trash = SwitchSettingCard(
            icon=FluentIcon.DELETE,
            title=tr("Move deleted backups to Trash"),
            content=tr(
                "Send deleted backup archives to the system Trash so they can be recovered. "
                "Turn off to delete them permanently."
            ),
            configItem=setting_backup_delete_to_trash,
        )
        self.__install_tooltip(
            self.card_backup_delete_to_trash,
            tr(
                "Use the system Trash for deleted backup archives; "
                "turn off to permanently delete them."
            ),
        )
        group.add_widget(setting_backup_delete_to_trash, self.card_backup_delete_to_trash, None)

        # Cancellazione dei backup
        self.card_clear_backups = PushSettingCard(
            text=tr("Clear backups"),
            icon=FluentIcon.DELETE,
            title=tr("Clear Backups of {name}", name=app.name),
            content=tr("This operation will delete all backup files created by the application."),
        )
        self.__install_tooltip(
            self.card_clear_backups,
            tr("Permanently delete all application backups to free up space"),
        )
        group.add_widget(None, self.card_clear_backups, self.signal_clear_backups_request)

        group.install_group_on(layout)

    def __choose_archive_temp_directory(self):
        """Open the folder picker used to choose the temporary archive directory."""
        current = app_settings.get(AppSettings.archive_temp_directory)
        directory = QFileDialog.getExistingDirectory(
            self, tr("Select the temporary archive directory"), current
        )
        if directory:
            app_settings.set(AppSettings.archive_temp_directory, directory)

    def __show_archive_temp_directory(self, directory: str):
        """Reflect the configured archive directory on its card."""
        self.card_archive_temp.setContent(directory or tr("Automatic location"))
        self.reset_archive_temp.setEnabled(bool(directory))

    def __add_group_search(self, layout: QVBoxLayout):
        """Build and add catalogue search settings to the layout."""
        group = SettingGroupManager(tr("Search settings"), self)

        # Numero massimo di risultati per snapshot
        self.card_search_max_results = ComboSettingCard(
            AppSettings.search_max_results,
            FluentIcon.SEARCH,
            tr("Maximum results per snapshot"),
            tr("Maximum number of matches displayed for each snapshot."),
            lambda value: f"{value:,}",
        )
        group.add_widget(None, self.card_search_max_results, None)

        # Tempo massimo per le espressioni regolari
        self.card_search_regex_timeout = ComboSettingCard(
            AppSettings.search_regex_timeout,
            FluentIcon.SEARCH,
            tr("Regex timeout"),
            tr("Time allowed for each regular-expression match operation."),
            lambda value: f"{value:g} s",
        )
        group.add_widget(None, self.card_search_regex_timeout, None)

        self.card_search_max_duration = ComboSettingCard(
            AppSettings.search_max_duration_seconds,
            FluentIcon.SEARCH,
            tr("Maximum search duration"),
            tr("Stop a search after this total duration and keep the results found so far."),
            self.__format_search_duration,
        )
        group.add_widget(None, self.card_search_max_duration, None)

        self.card_search_include_hidden = SwitchSettingCard(
            FluentIcon.SEARCH,
            tr("Include hidden items"),
            tr("Include hidden files and folders in catalogue searches."),
            configItem=AppSettings.search_include_hidden,
        )
        group.add_widget(AppSettings.search_include_hidden, self.card_search_include_hidden, None)

        self.card_search_hide_empty_snapshots = SwitchSettingCard(
            FluentIcon.SEARCH,
            tr("Hide snapshots with no results"),
            tr("When opening saved search results, omit snapshots with zero matches."),
            configItem=AppSettings.search_hide_empty_snapshots,
        )
        group.add_widget(
            AppSettings.search_hide_empty_snapshots,
            self.card_search_hide_empty_snapshots,
            None,
        )

        setting_search_extensions = AppSettings.search_extensions
        self.card_search_extensions = MasterListSettingCard(
            config_item=setting_search_extensions,
            item_type=MasterListSettingCard.Type.TEXT,
            card_title=tr("Search file extensions"),
            card_icon=FluentIcon.DOCUMENT,
            main_btn=PushButton(tr("Add extension"), self),
            card_content=tr("Manage the extensions available in catalogue search."),
            parent=cast(QWidget, self if setting_search_extensions.enabled else None),
            dialog_title=tr("Add extension"),
            dialog_content=tr("Enter a file extension (for example .py)"),
            dialog_button_yes=tr("Add"),
            dialog_button_no=tr("Cancel"),
            dialog_error=tr("The extension cannot be empty or already existing"),
            deletion_title=tr("Confirm deletion"),
            deletion_content=tr("Are you sure you want to delete this extension?"),
        )
        group.add_widget(setting_search_extensions, self.card_search_extensions, None)

        group.install_group_on(layout)

    @staticmethod
    def __format_search_duration(seconds: int) -> str:
        """Format the total search limit as a compact settings option."""
        if seconds < 60:
            return f"{seconds} s"
        minutes, remaining_seconds = divmod(seconds, 60)
        if remaining_seconds:
            return f"{minutes} min {remaining_seconds} s"
        return f"{minutes} min"

    def __add_group_favorites(self, layout: QVBoxLayout):
        """Build and add favorite folders and files to the layout."""
        group = SettingGroupManager(tr("Favorites"), self)

        # Cartelle preferite
        setting_fav_dirs = AppSettings.starred_dirs
        self.card_fav_dirs = MasterListSettingCard(
            config_item=setting_fav_dirs,
            item_type=MasterListSettingCard.Type.FOLDER,
            card_title=tr("Starred folders"),
            card_icon=FluentIcon.FOLDER,
            main_btn=PushButton(tr("Add folder"), self),
            card_content=tr("Add one or more starred folders"),
            parent=cast(QWidget, self if setting_fav_dirs.enabled else None),
            dialog_title=tr("Select folder"),
        )
        self.__install_tooltip(
            self.card_fav_dirs, tr("Manage your favorite folders for quick access")
        )
        group.add_widget(setting_fav_dirs, self.card_fav_dirs, None)

        # File preferiti
        setting_fav_files = AppSettings.starred_files
        self.card_fav_files = MasterListSettingCard(
            config_item=setting_fav_files,
            item_type=MasterListSettingCard.Type.FILE,
            card_title=tr("Starred files"),
            card_icon=FluentIcon.DOCUMENT,
            main_btn=PushButton(tr("Add file"), self),
            card_content=tr("Add one or more starred files"),
            parent=cast(QWidget, self if setting_fav_files.enabled else None),
            dialog_title=tr("Select file"),
            dialog_file_filter=tr("All Files (*.*)"),
        )
        self.__install_tooltip(
            self.card_fav_files, tr("Manage your favorite files for quick access")
        )
        group.add_widget(setting_fav_files, self.card_fav_files, None)

        group.install_group_on(layout)

    def __add_group_app(self, layout: QVBoxLayout):
        """Build and add general application settings to the layout."""
        group = SettingGroupManager(tr("Application"), self)

        # Cartella di lavoro
        self.card_working_folder = PushSettingCard(
            text=tr("Open Folder"),
            icon=FluentIcon.FOLDER,
            title=tr("Working folder of {name}", name=app.name),
            content=app.path.__str__(),
        )
        self.__install_tooltip(
            self.card_working_folder, tr("Open the current working folder of the application")
        )
        group.add_widget(None, self.card_working_folder, self.signal_open_dir_request)

        startup_screen_labels = {
            "home": tr("Home"),
            "catalogue": tr("Catalogue"),
            "search": tr("Search"),
            "history": tr("History"),
            "backup": tr("Backups"),
            "scripts": tr("Scripts"),
            "mcp": tr("MCP"),
            "help": tr("Help"),
            "settings": tr("Settings"),
        }
        self.card_startup_screen = ComboSettingCard(
            AppSettings.startup_screen,
            FluentIcon.HOME,
            tr("Startup screen"),
            tr("Choose which dashboard page to open when Snappy starts."),
            startup_screen_labels.__getitem__,
        )
        group.add_widget(None, self.card_startup_screen, None)

        self.card_start_with_system = SwitchSettingCard(
            FluentIcon.APPLICATION,
            tr("Launch Snappy at system startup"),
            tr(
                "Start automatically when you sign in. On Windows, this entry appears in "
                "Task Manager under Startup apps."
            ),
            configItem=AppSettings.start_with_system,
        )
        group.add_widget(AppSettings.start_with_system, self.card_start_with_system, None)

        # Tema dell'applicazione
        self.card_theme = OptionsSettingCard(
            AppSettings.themeMode,
            icon=FluentIcon.BRUSH,
            title=tr("Application theme"),
            content=tr("Select the application theme"),
            texts=[tr(mode.value) for mode in AppSettings.themeMode.options],
        )
        self.card_theme.optionChanged.connect(lambda: self.signal_theme_changed.emit())
        self.__install_tooltip(
            self.card_theme, tr("Change the visual appearance of the application")
        )
        group.add_widget(None, self.card_theme, None)

        # Lingua dell'applicazione
        self.card_language = OptionsSettingCard(
            AppSettings.language,
            icon=FluentIcon.LANGUAGE,
            title=tr("Language"),
            content=tr("Select the application language"),
            texts=[tr("English"), tr("Italian")],
        )
        self.card_language.optionChanged.connect(lambda: self.signal_language_changed.emit())
        self.__install_tooltip(
            self.card_language, tr("Change the display language of the application")
        )
        group.add_widget(None, self.card_language, None)

        scale_labels = {
            "system": tr("System"),
            0.75: "75%",
            1.0: "100%",
            1.25: "125%",
            1.5: "150%",
            1.75: "175%",
            2.0: "200%",
        }
        self.card_ui_scale = ComboSettingCard(
            AppSettings.ui_scale,
            FluentIcon.ZOOM,
            tr("Interface scale"),
            tr(
                "Use system display scaling or apply an additional scale to Snappy. "
                "Changes require restart."
            ),
            scale_labels.__getitem__,
        )
        group.add_widget(None, self.card_ui_scale, None)

        self.card_app_log_compression = SwitchSettingCard(
            icon=FluentIcon.DOCUMENT,
            title=tr("Compress application logs"),
            content=tr(
                "Compress rotated daily logs into ZIP archives. Changes apply at next startup."
            ),
            configItem=AppSettings.app_log_compression,
        )
        group.add_widget(AppSettings.app_log_compression, self.card_app_log_compression, None)

        retention_labels = {
            days: tr("1 day") if days == 1 else tr("{days} days", days=days)
            for days in AppSettings.app_log_retention_days.options
        }
        self.card_app_log_retention = ComboSettingCard(
            AppSettings.app_log_retention_days,
            FluentIcon.HISTORY,
            tr("Log retention"),
            tr("Choose how many days to keep application logs. Changes apply at next startup."),
            retention_labels.__getitem__,
        )
        group.add_widget(None, self.card_app_log_retention, None)

        group.install_group_on(layout)

    def __add_group_info(self, layout: QVBoxLayout):
        """Build and add application information to the layout."""
        group = SettingGroupManager(tr("Information"), self)

        # Informazioni sull'applicazione
        self.card_info_app = PushSettingCard(
            text=tr("Information"),
            icon=FluentIcon.APPLICATION,
            title=tr("About {name}", name=app.name),
            content=app.version,
        )
        self.__install_tooltip(
            self.card_info_app, tr("View information about the application version")
        )
        group.add_widget(None, self.card_info_app, self.signal_open_about_dialog_request)

        group.install_group_on(layout)
