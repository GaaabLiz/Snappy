from snappy.application import app


def test_network_folder_validator():
    validator = app.NetworkFolderValidator()
    assert validator.validate("some string") is True
    assert validator.validate(123) is False
    assert validator.validate(None) is False

    assert validator.correct("test") == "test"
    assert validator.correct(123) == "123"
    assert validator.correct(None) == ""


def test_pylizlib_logs_are_written_to_stdout_and_file(tmp_path):
    import io
    import sys

    from pylizlib.core.log.pylizLogger import logger as pylizlib_logger

    from snappy.application import app as app_module
    from snappy.application.logger import configure_logging

    stdout = io.StringIO()
    configure_logging(tmp_path, stdout)
    try:
        pylizlib_logger.info("pylizlib logging probe")

        log_file = next(tmp_path.glob("*.log"))
        file_output = log_file.read_text(encoding="utf-8")
        assert "PylizLib | pylizlib logging probe" in stdout.getvalue()
        assert "PylizLib | pylizlib logging probe" in file_output
    finally:
        configure_logging(app_module.PATH_LOGS, sys.stdout)


def test_unavailable_backup_path_preserves_other_saved_preferences(tmp_path):
    import json

    from qfluentwidgets import QConfig

    unavailable = tmp_path / "backup"
    unavailable.touch()
    catalogue_path = (tmp_path / "my-catalogue").as_posix()
    config_file = tmp_path / "Settings.json"
    config_file.write_text(
        json.dumps(
            {
                "backups": {"backup_path": unavailable.as_posix(), "backup_before_install": False},
                "snapshots": {"catalogue_path": catalogue_path},
                "app": {"language": "it"},
            }
        ),
        encoding="utf-8",
    )
    items = (
        app.AppSettings.backup_path,
        app.AppSettings.backup_before_install,
        app.AppSettings.catalogue_path,
        app.AppSettings.language,
    )
    previous = [item.value for item in items]
    try:
        reader = QConfig()
        reader.load(config_file, app.AppSettings())
        assert [item.value for item in items] == [
            unavailable.as_posix(),
            False,
            catalogue_path,
            "it",
        ]
        reader.save()
        assert json.loads(config_file.read_text(encoding="utf-8"))["app"]["language"] == "it"
        future_folder = tmp_path / "future"
        assert (
            app.AppSettings.backup_path.validator.correct(future_folder) == future_folder.as_posix()
        )
        assert not future_folder.exists()
    finally:
        for item, value in zip(items, previous):
            item.value = value


def test_sync_snap_settings_immediate(qtbot):
    import qfluentwidgets

    from snappy.application.app import AppSettings, snap_settings
    from snappy.controller.setting import SettingController

    # Initialize the controller so it attaches the signals
    class DummyModel:
        def update(self):
            pass

    ctrl = SettingController(DummyModel())
    qtbot.addWidget(ctrl.view)

    # Inizialmente impostiamo un valore noto
    qfluentwidgets.qconfig.set(AppSettings.backup_before_install, False)
    assert snap_settings.backup_pre_install is False

    # Modifichiamo il setting tramite l'interfaccia qconfig (simulando l'UI)
    qfluentwidgets.qconfig.set(AppSettings.backup_before_install, True)

    # Verifichiamo che il valore sia stato sincronizzato istantaneamente senza refresh
    assert snap_settings.backup_pre_install is True


def test_everyone_full_control_switch_is_visible_and_updates_settings(qtbot):
    import sys

    from PySide6.QtCore import Qt

    from snappy.application.app import AppSettings, app_settings, snap_settings
    from snappy.view.setting import WidgetSettings

    option = AppSettings.install_with_everyone_full_control
    assert option.defaultValue is (sys.platform == "win32")
    original = app_settings.get(option)
    try:
        app_settings.set(option, False)
        view = WidgetSettings()
        qtbot.addWidget(view)
        view.show()
        view.tabs.setCurrentItem(view.snapshots_tab.route_key)
        card = view.card_install_with_everyone_full_control
        assert card.isVisible()
        assert not card.isChecked()

        qtbot.mouseClick(card.switchButton.indicator, Qt.MouseButton.LeftButton)
        assert app_settings.get(option) is True
        assert snap_settings.install_with_everyone_full_control is True

        qtbot.mouseClick(card.switchButton.indicator, Qt.MouseButton.LeftButton)
        assert app_settings.get(option) is False
        assert snap_settings.install_with_everyone_full_control is False
    finally:
        app_settings.set(option, original)


def test_search_hidden_items_switch_is_visible_and_updates_settings(qtbot):
    from snappy.application.app import AppSettings, app_settings
    from snappy.view.setting import WidgetSettings

    option = AppSettings.search_include_hidden
    original = app_settings.get(option)
    try:
        app_settings.set(option, False)
        assert option.defaultValue is False

        view = WidgetSettings()
        qtbot.addWidget(view)
        view.show()
        view.tabs.setCurrentItem(view.search_tab.route_key)
        card = view.card_search_include_hidden
        assert card.isVisible()
        assert not card.isChecked()

        card.setChecked(True)
        assert app_settings.get(option) is True

        card.setChecked(False)
        assert app_settings.get(option) is False
    finally:
        app_settings.set(option, original)


def test_snapshot_preferences_update_the_library_settings(qtbot, monkeypatch, tmp_path):
    from pylizlib.core.os.snap import (
        CopyMetadataMode,
        ExtendedMetadataCopyStrategy,
        VerifiedFileCopyStrategy,
    )

    from snappy.application.app import AppSettings, app_settings, snap_settings
    from snappy.view.setting import WidgetSettings

    items = (
        AppSettings.copy_strategy,
        AppSettings.copy_metadata_mode,
        AppSettings.allow_legacy_snapshots,
        AppSettings.max_archive_gib,
        AppSettings.max_archive_entries,
        AppSettings.backup_compression_level,
        AppSettings.archive_temp_directory,
        AppSettings.search_max_results,
        AppSettings.search_regex_timeout,
        AppSettings.verify_backup_before_removal,
    )
    previous = [app_settings.get(item) for item in items]
    try:
        assert AppSettings.copy_strategy.defaultValue == "standard"
        assert AppSettings.copy_metadata_mode.defaultValue == "basic"
        assert AppSettings.allow_legacy_snapshots.defaultValue is True
        assert AppSettings.backup_compression_level.defaultValue == 6
        assert AppSettings.verify_backup_before_removal.defaultValue is False

        view = WidgetSettings()
        qtbot.addWidget(view)

        for card, value in (
            (view.card_copy_strategy, "verified"),
            (view.card_copy_metadata, "extended"),
            (view.card_archive_size, 250),
            (view.card_archive_entries, 500_000),
            (view.card_backup_compression, 1),
            (view.card_search_max_results, 2500),
            (view.card_search_regex_timeout, 0.5),
        ):
            card.combo_box.setCurrentIndex(card.combo_box.findData(value))

        assert snap_settings.copy_metadata_mode is CopyMetadataMode.EXTENDED
        assert isinstance(snap_settings.copy_strategy, ExtendedMetadataCopyStrategy)
        assert isinstance(snap_settings.copy_strategy.delegate, VerifiedFileCopyStrategy)
        assert snap_settings.max_archive_uncompressed_bytes == 250 * 1024**3
        assert snap_settings.max_archive_entries == 500_000
        assert snap_settings.backup_compression_level == 1
        assert app_settings.get(AppSettings.search_max_results) == 2500
        assert app_settings.get(AppSettings.search_regex_timeout) == 0.5

        view.card_allow_legacy_snapshots.setChecked(False)
        assert snap_settings.allow_unverified_legacy_snapshots is False

        view.card_verify_backup_before_removal.setChecked(True)
        assert app_settings.get(AppSettings.verify_backup_before_removal) is True
        view.card_verify_backup_before_removal.setChecked(False)
        assert app_settings.get(AppSettings.verify_backup_before_removal) is False

        monkeypatch.setattr(
            "snappy.view.settings.backups.QFileDialog.getExistingDirectory",
            lambda *_: str(tmp_path),
        )
        view.card_archive_temp.clicked.emit()
        assert snap_settings.archive_temp_directory == tmp_path
        view.backups_tab.reset_archive_temp.click()
        assert snap_settings.archive_temp_directory is None
    finally:
        for item, value in zip(items, previous):
            app_settings.set(item, value)


def test_auto_theme_updates_the_session_without_saving_a_fixed_theme():
    from types import SimpleNamespace

    from PySide6.QtCore import Qt
    from qfluentwidgets import Theme, qconfig

    from snappy.view.dashboard import DashboardView

    view = SimpleNamespace(_apply_theme=lambda theme: DashboardView._apply_theme(None, theme))
    original = qconfig.get(qconfig.themeMode)
    try:
        qconfig.set(qconfig.themeMode, Theme.AUTO, save=False)
        DashboardView._on_system_theme_changed(view, Qt.ColorScheme.Dark)
        assert qconfig.theme == Theme.DARK
        assert qconfig.get(qconfig.themeMode) == Theme.AUTO

        qconfig.set(qconfig.themeMode, Theme.LIGHT, save=False)
        DashboardView._on_system_theme_changed(view, Qt.ColorScheme.Dark)
        assert qconfig.theme == Theme.LIGHT
    finally:
        qconfig.set(qconfig.themeMode, original, save=False)


def test_backup_path_change_is_rolled_back_if_settings_cannot_be_saved(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock

    import pytest

    from snappy.application.app import AppSettings, app_settings, snap_settings
    from snappy.model.setting import SettingModel

    option = AppSettings.backup_path
    previous_value = app_settings.get(option)
    previous_path = snap_settings.backup_path
    new_folder = tmp_path / "backups"
    new_folder.mkdir()
    dashboard = SimpleNamespace(operation_active=False, update=Mock())
    model = SettingModel(dashboard)
    updates = []
    model.backup_path_updated.connect(updates.append)

    def fail_save():
        assert app_settings.get(option) == new_folder.as_posix()
        assert snap_settings.backup_path == previous_path
        raise OSError("Settings.json is not writable")

    monkeypatch.setattr(app_settings, "save", fail_save)
    with pytest.raises(OSError, match="Settings.json is not writable"):
        model.set_backup_path(str(new_folder))

    assert app_settings.get(option) == previous_value
    assert snap_settings.backup_path == previous_path
    assert updates == []
    dashboard.update.assert_not_called()


def test_catalogue_path_change_keeps_active_catalogue_when_settings_save_fails(
    monkeypatch, tmp_path
):
    from types import SimpleNamespace
    from unittest.mock import Mock

    import pytest
    from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings

    from snappy.application.app import AppSettings, app_settings
    from snappy.model import setting as setting_module
    from snappy.model.catalogue_config import CatalogueConfiguration, PreparedCatalogueConfiguration
    from snappy.model.setting import SettingModel

    option = AppSettings.catalogue_path
    previous_value = app_settings.get(option)
    old_path = tmp_path / "loaded-catalogue"
    new_path = tmp_path / "requested-catalogue"
    old_path.mkdir()
    new_path.mkdir()
    catalogue = SnapshotCatalogue(old_path)
    dashboard = SimpleNamespace(
        snap_catalogue=catalogue,
        operation_active=False,
        invalidate_catalogue_data=Mock(),
        update=Mock(),
    )
    model = SettingModel(dashboard)
    notifications = []
    model.catalogue_path_updated.connect(notifications.append)
    prepared = PreparedCatalogueConfiguration(
        CatalogueConfiguration(new_path),
        SimpleNamespace(path_catalogue=new_path, remote_identity=None),
        SnapshotSettings(),
    )
    save_attempts = Mock(side_effect=OSError("Could not save catalogue path"))
    monkeypatch.setattr(setting_module, "save_catalogue_configuration", save_attempts)
    with pytest.raises(OSError, match="Could not save catalogue path"):
        model.apply_catalogue_configuration(prepared)

    save_attempts.assert_called_once_with(prepared.configuration)
    assert app_settings.get(option) == previous_value
    assert catalogue.path_catalogue == old_path
    assert not dashboard.operation_active
    assert notifications == []
    dashboard.invalidate_catalogue_data.assert_not_called()
    dashboard.update.assert_not_called()


def test_catalogue_setting_rejects_relative_paths_and_keeps_offline_absolute_paths(tmp_path):
    from snappy.application.app import AppSettings

    validator = AppSettings.catalogue_path.validator
    offline = tmp_path / "offline"
    assert validator.correct("catalogue") == ""
    assert validator.correct(offline) == str(offline)
    assert not offline.exists()
