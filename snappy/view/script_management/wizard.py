"""Guided Fluent dialog for creating or editing a script."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.snap import Snapshot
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
    FluentIcon,
    LineEdit,
    MessageBoxBase,
    ProgressBar,
    PushButton,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import (
    LIVE_SNAPSHOT_TRIGGERS,
    CreateBackup,
    ReplaceLocation,
    ReplaceText,
    RunCommands,
    Script,
    ScriptConfiguration,
    Trigger,
    Variable,
)
from snappy.model.script_management.storage import validate_configuration
from snappy.view.script_management.cards import CardChoices, CardOption
from snappy.view.script_management.command_sequence import CommandSequence
from snappy.view.script_management.editors import ValidationMessage, field, paragraph, path_picker
from snappy.view.script_management.replacement_editor import ReplacementEditor, replacement_details
from snappy.view.script_management.selection import ReferencePicker
from snappy.view.script_management.trigger_filters import TriggerFilters

TRIGGER_NAMES = {
    Trigger.SNAPSHOT_INSTALLED: "Snapshot installed",
    Trigger.SNAPSHOT_CREATED: "Snapshot created",
    Trigger.SNAPSHOT_EDITED: "Snapshot modified",
    Trigger.SNAPSHOT_DELETED: "Snapshot deleted",
    Trigger.SNAPSHOT_DUPLICATED: "Snapshot duplicated",
    Trigger.LOCAL_FOLDERS_UPDATED: "Local folders updated",
    Trigger.BACKUP_CREATED: "Manual backup created",
    Trigger.BACKUP_DELETED: "Manual backup deleted",
}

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


def action_name(script: Script) -> str:
    if isinstance(script.action, ReplaceText):
        return tr("Replace text in a file")
    if isinstance(script.action, CreateBackup):
        return tr("Create snapshot backup")
    return tr("Shell commands")


class ScriptWizard(MessageBoxBase):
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
        super().__init__(parent)
        self.original = script
        self.script_id = script.id if script else uuid4().hex
        self.catalogue_path = catalogue_path
        self.snapshots = {snapshot.id: snapshot for snapshot in snapshots}
        self.snapshot_options = [
            (snapshot.id, f"{snapshot.name}  ·  {snapshot.id}") for snapshot in snapshots
        ]
        self.result_config: ScriptConfiguration | None = None

        self.widget.setFixedSize(
            min(760, max(470, parent.width() - 48)),
            min(680, max(410, parent.height() - 48)),
        )
        self.viewLayout.setContentsMargins(26, 22, 26, 10)
        self.viewLayout.setSpacing(12)
        self.viewLayout.addWidget(
            SubtitleLabel(tr("Edit script") if script else tr("Create script"), self)
        )
        self._build_progress()
        self.viewLayout.addSpacing(12)

        self.stack = QStackedWidget(self)
        self.viewLayout.addWidget(self.stack, 1)
        self._build_identity()
        self._build_launch()
        self._build_action()
        self._build_setup(config, save_variable)
        self._build_review()

        self.error = ValidationMessage(self.widget)
        self.viewLayout.addWidget(self.error)
        self._build_footer()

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
        self._show_step(0)

    def _build_progress(self):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.step_labels = []
        for index, title in enumerate(_STEPS):
            if index:
                row.addStretch(1)
            label = StrongBodyLabel(tr(title), self)
            self.step_labels.append(label)
            row.addWidget(label)
        self.viewLayout.addLayout(row)
        self.progress = ProgressBar(self)
        self.progress.setRange(0, len(_STEPS))
        self.progress.setFixedHeight(4)
        self.viewLayout.addWidget(self.progress)

    def _build_footer(self):
        self.buttonLayout.removeWidget(self.yesButton)
        self.buttonLayout.removeWidget(self.cancelButton)
        self.buttonLayout.setContentsMargins(26, 12, 26, 12)
        self.buttonGroup.setFixedHeight(62)
        self.back = PushButton(tr("Back"), self.buttonGroup, FluentIcon.LEFT_ARROW)
        self.back.clicked.connect(lambda: self._show_step(self.stack.currentIndex() - 1))
        self.buttonLayout.addWidget(self.back)
        self.buttonLayout.addStretch()
        self.cancelButton.setText(tr("Cancel"))
        self.buttonLayout.addWidget(self.cancelButton)
        self.buttonLayout.addWidget(self.yesButton)
        for button in (self.back, self.cancelButton, self.yesButton):
            button.setMinimumWidth(92)

    def _page(self, title: str, description: str) -> tuple[QWidget, QVBoxLayout]:
        scroll = SingleDirectionScrollArea(self.stack)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget(scroll)
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 4, 12, 8)
        body.setSpacing(9)
        body.setAlignment(Qt.AlignmentFlag.AlignTop)
        body.addWidget(SubtitleLabel(title, page))
        body.addWidget(paragraph(description, page))
        body.addSpacing(6)
        scroll.setWidget(page)
        scroll.enableTransparentBackground()
        self.stack.addWidget(scroll)
        return page, body

    def _build_identity(self):
        page, body = self._page(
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
        page, body = self._page(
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
            (CardOption(key, tr(name), _TRIGGER_ICONS[key]) for key, name in TRIGGER_NAMES.items()),
            self.trigger_settings,
            columns=2,
        )
        field(settings, tr("Trigger"), self.trigger)
        self.filters = TriggerFilters(self.snapshot_options, self, self.trigger_settings)
        settings.addWidget(self.filters)
        body.addWidget(self.trigger_settings)

    def _build_action(self):
        page, body = self._page(tr("Choose an action"), tr("Choose what the script will do."))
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
        page, body = self._page(
            tr("Configure the action"), tr("Set the target and what this script will do.")
        )
        self.text_panel = self._build_text_panel(page)
        self.backup_panel = self._build_backup_panel(page)
        self.command_panel = QWidget(page)
        commands = QVBoxLayout(self.command_panel)
        commands.setContentsMargins(0, 0, 0, 0)
        self.sequence = CommandSequence(config, self, self.command_panel, save_variable)
        commands.addWidget(self.sequence)
        self.directory = LineEdit(self.command_panel)
        self.directory.setPlaceholderText(tr("Snappy Scripts folder"))
        field(
            commands,
            tr("Working directory"),
            path_picker(self.directory, self.command_panel, directory=True),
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
        field(local, tr("Local file"), path_picker(self.file, self.local_target))

        self.trigger_target = QWidget(panel)
        automatic = QVBoxLayout(self.trigger_target)
        automatic.setContentsMargins(0, 0, 0, 0)
        self.target_snapshot = ReferencePicker(
            tr("Select snapshot"), tr("Choose a snapshot"), self, self.trigger_target
        )
        self.target_snapshot.set_options(self.snapshot_options)
        self.target_snapshot.changed.connect(self._refresh_folders)
        self.folder = ReferencePicker(
            tr("Select associated folder"),
            tr("Choose an associated folder"),
            self,
            self.trigger_target,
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
        self.replacement_editor = ReplacementEditor(panel)
        layout.addWidget(self.replacement_editor)
        return panel

    def _build_backup_panel(self, parent: QWidget):
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.backup_snapshot = ReferencePicker(
            tr("Select snapshot"), tr("Choose a snapshot"), self, panel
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
        page, body = self._page(tr("Review your script"), tr("Check the settings before saving."))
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

    def _show_step(self, step: int):
        self.stack.setCurrentIndex(step)
        page = self.stack.currentWidget()
        if isinstance(page, SingleDirectionScrollArea):
            page.verticalScrollBar().setValue(0)
        self.progress.setValue(step + 1)
        for i, label in enumerate(self.step_labels):
            prefix = "✓" if i < step else str(i + 1)
            label.setText(f"{prefix}  {tr(_STEPS[i])}")
            label.setEnabled(i <= step)
        self.back.setEnabled(step > 0)
        self.yesButton.setText(tr("Save") if step == len(_STEPS) - 1 else tr("Next"))
        self.yesButton.setDefault(True)
        self.error.show_message("")
        self.name_error.show_message("")
        if step == 0:
            self.name.setFocus()

    def validate(self) -> bool:
        step = self.stack.currentIndex()
        if step == 0 and not self.name.text().strip():
            self.name_error.show_message(tr("Enter a script name."))
            self.name.setFocus()
            return False
        if step < _SETUP_STEP:
            self._show_step(step + 1)
            return False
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
            self._show_step(step + 1)
            return False
        self.result_config = candidate
        return True

    def _render_review(self, script: Script):
        while (item := self.review_rows.takeAt(0)) is not None:
            if (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()
        mode = tr(TRIGGER_NAMES[script.trigger]) if script.trigger else tr("Manually")
        rows = [
            (tr("Name"), script.name),
            (tr("Run"), mode),
            (tr("Action"), action_name(script)),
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
            rows.extend(replacement_details(action.rule))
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
