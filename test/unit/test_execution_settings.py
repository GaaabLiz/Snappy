from snappy.application.app import AppSettings, app_settings


def test_execution_setting_defaults():
    assert app_settings.get(AppSettings.script_execution_retention_days) == 30
    assert app_settings.get(AppSettings.script_terminal_close_behavior) == "confirm"
