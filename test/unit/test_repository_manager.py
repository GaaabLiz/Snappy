from datetime import UTC, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from snappy.domain.script_definitions import Repository
from snappy.model.script_management.repository_checkout import CheckoutList, CreatedCheckout
from snappy.model.script_management.repository_content import RepositoryContent
from snappy.view.repository_manager import RepositoryInputDialog, RepositoryManagerDialog


def test_repository_form_validates_required_fields(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = RepositoryInputDialog(parent, clone=False)
    assert not dialog.validate()
    dialog.name.setText("Shared")
    assert dialog.validate()
    clone = RepositoryInputDialog(parent, clone=True)
    assert not clone.validate()
    clone.remote.setText("/tmp/example")
    assert clone.validate()


def test_repository_manager_selects_and_disables_actions_when_busy(qtbot, tmp_path):
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = RepositoryManagerDialog(parent)
    now = datetime.now(UTC)
    content = RepositoryContent(Repository("Example", now, now), (), (), (), ())
    entry = CreatedCheckout("a" * 32, tmp_path, content)
    dialog.show_checkouts(CheckoutList((entry,), ()))
    assert not dialog.sync_button.isEnabled()
    assert not dialog.remove_button.isEnabled()
    dialog.list.setCurrentRow(0)
    assert dialog.sync_button.isEnabled()
    assert dialog.remove_button.isEnabled()
    assert "Scripts: 0" in dialog.details.text()
    dialog.set_busy(True)
    assert not dialog.sync_button.isEnabled()
    assert not dialog.remove_button.isEnabled()
    assert not dialog.validate()
    dialog.set_busy(False)
    assert dialog.sync_button.isEnabled()
    events = []
    dialog.sync_requested.connect(events.append)
    dialog.sync_button.click()
    assert events == [entry.identity]


def test_repository_columns_and_conflict_banner(qtbot, tmp_path, monkeypatch):
    from snappy.application.app import app_settings
    from snappy.model.script_management.repository_operations import CheckoutStatus

    hidden = ["description"]
    monkeypatch.setattr(app_settings, "get", lambda _item: hidden.copy())
    monkeypatch.setattr(
        app_settings, "set", lambda _item, value: hidden.__setitem__(slice(None), value)
    )

    parent = QWidget()
    qtbot.addWidget(parent)
    window = RepositoryManagerDialog(parent)
    qtbot.addWidget(window)
    now = datetime.now(UTC)
    content = RepositoryContent(Repository("Example", now, now), (), (), (), ())
    entry = CreatedCheckout("a" * 32, tmp_path, content)
    status = CheckoutStatus(content, True, "main", True, (), (2, 3, 4), (0, 1))
    window.show_checkouts(CheckoutList((entry,), ()), {entry.identity: status})
    assert window.table.item(0, 6).text() == "2"
    assert window.table.item(0, 8).text() == "3"
    assert window.table.item(0, 10).text() == "4"
    assert window.table.isColumnHidden(1)
    window.show()
    actions = {action.data(): action for action in window.columns_menu.actions()}
    assert list(actions) == [key for key, _ in window.COLUMNS]
    qtbot.mouseClick(window.columns_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(window.columns_menu.isVisible)
    assert actions["remote_variables"].isChecked()
    actions["remote_variables"].trigger()
    window.columns_menu.close()
    assert window.table.isColumnHidden(6)
    actions["repository"].trigger()
    assert window.table.isColumnHidden(0)
    reopened = RepositoryManagerDialog(parent)
    qtbot.addWidget(reopened)
    assert reopened.table.isColumnHidden(6)
    assert reopened.table.isColumnHidden(0)
    window.select_checkout(entry.identity)
    window.show_conflict(entry.identity, "Example")
    assert not window.conflict_banner.isHidden()
    assert "Example" in window.conflict_banner.text()
    assert not window.sync_button.isEnabled()


def test_repository_details_filter_and_report_missing_dependencies(qtbot, tmp_path):
    from snappy.model.script_management.repository_content import MissingReference
    from snappy.view.repository_manager import RepositoryDetailsDialog
    from test.unit.test_script_definitions import CMD, REPO, SCRIPT

    parent = QWidget()
    qtbot.addWidget(parent)
    content = RepositoryContent(
        REPO, (), (CMD,), (SCRIPT,), (MissingReference(SCRIPT.id, "command", "missing"),)
    )
    dialog = RepositoryDetailsDialog(parent, CreatedCheckout("a" * 32, tmp_path, content))
    assert dialog.resources.count() == 2
    dialog.filter.setCurrentIndex(dialog.filter.findData("scripts"))
    assert dialog.resources.count() == 1
    assert "Missing dependencies: 1" in dialog.resources.item(0).text()
    dialog.filter.setCurrentIndex(dialog.filter.findData("commands"))
    assert dialog.resources.count() == 1
    assert CMD.name in dialog.resources.item(0).text()
