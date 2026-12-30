from snappy.application.app import AppSettings, app_settings


def test_execution_setting_defaults():
    assert app_settings.get(AppSettings.script_execution_retention_days) == 30
    assert app_settings.get(AppSettings.script_terminal_close_behavior) == "confirm"


def test_worker_limits_apply_live(qtbot, tmp_path):
    from snappy.core.snap import SnapshotCatalogue, SnapshotSettings
    from snappy.model.scripts.workspace import ScriptModel

    catalogue = SnapshotCatalogue(tmp_path / "catalogue", SnapshotSettings())
    (tmp_path / "data").mkdir()
    model = ScriptModel(tmp_path / "data", catalogue)
    automatic = model.delivery.pool.maxThreadCount()
    assert model.service.pool.pool.maxThreadCount() == 4
    assert app_settings.get(AppSettings.mcp_search_workers) == 1
    try:
        app_settings.set(AppSettings.script_event_workers, 1)
        app_settings.set(AppSettings.script_execution_workers, 2)
        assert model.delivery.pool.maxThreadCount() == 1
        assert model.service.pool.pool.maxThreadCount() == 2
    finally:
        app_settings.set(AppSettings.script_event_workers, 0)
        app_settings.set(AppSettings.script_execution_workers, 4)
    assert model.delivery.pool.maxThreadCount() == automatic
    model.deleteLater()
