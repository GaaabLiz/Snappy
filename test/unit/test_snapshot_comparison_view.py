from pathlib import Path

from pylizlib.core.os.snap import (
    SnapshotAssociationComparison,
    SnapshotComparedFile,
    SnapshotComparisonReport,
    SnapshotDiffStatus,
    SnapshotModifiedFile,
)
from PySide6.QtCore import Qt
from qfluentwidgets import BodyLabel, PlainTextEdit, SegmentedWidget, TableWidget

from snappy.application.i18n import tr
from snappy.view.snapshot_comparison import SnapshotComparisonDialog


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
    from PySide6.QtWidgets import QStackedWidget, QWidget

    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = SnapshotComparisonDialog(report, parent)
    qtbot.addWidget(dialog)
    dialog.show()
    tabs = dialog.findChild(SegmentedWidget)
    pages = dialog.findChild(QStackedWidget)
    assert pages.count() == 3
    assert pages.currentWidget().findChild(TableWidget).item(0, 1).text() == "added.txt"
    assert any("/local/folder" in label.text() for label in dialog.findChildren(BodyLabel))
    qtbot.mouseClick(tabs.widget("removed"), Qt.MouseButton.LeftButton)
    assert pages.currentWidget() is pages.widget(2)
    removed = pages.currentWidget().findChild(TableWidget)
    assert removed.isVisible()
    assert removed.rowCount() == 53
    assert removed.item(52, 1).text() == "removed-52.txt"

    qtbot.mouseClick(tabs.widget("modified"), Qt.MouseButton.LeftButton)
    assert pages.currentWidget() is pages.widget(1)
    modified = pages.currentWidget()
    table = modified.findChild(TableWidget)
    preview = modified.findChild(PlainTextEdit)
    table.setCurrentCell(0, 1)
    assert preview.toPlainText() == text
    table.setCurrentCell(1, 1)
    assert preview.toPlainText() == tr("Text preview unavailable for this file.")
    assert any(
        "Folder unavailable" in field.toPlainText() for field in dialog.findChildren(PlainTextEdit)
    )
