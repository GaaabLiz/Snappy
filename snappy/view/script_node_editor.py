"""Edit one trigger or action without publishing the enclosing script."""

import json
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

from pylizlib.qtfw.ui.forms import FormDialog, ValidationMessage
from PySide6.QtCore import Qt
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
    CaptionLabel,
    CardWidget,
    CheckBox,
    ComboBox,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    TextEdit,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.node_data import (
    aliases,
    parse_expression,
    render_expression,
)
from snappy.model.script_management.validation import validate_structure
from snappy.view.common.dialogs import choose_item, show_message
from snappy.view.common.script_errors import describe_script_error
from snappy.view.script_action_fields import ZipExtractionFields
from snappy.view.script_output_picker import OutputPicker


class WizardPages(QStackedWidget):
    """Size the scroll area using the visible form page."""

    def __init__(self, parent):
        super().__init__(parent)
        self.currentChanged.connect(lambda _: self.updateGeometry())

    def sizeHint(self):
        page = self.currentWidget()
        return page.sizeHint() if page is not None else super().sizeHint()

    def minimumSizeHint(self):
        page = self.currentWidget()
        return page.minimumSizeHint() if page is not None else super().minimumSizeHint()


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
        ("Install snapshot", d.InstallSnapshot),
        ("ZIP extraction", d.ExtractZip),
        ("Input", d.InputNode),
        ("Show alert", d.ShowAlert),
    )

    def __init__(
        self,
        parent: QWidget,
        commands=(),
        node: d.Node | None = None,
        *,
        catalogues=None,
        allowed_types: Iterable[type[d.Node]] | None = None,
        script: d.Script | None = None,
    ):
        super().__init__(parent)
        self.node = node
        self.script = script
        self.expression_fields = {}
        self.field_layouts = {}
        self.binding_buttons = {}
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
        self.wizard_pages = WizardPages(page)
        layout.addWidget(self.wizard_pages, 1)
        self.details_page = QWidget(page)
        details = QVBoxLayout(self.details_page)
        common = QFormLayout()
        common.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        common.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        common.setVerticalSpacing(12)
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
        details.addLayout(common)
        details.addStretch()
        self.wizard_pages.addWidget(self.details_page)
        self.settings_page = QWidget(page)
        settings = QVBoxLayout(self.settings_page)
        self.pages = WizardPages(self.settings_page)
        settings.addWidget(self.pages)
        settings.addStretch()
        self.wizard_pages.addWidget(self.settings_page)
        manual, form = self._page()
        manual_info = BodyLabel(tr("Run this script from the Scripts page."), manual)
        manual_info.setWordWrap(True)
        form.addRow(manual_info)
        self.pages.addWidget(manual)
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
        file_types = {kind for _, kind in self.available_types}
        for cls in (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson):
            if cls not in file_types:
                continue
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
                form.addRow(self._field_row(fields["first_only"]))
            self.file_fields[cls] = (target, fields)
            self.page_indexes[cls] = self.pages.addWidget(page)
        backup, form = self._page()
        self.backup_source = self._enum(form, "Snapshot source", d.TargetSource)
        self.backup_type = self._enum(form, "Backup type", d.BackupType)
        self.backup_catalogue = self._identity(form, "Catalogue ID", "catalogue")
        self.backup_snapshot = self._identity(form, "Snapshot ID", "snapshot")
        self.page_indexes[d.CreateBackup] = self.pages.addWidget(backup)
        self.zip_fields = ZipExtractionFields(self)
        self.field_layouts[self.zip_fields.archive] = self.zip_fields.archive_row
        self.page_indexes[d.ExtractZip] = self.pages.addWidget(self.zip_fields)
        install, form = self._page()
        self.install_catalogue = self._identity(form, "Catalogue ID", "catalogue")
        self.install_snapshot = self._identity(form, "Snapshot ID", "snapshot")
        self.page_indexes[d.InstallSnapshot] = self.pages.addWidget(install)
        prompt, form = self._page()
        if isinstance(node, d.InputNode):
            form.addRow(tr("Type"), BodyLabel(tr(node.value_type.value.capitalize()), prompt))
        self.prompt = self._line(form, "Input prompt")
        self.prompt.setPlaceholderText(tr("Uses the node name when empty."))
        self.page_indexes[d.InputNode] = self.pages.addWidget(prompt)
        alert, form = self._page()
        self.message = TextEdit(alert)
        self.message.setMinimumHeight(116)
        self.message.setPlaceholderText(tr("Enter the message to show."))
        form.addRow(tr("Message"), self._field_row(self.message))
        self.page_indexes[d.ShowAlert] = self.pages.addWidget(alert)
        self.kind.currentIndexChanged.connect(self._show_kind_page)
        if node is not None:
            self._load(node)
            if script is not None:
                self._build_bindings(node)
        self._show_kind_page()

    def _build_bindings(self, node):
        if isinstance(node, d.ShowAlert):
            widgets = {"message": self.message}
        elif isinstance(node, d.ExtractZip):
            widgets = {"archive": self.zip_fields.archive}
        elif isinstance(node, d.CreateBackup):
            widgets = {"snapshot": self.backup_snapshot}
        elif type(node) in self.file_fields:
            target, fields = self.file_fields[type(node)]
            widgets = {"path": target["path"], **fields}
        else:
            return
        names = aliases(self.script)
        existing = {
            item.field: item for item in self.script.field_bindings if item.node_id == node.id
        }
        for field, literal in widgets.items():
            layout = self.field_layouts[literal]
            row = literal.parentWidget()
            typed = isinstance(literal, CheckBox)
            editor = LineEdit(row) if typed else literal
            button = OutputPicker(editor, row)
            button.set_source(self.script, node, field)
            if not button.options:
                button.deleteLater()
                if typed:
                    editor.deleteLater()
                continue
            if typed:
                layout.addWidget(editor, 1)
                editor.setPlaceholderText(tr("Linked value"))
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
            self.binding_buttons[field] = button
            initial = self._field_text(literal) if not typed else ""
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

    def bindings(self):
        bindings = []
        for field, (editor, options, literal, was_bound) in self.expression_fields.items():
            text = self._field_text(editor)
            if text == literal and not was_bound:
                continue
            parts = parse_expression(text, options)
            if any(isinstance(part, d.OutputReference) for part in parts):
                bindings.append(d.FieldBinding(self.node.id, field, parts))
        return tuple(bindings)

    def _show_kind_page(self):
        self.pages.setCurrentIndex(self.page_indexes[self.kind.currentData()])

    def _page(self):
        page = QWidget(self)
        form = QFormLayout(page)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setVerticalSpacing(12)
        return page, form

    def _field_row(self, widget):
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget, 1)
        self.field_layouts[widget] = layout
        return row

    def _line(self, form, label):
        widget = LineEdit(self)
        form.addRow(tr(label), self._field_row(widget))
        return widget

    def _identity(self, form, label, kind, *, multiple=False):
        """Offer known catalogue or snapshot identities without hiding manual input."""
        widget = LineEdit(self)
        row = self._field_row(widget)
        button = PushButton(tr("Select"), row)
        row.layout().addWidget(button)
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
            configured = (
                associated
                and fields["association_source"].currentData()
                is d.AssociationSource.CONFIGURED_SNAPSHOT
            )
            for key in ("catalogue_id", "snapshot_id"):
                target_form.setRowVisible(fields[key].parentWidget(), configured)

        location.currentIndexChanged.connect(update_location)
        fields["association_source"].currentIndexChanged.connect(update_location)
        update_location()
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
        if isinstance(node, d.InputNode):
            self.prompt.setText(node.prompt)
        elif isinstance(node, d.ShowAlert):
            self.message.setPlainText(node.message)
        elif isinstance(node, d.AutomaticTrigger):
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
        elif isinstance(node, d.ExtractZip):
            self.zip_fields.load(node)
        elif isinstance(node, d.InstallSnapshot):
            self.install_catalogue.setText(node.catalogue_id)
            self.install_snapshot.setText(node.snapshot_id)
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
        bound = {item.field for item in self.bindings()}
        if cls is d.InputNode:
            return cls(**common, value_type=self.node.value_type, prompt=self.prompt.text())
        if cls is d.ShowAlert:
            return cls(**common, message="" if "message" in bound else self.message.toPlainText())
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
        if cls is d.ExtractZip:
            return cls(**common, **self.zip_fields.parameters(linked_archive="archive" in bound))
        if cls is d.InstallSnapshot:
            return cls(
                **common,
                catalogue_id=self.install_catalogue.text(),
                snapshot_id=self.install_snapshot.text(),
            )
        if cls is d.CreateBackup:
            return cls(
                **common,
                source=self.backup_source.currentData(),
                backup_type=self.backup_type.currentData(),
                catalogue_id=self.backup_catalogue.text().strip(),
                snapshot_id="" if "snapshot" in bound else self.backup_snapshot.text().strip(),
            )
        target_fields, fields = self.file_fields[cls]
        target = d.FileTarget(
            **{
                key: widget.currentData() if isinstance(widget, ComboBox) else widget.text().strip()
                for key, widget in target_fields.items()
            }
        )
        if target.location is not d.FileLocation.SNAPSHOT_FOLDER:
            target = d.FileTarget(target.location, target.path)
        elif target.association_source is not d.AssociationSource.CONFIGURED_SNAPSHOT:
            target = replace(target, catalogue_id="", snapshot_id="")
        values = {
            key: widget.isChecked() if isinstance(widget, CheckBox) else widget.text()
            for key, widget in fields.items()
        }
        for key in bound.intersection(values):
            values[key] = getattr(self.node, key)
        if cls is d.SetJson and "value" not in bound:
            values["value"] = json.loads(
                values["value"],
                parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON value")),
            )
        return cls(**common, target=None if "path" in bound else target, **values)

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
        """Show a validation message without leaving the current wizard page."""
        self.error.show_message(message)


class ScriptNodeEditor(FormDialog):
    """Guide the user through node details, configuration, and review."""

    def __init__(
        self,
        parent: QWidget,
        commands=(),
        node: d.Node | None = None,
        *,
        catalogues=None,
        allowed_types: Iterable[type[d.Node]] | None = None,
        script: d.Script | None = None,
    ):
        super().__init__(tr("Configure node"), parent, translate=tr)
        self.widget.setMinimumWidth(740)
        self.node_form = ScriptNodeForm(
            self,
            commands,
            node,
            catalogues=catalogues,
            allowed_types=allowed_types,
            script=script,
        )
        self.viewLayout.insertWidget(self.viewLayout.count() - 1, self.node_form)
        self.steps = [(tr("Details"), self.node_form.details_page)]
        if node is not None and type(node) in self.node_form.file_fields:
            target, _ = self.node_form.file_fields[type(node)]
            group = target["location"].parentWidget()
            page = QWidget(self.node_form.wizard_pages)
            layout = QVBoxLayout(page)
            layout.addWidget(group)
            layout.addStretch()
            self.node_form.wizard_pages.addWidget(page)
            self.steps.append((tr("Target file"), page))
        self.steps.append((tr("Configuration"), self.node_form.settings_page))

        review = QWidget(self.node_form.wizard_pages)
        layout = QVBoxLayout(review)
        self.review_name = StrongBodyLabel(review)
        self.review_name.setTextFormat(Qt.TextFormat.PlainText)
        self.review_values = BodyLabel(review)
        self.review_values.setWordWrap(True)
        self.review_values.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.review_name)
        layout.addWidget(self.review_values)
        layout.addStretch()
        self.node_form.wizard_pages.addWidget(review)
        self.steps.append((tr("Review"), review))

        self.step_labels = []
        self.step_lines = []
        bar = QHBoxLayout()
        for title, _ in self.steps:
            column = QWidget(self)
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(6)
            label = CaptionLabel(title, column)
            line = QWidget(column)
            line.setFixedHeight(3)
            column_layout.addWidget(label)
            column_layout.addWidget(line)
            self.step_labels.append(label)
            self.step_lines.append(line)
            bar.addWidget(column, 1)
        self.viewLayout.insertLayout(1, bar)
        self.yesButton.hide()
        self.back_button = PushButton(tr("Back"), self.buttonGroup)
        self.next_button = PrimaryPushButton(tr("Continue"), self.buttonGroup)
        self.buttonLayout.insertWidget(0, self.back_button)
        self.buttonLayout.addWidget(self.next_button)
        self.buttonLayout.insertStretch(1, 1)
        for button in (self.back_button, self.cancelButton, self.next_button):
            button.setFixedWidth(116)
        self.back_button.clicked.connect(lambda: self._show_step(self.step - 1))
        self.next_button.clicked.connect(self._forward)
        self._show_step(0)

    def _show_step(self, index):
        self.step = index
        self.node_form.wizard_pages.setCurrentWidget(self.steps[index][1])
        self.node_form.scroll.verticalScrollBar().setValue(0)
        self.node_form.show_error("")
        for number, item in enumerate(self.step_labels):
            font = item.font()
            font.setBold(number == index)
            item.setFont(font)
            item.setEnabled(number <= index)
            self.step_lines[number].setStyleSheet(
                "background: #50F3D5;" if number == index else "background: palette(mid);"
            )
        self.back_button.setEnabled(index > 0)
        self.next_button.setText(tr("Save") if index == len(self.steps) - 1 else tr("Continue"))

    def _forward(self):
        if self.step == 0 and not self.node_form.name.text().strip():
            self.node_form.show_error(tr("Enter a node name."))
            return
        if self.step == len(self.steps) - 1:
            if self.validate():
                self.accept()
            return
        if self.step == len(self.steps) - 2:
            if not self.validate():
                return
            node = self.get_node()
            self.review_name.setText(node.name)
            values = [self.node_form.kind.currentText(), node.description]
            if isinstance(node, d.InputNode):
                values.extend((tr(node.value_type.value.capitalize()), node.prompt or node.name))
            elif isinstance(node, d.ShowAlert):
                values.append(self.node_form.message.toPlainText())
            elif isinstance(node, d.RunCommand):
                values.append(self.node_form.command.currentText())
            elif isinstance(node, d.ExtractZip):
                values.extend((node.archive, node.custom_directory or tr("Working directory")))
                if node.replace_contents:
                    values.append(tr("Replace contents"))
            elif isinstance(node, d.CreateBackup):
                values.extend((self.node_form.backup_type.currentText(), node.snapshot_id))
            elif type(node) in self.node_form.file_fields:
                if node.target:
                    values.append(node.target.path)
                _, fields = self.node_form.file_fields[type(node)]
                values.extend(
                    widget.text() for widget in fields.values() if isinstance(widget, LineEdit)
                )
            linked = {binding.field for binding in self.node_form.bindings()}
            values.extend(
                self.node_form._field_text(editor)
                for field, (editor, _, _, _) in self.node_form.expression_fields.items()
                if field in linked
            )
            self.review_values.setText("\n".join(filter(None, dict.fromkeys(values))))
        self._show_step(self.step + 1)

    def get_node(self) -> d.Node:
        return self.node_form.get_node()

    def validate(self) -> bool:
        return self.node_form.validate()
