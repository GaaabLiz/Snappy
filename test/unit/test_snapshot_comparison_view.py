from pathlib import Path
from types import SimpleNamespace

from pylizlib.core.os.snap import (
    SnapshotAssociationComparison,
    SnapshotComparedFile,
    SnapshotComparisonReport,
    SnapshotDiffStatus,
    SnapshotModifiedFile,
)
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHeaderView, QStackedWidget, QWidget
from qfluentwidgets import BodyLabel, PlainTextEdit, PrimaryPushButton, PushButton, SegmentedWidget

from snappy.application.i18n import tr
from snappy.view.catalogue_snapshot_comparison import SnapshotComparisonDialog
from snappy.view.catalogue_snapshot_file_diff import SnapshotFileDiffWindow
from snappy.view.common.table import SnappyTableWidget


def test_comparison_dialog_displays_changes_and_opens_selected_file(qtbot):
    report = SnapshotComparisonReport(
        "snapshot",
        "Example",
        (
            SnapshotAssociationComparison(
                "first",
                Path("/local/folder"),
                added=(SnapshotComparedFile("added.txt", 5),),
                modified=(
                    SnapshotModifiedFile("changed.txt", 3, 3, SnapshotDiffStatus.TEXT),
                    SnapshotModifiedFile("binary.dat", 20, 30, SnapshotDiffStatus.BINARY),
                ),
                removed=tuple(SnapshotComparedFile(f"removed-{i}.txt", 10) for i in range(53)),
            ),
            SnapshotAssociationComparison("second", Path("/missing"), error="Folder unavailable"),
        ),
    )
    parent = QWidget()
    qtbot.addWidget(parent)
    snapshot_path = Path("/catalogue/snapshot")
    dialog = SnapshotComparisonDialog(report, parent, snapshot_path=snapshot_path)
    qtbot.addWidget(dialog)
    dialog.show()
    tabs = dialog.findChild(SegmentedWidget)
    pages = dialog.findChild(QStackedWidget)
    assert pages.count() == 3
    assert pages.currentWidget().findChild(SnappyTableWidget).item(0, 1).text() == "added.txt"
    summary = next(
        label.text()
        for label in dialog.findChildren(BodyLabel)
        if str(Path("/local/folder")) in label.text()
    )
    assert tr("{path} (local path)", path=Path("/local/folder")) in summary
    assert tr("{path} (snapshot path)", path=snapshot_path) in summary
    qtbot.mouseClick(tabs.widget("removed"), Qt.MouseButton.LeftButton)
    assert pages.currentWidget() is pages.widget(2)
    removed = pages.currentWidget().findChild(SnappyTableWidget)
    assert removed.isVisible()
    assert removed.rowCount() == 53
    assert removed.property("isBorderVisible")
    assert removed.horizontalHeader().sectionsMovable()
    assert removed.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive
    removed.horizontalHeader().moveSection(0, 2)
    assert removed.horizontalHeader().visualIndex(0) == 2
    assert removed.item(52, 1).text() == "removed-52.txt"

    qtbot.mouseClick(tabs.widget("modified"), Qt.MouseButton.LeftButton)
    assert pages.currentWidget() is pages.widget(1)
    modified = pages.currentWidget()
    table = modified.findChild(SnappyTableWidget)
    assert modified.findChild(PlainTextEdit) is None
    assert not dialog.details_button.isEnabled()
    with qtbot.waitSignal(dialog.file_diff_requested) as click:
        table.setCurrentCell(0, 1)
        assert dialog.details_button.isEnabled()
        qtbot.mouseClick(dialog.details_button, Qt.MouseButton.LeftButton)
    assert click.args == ["first", report.associations[0].modified[0]]

    position = table.visualItemRect(table.item(1, 1)).center()
    qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=position)
    with qtbot.waitSignal(dialog.file_diff_requested) as double_click:
        qtbot.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=position)
    assert double_click.args == ["first", report.associations[0].modified[1]]
    qtbot.mouseClick(tabs.widget("added"), Qt.MouseButton.LeftButton)
    assert not dialog.details_button.isEnabled()
    qtbot.mouseClick(tabs.widget("modified"), Qt.MouseButton.LeftButton)
    assert dialog.details_button.isEnabled()
    table.clearSelection()
    assert not dialog.details_button.isEnabled()
    assert any(
        "Folder unavailable" in field.toPlainText() for field in dialog.findChildren(PlainTextEdit)
    )

    update = dialog.findChild(PrimaryPushButton)
    assert update.text() == tr("Update with local")
    qtbot.mouseClick(update, Qt.MouseButton.LeftButton)
    assert dialog.result() == QDialog.DialogCode.Accepted

    dialog.show()
    close = next(
        button for button in dialog.findChildren(PushButton) if button.text() == tr("Close")
    )
    qtbot.mouseClick(close, Qt.MouseButton.LeftButton)
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_file_diff_shows_read_only_aligned_versions(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = SnapshotFileDiffWindow(
        "file.txt",
        [("context", False), ("old", True), (None, True), ("end", False)],
        [("context", False), ("new", True), ("added", True), ("end", False)],
        parent,
    )
    qtbot.addWidget(dialog)
    dialog.show()

    editors = {editor.accessibleName(): editor for editor in dialog.findChildren(PlainTextEdit)}
    archived = editors[tr("Snapshot version")]
    local = editors[tr("Local version")]
    assert archived.toPlainText().splitlines() == ["   1  context", "   2  old", "", "   3  end"]
    assert local.toPlainText().splitlines() == [
        "   1  context",
        "   2  new",
        "   3  added",
        "   4  end",
    ]
    assert archived.isReadOnly() and local.isReadOnly()
    assert [selection.cursor.blockNumber() for selection in archived.extraSelections()] == [1]
    assert [selection.cursor.blockNumber() for selection in local.extraSelections()] == [1, 2]


def test_non_text_comparison_shows_reason_without_opening_editor(qtbot, monkeypatch):
    from snappy.view import catalogue_snapshot_comparison as snapshot_comparison

    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = SnapshotComparisonDialog(
        SnapshotComparisonReport("snapshot", "Example", ()),
        parent,
        snapshot_path=Path("/catalogue/snapshot"),
    )
    qtbot.addWidget(dialog)
    dialog.show()
    messages = []
    monkeypatch.setattr(
        snapshot_comparison.MessageBox,
        "exec",
        lambda message: messages.append(message.contentLabel.text()),
    )

    for status in (SnapshotDiffStatus.BINARY, SnapshotDiffStatus.ENCODING_ONLY):
        dialog.show_file_diff(SimpleNamespace(status=status))

    assert messages == [
        tr("Viewing differences in binary files is not supported."),
        tr("The decoded text is the same. Only encoding or line endings differ."),
    ]
