from qfluentwidgets import qconfig

from snappy.view import dashboard


def test_dashboard_applies_saved_fluent_theme_on_start(qtbot, monkeypatch):
    themes = []
    colors = []
    monkeypatch.setattr(dashboard, "setTheme", lambda theme, *, save: themes.append((theme, save)))
    monkeypatch.setattr(
        dashboard, "setThemeColor", lambda color, *, save: colors.append((color, save))
    )

    view = dashboard.DashboardView()
    qtbot.addWidget(view)

    assert themes == [(qconfig.get(qconfig.themeMode), False)]
    assert colors == [(qconfig.get(qconfig.themeColor), False)]
