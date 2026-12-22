"""Guide the user through selecting, configuring, and reviewing an action."""

import json
from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

from pylizlib.qtfw.ui.forms import FormDialog, field
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    FluentIcon,
    InfoBadge,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    TextEdit,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import DefinitionKind
from snappy.model.script_management.node_data import INPUTS, compatible, outputs, parse_expression
from snappy.model.script_management.validation import validate_file_target, validate_structure
from snappy.view.common.script_errors import describe_script_error
from snappy.view.definition_manager import DefinitionManagerDialog
from snappy.view.script_action_fields import (
    ActionChoices,
    ActionFileTarget,
    ActionSection,
    SnapshotReferences,
    ZipExtractionFields,
)
from snappy.view.script_output_picker import OutputPicker
from snappy.view.script_trigger_wizard import TriggerChoiceCard

ACTION_CHOICES = (
    (d.ExtractZip, FluentIcon.FOLDER, "ZIP extraction", "Extracts a ZIP file into a local folder."),
    (d.ShowAlert, FluentIcon.INFO, "Show alert", "Displays a message in Snappy."),
    (d.RunCommand, FluentIcon.COMMAND_PROMPT, "Run command", "Runs a reusable command."),
    (d.ReplaceText, FluentIcon.EDIT, "Replace text", "Finds and replaces text in a file."),
    (
        d.ReplaceRegex,
        FluentIcon.CODE,
        "Replace text with regex",
        "Finds and replaces a regular expression.",
    ),
    (d.SetIni, FluentIcon.DOCUMENT, "Set INI value", "Sets a key in an INI file."),
    (d.SetJson, FluentIcon.CODE, "Set JSON value", "Sets a key in a JSON file."),
    (
        d.InstallSnapshot,
        FluentIcon.DOWNLOAD,
        "Install snapshot",
        "Installs a snapshot from the current catalogue.",
    ),
    (d.CreateBackup, FluentIcon.SAVE, "Create backup", "Creates a snapshot backup."),
)


def action_type_label(node: d.Action) -> str:
    """Return the translated action type shown on script cards."""
    return tr(
        next((title for cls, _, title, _ in ACTION_CHOICES if isinstance(node, cls)), "Action")
    )


def action_icon(node: d.Action):
    """Return the Fluent icon associated with an action definition."""
    return next(
        (icon for cls, icon, _, _ in ACTION_CHOICES if isinstance(node, cls)), FluentIcon.CODE
    )


def action_summary(node: d.Action, commands: dict[str, d.Command] | None = None) -> str:
    """Return a short, readable summary of the action's configured values."""
    commands = commands or {}
    if node.description.strip():
        return node.description.strip()
    if isinstance(node, d.ShowAlert):
        return _compact(node.message)
    if isinstance(node, d.RunCommand):
        command = commands.get(node.command_id)
        return command.name if command is not None else node.command_id
    if isinstance(node, (d.ReplaceText, d.ReplaceRegex)):
        path = node.target.path if node.target else ""
        needle = node.find if isinstance(node, d.ReplaceText) else node.pattern
        return _compact(f"{path}  ·  {needle} → {node.replacement}")
    if isinstance(node, d.SetIni):
        path = node.target.path if node.target else ""
        return _compact(f"{path}  ·  [{node.section}] {node.key}={node.value}")
    if isinstance(node, d.SetJson):
        path = node.target.path if node.target else ""
        value = json.dumps(node.value, ensure_ascii=False)
        return _compact(f"{path}  ·  {node.key}={value}")
    if isinstance(node, d.ExtractZip):
        return node.archive or node.custom_directory or tr("Working directory")
    if isinstance(node, d.InstallSnapshot):
        return node.snapshot_id
    if isinstance(node, d.CreateBackup):
        source = tr(node.source.value.replace("_", " ").capitalize())
        backup_type = tr(node.backup_type.value.replace("_", " ").capitalize())
        return _compact(f"{source}  ·  {backup_type}  ·  {node.catalogue_id} {node.snapshot_id}")
    return tr("Action")


def _compact(value: str) -> str:
    value = value.strip(" ·")
    return value if len(value) <= 120 else value[:117].rstrip() + "…"


class ScriptActionWizard(FormDialog):
    """Add an action only after its type, configuration, and review are complete."""

    def __init__(self, parent: QWidget, draft, *, catalogues=(), shareable=False, script=None):
        super().__init__(tr("Add action"), parent, translate=tr)
        self.widget.setMinimumWidth(820)
        self.widget.setMinimumHeight(min(680, max(580, parent.height() - 24)))
        self.draft = draft
        self.script = script
        self.result_links = ()
        self.result_bindings = ()
        self.input_pickers = {}
        self.catalogues = tuple(catalogues)
        self.shareable = shareable
        self.initial_changes = dict(draft.changes)
        self.initial_removals = dict(draft.removals)
        self.command_id = None
        self.step = 0
        self.action_type: type[d.Action] | None = None
        self.configured_type: type[d.Action] | None = None
        self.action_id = uuid4().hex
        self.result_action: d.Action | None = None

        self.stepper = QWidget(self)
        stepper_layout = QHBoxLayout(self.stepper)
        stepper_layout.setContentsMargins(0, 0, 0, 0)
        stepper_layout.setSpacing(10)
        self.step_labels = []
        self.step_lines = []
        for _ in range(6):
            column = QWidget(self.stepper)
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(8)
            label = StrongBodyLabel(column)
            line = QWidget(column)
            line.setFixedHeight(3)
            column_layout.addWidget(label)
            column_layout.addWidget(line)
            stepper_layout.addWidget(column, 1)
            self.step_labels.append((column, label))
            self.step_lines.append(line)
        self.viewLayout.insertWidget(1, self.stepper)
        self.viewLayout.insertSpacing(2, 12)

        self.pages = QStackedWidget(self)
        self._build_type_page()
        self.details_page, details = self._scroll_page(tr("Action details"))
        section = ActionSection(tr("Details"), self.details_page)
        self.name = LineEdit(section)
        self.name.setMinimumHeight(38)
        self.description = TextEdit(section)
        self.description.setMinimumHeight(90)
        field(section.fields, tr("Name"), self.name)
        field(section.fields, tr("Description"), self.description)
        details.addWidget(section)
        self.command_section = ActionSection(tr("Commands"), self.details_page)
        self.command_button = PushButton(tr("Select command"), self.command_section)
        self.command_button.clicked.connect(self._select_command)
        self.command_name = BodyLabel(self.command_section)
        self.command_name.setTextFormat(Qt.TextFormat.PlainText)
        self.command_name.setWordWrap(True)
        self.command_section.fields.addWidget(self.command_name)
        self.command_section.fields.addWidget(self.command_button)
        details.addWidget(self.command_section)
        self.input_page, input_layout = self._scroll_page(tr("Where should the inputs come from?"))
        source = ActionSection(tr("Input values"), self.input_page.widget())
        self.input_mode = ActionChoices(
            (
                (False, FluentIcon.EDIT, "Enter values myself"),
                (True, FluentIcon.LINK, "Use a previous node"),
            ),
            source,
        )
        self.source_node = ComboBox(source)
        self.source_node.setPlaceholderText(tr("Select a previous node"))
        source.fields.addWidget(self.input_mode)
        source.fields.addWidget(self.source_node)
        input_layout.addWidget(source)
        self.input_mode.changed.connect(lambda: self.source_node.setVisible(self.input_mode.value))
        self.source_node.hide()
        self.target_page, self.target_layout = self._scroll_page(tr("Choose the target file"))
        self.configure_page, self.configure_layout = self._scroll_page(tr("Configure the action"))
        self._build_review_page()
        self.viewLayout.insertWidget(self.viewLayout.count() - 1, self.pages, 1)

        self.yesButton.hide()
        self.cancelButton.hide()
        self.back_button = PushButton(tr("Back"), self.buttonGroup)
        self.back_button.clicked.connect(self._back)
        self.buttonLayout.addWidget(self.back_button)
        self.buttonLayout.addStretch(1)
        self.cancel_action = PushButton(tr("Cancel"), self.buttonGroup)
        self.cancel_action.clicked.connect(self.reject)
        self.buttonLayout.addWidget(self.cancel_action)
        self.forward_button = PrimaryPushButton(tr("Continue"), self.buttonGroup)
        self.forward_button.clicked.connect(self._forward)
        self.buttonLayout.addWidget(self.forward_button)
        self._show_step(0)

    def _build_type_page(self):
        page = QWidget(self.pages)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(SubtitleLabel(tr("Choose an action type"), page))
        intro = CaptionLabel(
            tr("The wizard guides setup before adding the action to the sequence."), page
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addWidget(StrongBodyLabel(tr("Action"), page))

        host = QWidget(page)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)
        self.type_cards = {}
        for index, (node_type, icon, title, description) in enumerate(ACTION_CHOICES):
            card = TriggerChoiceCard(icon, tr(title), tr(description), host)
            card.radio.toggled.connect(
                lambda checked, value=node_type: self._select_type(value) if checked else None
            )
            self.type_cards[node_type] = card
            grid.addWidget(card, index // 2, index % 2)
        layout.addWidget(host)
        layout.addStretch(1)
        self.pages.addWidget(page)
        self.type_page = page

    def _scroll_page(self, heading):
        page = SingleDirectionScrollArea(self.pages)
        page.setWidgetResizable(True)
        page.enableTransparentBackground()
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget(page)
        host.setObjectName("actionWizardPage")
        host.setStyleSheet("QWidget#actionWizardPage { background: transparent; }")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(2, 0, 14, 2)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(SubtitleLabel(heading, host))
        page.setWidget(host)
        self.pages.addWidget(page)
        return page, layout

    def _build_review_page(self):
        page, layout = self._scroll_page(tr("Review the action"))
        host = page.widget()
        intro = CaptionLabel(
            tr("The action enters the sequence only after you confirm this step."), host
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.review_panel = SimpleCardWidget(host)
        review_layout = QVBoxLayout(self.review_panel)
        review_layout.setContentsMargins(14, 14, 14, 14)
        review_layout.setSpacing(8)
        self.valid_badge = InfoBadge.success(tr("Configuration is valid"), self.review_panel)
        review_layout.addWidget(self.valid_badge, 0, Qt.AlignmentFlag.AlignLeft)
        self.review_title = SubtitleLabel(self.review_panel)
        review_layout.addWidget(self.review_title)
        self.review_type = CaptionLabel(self.review_panel)
        review_layout.addWidget(self.review_type)
        self.review_details = BodyLabel(self.review_panel)
        self.review_details.setTextFormat(Qt.TextFormat.PlainText)
        self.review_details.setWordWrap(True)
        review_layout.addWidget(self.review_details)
        layout.addWidget(self.review_panel)
        note = CaptionLabel(
            tr("After confirmation, the action is added to the end of the sequence."), host
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.review_page = page

    def _select_type(self, node_type: type[d.Action]):
        self.action_type = node_type
        for value, card in self.type_cards.items():
            card.set_selected(value is node_type)
        self._show_step(self.step)

    def _commands(self):
        resources = {key: record.definition for key, record in self.draft.base.definitions.items()}
        resources.update(self.draft.changes)
        for key in self.draft.removals:
            resources.pop(key, None)
        return {item.id: item for item in resources.values() if isinstance(item, d.Command)}

    def _select_command(self):
        dialog = DefinitionManagerDialog(
            self,
            self.draft,
            DefinitionKind.COMMAND,
            save_on_accept=False,
            shareable=self.shareable,
            select_command=True,
            command_id=self.command_id,
        )
        if dialog.exec():
            self.command_id = dialog.selected_command_id
            self._update_command()

    def _update_command(self):
        command = self._commands().get(self.command_id)
        self.command_name.setText(command.name if command else tr("No command selected"))

    @property
    def _steps(self):
        steps = [("Type", self.type_page), ("Details", self.details_page)]
        if self.action_type in INPUTS or self.action_type is d.InstallSnapshot:
            if self.script is not None and self.action_type in INPUTS:
                steps.append(("Input values", self.input_page))
            if self.action_type not in (
                d.CreateBackup,
                d.ShowAlert,
                d.InstallSnapshot,
                d.ExtractZip,
            ):
                steps.append(("Target file", self.target_page))
            steps.append(("Configure", self.configure_page))
        steps.append(("Review", self.review_page))
        return steps

    def _prepare_configuration(self):
        if self.configured_type is self.action_type:
            return
        if self.configured_type is d.RunCommand:
            self._restore_draft()
            self.command_id = None
        self.configured_type = self.action_type
        self.command_section.setVisible(self.action_type is d.RunCommand)
        self.input_pickers.clear()
        self.source_node.clear()
        candidate_fields = INPUTS.get(self.action_type, {}).values()
        for position, source in enumerate(self.script.nodes if self.script else (), 1):
            if any(
                compatible(value, target)
                for value in outputs(source).values()
                for target in candidate_fields
            ):
                self.source_node.addItem(f"{position}. {source.name}", userData=source.id)
        self.source_node.setCurrentIndex(-1)
        self.input_mode.group.button(0).setChecked(True)
        option = self.input_mode.group.button(1)
        option.parentWidget().setEnabled(bool(self.source_node.count()))
        option.parentWidget().setToolTip(
            "" if self.source_node.count() else tr("There are no compatible previous nodes.")
        )
        self._update_command()
        for layout in (self.target_layout, self.configure_layout):
            while layout.count() > 1:
                widget = layout.takeAt(1).widget()
                widget.hide()
                widget.deleteLater()
        if self.action_type is d.RunCommand:
            return
        if self.action_type is d.ExtractZip:
            self.zip_fields = ZipExtractionFields(self.configure_page.widget())
            self.configure_layout.addWidget(self.zip_fields)
            self._add_picker("archive", self.zip_fields.archive, self.zip_fields.archive_row)
            return
        if self.action_type is d.InstallSnapshot:
            section = ActionSection(tr("Install snapshot"), self.configure_page.widget())
            self.install_references = SnapshotReferences(self.catalogues, section)
            section.fields.addWidget(self.install_references)
            if len(self.catalogues) == 1:
                catalogue = self.install_references.catalogue
                catalogue.value = self.catalogues[0].id
                catalogue.button.setText(catalogue.label)
                catalogue.changed.emit()
                catalogue.hide()
            self.configure_layout.addWidget(section)
            return
        if self.action_type is d.CreateBackup:
            self._build_backup_options()
            return
        if self.action_type is d.ShowAlert:
            settings = ActionSection(tr("Message"), self.configure_page.widget())
            self.alert_message = TextEdit(settings)
            self.alert_message.setMinimumHeight(116)
            settings.fields.addWidget(self._input_row("message", self.alert_message, settings))
            self.configure_layout.addWidget(settings)
            return
        self.target = ActionFileTarget(self.catalogues, self.target_page.widget())
        self.target_layout.addWidget(self.target)
        self._add_picker("path", self.target.path, self.target.path_row)
        settings = ActionSection(tr("Action settings"), self.configure_page.widget())
        self.configure_layout.addWidget(settings)
        fields = {
            d.ReplaceText: (("find", "Find"), ("replacement", "Replace with")),
            d.ReplaceRegex: (("pattern", "Pattern"), ("replacement", "Replace with")),
            d.SetIni: (("section", "Section"), ("key", "Key"), ("value", "Value")),
            d.SetJson: (("key", "Key"), ("value", "JSON value")),
        }[self.action_type]
        self.values = {}
        for key, label in fields:
            widget = (
                TextEdit(settings)
                if self.action_type is d.SetJson and key == "value"
                else LineEdit(settings)
            )
            widget.setMinimumHeight(90 if isinstance(widget, TextEdit) else 36)
            field(settings.fields, tr(label), self._input_row(key, widget, settings))
            self.values[key] = widget
        if self.action_type is d.ReplaceRegex:
            self.first_only = CheckBox(tr("Replace first match only"), settings)
            self.first_only.setChecked(True)
            settings.fields.addWidget(self.first_only)
            self.linked_boolean = LineEdit(settings)
            self.linked_boolean.setPlaceholderText(tr("Linked value"))
            self.boolean_row = self._input_row("first_only", self.linked_boolean, settings)
            self.boolean_row.hide()
            settings.fields.addWidget(self.boolean_row)

    def _build_backup_options(self):
        target = ActionSection(tr("Snapshot source"), self.configure_page.widget())
        self.backup_source = ActionChoices(
            (
                (d.TargetSource.CONFIGURED, FluentIcon.LIBRARY, "Specific snapshot"),
                (d.TargetSource.EVENT, FluentIcon.HISTORY, "Snapshot from the trigger"),
            ),
            target,
        )
        target.fields.addWidget(self.backup_source)
        references = self.backup_references = SnapshotReferences(self.catalogues, target)
        target.fields.addWidget(references)
        self.linked_snapshot = LineEdit(target)
        self.linked_snapshot.setPlaceholderText(tr("Linked snapshot"))
        self.snapshot_row = self._input_row("snapshot", self.linked_snapshot, target)
        self.snapshot_row.hide()
        target.fields.addWidget(self.snapshot_row)
        self.backup_source.changed.connect(
            lambda: references.setVisible(self.backup_source.value is d.TargetSource.CONFIGURED)
        )
        self.configure_layout.addWidget(target)
        backup = ActionSection(tr("Backup type"), self.configure_page.widget())
        self.backup_type = ActionChoices(
            (
                (d.BackupType.SNAPSHOT, FluentIcon.SAVE, "Stored snapshot"),
                (d.BackupType.LOCAL_FOLDERS, FluentIcon.FOLDER, "Local folders"),
            ),
            backup,
        )
        backup.fields.addWidget(self.backup_type)
        self.configure_layout.addWidget(backup)

    def _add_picker(self, field_name, editor, layout):
        picker = OutputPicker(editor, editor.parentWidget())
        layout.addWidget(picker, 0, Qt.AlignmentFlag.AlignTop)
        self.input_pickers[field_name] = picker

    def _input_row(self, field_name, editor, parent):
        row = QWidget(parent)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(editor, 1)
        self._add_picker(field_name, editor, layout)
        return row

    def _chosen_links(self):
        if self.script is None or not self.input_mode.value:
            return ()
        if not (source_id := self.source_node.currentData()):
            raise ValueError(tr("Select a previous node"))
        return (d.DataLink(source_id, self.action_id),)

    def _configure_pickers(self):
        links = self._chosen_links()
        action = self.action_type(self.action_id, self.name.text())
        graph = replace(self.script, nodes=(*self.script.nodes, action), data_links=links)
        for field_name, picker in self.input_pickers.items():
            picker.set_source(graph if links else None, action, field_name)
        for key, row in (("first_only", "boolean_row"), ("snapshot", "snapshot_row")):
            if key in self.input_pickers:
                getattr(self, row).setVisible(bool(self.input_pickers[key].options))

    def _bindings(self):
        bound = []
        for field_name, picker in self.input_pickers.items():
            if not picker.options:
                continue
            editor = picker.editor
            text = editor.toPlainText() if isinstance(editor, TextEdit) else editor.text()
            parts = parse_expression(text, picker.options)
            if any(isinstance(part, d.OutputReference) for part in parts):
                bound.append(d.FieldBinding(self.action_id, field_name, parts))
            elif text.strip() and field_name in ("first_only", "snapshot"):
                raise ValueError(tr("Choose a linked value or clear the field."))
        return tuple(bound)

    def _make_action(self, bindings=()):
        cls = self.action_type
        common = dict(
            id=self.action_id,
            name=self.name.text().strip(),
            description=self.description.toPlainText().strip(),
        )
        if cls is d.RunCommand:
            return cls(**common, command_id=self.command_id)
        bound = {item.field for item in bindings}
        if cls is d.ShowAlert:
            return cls(
                **common, message="" if "message" in bound else self.alert_message.toPlainText()
            )
        if cls is d.ExtractZip:
            return cls(**common, **self.zip_fields.parameters(linked_archive="archive" in bound))
        if cls is d.InstallSnapshot:
            refs = self.install_references
            refs.require_selection()
            return cls(**common, catalogue_id=refs.catalogue.value, snapshot_id=refs.snapshot.value)
        if cls is d.CreateBackup:
            configured = (
                self.backup_source.value is d.TargetSource.CONFIGURED and "snapshot" not in bound
            )
            references = self.backup_references
            if configured:
                references.require_selection()
            return cls(
                **common,
                source=self.backup_source.value,
                backup_type=self.backup_type.value,
                catalogue_id=references.catalogue.value if configured else "",
                snapshot_id=references.snapshot.value if configured else "",
            )
        values = {
            key: widget.toPlainText() if isinstance(widget, TextEdit) else widget.text()
            for key, widget in self.values.items()
        }
        if cls is d.ReplaceRegex:
            values["first_only"] = self.first_only.isChecked()
        if cls is d.SetJson and "value" in bound:
            values["value"] = None
        elif cls is d.SetJson:

            def invalid_constant(_):
                raise ValueError(tr("Invalid JSON value"))

            try:
                values["value"] = json.loads(values["value"], parse_constant=invalid_constant)
            except json.JSONDecodeError as error:
                raise ValueError(
                    tr(
                        "Correct the JSON value at line {line}, column {column}.",
                        line=error.lineno,
                        column=error.colno,
                    )
                ) from error
        return cls(**common, target=None if "path" in bound else self.target.value(), **values)

    def _forward(self):
        steps = self._steps
        page = steps[self.step][1]
        if page is self.review_page:
            self._finish()
            return
        try:
            if page is self.type_page:
                if self.action_type is None:
                    raise ValueError(tr("Choose an action type before continuing."))
                self._prepare_configuration()
            elif page is self.details_page:
                if not self.name.text().strip():
                    raise ValueError(tr("Enter a node name."))
                if self.action_type is d.RunCommand and self.command_id not in self._commands():
                    raise ValueError(tr("Select a command."))
            elif page is self.input_page:
                self._configure_pickers()
            elif page is self.target_page:
                picker = self.input_pickers["path"]
                parts = (
                    parse_expression(self.target.path.text(), picker.options)
                    if picker.options
                    else ()
                )
                if not any(isinstance(part, d.OutputReference) for part in parts):
                    validate_file_target(self.target.value())
            if steps[self.step + 1][1] is self.review_page:
                bindings = self._bindings()
                links = self._chosen_links()
                node = self._make_action(bindings)
                now = datetime.now(timezone.utc)
                earlier = self.script.nodes if self.script else ()
                graph = d.Script(
                    "preview",
                    "Preview",
                    "",
                    now,
                    now,
                    (*earlier, node),
                    data_links=links,
                    field_bindings=bindings,
                )
                validate_structure(graph, node_id=node.id)
                self._show_review(node)
                self._reviewed_links, self._reviewed_bindings = links, bindings
                self._reviewed_action = node
        except (ValueError, TypeError) as error:
            self.show_error(describe_script_error(error))
            return
        self._show_step(self.step + 1)

    def _finish(self):
        self.result_action = self._reviewed_action
        self.result_links = self._reviewed_links
        self.result_bindings = self._reviewed_bindings
        super().accept()

    def _show_review(self, node: d.Action):
        self.review_title.setText(node.name)
        self.review_type.setText(action_type_label(node))
        summary = action_summary(replace(node, description=""), self._commands())
        if isinstance(node, d.ShowAlert):
            summary = self.alert_message.toPlainText()
        elif isinstance(node, d.ExtractZip):
            folder = node.custom_directory or tr("Working directory")
            summary = " → ".join((self.zip_fields.archive.text(), folder))
            if node.replace_contents:
                summary += "\n" + tr("Replace contents")
        elif isinstance(node, d.InstallSnapshot):
            summary = self.install_references.snapshot.label
        elif isinstance(node, d.CreateBackup):
            labels = [tr(node.backup_type.value.replace("_", " ").capitalize())]
            if node.source is d.TargetSource.CONFIGURED:
                refs = self.backup_references
                labels.extend((refs.catalogue.label, refs.snapshot.label))
            else:
                labels.append(tr("Snapshot from the trigger"))
            summary = " · ".join(labels)
        elif isinstance(node, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson)):
            target = self.target
            if node.target and node.target.location is d.FileLocation.SNAPSHOT_FOLDER:
                labels = [target.folder.label]
                if node.target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT:
                    labels[:0] = [
                        target.references.catalogue.label,
                        target.references.snapshot.label,
                    ]
                summary = " · ".join((*labels, summary))
        if self._chosen_links():
            source = self.source_node.currentText()
            summary = "\n".join(filter(None, (summary, tr("Input source") + " · " + source)))
        self.review_details.setText("\n".join(filter(None, (node.description, summary))))

    def _restore_draft(self):
        self.draft.changes = dict(self.initial_changes)
        self.draft.removals = dict(self.initial_removals)

    def reject(self):
        self._restore_draft()
        super().reject()

    def _back(self):
        if self.step > 0:
            self._show_step(self.step - 1)

    def _show_step(self, step: int):
        self.step = step
        steps = self._steps
        self.pages.setCurrentWidget(steps[step][1])
        for index, (column, label) in enumerate(self.step_labels):
            column.setVisible(index < len(steps))
            if index < len(steps):
                key = steps[index][0]
                label.setText(("✓ " if index < step else f"{index + 1}  ") + tr(key))
            self.step_lines[index].setStyleSheet(
                "background: #50F3D5;" if index == step else "background: palette(mid);"
            )
        self.back_button.setEnabled(step > 0)
        self.forward_button.setText(
            tr("Add action")
            if step == len(steps) - 1
            else tr("Review")
            if step == len(steps) - 2
            else tr("Continue")
        )
        self.forward_button.setEnabled(step != 0 or self.action_type is not None)
        self.show_error("")
