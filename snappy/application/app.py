import sys
from functools import partial
from pathlib import Path
from typing import TypedDict, cast

from loguru import logger
from pylizlib.core.app.pylizapp import PylizApp
from pylizlib.core.os.windows.commands import PATH_DEFAULT_GIT_BASH
from pylizlib.qtfw.domain.setting import QtFwQConfigItem
from pylizlib.qtfw.model.qconfig import ExecutableValidator, TextListValidator
from PySide6.QtGui import QColor
from qfluentwidgets import (
    BoolValidator,
    ColorValidator,
    ConfigSerializer,
    ConfigValidator,
    OptionsConfigItem,
    OptionsValidator,
    QConfig,
    RangeConfigItem,
    RangeValidator,
    qconfig,
)

from snappy.application.logger import configure_logging
from snappy.application.palette import AppColor
from snappy.core.catalogue.custom_fields import decode_custom_fields, encode_custom_fields
from snappy.core.snap import (
    CopyMetadataMode,
    DirectoryCopyStrategy,
    SequentialFileCopyStrategy,
    SnapshotSettings,
    VerifiedFileCopyStrategy,
)
from snappy.core.snap.searcher import SnapshotSearchParams
from snappy.core.snap.storage.archive_limits import (
    DEFAULT_MAX_ARCHIVE_ENTRIES,
    DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES,
)
from snappy.core.snap.storage.layout import REMOVAL_RECOVERY_PREFIX
from snappy.project import authors, name, version

# Application object
app = PylizApp(name, version, name, authors[0][0])

# Application directories
LOGS_FOLDER_NAME = "logs"
HISTORY_DATABASE_FILENAME = "history.db"
PATH_CATALOGUE = Path(app.get_path()) / "catalogue"
PATH_CATALOGUE_CLIENT_STATE = Path(app.get_path()) / "snappy_client_state"
PATH_SCRIPTS = Path(app.get_path()) / "scripts"
PATH_TRASH = Path(app.get_path()) / "trash"
PATH_LOGS = Path(app.get_path()) / LOGS_FOLDER_NAME
PATH_TEMP = Path(app.get_path()) / "temp"
PATH_BACKUPS = Path(app.get_path()) / "backups"
PATH_HISTORY = Path(app.get_path()) / "history"
PATH_SEARCHES = Path(app.get_path()) / "searches"
PATH_MCP = Path(app.get_path()) / "mcp"
PATH_SETTINGS_FILE = Path(app.get_path()) / "settings.json"

# Automatic update configuration
GITHUB_OWNER = "GaaabLiz"
GITHUB_REPOSITORY = "Snappy"
CHECK_INTERVAL_SECONDS = 24 * 60 * 60
UPDATE_DIRECTORY = PATH_TEMP / "updates"
LAST_CHECK_FILE = UPDATE_DIRECTORY / "last-check.txt"

# VALORI DI DEFAULT DELLE IMPOSTAZIONI
DEFAULT_SETTING_CATALOGUE_PATH = PATH_CATALOGUE.__str__()
DEFAULT_SETTING_STARRED_DIRS = []
DEFAULT_SETTING_STARRED_FILES = []
DEFAULT_SETTING_STARRED_EXES = []
DEFAULT_SETTING_STARRED_SERVICES = []
DEFAULT_SETTING_SNAPSHOT_TAGS = []
DEFAULT_SETTING_SEARCH_EXTENSIONS = [".txt", ".log", ".ini", ".json", ".xml"]
DEFAULT_SETTING_SNAPSHOTS_CUSTOM_DATA = ()
DEFAULT_SETTING_CATALOGUE_HIDDEN_COLUMNS = [
    "last_modified",
    "last_installed",
    "last_backup",
    "associated_folder_availability",
    "installed_on_this_pc",
]
DEFAULT_SETTING_PATH_GIT_BASH = PATH_DEFAULT_GIT_BASH.__str__()
DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_INSTALL = True
DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_EDIT = False
DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_UPDATE = True
DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_DELETE = True
DEFAULT_SETTING_CLEAR_SNAP_ATTACHED_FOLDERS_BEFORE_INSTALL = True
DEFAULT_SETTING_LANGUAGE = "en"
DEFAULT_SETTING_THEME_COLOR = AppColor.ACCENT.value[0]
EXIT_CODE_RESTART = 1000

# DEFINIZIONE DEI GRUPPI DI IMPOSTAZIONI
SETTING_GROUP_SNAPSHOTS = "snapshots"
SETTING_GROUP_SCRIPTS = "scripts"
SETTING_GROUP_FAVORITES = "favorites"
SETTING_GROUP_BACKUPS = "backups"
SETTING_GROUP_APP = "app"
SETTING_GROUP_SEARCH = "search"
SETTING_GROUP_MCP = "mcp"
BYTES_PER_GIB = 1024**3
COPY_STRATEGIES = {
    "standard": SequentialFileCopyStrategy,
    "verified": VerifiedFileCopyStrategy,
}

# GESTIONE RISORSE
RESOURCE_ID_LOGO = ":/resources/logo4-256x256.png"


# TODO: MOve to lib
class NetworkFolderValidator(ConfigValidator):
    """
    Validator that does not check if the folder exists, preventing automatic fallback for network
    drives.

    This is useful for configuration items that point to network paths which might not
    be immediately available when the application starts.
    """

    def validate(self, value):
        """
        Validate that the provided value is a string.

        Args:
            value: The value to validate.

        Returns:
            bool: True if the value is a string, False otherwise.
        """
        return isinstance(value, str)

    def correct(self, value):
        """
        Correct the value by converting it to a string.

        Args:
            value: The input value.

        Returns:
            str: The corrected string value or an empty string if None.
        """
        return str(value) if value else ""


class CatalogueFolderValidator(NetworkFolderValidator):
    """Keep only absolute catalogue paths without probing the filesystem."""

    def validate(self, value):
        return isinstance(value, str) and Path(value).is_absolute()

    def correct(self, value):
        path = super().correct(value)
        return path if self.validate(path) else ""


class BackupFolderValidator(NetworkFolderValidator):
    """Normalize a backup path without opening or creating the directory."""

    def correct(self, value):
        if not isinstance(value, (str, Path)) or not value:
            return PATH_BACKUPS.as_posix()
        return Path(value).absolute().as_posix()


class CustomFieldsSerializer(ConfigSerializer):
    serialize = staticmethod(encode_custom_fields)
    deserialize = staticmethod(decode_custom_fields)


# DEFINITION OF APPLICATION SETTINGS
class AppSettings(QConfig):
    """
    Configuration class for the application settings.

    This class defines all the customizable settings for the application using
    qfluentwidgets configuration items. It covers configurations, scripts,
    favorites, backups, and general app settings.
    """

    mcp_enabled = QtFwQConfigItem(True, SETTING_GROUP_MCP, "enabled", False, BoolValidator())
    mcp_port = RangeConfigItem(SETTING_GROUP_MCP, "port", 8765, RangeValidator(1024, 65535))

    mcp_search_workers = OptionsConfigItem(
        SETTING_GROUP_MCP, "search_workers", 1, OptionsValidator([1, 2, 3, 4])
    )
    script_execution_workers = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS, "execution_workers", 4, OptionsValidator([1, 2, 3, 4, 6, 8])
    )
    script_event_workers = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS, "event_workers", 0, OptionsValidator([0, 1, 2, 3, 4, 6, 8])
    )

    script_font_size = OptionsConfigItem(
        "scripts", "font_size", 15, OptionsValidator([10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 24])
    )
    script_default_working_directory = QtFwQConfigItem(
        True,
        SETTING_GROUP_SCRIPTS,
        "default_working_directory",
        "",
        NetworkFolderValidator(),
    )
    script_replacement_max_file_mib = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "text_replacement_max_file_mib",
        8,
        OptionsValidator([8, 16, 32]),
    )
    script_replacement_regex_timeout_seconds = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "text_replacement_regex_timeout_seconds",
        2,
        OptionsValidator([1, 2, 3, 5]),
    )
    script_continue_on_error = QtFwQConfigItem(
        True, "scripts", "continue_on_command_error", False, BoolValidator()
    )
    script_cancel_grace_period_seconds = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "command_cancellation_grace_period_seconds",
        0.5,
        OptionsValidator([0.0, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0]),
    )
    script_execution_retention_days = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "execution_retention_days",
        30,
        OptionsValidator([7, 30, 90, 365]),
    )
    script_terminal_close_behavior = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "terminal_close_behavior",
        "confirm",
        OptionsValidator(["confirm", "keep"]),
    )
    script_log_retention_days = OptionsConfigItem(
        "scripts", "log_retention_days", 0, OptionsValidator([0, 30, 90, 365])
    )
    script_notify_automatic_success = QtFwQConfigItem(
        True, "scripts", "notify_automatic_success", True, BoolValidator()
    )
    # Empty means discover Git on PATH; it is separate from the Git Bash shell.
    script_git_path = QtFwQConfigItem(True, SETTING_GROUP_SCRIPTS, "git_path", "")
    script_shells = QtFwQConfigItem(True, "scripts", "shells", [])
    ignored_script_shells = QtFwQConfigItem(
        True, "scripts", "ignored_shells", [], TextListValidator()
    )

    config_tags = QtFwQConfigItem(
        True,
        SETTING_GROUP_SNAPSHOTS,
        "tags",
        DEFAULT_SETTING_SNAPSHOT_TAGS,
        TextListValidator(),
    )
    catalogue_path = QtFwQConfigItem(
        True,
        SETTING_GROUP_SNAPSHOTS,
        "catalogue_path",
        DEFAULT_SETTING_CATALOGUE_PATH,
        CatalogueFolderValidator(),
    )
    catalogue_remote_enabled = QtFwQConfigItem(
        True, SETTING_GROUP_SNAPSHOTS, "remote_catalogue_enabled", False, BoolValidator()
    )
    catalogue_remote_filesystem = QtFwQConfigItem(
        True, SETTING_GROUP_SNAPSHOTS, "remote_catalogue_filesystem", "", NetworkFolderValidator()
    )
    catalogue_remote_source = QtFwQConfigItem(
        True, SETTING_GROUP_SNAPSHOTS, "remote_catalogue_share_source", "", NetworkFolderValidator()
    )
    catalogue_remote_id = QtFwQConfigItem(
        True, SETTING_GROUP_SNAPSHOTS, "remote_catalogue_identity", "", NetworkFolderValidator()
    )
    backup_before_install = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "backup_before_install",
        DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_INSTALL,
        BoolValidator(),
    )
    backup_before_edit = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "backup_before_edit",
        DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_EDIT,
        BoolValidator(),
    )
    backup_before_update = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "backup_before_update",
        DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_UPDATE,
        BoolValidator(),
    )
    backup_before_delete = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "backup_before_delete",
        DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_DELETE,
        BoolValidator(),
    )
    backup_delete_to_trash = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "move_deleted_backups_to_trash",
        False,
        BoolValidator(),
    )
    backup_path = QtFwQConfigItem(
        True, SETTING_GROUP_BACKUPS, "backup_path", PATH_BACKUPS.as_posix(), BackupFolderValidator()
    )
    backup_compression_level = OptionsConfigItem(
        SETTING_GROUP_BACKUPS,
        "compression_level",
        6,
        OptionsValidator([1, 6, 9]),
    )
    snap_custom_data = QtFwQConfigItem(
        True,
        SETTING_GROUP_SNAPSHOTS,
        "custom_data_fields",
        DEFAULT_SETTING_SNAPSHOTS_CUSTOM_DATA,
        serializer=CustomFieldsSerializer(),
    )
    catalogue_hidden_columns = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "hidden_catalogue_columns",
        DEFAULT_SETTING_CATALOGUE_HIDDEN_COLUMNS,
        TextListValidator(),
    )
    repository_hidden_columns = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "hidden_repository_columns",
        ["description", "working_tree"],
        TextListValidator(),
    )
    catalogue_column_order = QtFwQConfigItem(
        True, SETTING_GROUP_APP, "catalogue_column_order", [], TextListValidator()
    )
    git_bash_path = QtFwQConfigItem(
        True,
        SETTING_GROUP_SCRIPTS,
        "git_bash_path",
        DEFAULT_SETTING_PATH_GIT_BASH,
        ExecutableValidator(),
    )
    starred_dirs = QtFwQConfigItem(
        True,
        SETTING_GROUP_FAVORITES,
        "directories",
        DEFAULT_SETTING_STARRED_DIRS,
        TextListValidator(),
    )
    starred_files = QtFwQConfigItem(
        True,
        SETTING_GROUP_FAVORITES,
        "files",
        DEFAULT_SETTING_STARRED_FILES,
        TextListValidator(),
    )
    starred_exes = QtFwQConfigItem(
        True,
        SETTING_GROUP_FAVORITES,
        "executables",
        DEFAULT_SETTING_STARRED_EXES,
        TextListValidator(),
    )
    starred_services = QtFwQConfigItem(
        True,
        SETTING_GROUP_FAVORITES,
        "services",
        DEFAULT_SETTING_STARRED_SERVICES,
        TextListValidator(),
    )
    debug_test_mode = QtFwQConfigItem(
        False, SETTING_GROUP_APP, "debug_test_mode", False, BoolValidator()
    )
    clear_snap_attached_folders_before_install = QtFwQConfigItem(
        True,
        SETTING_GROUP_SNAPSHOTS,
        "clear_attached_folders_before_install",
        DEFAULT_SETTING_CLEAR_SNAP_ATTACHED_FOLDERS_BEFORE_INSTALL,
        BoolValidator(),
    )
    install_with_everyone_full_control = QtFwQConfigItem(
        True,
        SETTING_GROUP_SNAPSHOTS,
        "grant_everyone_full_control",
        sys.platform == "win32",
        BoolValidator(),
    )
    copy_strategy = OptionsConfigItem(
        SETTING_GROUP_SNAPSHOTS,
        "copy_strategy",
        "standard",
        OptionsValidator(list(COPY_STRATEGIES)),
    )
    copy_metadata_mode = OptionsConfigItem(
        SETTING_GROUP_SNAPSHOTS,
        "copy_metadata_mode",
        CopyMetadataMode.BASIC.value,
        OptionsValidator([mode.value for mode in CopyMetadataMode]),
    )
    archive_temp_directory = QtFwQConfigItem(
        True, SETTING_GROUP_BACKUPS, "archive_temporary_directory", "", NetworkFolderValidator()
    )
    max_archive_gib = OptionsConfigItem(
        SETTING_GROUP_BACKUPS,
        "max_expanded_archive_gib",
        DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES // BYTES_PER_GIB,
        OptionsValidator([25, 50, 100, 250, 500]),
    )
    max_archive_entries = OptionsConfigItem(
        SETTING_GROUP_BACKUPS,
        "max_archive_entries",
        DEFAULT_MAX_ARCHIVE_ENTRIES,
        OptionsValidator([100_000, 500_000, 1_000_000, 2_000_000]),
    )
    search_extensions = QtFwQConfigItem(
        True,
        SETTING_GROUP_SEARCH,
        "file_extensions",
        DEFAULT_SETTING_SEARCH_EXTENSIONS,
        TextListValidator(),
    )
    search_include_hidden = QtFwQConfigItem(
        True,
        SETTING_GROUP_SEARCH,
        "include_hidden_items",
        False,
        BoolValidator(),
    )
    search_hide_empty_snapshots = QtFwQConfigItem(
        True,
        SETTING_GROUP_SEARCH,
        "hide_snapshots_without_results",
        False,
        BoolValidator(),
    )
    search_max_results = OptionsConfigItem(
        SETTING_GROUP_SEARCH,
        "max_results_per_snapshot",
        SnapshotSearchParams.max_results,
        OptionsValidator([100, 500, 1_000, 2_500, 5_000, 10_000]),
    )
    search_regex_timeout = OptionsConfigItem(
        SETTING_GROUP_SEARCH,
        "regex_timeout_seconds",
        SnapshotSearchParams.regex_timeout_seconds,
        OptionsValidator([0.05, 0.1, 0.25, 0.5, 1.0, 2.0]),
    )
    search_max_duration_seconds = OptionsConfigItem(
        SETTING_GROUP_SEARCH,
        "max_duration_seconds",
        300,
        OptionsValidator([30, 60, 120, 300, 600, 900]),
    )
    language = OptionsConfigItem(
        SETTING_GROUP_APP, "language", DEFAULT_SETTING_LANGUAGE, OptionsValidator(["en", "it"])
    )
    startup_screen = OptionsConfigItem(
        SETTING_GROUP_APP,
        "startup_screen",
        "catalogue",
        OptionsValidator(
            [
                "catalogue",
                "home",
                "search",
                "history",
                "backup",
                "scripts",
                "mcp",
                "help",
                "settings",
            ]
        ),
    )
    help_last_topic = QtFwQConfigItem(
        True, SETTING_GROUP_APP, "help_last_topic", "", NetworkFolderValidator()
    )
    help_last_scroll = RangeConfigItem(
        SETTING_GROUP_APP, "help_last_scroll", 0, RangeValidator(0, 1_000_000_000)
    )
    start_with_system = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "launch_at_system_startup",
        False,
        BoolValidator(),
    )
    auto_check_updates = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "check_for_updates_automatically",
        True,
        BoolValidator(),
    )
    ui_scale = OptionsConfigItem(
        SETTING_GROUP_APP,
        "interface_scale",
        "system",
        OptionsValidator(["system", 0.75, 1.0, 1.25, 1.5, 1.75, 2.0]),
    )
    app_log_compression = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "compress_logs",
        False,
        BoolValidator(),
    )
    app_log_retention_days = OptionsConfigItem(
        SETTING_GROUP_APP,
        "log_retention_days",
        30,
        OptionsValidator([1, 3, 7, 15, 30, 60, 90]),
    )
    window_width = RangeConfigItem(
        SETTING_GROUP_APP, "window_width", 1100, RangeValidator(1, 16384)
    )
    window_height = RangeConfigItem(
        SETTING_GROUP_APP, "window_height", 700, RangeValidator(1, 16384)
    )


# Keep inherited QFluentWidgets settings inside Snappy's lowercase JSON schema.
QConfig.themeMode.group = "qfluentwidgets"
QConfig.themeMode.name = "theme_mode"
QConfig.themeColor.group = "qfluentwidgets"
QConfig.themeColor.name = "theme_color"
QConfig.fontFamilies.group = "qfluentwidgets"
QConfig.fontFamilies.name = "font_families"


# CARICAMENTO IMPOSTAZIONI
# Use the logo accent when settings.json has no valid theme_color value.
qconfig.themeColor.defaultValue = QColor(DEFAULT_SETTING_THEME_COLOR)
cast(ColorValidator, qconfig.themeColor.validator).default = QColor(DEFAULT_SETTING_THEME_COLOR)
qconfig.themeColor.value = QColor(DEFAULT_SETTING_THEME_COLOR)
app_settings = AppSettings()
qconfig.load(PATH_SETTINGS_FILE, app_settings)
configure_logging(
    PATH_LOGS,
    sys.stdout,
    retention_days=app_settings.get(AppSettings.app_log_retention_days),
    compress=app_settings.get(AppSettings.app_log_compression),
)
logger.info("{} Application Started. Version: {}", app.name, app.version)


def _optional_directory(value: str) -> Path | None:
    return Path(value) if value else None


def _archive_bytes(gib: int) -> int:
    return gib * BYTES_PER_GIB


def _copy_strategy(key: str):
    return COPY_STRATEGIES[key]()


_snapshot_preferences = {
    "install_with_everyone_full_control": (AppSettings.install_with_everyone_full_control, bool),
    "copy_strategy": (AppSettings.copy_strategy, _copy_strategy),
    "copy_metadata_mode": (AppSettings.copy_metadata_mode, CopyMetadataMode),
    "archive_temp_directory": (AppSettings.archive_temp_directory, _optional_directory),
    "max_archive_uncompressed_bytes": (AppSettings.max_archive_gib, _archive_bytes),
    "max_archive_entries": (AppSettings.max_archive_entries, int),
    "backup_delete_to_trash": (AppSettings.backup_delete_to_trash, bool),
    "backup_compression_level": (AppSettings.backup_compression_level, int),
}


class _SnapshotPreferences(TypedDict):
    install_with_everyone_full_control: bool
    copy_strategy: DirectoryCopyStrategy
    copy_metadata_mode: CopyMetadataMode
    archive_temp_directory: Path | None
    max_archive_uncompressed_bytes: int
    max_archive_entries: int
    backup_delete_to_trash: bool
    backup_compression_level: int


snap_settings = SnapshotSettings(
    local_source_excluded_directory_prefixes=(".snappy-replacement-", REMOVAL_RECOVERY_PREFIX),
    backup_path=Path(app_settings.get(AppSettings.backup_path)),
    backup_pre_install=app_settings.get(AppSettings.backup_before_install),
    backup_pre_delete=app_settings.get(AppSettings.backup_before_delete),
    backup_pre_modify=app_settings.get(AppSettings.backup_before_edit),
    snap_id_length=20,
    folder_id_length=6,
    **cast(
        _SnapshotPreferences,
        {
            attribute: convert(app_settings.get(item))
            for attribute, (item, convert) in _snapshot_preferences.items()
        },
    ),
)


def _apply_snapshot_preference(name, convert, value):
    setattr(snap_settings, name, convert(value))


for attribute, (item, convert) in _snapshot_preferences.items():
    item.valueChanged.connect(partial(_apply_snapshot_preference, attribute, convert))
