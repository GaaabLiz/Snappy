"""Guided Fluent dialog for creating or editing a script."""

from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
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
    FluentIcon,
    LineEdit,
    MessageBoxBase,
    PlainTextEdit,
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
    ReplaceText,
    RunCommands,
    Script,
    ScriptConfiguration,
    Trigger,
)
from snappy.model.script_management.storage import validate_configuration
from snappy.view.script_management.cards import CardChoices, CardOption
from snappy.view.script_management.command_sequence import CommandSequence
from snappy.view.script_management.editors import path_picker
from snappy.view.script_management.selection import ReferencePicker

TRIGGER_NAMES = {
    Trigger.SNAPSHOT_INSTALLED: "Snapshot installed",
    Trigger.SNAPSHOT_CREATED: "Snapshot created",
    Trigger.SNAPSHOT_EDITED: "Snapshot modified",
    Trigger.SNAPSHOT_DELETED: "Snapshot deleted",
    Trigger.BACKUP_CREATED: "Manual backup created",
    Trigger.BACKUP_DELETED: "Manual backup deleted",
}

_TRIGGER_ICONS = {
    Trigger.SNAPSHOT_INSTALLED: FluentIcon.DOWNLOAD,
    Trigger.SNAPSHOT_CREATED: FluentIcon.ADD,
    Trigger.SNAPSHOT_EDITED: FluentIcon.EDIT,
    Trigger.SNAPSHOT_DELETED: FluentIcon.DELETE,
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


def _field(layout: QVBoxLayout, label: str, widget: QWidget):
    heading = StrongBodyLabel(label, widget.parentWidget())
    heading.setBuddy(widget)
    group = QVBoxLayout()
    group.setContentsMargins(0, 5, 0, 5)
    group.setSpacing(6)
    group.addWidget(heading)
    group.addWidget(widget)
    layout.addLayout(group)


def _paragraph(text: str, parent: QWidget) -> CaptionLabel:
    label = CaptionLabel(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class ScriptWizard(MessageBoxBase):
    def __init__(
        self,
        config: ScriptConfiguration,
        catalogue_path: Path,
        snapshots: list[Snapshot],
        parent: QWidget,
        script: Script | None = None,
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
            min(624, max(410, parent.height() - 48)),
        )
        self.viewLayout.setContentsMargins(26, 22, 26, 10)
        self.viewLayout.setSpacing(12)
        self.viewLayout.addWidget(
            SubtitleLabel(tr("Edit script") if script else tr("Create script"), self)
        )
        self._build_progress()

        self.stack = QStackedWidget(self)
        self.viewLayout.addWidget(self.stack, 1)
        self._build_identity()
        self._build_launch()
        self._build_action()
        self._build_setup(config)
        self._build_review()

        self.error = _paragraph("", self)
        self.error.setTextColor(QColor("#9c201b"), QColor("#ffaaa3"))
        self.error.hide()
        self.viewLayout.addWidget(self.error)
        self._build_footer()

        self.kind.changed.connect(self._refresh_mode)
        self.mode.changed.connect(self._refresh_launch)
        self.trigger.changed.connect(self._refresh_launch)
        self.snapshot_filter.changed.connect(self._refresh_folders)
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
        row.setSpacing(12)
        self.step_labels = []
        for title in _STEPS:
            label = StrongBodyLabel(tr(title), self)
            self.step_labels.append(label)
            row.addWidget(label, 1)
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
        body.addWidget(_paragraph(description, page))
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
        _field(body, tr("Name"), self.name)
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
        _field(body, tr("Script type"), self.kind)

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
        _field(body, tr("Run"), self.mode)
        self.shell_note = _paragraph(tr("Shell scripts can only run manually."), page)
        body.addWidget(self.shell_note)
        self.trigger_settings = QWidget(page)
        settings = QVBoxLayout(self.trigger_settings)
        settings.setContentsMargins(0, 5, 0, 0)
        settings.setSpacing(9)
        self.enabled = CheckBox(tr("Enable this script"), self.trigger_settings)
        self.enabled.setChecked(True)
        settings.addWidget(self.enabled)
        settings.addSpacing(5)
        self.trigger = CardChoices(
            (CardOption(key, tr(name), _TRIGGER_ICONS[key]) for key, name in TRIGGER_NAMES.items()),
            self.trigger_settings,
            columns=2,
        )
        _field(settings, tr("Trigger"), self.trigger)
        self.snapshot_filter = ReferencePicker(
            tr("Snapshot filter"), tr("Any snapshot"), self, self.trigger_settings
        )
        self.snapshot_filter.set_options([("", tr("Any snapshot")), *self.snapshot_options])
        self.snapshot_filter.select("")
        self.scope = CheckBox(tr("Current catalogue only"), self.trigger_settings)
        self.scope.setChecked(True)
        _field(settings, tr("Snapshot filter"), self.snapshot_filter)
        settings.addWidget(self.scope)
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

    def _build_setup(self, config: ScriptConfiguration):
        page, body = self._page(
            tr("Configure the action"), tr("Set the target and what this script will do.")
        )
        self.text_panel = self._build_text_panel(page)
        self.backup_panel = self._build_backup_panel(page)
        self.command_panel = QWidget(page)
        commands = QVBoxLayout(self.command_panel)
        commands.setContentsMargins(0, 0, 0, 0)
        self.sequence = CommandSequence(config, self, self.command_panel)
        commands.addWidget(self.sequence)
        self.directory = LineEdit(self.command_panel)
        self.directory.setPlaceholderText(tr("Snappy Scripts folder"))
        _field(
            commands,
            tr("Working directory"),
            path_picker(self.directory, self.command_panel, directory=True),
        )
        for panel in (self.text_panel, self.backup_panel, self.command_panel):
            body.addWidget(panel)

    def _build_text_panel(self, parent: QWidget):
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.local_target = QWidget(panel)
        local = QVBoxLayout(self.local_target)
        local.setContentsMargins(0, 0, 0, 0)
        self.file = LineEdit(self.local_target)
        _field(local, tr("Local file"), path_picker(self.file, self.local_target))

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
        references = QHBoxLayout()
        references.setSpacing(12)
        for label, picker in (
            (tr("Snapshot"), self.target_snapshot),
            (tr("Associated folder"), self.folder),
        ):
            column = QVBoxLayout()
            _field(column, label, picker)
            references.addLayout(column, 1)
        automatic.addLayout(references)
        _field(automatic, tr("Relative file"), self.relative)

        layout.addWidget(self.local_target)
        layout.addWidget(self.trigger_target)
        self.find_text = PlainTextEdit(panel)
        self.replacement = PlainTextEdit(panel)
        text_columns = QHBoxLayout()
        text_columns.setSpacing(12)
        for label, editor in (
            (tr("Text to find"), self.find_text),
            (tr("Replacement"), self.replacement),
        ):
            editor.setFixedHeight(120)
            column = QVBoxLayout()
            _field(column, label, editor)
            column.addStretch()
            text_columns.addLayout(column, 1)
        layout.addLayout(text_columns)
        layout.addWidget(_paragraph(tr("The text to replace must appear exactly once."), panel))
        return panel

    def _build_backup_panel(self, parent: QWidget):
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.backup_snapshot = ReferencePicker(
            tr("Select snapshot"), tr("Choose a snapshot"), self, panel
        )
        _field(layout, tr("Snapshot"), self.backup_snapshot)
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
        _field(layout, tr("Backup source"), self.backup_type)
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

        allow_text = trigger in (None, Trigger.SNAPSHOT_INSTALLED)
        self.action.cards["replace"].setEnabled(allow_text)
        if not self.action.value() or (self.action.value() == "replace" and not allow_text):
            self.action.select("replace" if allow_text else "backup")
        self._refresh_action()

    def _refresh_action(self):
        shell = self.kind.value() == "shell"
        selected = self.action.value()
        triggered = self._current_trigger() is not None
        self.action.setVisible(not shell)
        self.shell_action.setVisible(shell)
        self.text_panel.setVisible(not shell and selected == "replace")
        self.backup_panel.setVisible(not shell and selected == "backup")
        self.command_panel.setVisible(shell)
        self.local_target.setVisible(not triggered)
        self.trigger_target.setVisible(triggered)
        self._refresh_folders()

    def _refresh_folders(self):
        if not hasattr(self, "folder"):
            return
        fixed = self.snapshot_filter.value
        self.scope.setEnabled(not fixed)
        if fixed:
            self.scope.setChecked(True)
        self.target_snapshot.setEnabled(not fixed and bool(self.snapshot_options))
        if fixed and self.target_snapshot.value != fixed:
            self.target_snapshot.select(fixed, unavailable=self.snapshot_filter.label())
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
            and self.target_snapshot.value == self.original.snapshot_id
        )
        self.folder.set_options(folders, single_default=not keep_unavailable)
        if keep_unavailable and retained not in self.folder.options:
            self.folder.select(retained, unavailable=tr("{name} (unavailable)", name=retained))

    def _load_script(self, script: Script):
        self.name.setText(script.name)
        self.enabled.setChecked(script.enabled if script.trigger is not None else True)
        self.kind.select("shell" if isinstance(script.action, RunCommands) else "internal")
        if script.trigger is not None:
            self.mode.select("automatic")
            self.trigger.select(script.trigger)
        self.scope.setChecked(bool(script.catalogue_path))
        self.snapshot_filter.select(
            script.snapshot_id, unavailable=tr("{name} (unavailable)", name=script.snapshot_id)
        )
        action = script.action
        if isinstance(action, ReplaceText):
            self.action.select("replace")
            self.find_text.setPlainText(action.find)
            self.replacement.setPlainText(action.replacement)
            if script.trigger is None:
                self.file.setText(action.path)
            else:
                self.relative.setText(action.path)
                self.folder.select(
                    action.folder_id, unavailable=tr("{name} (unavailable)", name=action.folder_id)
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
        snapshot_id = (self.snapshot_filter.value or "") if trigger else ""
        if self.kind.value() == "shell":
            action = RunCommands(tuple(self.sequence.ids), self.directory.text().strip())
        elif self.action.value() == "replace":
            if trigger is not None:
                snapshot_id = self.target_snapshot.value or ""
                if not snapshot_id or not self.folder.value:
                    raise ValueError(tr("Choose an installation snapshot and associated folder."))
            action = ReplaceText(
                self.relative.text().strip() if trigger else self.file.text().strip(),
                self.find_text.toPlainText(),
                self.replacement.toPlainText(),
                (self.folder.value or "") if trigger else "",
            )
        else:
            if self.backup_snapshot.value is None:
                raise ValueError(tr("Choose a snapshot to back up."))
            action = CreateBackup(self.backup_snapshot.value, self.backup_type.value() == "local")
        scoped = (trigger is not None and (self.scope.isChecked() or bool(snapshot_id))) or (
            isinstance(action, CreateBackup) and bool(action.snapshot_id)
        )
        return Script(
            self.script_id,
            self.name.text().strip(),
            action,
            trigger,
            trigger is None or self.enabled.isChecked(),
            str(self.catalogue_path) if scoped else "",
            snapshot_id,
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
        self.error.hide()
        if step == 0:
            self.name.setFocus()

    def validate(self) -> bool:
        step = self.stack.currentIndex()
        if step == 0 and not self.name.text().strip():
            self.error.setText(tr("Enter a script name."))
            self.error.show()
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
            self.error.setText(str(error))
            self.error.show()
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
            if script.trigger:
                rows.append((tr("Snapshot"), self.target_snapshot.label()))
            target = str(Path(self.folder.label()) / action.path) if script.trigger else action.path
            rows.extend(
                (
                    (tr("File"), target),
                    (tr("Text to find"), action.find),
                    (tr("Replacement"), action.replacement or tr("Remove the matching text")),
                )
            )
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
        if script.trigger and script.snapshot_id and not isinstance(action, ReplaceText):
            rows.append((tr("Snapshot filter"), self.snapshot_filter.label()))
        for index, (label, value) in enumerate(rows):
            heading = StrongBodyLabel(label, self)
            heading.setWordWrap(True)
            text = BodyLabel(value, self)
            text.setTextFormat(Qt.TextFormat.PlainText)
            text.setWordWrap(True)
            text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.review_rows.addWidget(heading, index, 0, Qt.AlignmentFlag.AlignTop)
            self.review_rows.addWidget(text, index, 1)
