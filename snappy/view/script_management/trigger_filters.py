"""Editors for automatic script catalogue and snapshot filters."""

from pylizlib.qtfw.widgets.input import MultiSelectionComboBox
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon, PushButton

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.view.script_management.cards import CardChoices, CardOption
from snappy.view.script_management.editors import field, paragraph
from snappy.view.script_management.selection import ReferenceDialog


class TriggerFilters(QWidget):
    def __init__(self, snapshots: list[tuple[str, str]], dialog: QWidget, parent: QWidget):
        super().__init__(parent)
        self.options = dict(snapshots)
        self.dialog = dialog
        self.snapshot_ids: tuple[str, ...] = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scope = CardChoices(
            (
                CardOption("current", tr("Current catalogue only"), FluentIcon.FOLDER),
                CardOption("all", tr("All catalogues"), FluentIcon.GLOBE),
            ),
            self,
            columns=2,
        )
        self.scope.select("current")
        field(layout, tr("Catalogue filter"), self.scope)
        self._scope_before_lock: str | None = None
        self.scope_note = paragraph(
            tr("The destination selected in Configuration requires the current catalogue."), self
        )
        self.scope_note.hide()
        layout.addWidget(self.scope_note)
        self.mode = CardChoices(
            (
                CardOption("any", tr("Any snapshot"), FluentIcon.LIBRARY),
                CardOption("selected", tr("Selected snapshots"), FluentIcon.CHECKBOX),
                CardOption("tags", tr("Snapshots with tags"), FluentIcon.TAG),
            ),
            self,
            columns=3,
        )
        field(layout, tr("Snapshot filter"), self.mode)

        self.snapshots = PushButton(tr("Select snapshots"), self)
        self.snapshots.clicked.connect(self._choose_snapshots)
        layout.addWidget(self.snapshots)
        self.tags = MultiSelectionComboBox(self)
        self.tags.setPlaceholderText(tr("Select tags"))
        self.tags.addItems(app_settings.get(AppSettings.config_tags))
        layout.addWidget(self.tags)
        self.mode.changed.connect(self._show_picker)
        self.mode.select("any")

    def restrict_catalogue(self, restricted: bool):
        if restricted and self._scope_before_lock is None:
            self._scope_before_lock = self.scope.value()
        if restricted:
            self.scope.select("current")
        self.scope.cards["all"].setEnabled(not restricted)
        self.scope_note.setVisible(restricted)
        if not restricted and self._scope_before_lock is not None:
            self.scope.select(self._scope_before_lock)
            self._scope_before_lock = None

    def _show_picker(self, mode: str):
        self.snapshots.setVisible(mode == "selected")
        self.tags.setVisible(mode == "tags")

    def _choose_snapshots(self):
        items = self.options.copy()
        for key in self.snapshot_ids:
            items.setdefault(key, key)
        dialog = ReferenceDialog(
            tr("Select snapshots"), items.items(), self.dialog, checked=self.snapshot_ids
        )
        if dialog.exec() and dialog.checked is not None:
            self._set_snapshots(dialog.checked)

    def _set_snapshots(self, keys: tuple[str, ...]):
        self.snapshot_ids = keys
        names = ", ".join(self.options.get(key, key) for key in keys)
        self.snapshots.setText(
            tr("{count} snapshots selected", count=len(keys)) if keys else tr("Select snapshots")
        )
        self.snapshots.setToolTip(names)

    def load(self, current_catalogue: bool, ids: tuple[str, ...], tags: tuple[str, ...]):
        self.scope.select("current" if current_catalogue else "all")
        self._set_snapshots(ids)
        if tags:
            self.tags.addItems([tag for tag in tags if self.tags.findText(tag) < 0])
            self.tags.setCheckedItems(list(tags))
        self.mode.select("tags" if tags else "selected" if ids else "any")

    def selection(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        if self.mode.value() == "selected":
            if not self.snapshot_ids:
                raise ValueError(tr("Select at least one snapshot."))
            return self.snapshot_ids, ()
        if self.mode.value() == "tags":
            tags = tuple(self.tags.get_items())
            if not tags:
                raise ValueError(tr("Select at least one tag."))
            return (), tags
        return (), ()
