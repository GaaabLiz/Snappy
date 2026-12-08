import sys
import types
from types import SimpleNamespace


def test_splash_controller(monkeypatch):
    import snappy.application.i18n

    monkeypatch.setattr(snappy.application.i18n, "tr", lambda x, **kw: x.format(**kw) if kw else x)

    # Mock QTimer, QEventLoop
    import PySide6.QtCore

    class FakeLoop:
        def quit(self):
            pass

        def exec(self):
            pass

    class FakeTimer:
        @classmethod
        def singleShot(cls, t, f):
            f()

    monkeypatch.setattr(PySide6.QtCore, "QEventLoop", FakeLoop)
    monkeypatch.setattr(PySide6.QtCore, "QTimer", FakeTimer)

    # Mock View & Model
    view_mod = types.ModuleType("snappy.view.splash")

    class FakeView:
        res = True

        def show_splash(self):
            pass

        def hide_overlay(self):
            pass

        def close_splash(self):
            pass

        def show_catalogue_error_dialog(self, path, error_message=""):
            return self.res

    view_mod.SplashWindow = FakeView
    monkeypatch.setitem(sys.modules, "snappy.view.splash", view_mod)

    model_mod = types.ModuleType("snappy.model.splash")

    class FakeModel:
        def __init__(self):
            self.valid = True
            self.default_set = False
            self.is_remote = False

        def get_catalogue_path_str(self):
            return "cat"

        def set_default_catalogue_path(self):
            self.default_set = True
            self.valid = True

        def get_configuration(self):
            return None

        def get_saved_remote_details(self):
            return "", "", ""

    model_mod.SplashModel = FakeModel
    monkeypatch.setitem(sys.modules, "snappy.model.splash", model_mod)

    sys.modules.pop("snappy.controller.splash", None)
    from snappy.controller.splash import SplashController

    ctrl = SplashController()
    prepared = SimpleNamespace(catalogue=object())

    def verify_catalogue():
        if not ctrl.model.valid:
            raise OSError("catalogue unavailable")
        return prepared

    monkeypatch.setattr(ctrl, "_SplashController__verify_catalogue", verify_catalogue)

    # start valid
    ctrl.start()
    assert not ctrl.model.default_set

    # start invalid, user says yes (use default)
    ctrl.model.valid = False
    ctrl.start()
    assert ctrl.model.default_set

    # start invalid, user says cancel (sys.exit)
    ctrl.model.valid = False
    ctrl.view.res = False
    exits = []
    monkeypatch.setattr(sys, "exit", lambda c: exits.append(c))
    ctrl.start()
    assert len(exits) == 1
    assert exits[0] == 0
