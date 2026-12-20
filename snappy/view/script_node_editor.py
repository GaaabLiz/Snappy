"""Edit one trigger or action without publishing the enclosing script."""

import json
from collections.abc import Iterable
from datetime import datetime, timezone
from uuid import uuid4

from pylizlib.qtfw.ui.forms import FormDialog, ValidationMessage
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CardWidget,
    CheckBox,
    ComboBox,
    LineEdit,
    PushButton,
    SingleDirectionScrollArea,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.validation import validate_structure
from snappy.view.common.dialogs import choose_item, show_message
from snappy.view.common.script_errors import describe_script_error


class ScriptNodeForm(QWidget):
    """Configure one script node inside a dialog or a multi-step wizard.

    The form returns a definition only; validation and publication of the
    complete script remain the responsibility of its enclosing editor.
    """

    TYPES = (
        ("Manual start", d.ManualTrigger),
        ("Automatic start", d.AutomaticTrigger),
        ("Run command", d.RunCommand),
        ("Replace text", d.ReplaceText),
        ("Replace text with regex", d.ReplaceRegex),
        ("Set INI value", d.SetIni),
        ("Set JSON value", d.SetJson),
        ("Create backup", d.CreateBackup),
    )

    def __init__(
        self,
        parent: QWidget,
        commands=(),
        node: d.Node | None = None,
        *,
        catalogues=None,
        allowed_types: Iterable[type[d.Node]] | None = None,
    ):
        super().__init__(parent)
        self.node = node
        self.catalogues = dict(catalogues or {})
        requested_types = set(allowed_types) if allowed_types is not None else None
        self.available_types = tuple(
            (label, cls)
            for label, cls in self.TYPES
            if requested_types is None or cls in requested_types
        )
        if not self.available_types:
            raise ValueError("At least one node type must be available")
        self.page_indexes = {d.ManualTrigger: 0}
        self.file_fields = {}
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(0, 0, 0, 0)
        self.root_layout.setSpacing(10)
        # The longest node forms must remain readable in a small editor window.
        scroll = SingleDirectionScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.enableTransparentBackground()
        scroll.setMinimumHeight(200)
        scroll.setMaximumHeight(max(420, parent.height() - 180))
        self.scroll = scroll
        page = QWidget(scroll)
        page.setObjectName("scriptNodeFields")
        page.setStyleSheet("QWidget#scriptNodeFields { background: transparent; }")
        layout = QVBoxLayout(page)
        scroll.setWidget(page)
        self.root_layout.addWidget(scroll, 1)
        self.error = ValidationMessage(self)
        self.root_layout.addWidget(self.error)
        common = QFormLayout()
        self.kind = ComboBox(self)
        for label, cls in self.available_types:
            self.kind.addItem(tr(label), userData=cls)
        self.name = LineEdit(self)
        self.description = LineEdit(self)
        common.addRow(tr("Type"), self.kind)
        kind_label = common.labelForField(self.kind)
        if len(self.available_types) == 1:
            self.kind.hide()
            if kind_label is not None:
                kind_label.hide()
        common.addRow(tr("Name"), self.name)
        common.addRow(tr("Description"), self.description)
        layout.addLayout(common)
        self.pages = QStackedWidget(self)
        layout.addWidget(self.pages)
        self.pages.addWidget(QWidget(self))
        self.page_indexes[d.ManualTrigger] = 0
        auto, form = self._page()
        self.event_type = self._enum(form, "Event", d.EventType)
        self.catalogue = self._identity(form, "Catalogue ID (empty means all)", "catalogue")
        self.snapshot_ids = self._identity(
            form, "Snapshot IDs (comma separated)", "snapshot", multiple=True
        )
        self.tags = self._line(form, "Tags (comma separated)")
        self.page_indexes[d.AutomaticTrigger] = self.pages.addWidget(auto)
        command, form = self._page()
        self.command = ComboBox(self)
        for item in commands:
            self.command.addItem(item.name, userData=item.id)
        form.addRow(tr("Command"), self.command)
        self.page_indexes[d.RunCommand] = self.pages.addWidget(command)
        for cls in (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson):
            page, form = self._page()
            target = self._target_form(form)
            fields = {}
            for field, label in {
                d.ReplaceText: (("find", "Find"), ("replacement", "Replace with")),
                d.ReplaceRegex: (("pattern", "Pattern"), ("replacement", "Replace with")),
                d.SetIni: (("section", "Section"), ("key", "Key"), ("value", "Value")),
                d.SetJson: (("key", "Key"), ("value", "JSON value")),
            }[cls]:
                fields[field] = self._line(form, label)
            if cls is d.ReplaceRegex:
                fields["first_only"] = CheckBox(tr("Replace first match only"), page)
                fields["first_only"].setChecked(True)
                form.addRow(fields["first_only"])
            self.file_fields[cls] = (target, fields)
            self.page_indexes[cls] = self.pages.addWidget(page)
        backup, form = self._page()
        self.backup_source = self._enum(form, "Snapshot source", d.TargetSource)
        self.backup_type = self._enum(form, "Backup type", d.BackupType)
        self.backup_catalogue = self._identity(form, "Catalogue ID", "catalogue")
        self.backup_snapshot = self._identity(form, "Snapshot ID", "snapshot")
        self.page_indexes[d.CreateBackup] = self.pages.addWidget(backup)
        self.kind.currentIndexChanged.connect(self._show_kind_page)
        if node is not None:
            self._load(node)
        else:
            self._show_kind_page()

    def _show_kind_page(self):
        self.pages.setCurrentIndex(self.page_indexes[self.kind.currentData()])

    def _page(self):
        page = QWidget(self)
        form = QFormLayout(page)
        return page, form

    def _line(self, form, label):
        widget = LineEdit(self)
        form.addRow(tr(label), widget)
        return widget

    def _identity(self, form, label, kind, *, multiple=False):
        """Offer known catalogue or snapshot identities without hiding manual input."""
        widget = LineEdit(self)
        row = QHBoxLayout()
        row.addWidget(widget)
        button = PushButton(tr("Select"), self)
        row.addWidget(button)
        form.addRow(tr(label), row)
        button.clicked.connect(lambda: self._choose_identity(widget, kind, multiple))
        return widget

    def _choose_identity(self, field, kind, multiple):
        if kind == "catalogue":
            choices = sorted(self.catalogues)
        else:
            choices = sorted({item for values in self.catalogues.values() for item in values})
        if not choices:
            show_message(self, tr("Scripts"), tr("No available items."))
            return
        value = choose_item(self, tr("Choose an item"), choices)
        if value:
            if multiple:
                current = [item.strip() for item in field.text().split(",") if item.strip()]
                if value not in current:
                    current.append(value)
                value = ", ".join(current)
            field.setText(value)

    def _enum(self, form, label, cls):
        widget = ComboBox(self)
        for value in cls:
            widget.addItem(tr(value.value.replace("_", " ").capitalize()), userData=value)
        form.addRow(tr(label), widget)
        return widget

    def _target_form(self, form):
        group = CardWidget(self)
        group_layout = QVBoxLayout(group)
        group_layout.addWidget(BodyLabel(tr("Target file"), group))
        target_form = QFormLayout()
        group_layout.addLayout(target_form)
        location = self._enum(target_form, "Location", d.FileLocation)
        fields = {
            "location": location,
            "path": LineEdit(self),
            "association_source": self._enum(
                target_form, "Association source", d.AssociationSource
            ),
            "catalogue_id": self._identity(target_form, "Catalogue ID", "catalogue"),
            "snapshot_id": self._identity(target_form, "Snapshot ID", "snapshot"),
            "folder_id": self._line(target_form, "Associated folder ID"),
        }
        path_row = QHBoxLayout()
        path_row.addWidget(fields["path"])
        browse = PushButton(tr("File…"), group)
        path_row.addWidget(browse)
        target_form.insertRow(1, tr("File path"), path_row)
        browse.setEnabled(location.currentData() is d.FileLocation.LOCAL)
        location.currentIndexChanged.connect(
            lambda: browse.setEnabled(location.currentData() is d.FileLocation.LOCAL)
        )
        browse.clicked.connect(lambda: self._choose_local_file(fields["path"]))
        form.addRow(group)
        return fields

    def _choose_local_file(self, field):
        """Select an absolute local file; relative targets remain explicitly entered."""
        path, _ = QFileDialog.getOpenFileName(self, tr("Target file"), field.text())
        if path:
            field.setText(path)

    @staticmethod
    def _select(combo, data):
        index = combo.findData(data)
        if index < 0 and data is not None:
            combo.addItem(str(data), userData=data)
            index = combo.count() - 1
        combo.setCurrentIndex(index)

    def _load(self, node):
        self._select(self.kind, type(node))
        self.name.setText(node.name)
        self.description.setText(node.description)
        if isinstance(node, d.AutomaticTrigger):
            self._select(self.event_type, node.event)
            self.catalogue.setText(node.catalogue_id)
            self.snapshot_ids.setText(", ".join(node.snapshot_ids))
            self.tags.setText(", ".join(node.snapshot_tags))
        elif isinstance(node, d.RunCommand):
            self._select(self.command, node.command_id)
        elif isinstance(node, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson)):
            target, fields = self.file_fields[type(node)]
            if node.target:
                for key, widget in target.items():
                    value = getattr(node.target, key)
                    self._select(widget, value) if isinstance(widget, ComboBox) else widget.setText(
                        value
                    )
            for key, widget in fields.items():
                value = getattr(node, key)
                if isinstance(widget, CheckBox):
                    widget.setChecked(value)
                elif isinstance(node, d.SetJson) and key == "value":
                    widget.setText(json.dumps(value, ensure_ascii=False))
                else:
                    widget.setText(value)
        elif isinstance(node, d.CreateBackup):
            self._select(self.backup_source, node.source)
            self._select(self.backup_type, node.backup_type)
            self.backup_catalogue.setText(node.catalogue_id)
            self.backup_snapshot.setText(node.snapshot_id)

    def get_node(self) -> d.Node:
        """Return the configured node; raise on invalid JSON or missing input."""
        cls = self.kind.currentData()
        name = self.name.text().strip()
        if not name:
            raise ValueError(tr("Enter a node name."))
        common = dict(
            id=self.node.id if self.node else uuid4().hex,
            name=name,
            description=self.description.text().strip(),
        )
        if cls is d.ManualTrigger:
            return cls(**common)
        if cls is d.AutomaticTrigger:
            catalogue = self.catalogue.text().strip()

            def split(text):
                return tuple(item.strip() for item in text.split(",") if item.strip())

            return cls(
                **common,
                event=self.event_type.currentData(),
                catalogue_scope=d.CatalogueScope.SELECTED if catalogue else d.CatalogueScope.ALL,
                catalogue_id=catalogue,
                snapshot_ids=split(self.snapshot_ids.text()),
                snapshot_tags=split(self.tags.text()),
            )
        if cls is d.RunCommand:
            if self.command.currentData() is None:
                raise ValueError(tr("Select a command."))
            return cls(**common, command_id=self.command.currentData())
        if cls is d.CreateBackup:
            return cls(
                **common,
                source=self.backup_source.currentData(),
                backup_type=self.backup_type.currentData(),
                catalogue_id=self.backup_catalogue.text().strip(),
                snapshot_id=self.backup_snapshot.text().strip(),
            )
        target_fields, fields = self.file_fields[cls]
        target = d.FileTarget(
            **{
                key: widget.currentData() if isinstance(widget, ComboBox) else widget.text().strip()
                for key, widget in target_fields.items()
            }
        )
        values = {
            key: widget.isChecked() if isinstance(widget, CheckBox) else widget.text()
            for key, widget in fields.items()
        }
        if cls is d.SetJson:
            values["value"] = json.loads(
                values["value"],
                parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON value")),
            )
        return cls(**common, target=target, **values)

    def validate(self) -> bool:
        try:
            node = self.get_node()
            now = datetime.now(timezone.utc)
            validate_structure(d.Script("preview", "Preview", "", now, now, (node,)))
        except (ValueError, TypeError) as error:
            self.show_error(describe_script_error(error))
            return False
        self.show_error("")
        return True

    def show_error(self, message: str):
        """Show a validation message without leaving the current wizard page."""
        self.error.show_message(message)


class ScriptNodeEditor(FormDialog):
    """Dialog wrapper for editing one existing trigger or action."""

    def __init__(
        self,
        parent: QWidget,
        commands=(),
        node: d.Node | None = None,
        *,
        catalogues=None,
        allowed_types: Iterable[type[d.Node]] | None = None,
    ):
        super().__init__(tr("Configure node"), parent, translate=tr)
        self.yesButton.setText(tr("OK"))
        self.widget.setMinimumWidth(520)
        self.node_form = ScriptNodeForm(
            self,
            commands,
            node,
            catalogues=catalogues,
            allowed_types=allowed_types,
        )
        self.viewLayout.insertWidget(self.viewLayout.count() - 1, self.node_form)

    def get_node(self) -> d.Node:
        return self.node_form.get_node()

    def validate(self) -> bool:
        return self.node_form.validate()
