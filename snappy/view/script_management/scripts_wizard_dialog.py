"""Guided Fluent dialog for creating or editing a script."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.snap import Snapshot
from pylizlib.qtfw.ui import CardChoices, CardOption, WizardDialog
from pylizlib.qtfw.ui.forms import ValidationMessage, field, paragraph, path_picker
from pylizlib.qtfw.ui.selection import ReferenceDialog, ReferencePicker
from pylizlib.qtfw.widgets.input import MultiSelectionComboBox
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    FluentIcon,
    LineEdit,
    ListWidget,
    PlainTextEdit,
    PushButton,
    SimpleCardWidget,
    StrongBodyLabel,
)

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.script_management.domain import (
    LIVE_SNAPSHOT_TRIGGERS,
    CreateBackup,
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplaceLocation,
    ReplacementRule,
    ReplaceText,
    RunCommands,
    Script,
    ScriptConfiguration,
    Trigger,
    Variable,
)
from snappy.model.script_management.storage import validate_configuration
from snappy.view.script_management.scripts_command_editor_dialog import CommandEditor
from snappy.view.util.scripts_presentation import ScriptPresentation

_TRIGGER_ICONS = {
    Trigger.SNAPSHOT_INSTALLED: FluentIcon.DOWNLOAD,
    Trigger.SNAPSHOT_CREATED: FluentIcon.ADD,
    Trigger.SNAPSHOT_EDITED: FluentIcon.EDIT,
    Trigger.SNAPSHOT_DELETED: FluentIcon.DELETE,
    Trigger.SNAPSHOT_DUPLICATED: FluentIcon.COPY,
    Trigger.LOCAL_FOLDERS_UPDATED: FluentIcon.SYNC,
    Trigger.BACKUP_CREATED: FluentIcon.SAVE,
    Trigger.BACKUP_DELETED: FluentIcon.REMOVE,
}

_STEPS = ("Script", "Launch", "Action", "Setup", "Review")
_SETUP_STEP = _STEPS.index("Setup")


class ScriptWizard(WizardDialog):
    def __init__(
        self,
        config: ScriptConfiguration,
        catalogue_path: Path,
        snapshots: list[Snapshot],
        parent: QWidget,
        script: Script | None = None,
        *,
        save_variable: Callable[[Variable], None] | None = None,
    ):
        super().__init__(
            "Edit script" if script else "Create script",
            _STEPS,
            parent,
            translate=tr,
            finish_text="Save",
            size=(
                min(760, max(470, parent.width() - 48)),
                min(680, max(410, parent.height() - 48)),
            ),
        )
        self.back.setIcon(FluentIcon.LEFT_ARROW)
        self.original = script
        self.script_id = script.id if script else uuid4().hex
        self.catalogue_path = catalogue_path
        self.snapshots = {snapshot.id: snapshot for snapshot in snapshots}
        self.snapshot_options = [
            (snapshot.id, f"{snapshot.name}  ·  {snapshot.id}") for snapshot in snapshots
        ]
        self.result_config: ScriptConfiguration | None = None

        self._build_identity()
        self._build_launch()
        self._build_action()
        self._build_setup(config, save_variable)
        self._build_review()

        self.kind.changed.connect(self._refresh_mode)
        self.mode.changed.connect(self._refresh_launch)
        self.trigger.changed.connect(self._refresh_launch)
        self.action.changed.connect(self._refresh_action)
        self.kind.select("internal")
        self.mode.select("manual")
        self.trigger.select(Trigger.SNAPSHOT_INSTALLED)
        self.backup_type.select("captured")
        if script is not None:
            self._load_script(script)
        self.start()

    def _build_identity(self):
        page, body = self.add_step_page(
            tr("Script details"), tr("Name the script and choose what it can do.")
        )
        self.name = LineEdit(page)
        self.name.setPlaceholderText(tr("e.g. Configure local paths"))
        field(body, tr("Name"), self.name)
        self.name_error = ValidationMessage(page)
        body.addWidget(self.name_error)
        self.name.textChanged.connect(lambda _: self.name_error.show_message(""))
        self.kind = CardChoices(
            (
                CardOption(
                    "internal",
                    tr("Internal script"),
                    FluentIcon.APPLICATION,
                    tr("Use an action built into Snappy."),
                ),
                CardOption(
                    "shell",
                    tr("Custom script"),
                    FluentIcon.COMMAND_PROMPT,
                    tr("Run an ordered sequence of shell commands."),
                ),
            ),
            page,
        )
        field(body, tr("Script type"), self.kind)

    def _build_launch(self):
        page, body = self.add_step_page(
            tr("When should it run?"), tr("Choose how Snappy starts this script.")
        )
        self.mode = CardChoices(
            (
                CardOption(
                    "manual", tr("Manually"), FluentIcon.PLAY, tr("Start it from the Scripts page.")
                ),
                CardOption(
                    "automatic",
                    tr("On trigger"),
                    FluentIcon.SYNC,
                    tr("Start it after a selected operation succeeds."),
                ),
            ),
            page,
            columns=2,
        )
        field(body, tr("Run"), self.mode)
        self.shell_note = paragraph(tr("Shell scripts can only run manually."), page)
        body.addWidget(self.shell_note)
        self.trigger_settings = QWidget(page)
        settings = QVBoxLayout(self.trigger_settings)
        settings.setContentsMargins(0, 5, 0, 0)
        settings.setSpacing(9)
        self.enabled = CardChoices(
            (
                CardOption(
                    "enabled",
                    tr("Activate immediately"),
                    FluentIcon.ACCEPT,
                    tr("The script runs automatically when its trigger occurs."),
                ),
                CardOption(
                    "disabled",
                    tr("Keep disabled"),
                    FluentIcon.PAUSE,
                    tr("Enable the script manually from the Scripts page when ready."),
                ),
            ),
            self.trigger_settings,
            columns=2,
        )
        self.enabled.select("enabled")
        field(settings, tr("Script activation status"), self.enabled)
        self.trigger = CardChoices(
            (
                CardOption(key, tr(name), _TRIGGER_ICONS[key])
                for key, name in ScriptPresentation.TRIGGER_NAMES.items()
            ),
            self.trigger_settings,
            columns=2,
        )
        field(settings, tr("Trigger"), self.trigger)
        self.filters = _TriggerFilters(self.snapshot_options, self, self.trigger_settings)
        settings.addWidget(self.filters)
        body.addWidget(self.trigger_settings)

    def _build_action(self):
        page, body = self.add_step_page(
            tr("Choose an action"), tr("Choose what the script will do.")
        )
        self.action = CardChoices(
            (
                CardOption("replace", tr("Replace text in a file"), FluentIcon.EDIT),
                CardOption("backup", tr("Create snapshot backup"), FluentIcon.SAVE),
            ),
            page,
            columns=2,
        )
        body.addWidget(self.action)
        self.shell_action = CardChoices(
            (CardOption("shell", tr("Shell commands"), FluentIcon.COMMAND_PROMPT),), page
        )
        self.shell_action.select("shell")
        body.addWidget(self.shell_action)

    def _build_setup(
        self, config: ScriptConfiguration, save_variable: Callable[[Variable], None] | None
    ):
        page, body = self.add_step_page(
            tr("Configure the action"), tr("Set the target and what this script will do.")
        )
        self.text_panel = self._build_text_panel(page)
        self.backup_panel = self._build_backup_panel(page)
        self.command_panel = QWidget(page)
        commands = QVBoxLayout(self.command_panel)
        commands.setContentsMargins(0, 0, 0, 0)
        self.sequence = _CommandSequence(config, self, self.command_panel, save_variable)
        commands.addWidget(self.sequence)
        self.directory = LineEdit(self.command_panel)
        self.directory.setPlaceholderText(tr("Snappy Scripts folder"))
        field(
            commands,
            tr("Working directory"),
            path_picker(self.directory, self.command_panel, directory=True, translate=tr),
        )
        self.catalogue_scope_note = paragraph(
            tr(
                "This script will run only for events in the destination catalogue ({path}).",
                path=self.catalogue_path,
            ),
            page,
        )
        self.catalogue_scope_note.hide()
        body.addWidget(self.catalogue_scope_note)
        self.backup_snapshot.changed.connect(self._refresh_catalogue_scope)
        for panel in (self.text_panel, self.backup_panel, self.command_panel):
            body.addWidget(panel)

    def _build_text_panel(self, parent: QWidget):
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.location = CardChoices(
            (
                CardOption(
                    ReplaceLocation.TRIGGER, tr("Snapshot from the trigger"), FluentIcon.LIBRARY
                ),
                CardOption(ReplaceLocation.LOCAL, tr("Local file"), FluentIcon.DOCUMENT),
                CardOption(ReplaceLocation.SNAPSHOT, tr("Specific snapshot"), FluentIcon.FOLDER),
            ),
            panel,
            columns=3,
        )
        self.location.select(ReplaceLocation.LOCAL)
        self.location.changed.connect(self._refresh_text_target)
        field(layout, tr("Where to apply changes"), self.location)
        self.local_target = QWidget(panel)
        local = QVBoxLayout(self.local_target)
        local.setContentsMargins(0, 0, 0, 0)
        self.file = LineEdit(self.local_target)
        field(local, tr("Local file"), path_picker(self.file, self.local_target, translate=tr))

        self.trigger_target = QWidget(panel)
        automatic = QVBoxLayout(self.trigger_target)
        automatic.setContentsMargins(0, 0, 0, 0)
        self.target_snapshot = ReferencePicker(
            tr("Select snapshot"),
            tr("Choose a snapshot"),
            self,
            self.trigger_target,
            translate=tr,
        )
        self.target_snapshot.set_options(self.snapshot_options)
        self.target_snapshot.changed.connect(self._refresh_folders)
        self.folder = ReferencePicker(
            tr("Select associated folder"),
            tr("Choose an associated folder"),
            self,
            self.trigger_target,
            translate=tr,
        )
        self.relative = LineEdit(self.trigger_target)
        self.relative.setPlaceholderText("config/settings.json")
        self.specific_target = QWidget(self.trigger_target)
        specific = QVBoxLayout(self.specific_target)
        specific.setContentsMargins(0, 0, 0, 0)
        field(specific, tr("Snapshot"), self.target_snapshot)
        self.folder_scope = CardChoices(
            (
                CardOption("all", tr("All associated folders"), FluentIcon.FOLDER),
                CardOption("one", tr("One associated folder"), FluentIcon.CHECKBOX),
            ),
            self.specific_target,
            columns=2,
        )
        field(specific, tr("Associated folders"), self.folder_scope)
        self.folder_scope.select("all")
        self.folder.setVisible(False)
        self.folder_scope.changed.connect(lambda value: self.folder.setVisible(value == "one"))
        specific.addWidget(self.folder)
        specific.addWidget(
            paragraph(
                tr("The file is changed in the local folders associated with this snapshot."),
                self.specific_target,
            )
        )
        automatic.addWidget(self.specific_target)
        self.trigger_folders = QWidget(self.trigger_target)
        installed = QVBoxLayout(self.trigger_folders)
        installed.setContentsMargins(0, 0, 0, 0)
        field(
            installed,
            tr("All associated folders"),
            paragraph(
                tr(
                    "The relative file will be updated wherever it exists in the installed folders."
                ),
                self.trigger_folders,
            ),
        )
        automatic.addWidget(self.trigger_folders)
        field(automatic, tr("Relative file"), self.relative)

        layout.addWidget(self.local_target)
        layout.addWidget(self.trigger_target)
        self.replacement_editor = _ReplacementEditor(panel)
        layout.addWidget(self.replacement_editor)
        return panel

    def _build_backup_panel(self, parent: QWidget):
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.backup_snapshot = ReferencePicker(
            tr("Select snapshot"),
            tr("Choose a snapshot"),
            self,
            panel,
            translate=tr,
        )
        field(layout, tr("Snapshot"), self.backup_snapshot)
        self.backup_type = CardChoices(
            (
                CardOption(
                    "captured",
                    tr("Stored snapshot"),
                    FluentIcon.ZIP_FOLDER,
                    tr("Back up the captured copy in the catalogue."),
                ),
                CardOption(
                    "local",
                    tr("Local folders"),
                    FluentIcon.FOLDER,
                    tr("Back up the current files on this computer."),
                ),
            ),
            panel,
        )
        field(layout, tr("Backup source"), self.backup_type)
        return panel

    def _build_review(self):
        page, body = self.add_step_page(
            tr("Review your script"), tr("Check the settings before saving.")
        )
        card = SimpleCardWidget(page)
        card.setBorderRadius(8)
        self.review_rows = QGridLayout(card)
        self.review_rows.setContentsMargins(18, 16, 18, 16)
        self.review_rows.setHorizontalSpacing(20)
        self.review_rows.setVerticalSpacing(12)
        self.review_rows.setColumnStretch(1, 1)
        body.addWidget(card)

    def _refresh_mode(self):
        shell = self.kind.value() == "shell"
        if shell:
            self.mode.select("manual")
        self.mode.cards["automatic"].setEnabled(not shell)
        self.shell_note.setVisible(shell)
        self._refresh_launch()

    def _current_trigger(self) -> Trigger | None:
        if self.mode.value() == "automatic" and self.trigger.value():
            return Trigger(self.trigger.value())
        return None

    def _refresh_launch(self):
        trigger = self._current_trigger()
        self.trigger_settings.setVisible(self.mode.value() == "automatic")
        dynamic = (
            [("", tr("Snapshot from the trigger"))] if trigger in LIVE_SNAPSHOT_TRIGGERS else []
        )
        self.backup_snapshot.set_options([*dynamic, *self.snapshot_options], single_default=True)
        if dynamic and self.backup_snapshot.value is None:
            self.backup_snapshot.select("")

        if not self.action.value():
            self.action.select("replace")
        self._refresh_action()

    def _refresh_action(self):
        shell = self.kind.value() == "shell"
        selected = self.action.value()
        self.action.setVisible(not shell)
        self.shell_action.setVisible(shell)
        self.text_panel.setVisible(not shell and selected == "replace")
        self.backup_panel.setVisible(not shell and selected == "backup")
        self.command_panel.setVisible(shell)
        self._refresh_text_target()
        self._refresh_folders()

    def _refresh_text_target(self, _value: str = ""):
        trigger_available = self._current_trigger() == Trigger.SNAPSHOT_INSTALLED
        self.location.cards[ReplaceLocation.TRIGGER].setEnabled(trigger_available)
        location = self.location.value()
        if location == ReplaceLocation.TRIGGER and not trigger_available:
            self.location.select(ReplaceLocation.LOCAL)
            return
        self.local_target.setVisible(location == ReplaceLocation.LOCAL)
        self.trigger_target.setVisible(location != ReplaceLocation.LOCAL)
        self.specific_target.setVisible(location == ReplaceLocation.SNAPSHOT)
        self.trigger_folders.setVisible(location == ReplaceLocation.TRIGGER)
        self._refresh_catalogue_scope()

    def _has_fixed_target(self) -> bool:
        if self.kind.value() == "shell":
            return False
        if self.action.value() == "replace":
            return self.location.value() == ReplaceLocation.SNAPSHOT
        return self.action.value() == "backup" and bool(self.backup_snapshot.value)

    def _refresh_catalogue_scope(self):
        restricted = self._current_trigger() is not None and self._has_fixed_target()
        self.filters.restrict_catalogue(restricted)
        self.catalogue_scope_note.setVisible(restricted)

    def _refresh_folders(self):
        if not hasattr(self, "folder"):
            return
        snapshot = self.snapshots.get(self.target_snapshot.value or "")
        folders = (
            [
                (association.folder_id, str(association.original_path))
                for association in snapshot.directories
            ]
            if snapshot
            else []
        )
        # Keep a stored reference visible if the same snapshot currently lacks it.
        retained = self.folder.value
        keep_unavailable = (
            self.original is not None
            and isinstance(self.original.action, ReplaceText)
            and retained == self.original.action.folder_id
            and self.target_snapshot.value
            == (self.original.action.snapshot_id or self.original.snapshot_id)
        )
        self.folder.set_options(folders, single_default=not keep_unavailable)
        if keep_unavailable and retained not in self.folder.options:
            self.folder.select(retained, unavailable=tr("{name} (unavailable)", name=retained))

    def _load_script(self, script: Script):
        self.name.setText(script.name)
        self.enabled.select("enabled" if script.enabled else "disabled")
        self.kind.select("shell" if isinstance(script.action, RunCommands) else "internal")
        if script.trigger is not None:
            self.mode.select("automatic")
            self.trigger.select(script.trigger)
        action = script.action
        ids = script.snapshot_ids
        if script.snapshot_id and not ids:
            ids = (script.snapshot_id,)
        self.filters.load(bool(script.catalogue_path), ids, script.snapshot_tags)
        if isinstance(action, ReplaceText):
            self.action.select("replace")
            self.replacement_editor.load(action.rule)
            location = action.location
            target_id = action.snapshot_id
            if location == ReplaceLocation.TRIGGER and script.snapshot_id and action.folder_id:
                location = ReplaceLocation.SNAPSHOT
                target_id = script.snapshot_id
            self.location.select(location)
            if location == ReplaceLocation.LOCAL:
                self.file.setText(action.path)
            else:
                self.relative.setText(action.path)
                if location == ReplaceLocation.SNAPSHOT:
                    self.target_snapshot.select(target_id, unavailable=target_id)
                    self.folder_scope.select("one" if action.folder_id else "all")
                    self.folder.select(
                        action.folder_id or None,
                        unavailable=tr("{name} (unavailable)", name=action.folder_id),
                    )
        elif isinstance(action, CreateBackup):
            self.action.select("backup")
            self.backup_snapshot.select(
                action.snapshot_id, unavailable=tr("{name} (unavailable)", name=action.snapshot_id)
            )
            self.backup_type.select("local" if action.local else "captured")
        else:
            self.sequence.ids = list(action.command_ids)
            self.sequence.reload()
            self.directory.setText(action.working_directory)

    def _make_script(self) -> Script:
        trigger = self._current_trigger()
        snapshot_ids, snapshot_tags = self.filters.selection() if trigger else ((), ())
        if self.kind.value() == "shell":
            action = RunCommands(tuple(self.sequence.ids), self.directory.text().strip())
        elif self.action.value() == "replace":
            location = ReplaceLocation(self.location.value())
            target_id = ""
            folder_id = ""
            if location == ReplaceLocation.SNAPSHOT:
                target_id = self.target_snapshot.value or ""
                if self.folder_scope.value() == "one":
                    folder_id = self.folder.value or ""
                    if not folder_id:
                        raise ValueError(tr("Choose an associated folder."))
            path = self.file.text() if location == ReplaceLocation.LOCAL else self.relative.text()
            action = ReplaceText(
                path.strip(), self.replacement_editor.rule(), folder_id, location, target_id
            )
        else:
            if self.backup_snapshot.value is None:
                raise ValueError(tr("Choose a snapshot to back up."))
            action = CreateBackup(self.backup_snapshot.value, self.backup_type.value() == "local")
        scoped = self._has_fixed_target() or (
            trigger is not None and self.filters.scope.value() == "current"
        )
        return Script(
            self.script_id,
            self.name.text().strip(),
            action,
            trigger,
            trigger is None or self.enabled.value() == "enabled",
            str(self.catalogue_path) if scoped else "",
            snapshot_ids=snapshot_ids,
            snapshot_tags=snapshot_tags,
        )

    def step_changed(self, step: int) -> None:
        self.name_error.show_message("")
        if step == 0:
            self.name.setFocus()

    def validate_step(self, step: int) -> bool:
        if step == 0 and not self.name.text().strip():
            self.name_error.show_message(tr("Enter a script name."))
            self.name.setFocus()
            return False
        if step < _SETUP_STEP:
            return True
        try:
            script = self._make_script()
            config = self.sequence.config
            scripts = tuple(script if item.id == script.id else item for item in config.scripts)
            if self.original is None:
                scripts = (*scripts, script)
            candidate = replace(config, scripts=scripts)
            validate_configuration(candidate)
        except ValueError as error:
            self.error.show_message(str(error))
            return False
        if step == _SETUP_STEP:
            self._render_review(script)
            return True
        self.result_config = candidate
        return True

    def _render_review(self, script: Script):
        while (item := self.review_rows.takeAt(0)) is not None:
            if (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()
        mode = (
            tr(ScriptPresentation.TRIGGER_NAMES[script.trigger])
            if script.trigger
            else tr("Manually")
        )
        rows = [
            (tr("Name"), script.name),
            (tr("Run"), mode),
            (tr("Action"), ScriptPresentation.action_name(script)),
        ]
        if script.trigger is not None:
            rows.append((tr("Status"), tr("Enabled") if script.enabled else tr("Disabled")))
        if script.catalogue_path:
            rows.append((tr("Catalogue"), script.catalogue_path))
        action = script.action
        if isinstance(action, ReplaceText):
            if action.location == ReplaceLocation.TRIGGER:
                rows.append((tr("Where to apply changes"), tr("Snapshot from the trigger")))
            elif action.location == ReplaceLocation.SNAPSHOT:
                rows.append((tr("Snapshot"), self.target_snapshot.label()))
            if action.location != ReplaceLocation.LOCAL:
                rows.append(
                    (
                        tr("Associated folders"),
                        self.folder.label() if action.folder_id else tr("All associated folders"),
                    )
                )
            rows.append((tr("File"), action.path))
            rows.extend(_ReplacementEditor.replacement_details(action.rule))
        elif isinstance(action, CreateBackup):
            rows.extend(
                (
                    (tr("Snapshot"), self.backup_snapshot.label()),
                    (
                        tr("Backup source"),
                        tr("Local folders") if action.local else tr("Stored snapshot"),
                    ),
                )
            )
        else:
            names = {command.id: command.name for command in self.sequence.config.commands}
            rows.extend(
                (
                    (
                        tr("Command sequence"),
                        "\n".join(
                            f"{i}. {names[key]}" for i, key in enumerate(action.command_ids, 1)
                        ),
                    ),
                    (
                        tr("Working directory"),
                        action.working_directory or tr("Snappy Scripts folder"),
                    ),
                )
            )
        if script.trigger:
            rows.append(
                (
                    tr("Catalogue filter"),
                    tr("Current catalogue only") if script.catalogue_path else tr("All catalogues"),
                )
            )
            names = [
                self.snapshots[key].name if key in self.snapshots else key
                for key in script.snapshot_ids
            ]
            rows.append(
                (
                    tr("Snapshot filter"),
                    ", ".join(names or list(script.snapshot_tags)) or tr("Any snapshot"),
                )
            )
        for index, (label, value) in enumerate(rows):
            heading = StrongBodyLabel(label, self)
            heading.setWordWrap(True)
            text = BodyLabel(value, self)
            text.setTextFormat(Qt.TextFormat.PlainText)
            text.setWordWrap(True)
            text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.review_rows.addWidget(heading, index, 0, Qt.AlignmentFlag.AlignTop)
            self.review_rows.addWidget(text, index, 1)


class _CommandSequence(QWidget):
    """Choose, create and arrange the shell commands of a manual script."""

    def __init__(
        self,
        config: ScriptConfiguration,
        wizard: QWidget,
        parent: QWidget,
        save_variable: Callable[[Variable], None] | None = None,
    ):
        super().__init__(parent)
        self.config = config
        self.wizard = wizard
        self.save_variable = save_variable
        self.ids: list[str] = []
        self.list = ListWidget(self)
        self.list.setFixedHeight(132)
        self.empty = CaptionLabel(tr("Add commands in the order they should run."), self)
        self.empty.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(StrongBodyLabel(tr("Command sequence"), self))
        add_bar = QHBoxLayout()
        self.add = PushButton(tr("Add command"), self, FluentIcon.ADD)
        self.add.clicked.connect(self._choose)
        new = PushButton(tr("New command"), self)
        new.clicked.connect(self._create)
        add_bar.addWidget(self.add)
        add_bar.addWidget(new)
        add_bar.addStretch()
        layout.addLayout(add_bar)
        layout.addWidget(self.empty)
        layout.addWidget(self.list)

        self.reorder = QWidget(self)
        buttons = QHBoxLayout(self.reorder)
        buttons.setContentsMargins(0, 0, 0, 0)
        self.up = PushButton(tr("Move up"), self, FluentIcon.UP)
        self.down = PushButton(tr("Move down"), self, FluentIcon.DOWN)
        self.remove = PushButton(tr("Remove"), self, FluentIcon.REMOVE)
        self.up.clicked.connect(lambda: self._move(-1))
        self.down.clicked.connect(lambda: self._move(1))
        self.remove.clicked.connect(self._remove)
        buttons.addStretch()
        for button in (self.up, self.down, self.remove):
            buttons.addWidget(button)
        layout.addWidget(self.reorder)
        self.list.currentRowChanged.connect(self._update_buttons)
        self.reload()

    def reload(self, row: int = -1):
        labels = {command.id: command.name for command in self.config.commands}
        self.list.clear()
        for i, command_id in enumerate(self.ids, 1):
            self.list.addItem(f"{i}.  {labels[command_id]}")
        self.list.setCurrentRow(row)
        self.empty.setVisible(not self.ids)
        self.list.setVisible(bool(self.ids))
        self.reorder.setVisible(bool(self.ids))
        self._update_buttons()

    def _update_buttons(self):
        row = self.list.currentRow()
        self.add.setEnabled(bool(self.config.commands))
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < len(self.ids) - 1)
        self.remove.setEnabled(row >= 0)

    def _choose(self):
        dialog = ReferenceDialog(
            tr("Add command"),
            ((item.id, item.name) for item in self.config.commands),
            self.wizard,
            translate=tr,
        )
        if dialog.exec() and dialog.selected is not None:
            self.ids.append(dialog.selected)
            self.reload(len(self.ids) - 1)

    def _remove(self):
        row = self.list.currentRow()
        if row >= 0:
            self.ids.pop(row)
            self.reload(min(row, len(self.ids) - 1))

    def _move(self, direction: int):
        row = self.list.currentRow()
        target = row + direction
        if row >= 0 and 0 <= target < len(self.ids):
            self.ids[row], self.ids[target] = self.ids[target], self.ids[row]
            self.reload(target)

    def _create(self):
        def save(variable: Variable):
            assert self.save_variable is not None
            self.save_variable(variable)
            self.config = replace(self.config, variables=(*self.config.variables, variable))

        dialog = CommandEditor(
            self.wizard,
            self.config.variables,
            save_variable=save if self.save_variable is not None else None,
        )
        while dialog.exec():
            command = dialog.get_command()
            candidate = replace(self.config, commands=(*self.config.commands, command))
            try:
                validate_configuration(candidate)
            except ValueError as error:
                dialog.show_error(str(error))
                continue
            self.config = candidate
            self.ids.append(command.id)
            self.reload(len(self.ids) - 1)
            return


class _TriggerFilters(QWidget):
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
            tr("Select snapshots"),
            items.items(),
            self.dialog,
            checked=self.snapshot_ids,
            translate=tr,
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


class _TextFields(QWidget):
    def __init__(self, labels: Sequence[str], parent: QWidget):
        super().__init__(parent)
        self.fields: list[PlainTextEdit] = []
        columns = QHBoxLayout(self)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        for label in labels:
            editor = PlainTextEdit(self)
            editor.setFixedHeight(120)
            column = QVBoxLayout()
            field(column, label, editor)
            column.addStretch()
            columns.addLayout(column, 1)
            self.fields.append(editor)


class _FormatterFields(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.layout_root = QVBoxLayout(self)
        self.layout_root.setContentsMargins(0, 0, 0, 0)
        self.layout_root.setSpacing(9)
        self.formats = CardChoices(
            (
                CardOption("ini", "INI (.ini)", FluentIcon.DOCUMENT),
                CardOption("json", "JSON (.json)", FluentIcon.CODE),
            ),
            self,
            columns=2,
        )
        field(self.layout_root, tr("File format"), self.formats)
        self.section = LineEdit(self)
        self.section_row = QWidget(self)
        section_layout = QVBoxLayout(self.section_row)
        section_layout.setContentsMargins(0, 0, 0, 0)
        field(section_layout, tr("INI section"), self.section)
        self.layout_root.addWidget(self.section_row)
        self.key = LineEdit(self)
        field(self.layout_root, tr("Key"), self.key)
        self.ini_value = LineEdit(self)
        self.ini_panel = QWidget(self)
        ini_layout = QVBoxLayout(self.ini_panel)
        ini_layout.setContentsMargins(0, 0, 0, 0)
        field(ini_layout, tr("Replacement value"), self.ini_value)
        self.layout_root.addWidget(self.ini_panel)

        self.json_panel = QWidget(self)
        json_layout = QVBoxLayout(self.json_panel)
        json_layout.setContentsMargins(0, 0, 0, 0)
        self.json_value = PlainTextEdit(self.json_panel)
        self.json_value.setFixedHeight(105)
        field(json_layout, tr("JSON value"), self.json_value)
        json_layout.addWidget(
            paragraph(
                tr('Use a root-level key and a JSON value, such as "text", 42 or true.'), self
            )
        )
        self.layout_root.addWidget(self.json_panel)
        self.formats.changed.connect(self._show_fields)
        self.formats.select("ini")

    def _show_fields(self, format_key: str):
        ini = format_key == "ini"
        self.section_row.setVisible(ini)
        self.ini_panel.setVisible(ini)
        self.json_panel.setVisible(not ini)

    def rule(self) -> IniReplacement | JsonReplacement:
        if self.formats.value() == "ini":
            return IniReplacement(
                self.section.text().strip(), self.key.text().strip(), self.ini_value.text()
            )
        return JsonReplacement(self.key.text(), self.json_value.toPlainText())

    def load(self, rule: IniReplacement | JsonReplacement):
        self.key.setText(rule.key)
        if isinstance(rule, IniReplacement):
            self.formats.select("ini")
            self.section.setText(rule.section)
            self.ini_value.setText(rule.value)
        else:
            self.formats.select("json")
            self.json_value.setPlainText(rule.value)


class _ReplacementEditor(QWidget):
    @staticmethod
    def replacement_details(rule: ReplacementRule) -> list[tuple[str, str]]:
        if isinstance(rule, IniReplacement):
            return [
                (tr("File format"), "INI"),
                (tr("INI section"), rule.section),
                (tr("Key"), rule.key),
                (tr("Replacement value"), rule.value),
            ]
        if isinstance(rule, JsonReplacement):
            return [
                (tr("File format"), "JSON"),
                (tr("Key"), rule.key),
                (tr("JSON value"), rule.value),
            ]
        replacement = rule.replacement or tr("Remove the matching text")
        if isinstance(rule, RegexReplacement):
            count = tr("First match") if rule.first_only else tr("All matches")
            return [
                (tr("Replacement mode"), tr("Regular expression")),
                (tr("Search pattern"), rule.pattern),
                (tr("Replacement template"), replacement),
                (tr("Occurrences"), count),
            ]
        return [(tr("Text to find"), rule.find), (tr("Replacement"), replacement)]

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        self.modes = CardChoices(
            (
                CardOption("literal", tr("Simple replacement"), FluentIcon.FONT),
                CardOption("regex", tr("Regular expression"), FluentIcon.CODE),
                CardOption("formatter", tr("Custom formatter"), FluentIcon.DOCUMENT),
            ),
            self,
            columns=3,
        )
        field(layout, tr("Replacement mode"), self.modes)
        self.literal = _TextFields((tr("Text to find"), tr("Replacement")), self)
        layout.addWidget(self.literal)
        self.literal_note = paragraph(tr("The text to replace must appear exactly once."), self)
        layout.addWidget(self.literal_note)
        self.regex_panel = QWidget(self)
        regex_layout = QVBoxLayout(self.regex_panel)
        regex_layout.setContentsMargins(0, 0, 0, 0)
        self.regex = _TextFields(
            (tr("Search pattern"), tr("Replacement template")), self.regex_panel
        )
        regex_layout.addWidget(self.regex)
        self.first_only = CheckBox(tr("Replace the first match only"), self.regex_panel)
        self.first_only.setChecked(True)
        regex_layout.addWidget(self.first_only)
        regex_layout.addWidget(
            paragraph(
                tr(r"Use \1 or \g<name> to reuse captured text. Uncheck to replace all matches."),
                self.regex_panel,
            )
        )
        layout.addWidget(self.regex_panel)
        self.formatter = _FormatterFields(self)
        layout.addWidget(self.formatter)
        self.modes.changed.connect(self._show_mode)
        self.modes.select("literal")

    def _show_mode(self, mode: str):
        self.literal.setVisible(mode == "literal")
        self.literal_note.setVisible(mode == "literal")
        self.regex_panel.setVisible(mode == "regex")
        self.formatter.setVisible(mode == "formatter")

    def rule(self) -> ReplacementRule:
        mode = self.modes.value()
        if mode == "formatter":
            return self.formatter.rule()
        if mode == "regex":
            pattern, template = self.regex.fields
            return RegexReplacement(
                pattern.toPlainText(), template.toPlainText(), self.first_only.isChecked()
            )
        find, replacement = self.literal.fields
        return LiteralReplacement(find.toPlainText(), replacement.toPlainText())

    def load(self, rule: ReplacementRule):
        if isinstance(rule, (IniReplacement, JsonReplacement)):
            self.modes.select("formatter")
            self.formatter.load(rule)
        elif isinstance(rule, RegexReplacement):
            self.modes.select("regex")
            self.regex.fields[0].setPlainText(rule.pattern)
            self.regex.fields[1].setPlainText(rule.replacement)
            self.first_only.setChecked(rule.first_only)
        else:
            self.modes.select("literal")
            self.literal.fields[0].setPlainText(rule.find)
            self.literal.fields[1].setPlainText(rule.replacement)
