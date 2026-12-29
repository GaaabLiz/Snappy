from pathlib import Path

from snappy.application.app import (
    DEFAULT_SETTING_CATALOGUE_PATH,
    AppSettings,
    app_settings,
    snap_settings,
)
from snappy.core.catalogue.configuration import (
    CatalogueConfiguration,
    PreparedCatalogueConfiguration,
)
from snappy.model.catalogue.configuration import (
    configured_catalogue_configuration,
    open_configured_catalogue,
    save_catalogue_configuration,
)


class SplashModel:
    """
    Model handling the initial splash screen logic and configuration checks.
    """

    def __init__(self):
        """
        Initializes the SplashModel.
        """
        self.catalogue = None
        self.configuration: CatalogueConfiguration | None = None
        self.last_error: Exception | None = None

    def open_catalogue(self) -> PreparedCatalogueConfiguration:
        """Open and verify the saved catalogue with the settings used by the dashboard."""
        prepared = open_configured_catalogue()
        self.catalogue = prepared.catalogue
        self.configuration = prepared.configuration
        self.last_error = None
        return prepared

    def check_catalogue_path(self) -> bool:
        """
        Checks if the catalogue path exists and is accessible.

        Returns:
            bool: True if the path exists and is a directory, False otherwise.
        """
        try:
            self.open_catalogue()
            return True
        except Exception as error:
            self.last_error = error
            return False

    def get_catalogue_path_str(self) -> str:
        """
        Returns the currently configured catalogue path as a string.

        Returns:
            str: The currently configured path.
        """
        return app_settings.get(AppSettings.catalogue_path)

    def set_default_catalogue_path(self):
        """
        Resets the catalogue path to the default value and saves the settings.
        """
        Path(DEFAULT_SETTING_CATALOGUE_PATH).mkdir(parents=True, exist_ok=True)
        save_catalogue_configuration(CatalogueConfiguration(Path(DEFAULT_SETTING_CATALOGUE_PATH)))
        snap_settings.client_state_directory = None

    @property
    def is_remote(self) -> bool:
        return bool(app_settings.get(AppSettings.catalogue_remote_enabled))

    def get_saved_remote_details(self) -> tuple[str, str, str]:
        """Return the persisted expected share and UUID even when parsing fails."""
        return (
            str(app_settings.get(AppSettings.catalogue_remote_filesystem) or ""),
            str(app_settings.get(AppSettings.catalogue_remote_source) or ""),
            str(app_settings.get(AppSettings.catalogue_remote_id) or ""),
        )

    def get_configuration(self) -> CatalogueConfiguration | None:
        """Return parsed settings if they are complete enough to display."""
        try:
            return configured_catalogue_configuration()
        except Exception:
            return None
