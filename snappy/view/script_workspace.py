"""Unified list of scripts and their independent execution records."""

from collections import Counter

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidgetItem,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import BodyLabel, CheckBox, ListWidget, PrimaryPushButton, PushButton

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.view.common.frame import SnappyQFrame


class ScriptWorkspace(SnappyQFrame):
    """Present one script list alongside individually selectable executions.

    This widget only emits user requests. The controller performs disk access,
    rechecks run state and connects the requests to the execution service.
    """

    create_requested = Signal()
    import_requested = Signal()
    template_requested = Signal()
    edit_requested = Signal(str)
    export_requested = Signal(str)
    remove_requested = Signal(str)
    play_requested = Signal(str)
    stop_requested = Signal(str)
    dismiss_requested = Signal(str)
    detail_requested = Signal(str)
    enabled_requested = Signal(str, bool)
    variables_requested = Signal()
    commands_requested = Signal()
    repositories_requested = Signal()

    create: PrimaryPushButton
    import_script: PushButton
    from_template: PushButton
    variables: PushButton
    commands: PushButton
    repositories: PushButton
    play: PushButton
    edit: PushButton
    export: PushButton
    remove: PushButton
    stop: PushButton
    detail: PushButton
    dismiss: PushButton

    def __init__(self):
        super().__init__(tr("Scripts"), subtitle=tr("Manage scripts and their executions."))
        self.scripts = ()
        self.runs = ()
        self.active = set()
        toolbar = QHBoxLayout()
        for name, title, signal in (
            ("create", "Create script", self.create_requested),
            ("import_script", "Import", self.import_requested),
            ("from_template", "From repository", self.template_requested),
            ("variables", "Variables", self.variables_requested),
            ("commands", "Commands", self.commands_requested),
            ("repositories", "Repositories", self.repositories_requested),
        ):
            button = (PrimaryPushButton if name == "create" else PushButton)(tr(title), self)
            setattr(self, name, button)
            button.clicked.connect(lambda checked=False, target=signal: target.emit())
            toolbar.addWidget(button)
        self.master_layout.addLayout(toolbar)
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.master_layout.addWidget(splitter)
        script_panel = QWidget(splitter)
        script_layout = QVBoxLayout(script_panel)
        script_layout.addWidget(BodyLabel(tr("Scripts"), script_panel))
        self.script_list = ListWidget(script_panel)
        script_layout.addWidget(self.script_list)
        script_buttons = QHBoxLayout()
        for name, label, callback in (
            ("play", "Play", self._play),
            ("edit", "Edit", self._edit),
            ("export", "Export", self._export),
            ("remove", "Remove", self._remove),
        ):
            button = PushButton(tr(label), script_panel)
            setattr(self, name, button)
            button.clicked.connect(callback)
            script_buttons.addWidget(button)
        script_layout.addLayout(script_buttons)
        self.automatic = CheckBox(tr("Enable automatic starts"), script_panel)
        self.automatic.toggled.connect(self._automatic_toggled)
        script_layout.addWidget(self.automatic)
        run_panel = QWidget(splitter)
        run_layout = QVBoxLayout(run_panel)
        run_layout.addWidget(BodyLabel(tr("Executions"), run_panel))
        self.run_list = ListWidget(run_panel)
        run_layout.addWidget(self.run_list)
        run_buttons = QHBoxLayout()
        for name, label, callback in (
            ("stop", "Stop", self._stop),
            ("detail", "Details", self._detail),
            ("dismiss", "Remove from history", self._dismiss),
        ):
            button = PushButton(tr(label), run_panel)
            setattr(self, name, button)
            button.clicked.connect(callback)
            run_buttons.addWidget(button)
        run_layout.addLayout(run_buttons)
        splitter.addWidget(script_panel)
        splitter.addWidget(run_panel)
        self.script_list.currentRowChanged.connect(self._selection)
        self.run_list.currentRowChanged.connect(self._selection)
        self._selection()

    @staticmethod
    def _selected(widget):
        item = widget.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def update_scripts(self, scripts, active_by_script=None):
        """Refresh published definitions while keeping the selected ID."""
        selected = self._selected(self.script_list)
        self.scripts = tuple(scripts)
        counts = Counter(active_by_script or ())
        self.script_list.clear()
        for script in self.scripts:
            kinds = []
            if any(isinstance(node, d.ManualTrigger) for node in script.nodes):
                kinds.append(tr("Manual"))
            if any(isinstance(node, d.AutomaticTrigger) for node in script.nodes):
                kinds.append(
                    tr("Automatic") if script.automatic_enabled else tr("Automatic disabled")
                )
            label = f"{script.name} · {', '.join(kinds)}"
            if counts[script.id]:
                label += f" · {counts[script.id]} {tr('running')}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, script.id)
            self.script_list.addItem(item)
            if script.id == selected:
                self.script_list.setCurrentItem(item)
        self._selection()

    def update_runs(self, runs, active_ids=(), *, active_phases=None):
        """Refresh recorded runs, marking active IDs independently of status text."""
        selected = self._selected(self.run_list)
        self.runs = tuple(runs)
        self.active = set(active_ids)
        phases = active_phases or {}
        self.run_list.clear()
        for run in self.runs:
            status = tr("Stopping") if phases.get(run.id) == "stopping" else run.status
            name = getattr(run, "script_name", "")
            trigger = getattr(run, "trigger_name", "")
            label = " · ".join(
                str(part) for part in (name, trigger, run.started_at, status, run.id[:8]) if part
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, run.id)
            self.run_list.addItem(item)
            if run.id == selected:
                self.run_list.setCurrentItem(item)
        self._selection()

    def _selection(self, *_):
        script_id, run_id = self._selected(self.script_list), self._selected(self.run_list)
        script = next((item for item in self.scripts if item.id == script_id), None)
        has_automatic = script is not None and any(
            isinstance(node, d.AutomaticTrigger) for node in script.nodes
        )
        self.automatic.blockSignals(True)
        self.automatic.setChecked(bool(script and script.automatic_enabled))
        self.automatic.setEnabled(has_automatic)
        self.automatic.blockSignals(False)
        self.edit.setEnabled(script is not None)
        self.export.setEnabled(script is not None)
        self.remove.setEnabled(script is not None)
        self.play.setEnabled(
            script is not None and any(isinstance(n, d.ManualTrigger) for n in script.nodes)
        )
        self.stop.setEnabled(run_id in self.active)
        self.detail.setEnabled(run_id is not None)
        self.dismiss.setEnabled(run_id is not None and run_id not in self.active)

    def _automatic_toggled(self, enabled):
        script_id = self._selected(self.script_list)
        if script_id is not None:
            self.enabled_requested.emit(script_id, enabled)

    def _play(self):
        self.play_requested.emit(self._selected(self.script_list))

    def _edit(self):
        self.edit_requested.emit(self._selected(self.script_list))

    def _export(self):
        self.export_requested.emit(self._selected(self.script_list))

    def _remove(self):
        self.remove_requested.emit(self._selected(self.script_list))

    def _stop(self):
        self.stop_requested.emit(self._selected(self.run_list))

    def _detail(self):
        self.detail_requested.emit(self._selected(self.run_list))

    def _dismiss(self):
        self.dismiss_requested.emit(self._selected(self.run_list))
