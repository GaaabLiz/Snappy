"""Sectioned controls for the node inspector."""

from typing import TypedDict

from pylizlib.qtfw.ui.forms import field
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CheckBox,
    ComboBox,
    FluentIcon,
    LineEdit,
    PushButton,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.view.script_inspector_section import ScriptInspectorSection


class ZipParameters(TypedDict):
    archive: str
    destination: d.ZipDestination
    custom_directory: str
    replace_contents: bool


class ZipExtractionFields(ScriptInspectorSection):
    """Configure the source and destination of ZIP extraction."""

    def __init__(self, parent):
        super().__init__(parent, tr("ZIP extraction"), FluentIcon.FOLDER, expanded=True)
        self.archive = LineEdit(self)
        self.archive_row = self._path_field(tr("ZIP file"), self.archive, self._choose_archive)
        self.destination = ComboBox(self)
        self.destination.addItem(
            tr("Working directory"), userData=d.ZipDestination.WORKING_DIRECTORY
        )
        self.destination.addItem(tr("Custom folder"), userData=d.ZipDestination.CUSTOM)
        field(self.fields, tr("Extract to"), self.destination)
        self.custom_directory = LineEdit(self)
        self.custom_field = QWidget(self)
        custom_layout = QVBoxLayout(self.custom_field)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        self._path_field(
            tr("Destination folder"), self.custom_directory, self._choose_directory, custom_layout
        )
        self.fields.addWidget(self.custom_field)
        self.replace_contents = CheckBox(tr("Replace contents"), self)
        self.replace_contents.setToolTip(
            tr("Replace files and entire folders that have the same name as entries in the ZIP.")
        )
        self.fields.addWidget(self.replace_contents)
        self.destination.currentIndexChanged.connect(self._refresh_destination)
        self._refresh_destination()

    def _path_field(self, label, editor, browse, layout=None):
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(editor, 1)
        button = PushButton(tr("Browse…"), row)
        button.clicked.connect(browse)
        row_layout.addWidget(button)
        field(self.fields if layout is None else layout, label, row)
        return row_layout

    def _choose_archive(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("ZIP file"), self.archive.text(), "ZIP (*.zip)"
        )
        if path:
            self.archive.setText(path)

    def _choose_directory(self):
        path = QFileDialog.getExistingDirectory(
            self, tr("Destination folder"), self.custom_directory.text()
        )
        if path:
            self.custom_directory.setText(path)

    def _refresh_destination(self):
        self.custom_field.setVisible(self.destination.currentData() is d.ZipDestination.CUSTOM)

    def load(self, node):
        self.archive.setText(node.archive)
        self.destination.setCurrentIndex(self.destination.findData(node.destination))
        self.custom_directory.setText(node.custom_directory)
        self.replace_contents.setChecked(node.replace_contents)

    def parameters(self, *, linked_archive: bool = False) -> ZipParameters:
        destination = self.destination.currentData()
        if not isinstance(destination, d.ZipDestination):
            destination = d.ZipDestination.WORKING_DIRECTORY
        return dict(
            archive="" if linked_archive else self.archive.text().strip(),
            destination=destination,
            custom_directory=self.custom_directory.text().strip()
            if destination is d.ZipDestination.CUSTOM
            else "",
            replace_contents=self.replace_contents.isChecked(),
        )
