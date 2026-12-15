from types import SimpleNamespace

from PySide6.QtGui import QCloseEvent

from snappy.view import dashboard


def test_active_execution_blocks_dashboard_close(monkeypatch):
    messages = []

    class Button:
        def setText(self, text):
            pass

        def hide(self):
            pass

    class Message:
        def __init__(self, title, text, parent):
            messages.append((title, text))
            self.yesButton = Button()
            self.cancelButton = Button()

        def exec(self):
            return True

    monkeypatch.setattr(dashboard, "MessageBox", Message)
    view = SimpleNamespace(
        _save_manual_window_size=lambda: None,
        scripts_active=lambda: True,
        _close_pending=False,
        cli_running=lambda: False,
    )
    event = QCloseEvent()
    dashboard.DashboardView.closeEvent(view, event)
    assert not event.isAccepted()
    assert messages


def test_cancelled_editor_blocks_dashboard_close():
    view = SimpleNamespace(
        _save_manual_window_size=lambda: None,
        scripts_active=lambda: False,
        close_script_editors=lambda: False,
        _close_pending=False,
        cli_running=lambda: False,
    )
    event = QCloseEvent()
    dashboard.DashboardView.closeEvent(view, event)
    assert not event.isAccepted()


def test_execution_started_during_editor_prompt_blocks_close(monkeypatch):
    class Button:
        def setText(self, text):
            pass

        def hide(self):
            pass

    class Message:
        def __init__(self, *args):
            self.yesButton = Button()
            self.cancelButton = Button()

        def exec(self):
            return True

    monkeypatch.setattr(dashboard, "MessageBox", Message)
    states = iter((False, True))
    view = SimpleNamespace(
        _save_manual_window_size=lambda: None,
        scripts_active=lambda: next(states),
        close_script_editors=lambda: True,
        _close_pending=False,
        cli_running=lambda: False,
    )
    event = QCloseEvent()
    dashboard.DashboardView.closeEvent(view, event)
    assert not event.isAccepted()
