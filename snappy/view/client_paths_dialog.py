"""Per-snapshot mapping from shared associations to folders on this computer."""

from pathlib import Path

from pylizlib.core.os.snap import Snapshot
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import BodyLabel, LineEdit, PrimaryPushButton, PushButton

from snappy.application.i18n import tr
from snappy.view.common.dialogs import show_message


class ClientPathsDialog(QDialog):
    """Edit a complete folder-ID mapping for one shared snapshot."""

    def __init__(self, snapshot: Snapshot, existing: dict[str, Path], parent=None):
        super().__init__(parent)
        self.snapshot = snapshot
        self.setWindowTitle(tr("Map folders on this computer"))
        self.setMinimumWidth(680)
        self._edits: dict[str, LineEdit] = {}

        layout = QVBoxLayout(self)
        description = BodyLabel(
            tr(
                "Choose the local destination for each folder in {name}. These paths apply only "
                "to this Snappy profile.",
                name=snapshot.name,
            ),
            self,
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        form = QFormLayout()
        for association in snapshot.directories:
            row = QWidget(self)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            edit = LineEdit(row)
            edit.setText(str(existing.get(association.folder_id, "")))
            edit.setPlaceholderText(tr("Choose a local folder"))
            browse = PushButton(tr("Browse…"), row)
            browse.clicked.connect(lambda checked=False, target=edit: self._browse(target))
            row_layout.addWidget(edit, 1)
            row_layout.addWidget(browse)
            self._edits[association.folder_id] = edit
            label = tr(
                "Folder {index} · {name}",
                index=association.index + 1,
                name=Path(association.original_path).name,
            )
            form.addRow(label, row)

        layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = PushButton(tr("Cancel"), self)
        save = PrimaryPushButton(tr("Save mappings"), self)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    @property
    def paths(self) -> dict[str, Path]:
        return {
            folder_id: Path(edit.text().strip()).expanduser()
            for folder_id, edit in self._edits.items()
        }

    def accept(self):
        values = self.paths
        if any(not str(path) or not path.is_absolute() for path in values.values()):
            show_message(
                self,
                tr("Folder mapping required"),
                tr("Choose an absolute local path for every snapshot folder."),
            )
            return
        super().accept()

    def _browse(self, edit: LineEdit):
        directory = QFileDialog.getExistingDirectory(
            self,
            tr("Choose a local folder"),
            edit.text() or str(Path.home()),
        )
        if directory:
            edit.setText(directory)
