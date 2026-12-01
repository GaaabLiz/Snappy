from pathlib import Path

import pytest
from pylizlib.core.os.snap import SnapshotSortKey
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QDialog, QWidget
from qfluentwidgets import (
    BodyLabel,
    PushButton,
    StrongBodyLabel,
    TableWidget,
    Theme,
    qconfig,
    setTheme,
)

from snappy.view.catalogue import SnapshotCatalogueWidget, UnreadableSnapshotsDialog
from snappy.view.util.confirmation import ConfirmationSection, OperationConfirmationDialog


def test_catalogue_view(qtbot, monkeypatch):
    from PySide6.QtGui import QStandardItemModel

    class DummyModel:
        def get_all_snapshots(self):
            return []

        def filter(self, *args):
            pass

        table_model = QStandardItemModel()

    view = SnapshotCatalogueWidget(DummyModel())
    qtbot.addWidget(view)

    assert view.load_warning.isHidden()
    issues = (
        (Path("/catalogue/broken"), "Invalid JSON"),
        (Path("/catalogue/missing"), "Missing JSON"),
    )
    view.set_unreadable_snapshots(issues)
    assert not view.load_warning.isHidden()

    displayed = []
    monkeypatch.setattr(UnreadableSnapshotsDialog, "exec", lambda dialog: displayed.append(dialog))
    view.load_warning.findChild(PushButton).click()
    table = displayed[0].findChild(TableWidget)
    assert table.rowCount() == 2
    assert [(table.item(row, 0).text(), table.item(row, 1).text()) for row in range(2)] == [
        (str(path), reason) for path, reason in issues
    ]
    view.set_unreadable_snapshots(())
    assert view.load_warning.isHidden()

    # Sort Type changed
    view._on_sort_type_changed(SnapshotSortKey.NAME)
    assert view._current_sort_key == SnapshotSortKey.NAME

    # Sort Direction changed
    view._on_sort_direction_changed(True)
    assert view._current_sort_reverse is True

    # Selection changed
    view.table.clearSelection()
    view._on_item_selection_changed()
    assert view.action_edit.isEnabled() is False


@pytest.mark.parametrize("theme", [Theme.LIGHT, Theme.DARK])
def test_confirmation_keeps_sections_and_paths_visible_in_a_compact_dialog(qtbot, theme):
    previous_theme = qconfig.theme
    setTheme(theme)
    try:
        parent = QWidget()
        parent.resize(640, 480)
        qtbot.addWidget(parent)
        parent.show()

        base = Path("/example")
        path = base / "Project & config <b>"
        many_paths = [path, base / ("long" * 60), *(base / f"folder {i}" for i in range(50))]

        def make_dialog(entries):
            dialog = OperationConfirmationDialog(
                [
                    ConfirmationSection("Backup", [base / "backup"], "Create an archive."),
                    ConfirmationSection("Replace folders", entries),
                ],
                "Install snapshot",
                "You are about to install the snapshot “Test & <b>”.",
                "Install",
                parent,
            )
            qtbot.addWidget(dialog)
            dialog.show()
            return dialog

        compact = make_dialog([path])
        expanded = make_dialog(many_paths)
        qtbot.waitUntil(lambda: expanded.summary.verticalScrollBar().maximum() > 0)

        assert compact.summary.height() < expanded.summary.height() <= 210
        assert compact.summary.verticalScrollBar().maximum() == 0
        assert expanded.viewLayout.itemAt(1).widget().text().endswith("“Test & <b>”.")
        assert [label.text() for label in expanded.summary.findChildren(StrongBodyLabel)] == [
            "Backup",
            "Replace folders",
        ]
        rows = [
            label
            for label in expanded.summary.findChildren(BodyLabel)
            if label.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
        ]
        assert [label.text() for label in rows] == [
            str(base / "backup"),
            *(str(entry) for entry in many_paths),
        ]
        assert all(label.textFormat() == Qt.TextFormat.PlainText for label in rows)
        expanded.summary.verticalScrollBar().setValue(
            expanded.summary.verticalScrollBar().maximum()
        )
        viewport = expanded.summary.viewport()
        assert viewport.rect().contains(rows[-1].mapTo(viewport, QPoint(0, 0)))
        assert expanded.cancelButton.isVisible()
        assert expanded.cancelButton.isDefault()
        expanded.cancelButton.click()
        assert expanded.result() == QDialog.DialogCode.Rejected
    finally:
        setTheme(previous_theme)
