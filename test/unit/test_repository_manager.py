from datetime import UTC, datetime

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
    assert not dialog.fetch.isEnabled()
    assert not dialog.remove_button.isEnabled()
    dialog.list.setCurrentRow(0)
    assert dialog.fetch.isEnabled()
    assert dialog.remove_button.isEnabled()
    assert "Scripts: 0" in dialog.details.text()
    dialog.set_busy(True)
    assert not dialog.fetch.isEnabled()
    assert not dialog.remove_button.isEnabled()
    assert not dialog.validate()
    dialog.set_busy(False)
    assert dialog.fetch.isEnabled()
    events = []
    dialog.operation_requested.connect(lambda *args: events.append(args))
    dialog.fetch.click()
    assert events == [("fetch", entry.identity)]


def test_commit_dialog_requires_selection_and_excludes_staged_files(qtbot):
    from PySide6.QtCore import Qt

    from snappy.model.script_management.repository_operations import ChangedFile
    from snappy.view.repository_manager import RepositoryCommitDialog

    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = RepositoryCommitDialog(
        parent,
        (
            ChangedFile("repo.json", False),
            ChangedFile("staged.json", True, True),
            ChangedFile("complete.json", True),
        ),
    )
    assert not dialog.files.item(1).flags() & Qt.ItemFlag.ItemIsEnabled
    assert dialog.files.item(2).flags() & Qt.ItemFlag.ItemIsEnabled
    assert not dialog.validate()
    dialog.files.item(0).setCheckState(Qt.CheckState.Checked)
    assert not dialog.validate()
    dialog.message.setText("Update repository")
    assert dialog.validate()
    assert dialog.selected_paths() == ("repo.json",)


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
