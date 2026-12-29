from pathlib import Path

import pytest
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

from snappy.core.snap import RetainedOriginal, SnapshotSortKey
from snappy.view.catalogue.catalogue import SnapshotCatalogueWidget
from snappy.view.catalogue.dialogs import (
    RetainedOriginalsDialog,
    UnreadableSnapshotsDialog,
)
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
    retained_requested = []
    view.signal_retained_originals_requested.connect(lambda: retained_requested.append(True))
    options_menu = view._SnapshotCatalogueWidget__get_catalogue_options_menu()
    retained_action = next(
        action for action in options_menu.actions() if action.text() == "Retained original copies"
    )
    retained_action.trigger()
    assert retained_requested == [True]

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


def test_retained_originals_dialog_selects_paths_and_emits_manual_actions(qtbot, tmp_path):
    from dataclasses import replace

    record = RetainedOriginal(
        record_id="retained-1",
        snapshot_id="snapshot-1",
        operation_id="operation-1",
        operation="restore_ad",
        original_path=tmp_path / "game",
        retained_path=tmp_path / "game_bck_ABC123",
        device=1,
        inode=2,
        owner="client-1",
        entry_type="directory",
        created_at="2026-12-27T10:00:00+00:00",
    )
    dialog = RetainedOriginalsDialog((record,), None)
    qtbot.addWidget(dialog)
    opened = []
    deleted = []
    forgotten = []
    refreshed = []
    dialog.signal_open_requested.connect(opened.append)
    dialog.signal_delete_requested.connect(deleted.append)
    dialog.signal_forget_requested.connect(forgotten.append)
    dialog.signal_refresh_requested.connect(lambda: refreshed.append(True))

    assert dialog.table.rowCount() == 1
    assert dialog.table.item(0, 0).text() == record.snapshot_id
    assert dialog.table.item(0, 1).text() == "Restore Ad"
    assert dialog.table.item(0, 2).text() == "Available"
    assert dialog.table.item(0, 3).text() == str(record.original_path)
    assert dialog.table.item(0, 4).text() == str(record.retained_path)
    assert not dialog.delete_button.isEnabled()

    dialog.table.selectRow(0)
    assert dialog.open_button.isEnabled()
    dialog.open_button.click()
    dialog.delete_button.click()

    assert opened == [record]
    assert deleted == [record]
    stale = replace(record, status="identity_changed")
    dialog.set_records((stale,))
    dialog.table.selectRow(0)
    assert not dialog.open_button.isEnabled()
    assert not dialog.delete_button.isEnabled()
    assert dialog.forget_button.isEnabled()
    dialog.forget_button.click()
    dialog.refresh_button.click()
    assert forgotten == [stale]
    assert refreshed == [True]

    dialog.set_records(())
    assert dialog.table.rowCount() == 0
    assert not dialog.empty_label.isHidden()
    assert not dialog.delete_button.isEnabled()
    assert not dialog.forget_button.isEnabled()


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
