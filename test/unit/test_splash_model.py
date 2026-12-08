from pathlib import Path
from types import SimpleNamespace

from snappy.application.app import AppSettings
from snappy.model import splash as splash_module


class _Settings:
    def __init__(self, path):
        self.values = {
            AppSettings.catalogue_path: str(path),
            AppSettings.catalogue_remote_enabled: False,
            AppSettings.catalogue_remote_filesystem: "",
            AppSettings.catalogue_remote_source: "",
            AppSettings.catalogue_remote_id: "",
        }

    def get(self, item):
        return self.values.get(item)


def test_splash_model_opens_the_saved_catalogue(monkeypatch, tmp_path):
    prepared = SimpleNamespace(
        catalogue=object(),
        configuration=SimpleNamespace(path=tmp_path),
    )
    monkeypatch.setattr(splash_module, "open_configured_catalogue", lambda: prepared)
    model = splash_module.SplashModel()

    assert model.open_catalogue() is prepared
    assert model.catalogue is prepared.catalogue
    assert model.configuration is prepared.configuration
    assert model.last_error is None


def test_check_catalogue_path_reports_open_failure(monkeypatch, tmp_path):
    failure = OSError("catalogue unavailable")
    monkeypatch.setattr(
        splash_module,
        "open_configured_catalogue",
        lambda: (_ for _ in ()).throw(failure),
    )
    model = splash_module.SplashModel()

    assert model.check_catalogue_path() is False
    assert model.last_error is failure


def test_splash_model_reads_saved_path_and_remote_details(monkeypatch, tmp_path):
    settings = _Settings(tmp_path)
    settings.values.update(
        {
            AppSettings.catalogue_remote_enabled: True,
            AppSettings.catalogue_remote_filesystem: "cifs",
            AppSettings.catalogue_remote_source: "//server/share",
            AppSettings.catalogue_remote_id: "catalogue-uuid",
        }
    )
    monkeypatch.setattr(splash_module, "app_settings", settings)
    model = splash_module.SplashModel()

    assert model.get_catalogue_path_str() == str(tmp_path)
    assert model.is_remote is True
    assert model.get_saved_remote_details() == (
        "cifs",
        "//server/share",
        "catalogue-uuid",
    )


def test_set_default_catalogue_saves_a_local_selection(monkeypatch, tmp_path):
    default = tmp_path / "Catalogue"
    saved = []
    snap_settings = SimpleNamespace(client_state_directory=tmp_path / "old-state")
    monkeypatch.setattr(splash_module, "DEFAULT_SETTING_CATALOGUE_PATH", str(default))
    monkeypatch.setattr(splash_module, "snap_settings", snap_settings)
    monkeypatch.setattr(splash_module, "save_catalogue_configuration", saved.append)
    model = splash_module.SplashModel()

    model.set_default_catalogue_path()

    assert default.is_dir()
    assert saved == [splash_module.CatalogueConfiguration(Path(default))]
    assert snap_settings.client_state_directory is None
