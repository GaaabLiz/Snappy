"""Dialog for selecting a local or mounted remote snapshot catalogue."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QVBoxLayout,
)
from qfluentwidgets import BodyLabel, ComboBox, LineEdit, PrimaryPushButton, PushButton

from snappy.application.i18n import tr


class CatalogueStorageDialog(QDialog):
    """Collect a catalogue folder and whether it is mounted from a network share."""

    def __init__(self, path: str, remote: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Catalogue storage"))
        self.setMinimumWidth(560)

        self.storage_type = ComboBox(self)
        self.storage_type.addItem(tr("Local folder"), userData=False)
        self.storage_type.addItem(tr("Network share"), userData=True)
        self.storage_type.setCurrentIndex(1 if remote else 0)

        self.path_edit = LineEdit(self)
        self.path_edit.setText(path)
        self.path_edit.setPlaceholderText(tr("Choose a catalogue folder"))
        self.browse_button = PushButton(tr("Browse…"), self)
        path_row = QHBoxLayout()
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(self.browse_button)

        self.description = BodyLabel(self)
        self.description.setWordWrap(True)
        self.description.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        form = QFormLayout()
        form.addRow(tr("Storage type"), self.storage_type)
        form.addRow(tr("Catalogue folder"), path_row)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = PushButton(tr("Cancel"), self)
        accept = PrimaryPushButton(tr("Use catalogue"), self)
        buttons.addWidget(cancel)
        buttons.addWidget(accept)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.description)
        layout.addLayout(buttons)

        self.browse_button.clicked.connect(self._browse)
        self.storage_type.currentIndexChanged.connect(self._update_description)
        accept.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        self._update_description()

    @property
    def is_remote(self) -> bool:
        return bool(self.storage_type.currentData())

    @property
    def catalogue_path(self) -> str:
        return self.path_edit.text().strip()

    def _browse(self):
        directory = QFileDialog.getExistingDirectory(
            self,
            tr("Select the catalogue folder"),
            self.catalogue_path or str(Path.home()),
        )
        if directory:
            self.path_edit.setText(directory)

    def _update_description(self):
        if self.is_remote:
            self.description.setText(
                tr(
                    "Select an existing, mounted network share. Snappy checks this account's "
                    "create, modify, rename and delete access, then verifies both catalogue locks."
                )
            )
        else:
            self.description.setText(tr("Select a local folder for the snapshot catalogue."))
