from PySide6.QtWidgets import QWidget

from snappy.view.settings.scripts import ScriptsSettingsTab


def test_settings_show_connected_terminal_and_directory_controls(qtbot):
    parent = QWidget()
    tab = ScriptsSettingsTab(parent)
    qtbot.addWidget(tab)
    assert tab.card_terminal_behavior is not None
    assert tab.card_event_workers is not None
    assert tab.card_execution_workers is not None
    assert tab.card_execution_retention is not None
    assert not hasattr(tab, "card_script_continue_on_error")
    assert not hasattr(tab, "card_script_cancel_grace_period")
    assert not hasattr(tab, "card_script_replacement_size")


def test_git_probe_shows_latest_result_and_unavailable(qtbot, monkeypatch, tmp_path):
    from threading import Event

    from pylizlib.core.os.git import GitUnavailableError

    from snappy.view.settings import scripts

    first_started = Event()
    release_first = Event()

    def probe(path):
        if path == "slow":
            first_started.set()
            assert release_first.wait(5)
            return tmp_path / "old"
        if path == "missing":
            raise GitUnavailableError("missing")
        return tmp_path / "git"

    monkeypatch.setattr(scripts, "resolve_git", probe)
    parent = QWidget()
    tab = ScriptsSettingsTab(parent)
    qtbot.addWidget(tab)
    qtbot.waitUntil(lambda: not tab._git_jobs)
    tab._probe_git("slow")
    qtbot.waitUntil(first_started.is_set)
    tab._probe_git("missing")
    qtbot.waitUntil(lambda: "unavailable" in tab.card_git.contentLabel.text())
    release_first.set()
    qtbot.waitUntil(lambda: not tab._git_jobs)
    assert "unavailable" in tab.card_git.contentLabel.text()


def test_git_probe_finishes_after_settings_are_destroyed(qtbot, monkeypatch, tmp_path):
    from threading import Event

    from PySide6.QtCore import QThreadPool

    from snappy.view.settings import scripts

    started = Event()
    release = Event()

    def probe(path):
        started.set()
        assert release.wait(5)
        return tmp_path / "git"

    monkeypatch.setattr(scripts, "resolve_git", probe)
    parent = QWidget()
    tab = ScriptsSettingsTab(parent)
    qtbot.addWidget(parent)
    qtbot.waitUntil(started.is_set)
    tab.deleteLater()
    qtbot.waitUntil(lambda: not __import__("shiboken6").isValid(tab))
    release.set()
    assert QThreadPool.globalInstance().waitForDone(5000)
    qtbot.wait(20)
