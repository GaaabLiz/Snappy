import sys
from functools import partial
from pathlib import Path
from typing import TypedDict, cast

from loguru import logger
from pylizlib.core.app.pylizapp import PylizApp
from pylizlib.core.os.snap import (
    CopyMetadataMode,
    DirectoryCopyStrategy,
    SequentialFileCopyStrategy,
    SnapshotSettings,
    VerifiedFileCopyStrategy,
)
from pylizlib.core.os.snap.searcher import SnapshotSearchParams
from pylizlib.core.os.snap.storage.archive_limits import (
    DEFAULT_MAX_ARCHIVE_ENTRIES,
    DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES,
)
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
from snappy.domain.custom_fields import decode_custom_fields, encode_custom_fields
from snappy.project import authors, name, version

# Application object
app = PylizApp(name, version, name, authors[0][0])

# Application directories
PATH_CATALOGUE = Path(app.get_path()).joinpath("Catalogue")
PATH_CATALOGUE_CLIENT_STATE = Path(app.get_path()).joinpath("CatalogueClientState")
PATH_SCRIPTS = Path(app.get_path()).joinpath("Scripts")
PATH_TRASH = Path(app.get_path()).joinpath("Trash")
PATH_LOGS = Path(app.get_path()).joinpath("Logs")
PATH_TEMP = Path(app.get_path()).joinpath("Temp")
PATH_BACKUPS = Path(app.get_path()).joinpath("Backups")
PATH_JSON_SETTING_FILE = Path(app.get_path()).joinpath("Settings.json")

# VALORI DI DEFAULT DELLE IMPOSTAZIONI
DEFAULT_SETTING_CATALOGUE_PATH = PATH_CATALOGUE.__str__()
DEFAULT_SETTING_STARRED_DIRS = []
DEFAULT_SETTING_STARRED_FILES = []
DEFAULT_SETTING_STARRED_EXES = []
DEFAULT_SETTING_STARRED_SERVICES = []
DEFAULT_SETTING_CONFIGURATION_TAGS = []
DEFAULT_SETTING_SEARCH_EXTENSIONS = [".txt", ".log", ".ini", ".json", ".xml"]
DEFAULT_SETTING_SNAPSHOTS_CUSTOM_DATA = ()
DEFAULT_SETTING_CATALOGUE_HIDDEN_COLUMNS = [
    "last_modified",
    "last_installed",
    "last_backup",
    "associated_folder_availability",
]
DEFAULT_SETTING_PATH_GIT_BASH = PATH_DEFAULT_GIT_BASH.__str__()
DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_INSTALL = True
DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_EDIT = False
DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_DELETE = True
DEFAULT_SETTING_CLEAR_SNAP_ATTACHED_FOLDERS_BEFORE_INSTALL = True
DEFAULT_SETTING_LANGUAGE = "en"
DEFAULT_SETTING_THEME_COLOR = AppColor.ACCENT.value[0]
EXIT_CODE_RESTART = 1000

# DEFINIZIONE DEI GRUPPI DI IMPOSTAZIONI
SETTING_GROUP_CONFIGS = "Configurazioni"
SETTING_GROUP_SCRIPTS = "Scripts"
SETTING_GROUP_FAVORITES = "Preferiti"
SETTING_GROUP_BACKUPS = "Backups"
SETTING_GROUP_APP = "App"
SETTING_GROUP_SEARCH = "Search"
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

    mcp_enabled = QtFwQConfigItem(True, "MCP", "Enabled", False, BoolValidator())
    mcp_port = RangeConfigItem("MCP", "Port", 8765, RangeValidator(1024, 65535))

    script_font_size = OptionsConfigItem(
        "Scripts", "Font size", 15, OptionsValidator([10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 24])
    )
    script_default_working_directory = QtFwQConfigItem(
        True,
        SETTING_GROUP_SCRIPTS,
        "Default working directory for new scripts",
        "",
        NetworkFolderValidator(),
    )
    script_replacement_max_file_mib = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "Text replacement maximum file size MiB",
        8,
        OptionsValidator([8, 16, 32]),
    )
    script_replacement_regex_timeout_seconds = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "Text replacement regex timeout seconds",
        2,
        OptionsValidator([1, 2, 3, 5]),
    )
    script_continue_on_error = QtFwQConfigItem(
        True, "Scripts", "Continue on command error", False, BoolValidator()
    )
    script_cancel_grace_period_seconds = OptionsConfigItem(
        SETTING_GROUP_SCRIPTS,
        "Command cancellation grace period seconds",
        0.5,
        OptionsValidator([0.0, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0]),
    )
    script_log_retention_days = OptionsConfigItem(
        "Scripts", "Log retention days", 0, OptionsValidator([0, 30, 90, 365])
    )
    script_notify_automatic_success = QtFwQConfigItem(
        True, "Scripts", "Notify automatic success", True, BoolValidator()
    )
    script_shells = QtFwQConfigItem(True, "Scripts", "Shells", [])
    ignored_script_shells = QtFwQConfigItem(
        True, "Scripts", "Ignored shells", [], TextListValidator()
    )

    config_tags = QtFwQConfigItem(
        True,
        SETTING_GROUP_CONFIGS,
        "Tag configurazioni",
        DEFAULT_SETTING_CONFIGURATION_TAGS,
        TextListValidator(),
    )
    catalogue_path = QtFwQConfigItem(
        True,
        SETTING_GROUP_CONFIGS,
        "Catalogue Path",
        DEFAULT_SETTING_CATALOGUE_PATH,
        CatalogueFolderValidator(),
    )
    catalogue_remote_enabled = QtFwQConfigItem(
        True, SETTING_GROUP_CONFIGS, "Remote catalogue", False, BoolValidator()
    )
    catalogue_remote_filesystem = QtFwQConfigItem(
        True, SETTING_GROUP_CONFIGS, "Catalogue filesystem", "", NetworkFolderValidator()
    )
    catalogue_remote_source = QtFwQConfigItem(
        True, SETTING_GROUP_CONFIGS, "Catalogue share source", "", NetworkFolderValidator()
    )
    catalogue_remote_id = QtFwQConfigItem(
        True, SETTING_GROUP_CONFIGS, "Catalogue identity", "", NetworkFolderValidator()
    )
    backup_before_install = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "Backup Before Install",
        DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_INSTALL,
        BoolValidator(),
    )
    backup_before_edit = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "Backup Before Edit",
        DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_EDIT,
        BoolValidator(),
    )
    backup_before_delete = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "Backup Before Delete",
        DEFAULT_SETTING_CONFIG_BACKUP_BEFORE_DELETE,
        BoolValidator(),
    )
    backup_delete_to_trash = QtFwQConfigItem(
        True,
        SETTING_GROUP_BACKUPS,
        "Move deleted backups to Trash",
        False,
        BoolValidator(),
    )
    backup_path = QtFwQConfigItem(
        True, SETTING_GROUP_BACKUPS, "Backup Path", PATH_BACKUPS.as_posix(), BackupFolderValidator()
    )
    backup_compression_level = OptionsConfigItem(
        SETTING_GROUP_BACKUPS,
        "Backup compression level",
        6,
        OptionsValidator([1, 6, 9]),
    )
    snap_custom_data = QtFwQConfigItem(
        True,
        SETTING_GROUP_CONFIGS,
        "Snapshots custom data",
        DEFAULT_SETTING_SNAPSHOTS_CUSTOM_DATA,
        serializer=CustomFieldsSerializer(),
    )
    catalogue_hidden_columns = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "Hidden catalogue columns",
        DEFAULT_SETTING_CATALOGUE_HIDDEN_COLUMNS,
        TextListValidator(),
    )
    catalogue_column_order = QtFwQConfigItem(
        True, SETTING_GROUP_APP, "Catalogue column order", [], TextListValidator()
    )
    catalogue_date_columns_initialized = QtFwQConfigItem(
        True, SETTING_GROUP_APP, "Catalogue date columns initialized", False, BoolValidator()
    )
    catalogue_local_availability_column_initialized = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "Catalogue local availability column initialized",
        False,
        BoolValidator(),
    )
    git_bash_path = QtFwQConfigItem(
        True,
        SETTING_GROUP_SCRIPTS,
        "Git Bash path",
        DEFAULT_SETTING_PATH_GIT_BASH,
        ExecutableValidator(),
    )
    starred_dirs = QtFwQConfigItem(
        True,
        SETTING_GROUP_FAVORITES,
        "Cartelle preferite",
        DEFAULT_SETTING_STARRED_DIRS,
        TextListValidator(),
    )
    starred_files = QtFwQConfigItem(
        True,
        SETTING_GROUP_FAVORITES,
        "File preferiti",
        DEFAULT_SETTING_STARRED_FILES,
        TextListValidator(),
    )
    # Eseguibili e servizi non sono impostazioni attive né vengono serializzati.
    # starred_exes = QtFwQConfigItem(True, SETTING_GROUP_FAVORITES, "Eseguibili Preferiti",
    # DEFAULT_SETTING_STARRED_EXES, TextListValidator())
    # starred_services = QtFwQConfigItem(True, SETTING_GROUP_FAVORITES, "Servizi Preferiti",
    # DEFAULT_SETTING_STARRED_SERVICES, TextListValidator())
    debug_test_mode = QtFwQConfigItem(
        False, SETTING_GROUP_APP, "DebugTestMode", False, BoolValidator()
    )
    clear_snap_attached_folders_before_install = QtFwQConfigItem(
        True,
        SETTING_GROUP_CONFIGS,
        "Clear snap attached folders before install",
        DEFAULT_SETTING_CLEAR_SNAP_ATTACHED_FOLDERS_BEFORE_INSTALL,
        BoolValidator(),
    )
    install_with_everyone_full_control = QtFwQConfigItem(
        True,
        SETTING_GROUP_CONFIGS,
        "Grant Everyone full control",
        sys.platform == "win32",
        BoolValidator(),
    )
    verify_backup_before_removal = QtFwQConfigItem(
        True, SETTING_GROUP_CONFIGS, "Verify backup before removal", False, BoolValidator()
    )
    allow_legacy_snapshots = QtFwQConfigItem(
        True, SETTING_GROUP_CONFIGS, "Allow legacy snapshots", True, BoolValidator()
    )
    copy_strategy = OptionsConfigItem(
        SETTING_GROUP_CONFIGS, "Copy strategy", "standard", OptionsValidator(list(COPY_STRATEGIES))
    )
    copy_metadata_mode = OptionsConfigItem(
        SETTING_GROUP_CONFIGS,
        "Copy metadata mode",
        CopyMetadataMode.BASIC.value,
        OptionsValidator([mode.value for mode in CopyMetadataMode]),
    )
    archive_temp_directory = QtFwQConfigItem(
        True, SETTING_GROUP_BACKUPS, "Archive temporary directory", "", NetworkFolderValidator()
    )
    max_archive_gib = OptionsConfigItem(
        SETTING_GROUP_BACKUPS,
        "Maximum expanded archive GiB",
        DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES // BYTES_PER_GIB,
        OptionsValidator([25, 50, 100, 250, 500]),
    )
    max_archive_entries = OptionsConfigItem(
        SETTING_GROUP_BACKUPS,
        "Maximum archive entries",
        DEFAULT_MAX_ARCHIVE_ENTRIES,
        OptionsValidator([100_000, 500_000, 1_000_000, 2_000_000]),
    )
    search_extensions = QtFwQConfigItem(
        True,
        SETTING_GROUP_SEARCH,
        "File Extensions",
        DEFAULT_SETTING_SEARCH_EXTENSIONS,
        TextListValidator(),
    )
    search_include_hidden = QtFwQConfigItem(
        True,
        SETTING_GROUP_SEARCH,
        "Include hidden items",
        False,
        BoolValidator(),
    )
    search_hide_empty_snapshots = QtFwQConfigItem(
        True,
        SETTING_GROUP_SEARCH,
        "Hide snapshots with no results",
        False,
        BoolValidator(),
    )
    search_max_results = OptionsConfigItem(
        SETTING_GROUP_SEARCH,
        "Maximum results per snapshot",
        SnapshotSearchParams.max_results,
        OptionsValidator([100, 500, 1_000, 2_500, 5_000, 10_000]),
    )
    search_regex_timeout = OptionsConfigItem(
        SETTING_GROUP_SEARCH,
        "Regex timeout seconds",
        SnapshotSearchParams.regex_timeout_seconds,
        OptionsValidator([0.05, 0.1, 0.25, 0.5, 1.0, 2.0]),
    )
    search_max_duration_seconds = OptionsConfigItem(
        SETTING_GROUP_SEARCH,
        "Maximum search duration seconds",
        300,
        OptionsValidator([30, 60, 120, 300, 600, 900]),
    )
    language = OptionsConfigItem(
        SETTING_GROUP_APP, "Language", DEFAULT_SETTING_LANGUAGE, OptionsValidator(["en", "it"])
    )
    startup_screen = OptionsConfigItem(
        SETTING_GROUP_APP,
        "Startup screen",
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
    start_with_system = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "Launch Snappy at system startup",
        False,
        BoolValidator(),
    )
    ui_scale = OptionsConfigItem(
        SETTING_GROUP_APP,
        "Interface scale",
        "system",
        OptionsValidator(["system", 0.75, 1.0, 1.25, 1.5, 1.75, 2.0]),
    )
    app_log_compression = QtFwQConfigItem(
        True,
        SETTING_GROUP_APP,
        "Compress application logs",
        False,
        BoolValidator(),
    )
    app_log_retention_days = OptionsConfigItem(
        SETTING_GROUP_APP,
        "Log retention days",
        30,
        OptionsValidator([1, 3, 7, 15, 30, 60, 90]),
    )
    window_width = RangeConfigItem(
        SETTING_GROUP_APP, "Window width", 1100, RangeValidator(1, 16384)
    )
    window_height = RangeConfigItem(
        SETTING_GROUP_APP, "Window height", 700, RangeValidator(1, 16384)
    )


# CARICAMENTO IMPOSTAZIONI
# Use the logo accent when Settings.json has no valid ThemeColor value.
qconfig.themeColor.defaultValue = QColor(DEFAULT_SETTING_THEME_COLOR)
cast(ColorValidator, qconfig.themeColor.validator).default = QColor(DEFAULT_SETTING_THEME_COLOR)
qconfig.themeColor.value = QColor(DEFAULT_SETTING_THEME_COLOR)
app_settings = AppSettings()
qconfig.load(PATH_JSON_SETTING_FILE, app_settings)
configure_logging(
    PATH_LOGS,
    sys.stdout,
    retention_days=app_settings.get(AppSettings.app_log_retention_days),
    compress=app_settings.get(AppSettings.app_log_compression),
)
logger.info("{} Application Started. Version: {}", app.name, app.version)

if not app_settings.get(AppSettings.catalogue_date_columns_initialized):
    hidden_columns = set(app_settings.get(AppSettings.catalogue_hidden_columns) or [])
    hidden_columns.update(DEFAULT_SETTING_CATALOGUE_HIDDEN_COLUMNS)
    app_settings.set(AppSettings.catalogue_hidden_columns, sorted(hidden_columns))
    app_settings.set(AppSettings.catalogue_date_columns_initialized, True)

if not app_settings.get(AppSettings.catalogue_local_availability_column_initialized):
    hidden_columns = set(app_settings.get(AppSettings.catalogue_hidden_columns) or [])
    hidden_columns.add("associated_folder_availability")
    app_settings.set(AppSettings.catalogue_hidden_columns, sorted(hidden_columns))
    app_settings.set(AppSettings.catalogue_local_availability_column_initialized, True)


def _optional_directory(value: str) -> Path | None:
    return Path(value) if value else None


def _archive_bytes(gib: int) -> int:
    return gib * BYTES_PER_GIB


def _copy_strategy(key: str):
    return COPY_STRATEGIES[key]()


_snapshot_preferences = {
    "install_with_everyone_full_control": (AppSettings.install_with_everyone_full_control, bool),
    "allow_unverified_legacy_snapshots": (AppSettings.allow_legacy_snapshots, bool),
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
    allow_unverified_legacy_snapshots: bool
    copy_strategy: DirectoryCopyStrategy
    copy_metadata_mode: CopyMetadataMode
    archive_temp_directory: Path | None
    max_archive_uncompressed_bytes: int
    max_archive_entries: int
    backup_delete_to_trash: bool
    backup_compression_level: int


snap_settings = SnapshotSettings(
    local_source_excluded_directory_prefixes=(".snappy-replacement-", ".pyliz-removal-recovery-"),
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
