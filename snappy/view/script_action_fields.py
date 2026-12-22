"""Sectioned action controls for the script wizard."""

from pylizlib.qtfw.ui.forms import FormDialog, field
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CheckBox,
    ComboBox,
    FluentIcon,
    LineEdit,
    ListWidget,
    PushButton,
    SearchLineEdit,
    SimpleCardWidget,
    StrongBodyLabel,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.view.script_trigger_wizard import TriggerChoiceCard


class ActionSection(SimpleCardWidget):
    """A heading and vertically stacked fields."""

    def __init__(self, title, parent):
        super().__init__(parent)
        self.fields = QVBoxLayout(self)
        self.fields.setContentsMargins(14, 12, 14, 12)
        self.fields.setSpacing(8)
        self.fields.addWidget(StrongBodyLabel(title, self))


class ActionChoices(QWidget):
    """A mutually exclusive row of Fluent wizard cards."""

    changed = Signal()

    def __init__(self, options, parent):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.group = QButtonGroup(self)
        self.values = []
        for index, (value, icon, title) in enumerate(options):
            self.values.append(value)
            card = TriggerChoiceCard(icon, tr(title), "", self)
            card.title.setWordWrap(True)
            card.description.hide()
            card.setMinimumHeight(56)
            self.group.addButton(card.radio, index)
            card.radio.toggled.connect(card.set_selected)
            layout.addWidget(card, 1)
        self.group.button(0).setChecked(True)
        self.group.idToggled.connect(lambda _, checked: self.changed.emit() if checked else None)

    @property
    def value(self):
        return self.values[self.group.checkedId()]


class ActionReference(QWidget):
    """Pick a named catalogue, snapshot or folder while retaining its stable key."""

    changed = Signal()

    def __init__(self, prompt, parent):
        super().__init__(parent)
        self.button = PushButton(prompt, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        self.prompt = prompt
        self.options = {}
        self.value = ""
        self.button.clicked.connect(self._choose)

    @property
    def label(self):
        return self.options.get(self.value, self.prompt)

    def set_options(self, options):
        self.options = dict(options)
        if self.value not in self.options:
            self.value = ""
        self.button.setEnabled(bool(self.options))
        self.button.setText(self.options.get(self.value, self.prompt))
        self.button.setToolTip(
            self.options.get(self.value, "") if self.options else tr("No available items.")
        )

    def _choose(self):
        dialog = FormDialog(self.prompt, self.window(), translate=tr)
        dialog.yesButton.setText(tr("Select"))
        dialog.yesButton.setEnabled(False)
        search = SearchLineEdit(dialog)
        search.setPlaceholderText(tr("Search"))
        entries = ListWidget(dialog)
        entries.setMinimumHeight(220)
        for key, label in sorted(self.options.items(), key=lambda item: item[1].casefold()):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(label)
            entries.addItem(item)
            if key == self.value:
                entries.setCurrentItem(item)

        def filter_entries(query):
            for index in range(entries.count()):
                item = entries.item(index)
                item.setHidden(query.casefold() not in item.text().casefold())
            current = entries.currentItem()
            if current is not None and current.isHidden():
                entries.setCurrentItem(None)

        search.textChanged.connect(filter_entries)
        entries.currentItemChanged.connect(
            lambda item, _: dialog.yesButton.setEnabled(item is not None)
        )
        entries.itemDoubleClicked.connect(lambda _: dialog.accept())
        dialog.yesButton.setEnabled(entries.currentItem() is not None)
        form = dialog.form()
        form.addRow(search)
        form.addRow(entries)
        if dialog.exec() and (item := entries.currentItem()) is not None:
            self.value = item.data(Qt.ItemDataRole.UserRole)
            self.button.setText(item.text())
            self.button.setToolTip(item.text())
            self.changed.emit()


class SnapshotReferences(QWidget):
    """Limit snapshot choices to the selected catalogue."""

    changed = Signal()

    def __init__(self, catalogues, parent):
        super().__init__(parent)
        self.catalogues = {item.id: item for item in catalogues}
        self.snapshots = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.catalogue = ActionReference(tr("Choose a catalogue"), self)
        self.snapshot = ActionReference(tr("Choose a snapshot"), self)
        self.catalogue.set_options((item.id, item.name) for item in catalogues)
        self.catalogue.changed.connect(self._refresh_snapshots)
        self.snapshot.changed.connect(self.changed)
        field(layout, tr("Catalogue"), self.catalogue)
        field(layout, tr("Snapshot"), self.snapshot)
        self._refresh_snapshots()

    def _refresh_snapshots(self):
        catalogue = self.catalogues.get(self.catalogue.value)
        self.snapshots = {item.id: item for item in catalogue.snapshots} if catalogue else {}
        self.snapshot.set_options((item.id, item.name) for item in self.snapshots.values())
        self.changed.emit()

    def require_selection(self):
        if not self.catalogue.value or not self.snapshot.value:
            raise ValueError(tr("Choose both a catalogue and a snapshot for the action."))


class ActionFileTarget(ActionSection):
    """Configure either a local path or a named snapshot association."""

    def __init__(self, catalogues, parent):
        super().__init__(tr("Target file"), parent)
        self.location = ActionChoices(
            (
                (d.FileLocation.LOCAL, FluentIcon.DOCUMENT, "Local file"),
                (d.FileLocation.WORKING_DIRECTORY, FluentIcon.FOLDER, "Working directory"),
                (d.FileLocation.SNAPSHOT_FOLDER, FluentIcon.LIBRARY, "Snapshot folder"),
            ),
            self,
        )
        field(self.fields, tr("Location"), self.location)
        self.associations = QWidget(self)
        layout = QVBoxLayout(self.associations)
        layout.setContentsMargins(0, 0, 0, 0)
        self.source = ActionChoices(
            (
                (d.AssociationSource.CONFIGURED_SNAPSHOT, FluentIcon.LIBRARY, "Specific snapshot"),
                (
                    d.AssociationSource.EVENT_SNAPSHOT,
                    FluentIcon.HISTORY,
                    "Snapshot from the trigger",
                ),
                (d.AssociationSource.INSTALLATION, FluentIcon.DOWNLOAD, "Installed snapshot"),
            ),
            self.associations,
        )
        field(layout, tr("Association source"), self.source)
        self.references = SnapshotReferences(catalogues, self.associations)
        layout.addWidget(self.references)
        self.folder = ActionReference(tr("Choose an associated folder"), self.associations)
        field(layout, tr("Associated folder"), self.folder)
        self.fields.addWidget(self.associations)
        self.path = LineEdit(self)
        row = QWidget(self)
        self.path_row = QHBoxLayout(row)
        self.path_row.setContentsMargins(0, 0, 0, 0)
        self.path_row.addWidget(self.path, 1)
        field(self.fields, tr("File path"), row)
        self.browse = PushButton(tr("Choose file"), self, FluentIcon.DOCUMENT)
        self.browse.clicked.connect(self._browse)
        self.fields.addWidget(self.browse)
        self.location.changed.connect(self._refresh)
        self.source.changed.connect(self._refresh)
        self.references.changed.connect(self._refresh)
        self._refresh()

    def _refresh(self):
        local = self.location.value is d.FileLocation.LOCAL
        self.associations.setVisible(self.location.value is d.FileLocation.SNAPSHOT_FOLDER)
        self.browse.setVisible(local)
        self.path.setPlaceholderText(
            tr("Full file path") if local else tr("Path relative to the selected folder")
        )
        configured = self.source.value is d.AssociationSource.CONFIGURED_SNAPSHOT
        self.references.setVisible(configured)
        if configured:
            snapshot = self.references.snapshots.get(self.references.snapshot.value)
            folders = snapshot.folders if snapshot else ()
        else:
            folders = tuple(
                (identity, f"{path} · {snapshot.name}")
                for catalogue in self.references.catalogues.values()
                for snapshot in catalogue.snapshots
                for identity, path in snapshot.folders
            )
        self.folder.set_options(folders)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Target file"), self.path.text())
        if path:
            self.path.setText(path)

    def value(self):
        location = self.location.value
        path = self.path.text().strip()
        if location is not d.FileLocation.SNAPSHOT_FOLDER:
            return d.FileTarget(location, path)
        source = self.source.value
        configured = source is d.AssociationSource.CONFIGURED_SNAPSHOT
        if configured:
            self.references.require_selection()
        if not self.folder.value:
            raise ValueError(tr("Choose the snapshot folder that contains the file."))
        return d.FileTarget(
            location,
            path,
            source,
            catalogue_id=self.references.catalogue.value if configured else "",
            snapshot_id=self.references.snapshot.value if configured else "",
            folder_id=self.folder.value,
        )


class ZipExtractionFields(ActionSection):
    """Shared ZIP configuration for the creation and edit wizards."""

    def __init__(self, parent):
        super().__init__(tr("ZIP extraction"), parent)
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

    def parameters(self, *, linked_archive=False):
        destination = self.destination.currentData()
        return dict(
            archive="" if linked_archive else self.archive.text().strip(),
            destination=destination,
            custom_directory=self.custom_directory.text().strip()
            if destination is d.ZipDestination.CUSTOM
            else "",
            replace_contents=self.replace_contents.isChecked(),
        )
