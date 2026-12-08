import sys
from types import SimpleNamespace

from snappy.controller.splash import SplashController


def test_splash_e2e_catalogue_exists(qtbot, monkeypatch):
    """Test splash screen when catalogue exists."""
    controller = SplashController()
    qtbot.addWidget(controller.view)

    # Mock so it doesn't block for 1 second
    monkeypatch.setattr("PySide6.QtCore.QEventLoop.exec", lambda self: None)
    prepared = SimpleNamespace(catalogue=object())
    monkeypatch.setattr(controller, "_SplashController__verify_catalogue", lambda: prepared)

    assert controller.start() is prepared.catalogue

    assert controller.view.isHidden()


def test_splash_e2e_catalogue_missing_use_default(qtbot, monkeypatch):
    """Test splash screen when catalogue is missing and user clicks yes."""
    controller = SplashController()
    qtbot.addWidget(controller.view)

    # Mock so it doesn't block for 1 second
    monkeypatch.setattr("PySide6.QtCore.QEventLoop.exec", lambda self: None)
    prepared = SimpleNamespace(catalogue=object())
    attempts = iter([OSError("catalogue missing"), prepared])
    monkeypatch.setattr(
        controller,
        "_SplashController__verify_catalogue",
        lambda: next(attempts),
    )
    monkeypatch.setattr(controller.view, "show_catalogue_error_dialog", lambda *_args: True)

    controller.start()

    # In case 1 (yes), it sets default catalogue path
    from pathlib import Path

    from snappy.application.app import AppSettings, app, app_settings

    assert app_settings.get(AppSettings.catalogue_path) == str(Path(app.path) / "Catalogue")


def test_splash_e2e_catalogue_missing_exit(qtbot, monkeypatch):
    """Test splash screen when catalogue is missing and user clicks cancel."""
    controller = SplashController()
    qtbot.addWidget(controller.view)

    # Mock so it doesn't block for 1 second
    monkeypatch.setattr("PySide6.QtCore.QEventLoop.exec", lambda self: None)
    monkeypatch.setattr(
        controller,
        "_SplashController__verify_catalogue",
        lambda: (_ for _ in ()).throw(OSError("catalogue missing")),
    )
    monkeypatch.setattr(controller.view, "show_catalogue_error_dialog", lambda *_args: False)

    # Mock sys.exit
    exits = []
    monkeypatch.setattr(sys, "exit", lambda c: exits.append(c))

    controller.start()

    # Ensure it exited
    assert len(exits) == 1
    assert exits[0] == 0
