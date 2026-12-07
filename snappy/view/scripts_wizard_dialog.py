"""Guided Fluent dialog for creating or editing a script."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.snap import Snapshot
from pylizlib.qtfw.ui import CardChoices, CardOption, WizardDialog
from pylizlib.qtfw.ui.forms import ValidationMessage, field, paragraph
from pylizlib.qtfw.ui.selection import ReferenceDialog, ReferencePicker
from pylizlib.qtfw.widgets.input import MultiSelectionComboBox
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    FluentIcon,
    LineEdit,
    ListWidget,
    PlainTextEdit,
    PushButton,
    SimpleCardWidget,
    StrongBodyLabel,
)

from snappy.application.app import AppSettings, PATH_SCRIPTS, app_settings
from snappy.application.i18n import tr
from snappy.domain.scripts import (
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
    ScriptPresentation,
    Trigger,
    Variable,
)
from snappy.model.script_management.storage import validate_configuration
from snappy.view.scripts_commands import CommandEditor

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


def _script_path_picker(
    field_widget: LineEdit,
    parent: QWidget,
    *,
    directory: bool = False,
    initial_directory: str = "",
) -> QWidget:
    """Create a path picker that can start in a configured folder."""
    widget = QWidget(parent)
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(field_widget)
    browse = PushButton(tr("Browse…"), widget)
    layout.addWidget(browse)

    def choose():
        start = field_widget.text().strip() or initial_directory
        if directory:
            path = QFileDialog.getExistingDirectory(widget, tr("Select a folder"), start)
        else:
            path = QFileDialog.getOpenFileName(widget, tr("Select a file"), start)[0]
        if path:
            field_widget.setText(path)

    browse.clicked.connect(choose)
    return widget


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
        self.default_working_directory = ""
        self.path_dialog_initial_directory = ""
        if script is None:
            self.default_working_directory = app_settings.get(
                AppSettings.script_default_working_directory
            )
            self.path_dialog_initial_directory = (
                self.default_working_directory or PATH_SCRIPTS.as_posix()
            )
        snapshot_index = {snapshot.id: snapshot for snapshot in snapshots}
        options = [(item.id, f"{item.name}  ·  {item.id}") for item in snapshots]
        self.result_config: ScriptConfiguration | None = None

        self.identity = _IdentityStep(self)
        self.launch = _LaunchStep(self, options)
        self.action_step = _ActionStep(self)
        self.setup = _SetupStep(self, config, options, snapshot_index, script, save_variable)
        self.review = _ReviewStep(self, snapshot_index, self.setup)

        self.identity.kind.changed.connect(self._sync_kind)
        self.launch.mode.changed.connect(self._sync_trigger)
        self.launch.trigger.changed.connect(self._sync_trigger)
        self.action_step.action.changed.connect(self._sync_action)
        self.setup.text_panel.location.changed.connect(self._sync_scope)
        self.setup.backup_panel.backup_snapshot.changed.connect(self._sync_scope)

        self._sync_kind()
        if script is not None:
            self.identity.load(script)
            self.launch.load(script)
            self.action_step.load(script)
            self.setup.load(script)
        self.start()

    def _sync_kind(self):
        shell = self.identity.is_shell
        self.launch.set_shell(shell)
        self.action_step.set_shell(shell)
        self._sync_action()

    def _sync_trigger(self):
        self.setup.set_trigger(self.launch.current_trigger())
        self._sync_scope()

    def _sync_action(self):
        self.setup.show_action(self.action_step.selection)
        self._sync_scope()

    def _sync_scope(self):
        restricted = self.launch.current_trigger() is not None and self.setup.has_fixed_target()
        self.launch.filters.restrict_catalogue(restricted)
        self.setup.catalogue_scope_note.setVisible(restricted)

    def _make_script(self) -> Script:
        trigger = self.launch.current_trigger()
        ids, tags = self.launch.filters.selection() if trigger else ((), ())
        scoped = self.setup.has_fixed_target() or (
            trigger is not None and self.launch.filters.scope.value() == "current"
        )
        return Script(
            self.script_id,
            self.identity.name.text().strip(),
            self.setup.make_action(),
            trigger,
            trigger is None or self.launch.enabled.value() == "enabled",
            str(self.catalogue_path) if scoped else "",
            snapshot_ids=ids,
            snapshot_tags=tags,
        )

    def step_changed(self, step: int) -> None:
        if step == 0:
            self.identity.name.setFocus()

    def validate_step(self, step: int) -> bool:
        if step == 0:
            return self.identity.validate()
        if step < _SETUP_STEP:
            return True
        try:
            script = self._make_script()
            config = self.setup.sequence.config
            scripts = tuple(script if item.id == script.id else item for item in config.scripts)
            if self.original is None:
                scripts = (*scripts, script)
            candidate = replace(config, scripts=scripts)
            validate_configuration(candidate)
        except ValueError as error:
            self.error.show_message(str(error))
            return False
        if step == _SETUP_STEP:
            self.review.render(script)
            return True
        self.result_config = candidate
        return True


class _IdentityStep:
    def __init__(self, wizard: ScriptWizard):
        page, body = wizard.add_step_page(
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
        self.kind.select("internal")

    @property
    def is_shell(self) -> bool:
        return self.kind.value() == "shell"

    def load(self, script: Script):
        self.name.setText(script.name)
        self.kind.select("shell" if isinstance(script.action, RunCommands) else "internal")

    def validate(self) -> bool:
        if self.name.text().strip():
            return True
        self.name_error.show_message(tr("Enter a script name."))
        self.name.setFocus()
        return False


class _LaunchStep:
    def __init__(self, wizard: ScriptWizard, options: list[tuple[str, str]]):
        page, body = wizard.add_step_page(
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
        self.filters = _TriggerFilters(options, wizard, self.trigger_settings)
        settings.addWidget(self.filters)
        body.addWidget(self.trigger_settings)
        self.mode.select("manual")
        self.trigger.select(Trigger.SNAPSHOT_INSTALLED)
        self.mode.changed.connect(self._update_visibility)
        self._update_visibility()

    def _update_visibility(self):
        self.trigger_settings.setVisible(self.mode.value() == "automatic")

    def set_shell(self, shell: bool):
        if shell:
            self.mode.select("manual")
        self.mode.cards["automatic"].setEnabled(not shell)
        self.shell_note.setVisible(shell)

    def current_trigger(self) -> Trigger | None:
        if self.mode.value() == "automatic" and self.trigger.value():
            return Trigger(self.trigger.value())
        return None

    def load(self, script: Script):
        self.enabled.select("enabled" if script.enabled else "disabled")
        if script.trigger is not None:
            self.mode.select("automatic")
            self.trigger.select(script.trigger)
        ids = script.snapshot_ids or ((script.snapshot_id,) if script.snapshot_id else ())
        self.filters.load(bool(script.catalogue_path), ids, script.snapshot_tags)


class _ActionStep:
    def __init__(self, wizard: ScriptWizard):
        page, body = wizard.add_step_page(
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
        self.action.select("replace")
        self._shell = False

    @property
    def selection(self) -> str:
        return "shell" if self._shell else self.action.value()

    def set_shell(self, shell: bool):
        self._shell = shell
        self.action.setVisible(not shell)
        self.shell_action.setVisible(shell)

    def load(self, script: Script):
        if isinstance(script.action, CreateBackup):
            self.action.select("backup")
        elif isinstance(script.action, ReplaceText):
            self.action.select("replace")


class _SetupStep:
    def __init__(
        self,
        wizard: ScriptWizard,
        config: ScriptConfiguration,
        options: list[tuple[str, str]],
        snapshots: dict[str, Snapshot],
        original: Script | None,
        save_variable: Callable[[Variable], None] | None,
    ):
        page, body = wizard.add_step_page(
            tr("Configure the action"), tr("Set the target and what this script will do.")
        )
        self.text_panel = _ReplaceTextPanel(wizard, page, options, snapshots, original)
        self.backup_panel = _BackupPanel(wizard, page, options)
        self.command_panel = QWidget(page)
        commands = QVBoxLayout(self.command_panel)
        commands.setContentsMargins(0, 0, 0, 0)
        self.sequence = _CommandSequence(config, wizard, self.command_panel, save_variable)
        commands.addWidget(self.sequence)

        self.favorite_directories = tuple(
            dict.fromkeys(
                directory
                for directory in app_settings.get(AppSettings.starred_dirs)
                if directory and directory.strip()
            )
        )
        self.directory_source = CardChoices(
            (
                CardOption(
                    "favorites",
                    tr("Favorite folder"),
                    FluentIcon.FOLDER,
                    tr("Choose a folder saved in Snappy favorites.")
                    if self.favorite_directories
                    else tr("Add favorite folders in Settings to enable this choice."),
                ),
                CardOption(
                    "custom",
                    tr("Custom path"),
                    FluentIcon.EDIT,
                    tr("Enter a path or browse for a folder."),
                ),
            ),
            self.command_panel,
            columns=2,
        )
        self.directory_source.select("custom")
        self.directory_source.cards["favorites"].setEnabled(bool(self.favorite_directories))
        field(commands, tr("Working directory mode"), self.directory_source)

        self.directory = LineEdit(self.command_panel)
        self.directory.setText(wizard.default_working_directory)
        self.directory.setPlaceholderText(tr("Snappy Scripts folder"))
        self.custom_directory_panel = QWidget(self.command_panel)
        custom_directory_layout = QVBoxLayout(self.custom_directory_panel)
        custom_directory_layout.setContentsMargins(0, 0, 0, 0)
        field(
            custom_directory_layout,
            tr("Working directory"),
            _script_path_picker(
                self.directory,
                self.custom_directory_panel,
                directory=True,
                initial_directory=wizard.path_dialog_initial_directory,
            ),
        )
        commands.addWidget(self.custom_directory_panel)

        self.favorite_directory_panel = QWidget(self.command_panel)
        favorite_directory_layout = QVBoxLayout(self.favorite_directory_panel)
        favorite_directory_layout.setContentsMargins(0, 0, 0, 0)
        self.favorite_directory = ComboBox(self.favorite_directory_panel)
        self.favorite_directory.setPlaceholderText(tr("Choose a favorite folder."))
        for directory in self.favorite_directories:
            self.favorite_directory.addItem(directory, userData=directory)
        self.favorite_directory.setCurrentIndex(-1)
        field(
            favorite_directory_layout,
            tr("Working directory"),
            self.favorite_directory,
        )
        commands.addWidget(self.favorite_directory_panel)
        self.directory_source.changed.connect(self._show_directory_source)
        self._show_directory_source("custom")
        self.catalogue_scope_note = paragraph(
            tr(
                "This script will run only for events in the destination catalogue ({path}).",
                path=wizard.catalogue_path,
            ),
            page,
        )
        self.catalogue_scope_note.hide()
        body.addWidget(self.catalogue_scope_note)
        for panel in (self.text_panel, self.backup_panel, self.command_panel):
            body.addWidget(panel)
        self.panels = {
            "replace": self.text_panel,
            "backup": self.backup_panel,
            "shell": self.command_panel,
        }
        self.selected = "replace"

    def _show_directory_source(self, source: str):
        use_favorite = source == "favorites"
        self.favorite_directory_panel.setVisible(use_favorite)
        self.custom_directory_panel.setVisible(not use_favorite)

    def show_action(self, selected: str):
        self.selected = selected
        for key, panel in self.panels.items():
            panel.setVisible(key == selected)

    def set_trigger(self, trigger: Trigger | None):
        self.text_panel.set_trigger(trigger)
        self.backup_panel.set_trigger(trigger)

    def has_fixed_target(self) -> bool:
        if self.selected == "replace":
            return self.text_panel.location.value() == ReplaceLocation.SNAPSHOT
        return self.selected == "backup" and bool(self.backup_panel.backup_snapshot.value)

    def load(self, script: Script):
        action = script.action
        if isinstance(action, ReplaceText):
            self.text_panel.load(action, script.snapshot_id)
        elif isinstance(action, CreateBackup):
            self.backup_panel.load(action)
        else:
            self.sequence.ids = list(action.command_ids)
            self.sequence.reload()
            self.directory.setText(action.working_directory)
            favorite_index = self.favorite_directory.findData(action.working_directory)
            if favorite_index >= 0:
                self.favorite_directory.setCurrentIndex(favorite_index)
                self.directory_source.select("favorites")
            else:
                self.directory_source.select("custom")

    def make_action(self) -> ReplaceText | CreateBackup | RunCommands:
        if self.selected == "shell":
            if self.directory_source.value() == "favorites":
                working_directory = self.favorite_directory.currentData()
                if not working_directory:
                    raise ValueError(tr("Choose a favorite folder."))
            else:
                working_directory = self.directory.text().strip()
            return RunCommands(tuple(self.sequence.ids), str(working_directory))
        if self.selected == "replace":
            return self.text_panel.make_action()
        return self.backup_panel.make_action()


class _ReplaceTextPanel(QWidget):
    def __init__(
        self,
        wizard: ScriptWizard,
        parent: QWidget,
        options: list[tuple[str, str]],
        snapshots: dict[str, Snapshot],
        original: Script | None,
    ):
        super().__init__(parent)
        self.snapshots = snapshots
        self.original = original
        self.path_dialog_initial_directory = wizard.path_dialog_initial_directory
        self.trigger_available = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.location = CardChoices(
            (
                CardOption(
                    ReplaceLocation.TRIGGER, tr("Snapshot from the trigger"), FluentIcon.LIBRARY
                ),
                CardOption(ReplaceLocation.LOCAL, tr("Local file"), FluentIcon.DOCUMENT),
                CardOption(ReplaceLocation.SNAPSHOT, tr("Specific snapshot"), FluentIcon.FOLDER),
            ),
            self,
            columns=3,
        )
        self.location.select(ReplaceLocation.LOCAL)
        self.location.changed.connect(self._refresh_text_target)
        field(layout, tr("Where to apply changes"), self.location)
        self._build_local_target()
        self._build_associated_target(wizard, options)
        layout.addWidget(self.local_target)
        layout.addWidget(self.trigger_target)
        self.replacement_editor = _ReplacementEditor(self)
        layout.addWidget(self.replacement_editor)
        self.set_trigger(None)
        self._refresh_folders()

    def _build_local_target(self):
        self.local_target = QWidget(self)
        local = QVBoxLayout(self.local_target)
        local.setContentsMargins(0, 0, 0, 0)
        self.file = LineEdit(self.local_target)
        field(
            local,
            tr("Local file"),
            _script_path_picker(
                self.file,
                self.local_target,
                initial_directory=self.path_dialog_initial_directory,
            ),
        )

    def _build_associated_target(self, wizard: ScriptWizard, options: list[tuple[str, str]]):
        self.trigger_target = QWidget(self)
        automatic = QVBoxLayout(self.trigger_target)
        automatic.setContentsMargins(0, 0, 0, 0)
        self.target_snapshot = ReferencePicker(
            tr("Select snapshot"),
            tr("Choose a snapshot"),
            wizard,
            self.trigger_target,
            translate=tr,
        )
        self.target_snapshot.set_options(options)
        self.target_snapshot.changed.connect(self._refresh_folders)
        self.folder = ReferencePicker(
            tr("Select associated folder"),
            tr("Choose an associated folder"),
            wizard,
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

    def set_trigger(self, trigger: Trigger | None):
        self.trigger_available = trigger == Trigger.SNAPSHOT_INSTALLED
        self._refresh_text_target()

    def _refresh_text_target(self, _value: str = ""):
        self.location.cards[ReplaceLocation.TRIGGER].setEnabled(self.trigger_available)
        location = self.location.value()
        if location == ReplaceLocation.TRIGGER and not self.trigger_available:
            self.location.select(ReplaceLocation.LOCAL)
            return
        self.local_target.setVisible(location == ReplaceLocation.LOCAL)
        self.trigger_target.setVisible(location != ReplaceLocation.LOCAL)
        self.specific_target.setVisible(location == ReplaceLocation.SNAPSHOT)
        self.trigger_folders.setVisible(location == ReplaceLocation.TRIGGER)

    def _refresh_folders(self):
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

    def load(self, action: ReplaceText, legacy_snapshot_id: str):
        self.replacement_editor.load(action.rule)
        location = action.location
        target_id = action.snapshot_id
        if location == ReplaceLocation.TRIGGER and legacy_snapshot_id and action.folder_id:
            location = ReplaceLocation.SNAPSHOT
            target_id = legacy_snapshot_id
        self.location.select(location)
        if location == ReplaceLocation.LOCAL:
            self.file.setText(action.path)
        else:
            self.relative.setText(action.path)
            if location == ReplaceLocation.SNAPSHOT:
                self.target_snapshot.select(
                    target_id, unavailable=tr("{name} (unavailable)", name=target_id)
                )
                self.folder_scope.select("one" if action.folder_id else "all")
                self.folder.select(
                    action.folder_id or None,
                    unavailable=tr("{name} (unavailable)", name=action.folder_id),
                )

    def make_action(self) -> ReplaceText:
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
        return ReplaceText(
            path.strip(), self.replacement_editor.rule(), folder_id, location, target_id
        )


class _BackupPanel(QWidget):
    def __init__(self, wizard: ScriptWizard, parent: QWidget, options: list[tuple[str, str]]):
        super().__init__(parent)
        self.options = options
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.backup_snapshot = ReferencePicker(
            tr("Select snapshot"),
            tr("Choose a snapshot"),
            wizard,
            self,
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
            self,
        )
        field(layout, tr("Backup source"), self.backup_type)
        self.backup_type.select("captured")
        self.set_trigger(None)

    def set_trigger(self, trigger: Trigger | None):
        dynamic = (
            [("", tr("Snapshot from the trigger"))] if trigger in LIVE_SNAPSHOT_TRIGGERS else []
        )
        self.backup_snapshot.set_options([*dynamic, *self.options], single_default=True)
        if dynamic and self.backup_snapshot.value is None:
            self.backup_snapshot.select("")

    def load(self, action: CreateBackup):
        self.backup_snapshot.select(
            action.snapshot_id, unavailable=tr("{name} (unavailable)", name=action.snapshot_id)
        )
        self.backup_type.select("local" if action.local else "captured")

    def make_action(self) -> CreateBackup:
        if self.backup_snapshot.value is None:
            raise ValueError(tr("Choose a snapshot to back up."))
        return CreateBackup(self.backup_snapshot.value, self.backup_type.value() == "local")


class _ReviewStep:
    def __init__(self, wizard: ScriptWizard, snapshots: dict[str, Snapshot], setup: _SetupStep):
        self.snapshots = snapshots
        self.setup = setup
        page, body = wizard.add_step_page(
            tr("Review your script"), tr("Check the settings before saving.")
        )
        self.card = SimpleCardWidget(page)
        self.card.setBorderRadius(8)
        self.review_rows = QGridLayout(self.card)
        self.review_rows.setContentsMargins(18, 16, 18, 16)
        self.review_rows.setHorizontalSpacing(20)
        self.review_rows.setVerticalSpacing(12)
        self.review_rows.setColumnStretch(1, 1)
        body.addWidget(self.card)

    def render(self, script: Script):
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
            (tr("Action"), tr(ScriptPresentation.action_name(script))),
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
                rows.append((tr("Snapshot"), self.setup.text_panel.target_snapshot.label()))
            if action.location != ReplaceLocation.LOCAL:
                rows.append(
                    (
                        tr("Associated folders"),
                        self.setup.text_panel.folder.label()
                        if action.folder_id
                        else tr("All associated folders"),
                    )
                )
            rows.append((tr("File"), action.path))
            rows.extend(_ReplacementEditor.replacement_details(action.rule))
        elif isinstance(action, CreateBackup):
            rows.extend(
                (
                    (tr("Snapshot"), self.setup.backup_panel.backup_snapshot.label()),
                    (
                        tr("Backup source"),
                        tr("Local folders") if action.local else tr("Stored snapshot"),
                    ),
                )
            )
        else:
            names = {command.id: command.name for command in self.setup.sequence.config.commands}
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
            heading = StrongBodyLabel(label, self.card)
            heading.setWordWrap(True)
            text = BodyLabel(value, self.card)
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
