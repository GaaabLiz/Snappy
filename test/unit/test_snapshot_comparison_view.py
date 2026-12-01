from pathlib import Path

from pylizlib.core.os.snap import (
    SnapshotAssociationComparison,
    SnapshotComparedFile,
    SnapshotComparisonReport,
    SnapshotDiffStatus,
    SnapshotModifiedFile,
)
from qfluentwidgets import PlainTextEdit, TableWidget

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
                removed=(SnapshotComparedFile("removed.txt", 10),),
            ),
            SnapshotAssociationComparison("second", Path("/missing"), error="Folder unavailable"),
        ),
    )
    from PySide6.QtWidgets import QStackedWidget, QWidget

    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = SnapshotComparisonDialog(report, parent)
    qtbot.addWidget(dialog)
    tabs = dialog.findChild(QStackedWidget)
    assert tabs.count() == 3
    assert tabs.widget(0).findChild(TableWidget).item(0, 1).text() == "added.txt"
    assert tabs.widget(2).findChild(TableWidget).item(0, 1).text() == "removed.txt"
    modified = tabs.widget(1)
    table = modified.findChild(TableWidget)
    preview = modified.findChild(PlainTextEdit)
    table.setCurrentCell(0, 1)
    assert preview.toPlainText() == text
    table.setCurrentCell(1, 1)
    assert preview.toPlainText() == tr("Text preview unavailable for this file.")
    assert any(
        "Folder unavailable" in field.toPlainText() for field in dialog.findChildren(PlainTextEdit)
    )
