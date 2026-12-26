"""Edit one trigger or action without publishing the enclosing script."""

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, cast

from pylizlib.qtfw.ui.forms import ValidationMessage
from PySide6.QtCore import QSignalBlocker, Qt, Signal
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
    CheckBox,
    ComboBox,
    FluentIcon,
    LineEdit,
    PushButton,
    SingleDirectionScrollArea,
    TextEdit,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.local_path_rules import relative_entry_parts
from snappy.model.script_management.node_data import (
    aliases,
    parse_expression,
    render_expression,
)
from snappy.model.script_management.validation import validate_structure
from snappy.view.common.dialogs import choose_item, show_message
from snappy.view.common.script_errors import describe_script_error
from snappy.view.script_action_fields import ZipExtractionFields
from snappy.view.script_choices import EVENTS
from snappy.view.script_inspector_section import ScriptInspectorSection
from snappy.view.script_output_picker import OutputPicker

FileNodeType = type[d.ReplaceText] | type[d.ReplaceRegex] | type[d.SetIni] | type[d.SetJson]
TargetFieldWidget = ComboBox | LineEdit
ActionFieldWidget = LineEdit | CheckBox


class ScriptNodeForm(QWidget):
    """Edit a fixed node type, retaining raw field values in the form."""

    changed = Signal()
    command_requested = Signal()

    def __init__(
        self,
        parent: QWidget,
        commands=(),
        node: d.Node | None = None,
        *,
        catalogues=None,
        script: d.Script | None = None,
        action_catalogues=(),
    ):
        super().__init__(parent)
        if node is None:
            raise ValueError("A node is required to edit its fields")
        self.node = node
        self.script = script
        self.action_catalogues = {item.id: item for item in action_catalogues}
        self.identity_fields: dict[LineEdit, tuple[str, QFormLayout]] = {}
        self.expression_fields: dict[
            str, tuple[LineEdit | TextEdit, dict[str, d.OutputReference], str, bool]
        ] = {}
        self.field_layouts: dict[QWidget, QHBoxLayout] = {}
        self.binding_buttons: dict[str, OutputPicker] = {}
        self.catalogues = dict(catalogues or {})
        self.file_fields: dict[
            FileNodeType,
            tuple[dict[str, TargetFieldWidget], dict[str, ActionFieldWidget]],
        ] = {}
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(0, 0, 0, 0)
        self.root_layout.setSpacing(10)
        # The longest node forms must remain readable in a small editor window.
        scroll = SingleDirectionScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.enableTransparentBackground()
        scroll.setMinimumHeight(200)
        page = QWidget(scroll)
        page.setObjectName("scriptNodeFields")
        page.setStyleSheet("QWidget#scriptNodeFields { background: transparent; }")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 12, 12)
        layout.setSpacing(10)
        scroll.setWidget(page)
        self.root_layout.addWidget(scroll, 1)
        self.error = ValidationMessage(self)
        layout.addWidget(self.error)
        detail, common = self._page("Details", FluentIcon.INFO)
        self.name = self._line(common, "Name")
        self.description = self._line(common, "Description")
        layout.addWidget(detail)
        self.pages = QStackedWidget(page)
        self.pages.hide()
        self.page_indexes: dict[type[d.Node], int] = {
            d.ManualTrigger: self.pages.addWidget(QWidget(self.pages))
        }
        auto = QWidget(self.pages)
        auto_layout = QVBoxLayout(auto)
        auto_layout.setContentsMargins(0, 0, 0, 0)
        auto_layout.setSpacing(10)
        section, form = self._page("Event")
        self.event_type = ComboBox(self)
        for event, icon, title, _ in EVENTS:
            self.event_type.addItem(tr(title), icon=icon, userData=event)
        form.addRow(self.event_type)
        auto_layout.addWidget(section)
        section, form = self._page("Catalogue scope")
        self.scope = self._enum(form, "Scope", d.CatalogueScope)
        self.catalogue = self._identity(form, "Catalogue ID", "catalogue")
        auto_layout.addWidget(section)
        section, form = self._page("Snapshot filters")
        self.snapshot_ids = self._identity(
            form, "Snapshot IDs (comma separated)", "snapshot", multiple=True
        )
        self.tags = self._line(form, "Tags (comma separated)")
        auto_layout.addWidget(section)
        self.page_indexes[d.AutomaticTrigger] = self.pages.addWidget(auto)
        command, form = self._page("Command")
        self.command = ComboBox(self)
        for item in commands:
            self.command.addItem(item.name, userData=item.id)
        form.addRow(tr("Command"), self.command)
        manage = PushButton(tr("Choose or create command"), command)
        manage.clicked.connect(self.command_requested)
        form.addRow(manage)
        self.page_indexes[d.RunCommand] = self.pages.addWidget(command)
        for cls in (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson):
            if cls is not type(node):
                continue
            page, form = self._page("Action settings")
            file_page = QWidget(self.pages)
            file_layout = QVBoxLayout(file_page)
            file_layout.setContentsMargins(0, 0, 0, 0)
            file_layout.setSpacing(10)
            target_section, target_form = self._page("Target file", FluentIcon.DOCUMENT)
            target = self._target_form(target_form)
            file_layout.addWidget(target_section)
            file_layout.addWidget(page)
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
                form.addRow(self._field_row(fields["first_only"]))
            self.file_fields[cls] = (target, fields)
            self.page_indexes[cls] = self.pages.addWidget(file_page)
        backup, form = self._page("Backup")
        self.backup_form = form
        self.backup_source = ComboBox(self)
        for source, label in (
            (d.TargetSource.CONFIGURED, "Specific snapshot"),
            (d.TargetSource.EVENT, "Snapshot from the trigger"),
            (d.TargetSource.LOCAL_FOLDER, "Local folder"),
        ):
            self.backup_source.addItem(tr(label), userData=source)
        form.addRow(tr("Backup source"), self.backup_source)
        self.backup_type = self._enum(form, "Backup type", d.BackupType)
        self.backup_catalogue = self._identity(form, "Catalogue ID", "catalogue")
        self.backup_snapshot = self._identity(form, "Snapshot ID", "snapshot")
        self.backup_local_folder = self._directory_field(form, "Local folder")
        self.backup_directory = self._directory_field(form, "Backup directory")
        self.backup_include_previous_versions = CheckBox(
            tr("Include previous Snappy versions"), backup
        )
        form.addRow(self.backup_include_previous_versions)
        self.page_indexes[d.CreateBackup] = self.pages.addWidget(backup)
        copy, form = self._page("Replace file or folder", FluentIcon.COPY)
        self.copy_source = self._directory_field(form, "Source folder")
        self.copy_relative = self._line(form, "Relative path to copy")
        self.copy_relative.setPlaceholderText("config")
        self.copy_destination = self._directory_field(
            form, "Destination path", relative=self.copy_relative
        )
        self.copy_destination.setToolTip(
            tr("Enter the full path of the file or folder to replace, including its name.")
        )
        self.page_indexes[d.ReplaceLocalEntry] = self.pages.addWidget(copy)
        self.zip_fields = ZipExtractionFields(self)
        self.field_layouts[self.zip_fields.archive] = self.zip_fields.archive_row
        self.page_indexes[d.ExtractZip] = self.pages.addWidget(self.zip_fields)
        install, form = self._page("Install snapshot")
        self.install_catalogue = self._identity(form, "Catalogue ID", "catalogue")
        self.install_snapshot = self._identity(form, "Snapshot ID", "snapshot")
        self.page_indexes[d.InstallSnapshot] = self.pages.addWidget(install)
        prompt, form = self._page("Input")
        if isinstance(node, d.InputNode):
            form.addRow(tr("Type"), BodyLabel(tr(node.value_type.value.capitalize()), prompt))
        self.prompt = self._line(form, "Input prompt")
        self.prompt.setPlaceholderText(tr("Uses the node name when empty."))
        self.page_indexes[d.InputNode] = self.pages.addWidget(prompt)
        alert, form = self._page("Message")
        self.message = TextEdit(alert)
        self.message.setMinimumHeight(116)
        self.message.setPlaceholderText(tr("Enter the message to show."))
        form.addRow(tr("Message"), self._field_row(self.message))
        self.page_indexes[d.ShowAlert] = self.pages.addWidget(alert)
        settings = self.pages.widget(self.page_indexes[type(node)])
        assert settings is not None
        if not isinstance(node, d.ManualTrigger):
            self.pages.removeWidget(settings)
            layout.addWidget(settings)
            settings.show()
        layout.addStretch()
        self._load(node)
        if script is not None:
            self._build_bindings(node)
        self.scope.currentIndexChanged.connect(self._update_trigger_scope)
        self.backup_source.currentIndexChanged.connect(self._update_backup_source)
        self._update_trigger_scope()
        self._update_backup_source()
        self._connect_changes()

    def _connect_changes(self):
        for widget_type, signal in (
            (LineEdit, "textChanged"),
            (TextEdit, "textChanged"),
            (ComboBox, "currentIndexChanged"),
            (CheckBox, "toggled"),
        ):
            for widget in self.findChildren(widget_type):
                getattr(widget, signal).connect(self.changed)

    def _update_trigger_scope(self):
        selected = self.scope.currentData() is d.CatalogueScope.SELECTED
        for widget in (self.catalogue, self.snapshot_ids):
            row = widget.parentWidget()
            if row is not None:
                self.identity_fields[widget][1].setRowVisible(row, selected)

    def _update_backup_source(self):
        source = self.backup_source.currentData()
        local = source is d.TargetSource.LOCAL_FOLDER
        for widget in (self.backup_catalogue, self.backup_snapshot):
            self.backup_form.setRowVisible(
                widget.parentWidget(), source is d.TargetSource.CONFIGURED
            )
        self.backup_form.setRowVisible(self.backup_type, not local)
        for widget in (self.backup_local_folder, self.backup_directory):
            self.backup_form.setRowVisible(widget.parentWidget(), local)
        self.backup_form.setRowVisible(self.backup_include_previous_versions, local)

    def update_choices(self, script, commands):
        previous = self.script
        self.script = script
        selected = self.command.currentData()
        with QSignalBlocker(self.command):
            self.command.clear()
            self.command.addItem(tr("Choose a command"), userData="")
            for command in commands:
                self.command.addItem(command.name, userData=command.id)
            self._select(self.command, selected or "")
        names = aliases(script)
        old_names = aliases(previous) if previous is not None else {}
        for field, picker in self.binding_buttons.items():
            editor, _, literal, was_bound = self.expression_fields[field]
            binding = next(
                (
                    entry
                    for entry in script.field_bindings
                    if entry.node_id == self.node.id and entry.field == field
                ),
                None,
            )
            if binding is not None and self._field_text(editor) == render_expression(
                binding, old_names
            ):
                with QSignalBlocker(editor):
                    text = render_expression(binding, names)
                    if isinstance(editor, TextEdit):
                        editor.setPlainText(text)
                    else:
                        editor.setText(text)
            picker.set_source(script, self.node, field)
            if field == "first_only":
                editor.setVisible(bool(picker.options))
            self.expression_fields[field] = (editor, picker.options, literal, was_bound)

    def draft_values(self):
        """Return the editable definition and any fields that could not be parsed."""
        errors = []
        bindings, literals = self._parse_expressions(errors)
        return (
            self.get_node(bindings=bindings, literal_values=literals, errors=errors),
            bindings,
            tuple(errors),
        )

    def _build_bindings(self, node):
        script = self.script
        if script is None:
            return
        if isinstance(node, d.ShowAlert):
            widgets = {"message": self.message}
        elif isinstance(node, d.ExtractZip):
            widgets = {"archive": self.zip_fields.archive}
        elif isinstance(node, d.CreateBackup):
            widgets = {"snapshot": self.backup_snapshot}
        elif isinstance(node, d.ReplaceLocalEntry):
            widgets = {"source_directory": self.copy_source}
        elif type(node) in self.file_fields:
            target, fields = self.file_fields[type(node)]
            widgets = {"path": target["path"], **fields}
        else:
            return
        names = aliases(script)
        existing = {item.field: item for item in script.field_bindings if item.node_id == node.id}
        for field, literal in widgets.items():
            layout = self.field_layouts[literal]
            row = literal.parentWidget()
            if isinstance(literal, CheckBox):
                editor: LineEdit | TextEdit = LineEdit(row)
                typed = True
                initial = ""
            elif isinstance(literal, (LineEdit, TextEdit)):
                editor = literal
                typed = False
                initial = self._field_text(literal)
            else:
                continue
            button = OutputPicker(editor, row)
            button.set_source(script, node, field)
            if typed:
                editor.setVisible(bool(button.options))
                layout.addWidget(editor, 1)
                editor.setPlaceholderText(tr("Linked value"))
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
            self.binding_buttons[field] = button
            if field in existing:
                expression = render_expression(existing[field], names)
                if isinstance(editor, TextEdit):
                    editor.setPlainText(expression)
                else:
                    editor.setText(expression)
            self.expression_fields[field] = (editor, button.options, initial, field in existing)

    @staticmethod
    def _field_text(editor):
        return editor.toPlainText() if isinstance(editor, TextEdit) else editor.text()

    def _parse_expressions(self, errors=None):
        bindings = []
        literal_values = {}
        for field, (editor, options, literal, was_bound) in self.expression_fields.items():
            if (
                field == "snapshot"
                and self.backup_source.currentData() is d.TargetSource.LOCAL_FOLDER
            ):
                continue
            text = self._field_text(editor)
            if text == literal and not was_bound and r"\{{" not in text:
                literal_values[field] = text
                continue
            try:
                parts = parse_expression(
                    text,
                    options,
                    allow_unknown_literals=not options and not was_bound,
                )
                if (
                    field in ("first_only", "snapshot")
                    and text.strip()
                    and (field == "first_only" or "{{" in text)
                    and not any(isinstance(part, d.OutputReference) for part in parts)
                ):
                    raise ValueError(tr("Choose a linked value or clear the field."))
            except ValueError as error:
                if errors is None:
                    raise
                errors.append(describe_script_error(error))
                literal_values[field] = text
                bindings.extend(
                    item
                    for item in (self.script.field_bindings if self.script is not None else ())
                    if item.node_id == self.node.id and item.field == field
                )
                continue
            if any(isinstance(part, d.OutputReference) for part in parts):
                bindings.append(d.FieldBinding(self.node.id, field, parts))
            else:
                literal_values[field] = "".join(part for part in parts if isinstance(part, str))
        return tuple(bindings), literal_values

    def bindings(self, errors=None):
        return self._parse_expressions(errors)[0]

    def _page(self, title, icon=FluentIcon.SETTING):
        page = ScriptInspectorSection(self, tr(title), icon, expanded=True)
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(8)
        page.fields.addLayout(form)
        return page, form

    def _field_row(self, widget):
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget, 1)
        self.field_layouts[widget] = layout
        return row

    def _line(self, form, label) -> LineEdit:
        widget = LineEdit(self)
        form.addRow(tr(label), self._field_row(widget))
        return widget

    def _directory_field(self, form, label, *, relative=None):
        editor = self._line(form, label)
        row = self.field_layouts[editor]
        button = PushButton(
            tr("Choose parent folder") if relative else tr("Browse…"), editor.parentWidget()
        )
        row.addWidget(button)

        def browse():
            name = None
            if relative is not None:
                try:
                    name = relative_entry_parts(relative.text().strip())[-1]
                except ValueError:
                    relative.setFocus()
                    return
            folder = QFileDialog.getExistingDirectory(self, tr(label), editor.text())
            if folder:
                editor.setText(str(Path(folder) / name) if name else folder)

        button.clicked.connect(browse)
        return editor

    def _identity(self, form, label, kind, *, multiple=False) -> LineEdit:
        """Offer known catalogue or snapshot identities without hiding manual input."""
        widget = LineEdit(self)
        row = self._field_row(widget)
        button = PushButton(tr("Select"), row)
        row.layout().addWidget(button)
        form.addRow(tr(label), row)
        self.identity_fields[widget] = (kind, form)
        button.clicked.connect(lambda: self._choose_identity(widget, kind, multiple))
        return widget

    def _choose_identity(self, field, kind, multiple):
        _, form = self.identity_fields[field]
        catalogue_id = next(
            (
                widget.text().strip()
                for widget, (role, owner) in self.identity_fields.items()
                if owner is form and role == "catalogue"
            ),
            "",
        )
        if field is self.snapshot_ids:
            catalogue_id = self.catalogue.text().strip()
        catalogue = self.action_catalogues.get(catalogue_id)
        if kind == "catalogue":
            options = {identity: identity for identity in self.catalogues}
            options.update({item.id: item.name for item in self.action_catalogues.values()})
        elif kind == "folder":
            snapshot_id = next(
                (
                    widget.text().strip()
                    for widget, (role, owner) in self.identity_fields.items()
                    if owner is form and role == "snapshot"
                ),
                "",
            )
            options = {
                identity: path
                for item in ((catalogue,) if catalogue else self.action_catalogues.values())
                for snapshot in item.snapshots
                if not snapshot_id or snapshot.id == snapshot_id
                for identity, path in snapshot.folders
            }
        elif catalogue is not None:
            options = {item.id: item.name for item in catalogue.snapshots}
        else:
            values = (
                self.catalogues.get(catalogue_id, ())
                if catalogue_id
                else {item for values in self.catalogues.values() for item in values}
            )
            options = {item: item for item in values}
        if not options:
            show_message(self, tr("Scripts"), tr("No available items."))
            return
        labels = {
            f"{label} · {key}" if label != key else key: key for key, label in options.items()
        }
        value = labels.get(
            choose_item(self, tr("Choose an item"), sorted(labels, key=str.casefold))
        )
        if value:
            if multiple:
                current = [item.strip() for item in field.text().split(",") if item.strip()]
                if value not in current:
                    current.append(value)
                value = ", ".join(current)
            field.setText(value)

    def _enum(self, form, label, cls) -> ComboBox:
        widget = ComboBox(self)
        for value in cls:
            widget.addItem(tr(value.value.replace("_", " ").capitalize()), userData=value)
        form.addRow(tr(label), widget)
        return widget

    def _target_form(self, target_form) -> dict[str, TargetFieldWidget]:
        location = self._enum(target_form, "Location", d.FileLocation)
        fields = {
            "location": location,
            "path": LineEdit(self),
            "association_source": self._enum(
                target_form, "Association source", d.AssociationSource
            ),
            "catalogue_id": self._identity(target_form, "Catalogue ID", "catalogue"),
            "snapshot_id": self._identity(target_form, "Snapshot ID", "snapshot"),
            "folder_id": self._identity(target_form, "Associated folder ID", "folder"),
        }
        path_row = self._field_row(fields["path"])
        browse = PushButton(tr("File…"), path_row)
        path_row.layout().addWidget(browse)
        target_form.insertRow(1, tr("File path"), path_row)

        def update_location():
            selected = location.currentData()
            associated = selected is d.FileLocation.SNAPSHOT_FOLDER
            browse.setEnabled(selected is d.FileLocation.LOCAL)
            target_form.setRowVisible(fields["association_source"], associated)
            target_form.setRowVisible(fields["folder_id"].parentWidget(), associated)
            source_field = fields["association_source"]
            configured = bool(
                associated
                and isinstance(source_field, ComboBox)
                and source_field.currentData() is d.AssociationSource.CONFIGURED_SNAPSHOT
            )
            for key in ("catalogue_id", "snapshot_id"):
                target_form.setRowVisible(fields[key].parentWidget(), configured)

        location.currentIndexChanged.connect(update_location)
        fields["association_source"].currentIndexChanged.connect(update_location)
        update_location()
        browse.clicked.connect(lambda: self._choose_local_file(fields["path"]))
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
        self.name.setText(node.name)
        self.description.setText(node.description)
        if isinstance(node, d.InputNode):
            self.prompt.setText(node.prompt)
        elif isinstance(node, d.ShowAlert):
            self.message.setPlainText(node.message)
        elif isinstance(node, d.AutomaticTrigger):
            self._select(self.event_type, node.event)
            if self.scope is not None:
                self._select(self.scope, node.catalogue_scope)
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
        elif isinstance(node, d.ExtractZip):
            self.zip_fields.load(node)
        elif isinstance(node, d.ReplaceLocalEntry):
            self.copy_source.setText(node.source_directory)
            self.copy_relative.setText(node.relative_path)
            self.copy_destination.setText(node.destination)
        elif isinstance(node, d.InstallSnapshot):
            self.install_catalogue.setText(node.catalogue_id)
            self.install_snapshot.setText(node.snapshot_id)
        elif isinstance(node, d.CreateBackup):
            self._select(self.backup_source, node.source)
            self._select(self.backup_type, node.backup_type)
            self.backup_catalogue.setText(node.catalogue_id)
            self.backup_snapshot.setText(node.snapshot_id)
            self.backup_local_folder.setText(node.local_folder)
            self.backup_directory.setText(node.backup_directory)
            self.backup_include_previous_versions.setChecked(node.include_previous_versions)

    def get_node(self, *, bindings=None, literal_values=None, errors=None) -> d.Node:
        """Return the configured node; raise on invalid JSON or missing input."""
        if bindings is None:
            bindings, literal_values = self._parse_expressions(errors)
        elif literal_values is None:
            _, literal_values = self._parse_expressions(errors)
        cls = type(self.node)
        name = self.name.text().strip()
        if not name and errors is None:
            raise ValueError(tr("Enter a node name."))
        common = dict(
            id=self.node.id,
            name=name,
            description=self.description.text().strip(),
        )
        bound = {item.field for item in bindings}
        if isinstance(self.node, d.InputNode):
            return d.InputNode(**common, value_type=self.node.value_type, prompt=self.prompt.text())
        if cls is d.ShowAlert:
            return cls(
                **common,
                message=""
                if "message" in bound
                else literal_values.get("message", self.message.toPlainText()),
            )
        if cls is d.ManualTrigger:
            return cls(**common)
        if cls is d.AutomaticTrigger:
            catalogue = self.catalogue.text().strip()
            scope = self.scope.currentData()

            def split(text):
                return tuple(item.strip() for item in text.split(",") if item.strip())

            return cls(
                **common,
                event=self.event_type.currentData(),
                catalogue_scope=scope,
                catalogue_id=catalogue if scope is d.CatalogueScope.SELECTED else "",
                snapshot_ids=split(self.snapshot_ids.text())
                if scope is d.CatalogueScope.SELECTED
                else (),
                snapshot_tags=split(self.tags.text()),
            )
        if cls is d.RunCommand:
            if self.command.currentData() is None and errors is None:
                raise ValueError(tr("Select a command."))
            return cls(**common, command_id=self.command.currentData() or "")
        if cls is d.ExtractZip:
            parameters = self.zip_fields.parameters(linked_archive="archive" in bound)
            if "archive" not in bound:
                parameters["archive"] = literal_values.get("archive", parameters["archive"]).strip()
            return d.ExtractZip(
                **common,
                archive=parameters["archive"],
                destination=parameters["destination"],
                custom_directory=parameters["custom_directory"],
                replace_contents=parameters["replace_contents"],
            )
        if cls is d.ReplaceLocalEntry:
            return cls(
                **common,
                source_directory=""
                if "source_directory" in bound
                else literal_values.get("source_directory", self.copy_source.text()).strip(),
                relative_path=self.copy_relative.text().strip(),
                destination=self.copy_destination.text().strip(),
            )
        if cls is d.InstallSnapshot:
            return cls(
                **common,
                catalogue_id=self.install_catalogue.text(),
                snapshot_id=self.install_snapshot.text(),
            )
        if cls is d.CreateBackup:
            source = self.backup_source.currentData()
            configured = source is d.TargetSource.CONFIGURED and "snapshot" not in bound
            local = source is d.TargetSource.LOCAL_FOLDER
            return cls(
                **common,
                source=source,
                backup_type=self.backup_type.currentData(),
                catalogue_id=self.backup_catalogue.text().strip() if configured else "",
                snapshot_id=self.backup_snapshot.text().strip() if configured else "",
                local_folder=self.backup_local_folder.text().strip() if local else "",
                backup_directory=self.backup_directory.text().strip() if local else "",
                include_previous_versions=(
                    self.backup_include_previous_versions.isChecked() if local else False
                ),
            )
        target_fields, fields = self.file_fields[cast(FileNodeType, cls)]
        target = d.FileTarget(
            **{
                key: widget.currentData()
                if isinstance(widget, ComboBox)
                else literal_values.get(key, widget.text()).strip()
                for key, widget in target_fields.items()
            }
        )
        if target.location is not d.FileLocation.SNAPSHOT_FOLDER:
            target = d.FileTarget(target.location, target.path)
        elif target.association_source is not d.AssociationSource.CONFIGURED_SNAPSHOT:
            target = replace(target, catalogue_id="", snapshot_id="")
        values: dict[str, object] = {
            key: widget.isChecked() if isinstance(widget, CheckBox) else widget.text()
            for key, widget in fields.items()
        }
        for key, value in literal_values.items():
            if key in values and not isinstance(fields[key], CheckBox):
                values[key] = value
        for key in bound.intersection(values):
            values[key] = getattr(self.node, key)
        if isinstance(self.node, d.SetJson) and "value" not in bound:
            try:
                raw_value = values["value"]
                if not isinstance(raw_value, str):
                    raise ValueError("Invalid JSON value")
                values["value"] = json.loads(
                    raw_value,
                    parse_constant=lambda _: (_ for _ in ()).throw(
                        ValueError("Invalid JSON value")
                    ),
                )
            except ValueError as error:
                if errors is None:
                    raise
                errors.append(describe_script_error(error))
                if isinstance(self.node, d.SetJson):
                    values["value"] = self.node.value
        constructor = cast(Callable[..., d.Node], cls)
        return constructor(**common, target=None if "path" in bound else target, **values)

    def validate(self) -> bool:
        try:
            node = self.get_node()
            now = datetime.now(timezone.utc)
            if self.script is None:
                validate_structure(d.Script("preview", "Preview", "", now, now, (node,)))
            else:
                validate_structure(
                    replace(
                        self.script,
                        nodes=tuple(
                            node if item.id == node.id else item for item in self.script.nodes
                        ),
                        field_bindings=tuple(
                            item for item in self.script.field_bindings if item.node_id != node.id
                        )
                        + self.bindings(),
                    ),
                    node_id=node.id,
                )
        except (ValueError, TypeError) as error:
            self.show_error(describe_script_error(error))
            return False
        self.show_error("")
        return True

    def show_error(self, message: str):
        """Show the issues associated with this node."""
        self.error.show_message(message)
