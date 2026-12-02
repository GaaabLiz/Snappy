from pathlib import Path

from pylizlib.core.os.snap import (
    SnapshotAssociationComparison,
    SnapshotComparedFile,
    SnapshotComparisonReport,
    SnapshotDiffStatus,
    SnapshotModifiedFile,
)
from PySide6.QtCore import Qt
from qfluentwidgets import BodyLabel, PlainTextEdit, PrimaryPushButton, PushButton, SegmentedWidget

from snappy.application.i18n import tr
from snappy.view.snapshot_comparison import SnapshotComparisonDialog
from snappy.view.util.table import SnappyTableWidget


def test_comparison_dialog_displays_changes_and_prepared_diffs(qtbot):
    text = "--- snapshot\n+++ local\n-old\n+new\n"
    report = SnapshotComparisonReport(
        "snapshot",
        "Example",
        (
            SnapshotAssociationComparison(
                "first",
                Path("/local/folder"),
                added=(SnapshotComparedFile("added.txt", 5),),
                modified=(
                    SnapshotModifiedFile("changed.txt", 3, 3, SnapshotDiffStatus.TEXT, text),
                    SnapshotModifiedFile("binary.dat", 20, 30, SnapshotDiffStatus.BINARY),
                ),
                removed=tuple(SnapshotComparedFile(f"removed-{i}.txt", 10) for i in range(53)),
            ),
            SnapshotAssociationComparison("second", Path("/missing"), error="Folder unavailable"),
        ),
    )
    from PySide6.QtWidgets import QDialog, QHeaderView, QStackedWidget, QWidget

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
        label.text() for label in dialog.findChildren(BodyLabel) if "/local/folder" in label.text()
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
    preview = modified.findChild(PlainTextEdit)
    table.setCurrentCell(0, 1)
    assert preview.toPlainText() == text
    table.setCurrentCell(1, 1)
    assert preview.toPlainText() == tr("Text preview unavailable for this file.")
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
