"""Inspect run history and live execution state in one modeless window."""

from collections.abc import Sequence
from datetime import datetime, timezone
from functools import partial

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QListWidgetItem,
    QSizePolicy,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon,
    InfoBadge,
    ListWidget,
    PushButton,
    SearchLineEdit,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    TextEdit,
    isDarkTheme,
    qconfig,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.model.script_management.execution_history import ExecutionSummary
from snappy.model.script_management.execution_inspection import ExecutionInspection, ExecutionNode
from snappy.view.common.dialogs import apply_fluent_dialog_theme
from snappy.view.script_appearance import script_appearance
from snappy.view.script_card import ScriptIconTile


def status_label(status):
    return {
        "running": tr("Running"),
        "stopping": tr("Stopping"),
        "preparing": tr("Preparing"),
        "waiting_input": tr("Waiting for input"),
        "snapshot_input": tr("Validating snapshot"),
        "showing_alert": tr("Showing alert"),
        "installing_snapshot": tr("Installing snapshot"),
        "finishing": tr("Finishing"),
        "aborting": tr("Stopping"),
        "succeeded": tr("Succeeded"),
        "completed_with_errors": tr("Completed with errors"),
        "completed": tr("Succeeded"),
        "failed": tr("Failed"),
        "cancelled": tr("Cancelled"),
        "interrupted": tr("Interrupted"),
        "waiting": tr("Waiting"),
        "skipped": tr("Skipped"),
        "triggered": tr("Triggered"),
        "not_triggered": tr("Not triggered"),
        "unknown": tr("No recorded result"),
    }.get(status, status)


def status_badge(status, parent):
    text = status_label(status)
    if status in ("succeeded", "completed", "triggered"):
        return InfoBadge.success(text, parent)
    if status == "failed":
        return InfoBadge.error(text, parent)
    if status in ("stopping", "interrupted", "completed_with_errors", "aborting"):
        return InfoBadge.warning(text, parent)
    return InfoBadge.info(text, parent) if status == "running" else CaptionLabel(text, parent)


def plain_label(widget_type, text, parent):
    label = widget_type(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def timing(run):
    try:
        start = datetime.fromisoformat(run.started_at)
        if run.finished_at:
            end = datetime.fromisoformat(run.finished_at)
        elif run.status == "running":
            end = datetime.now(start.tzinfo or timezone.utc)
            if start.tzinfo is None:
                end = end.replace(tzinfo=None)
        else:
            end = None
        elapsed = max(0, (end - start).total_seconds()) if end else None
    except (TypeError, ValueError):
        return run.started_at, ""
    return start.astimezone().strftime("%d %b %Y, %H:%M:%S"), (
        tr("{duration} s", duration=f"{elapsed:.1f}") if elapsed is not None else ""
    )


class DetailSection(SimpleCardWidget):
    """Collapsible details with a keyboard-accessible header."""

    def __init__(self, title, parent, *, status=None, expanded=False):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(0)
        header = QHBoxLayout()
        header.setSpacing(12)
        self.toggle = QToolButton(self)
        self.toggle.setText(title)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setAutoRaise(True)
        self.toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._style_header()
        qconfig.themeChanged.connect(self._style_header)
        self.toggle.setCheckable(True)
        header.addWidget(self.toggle, 1)
        if status:
            header.addWidget(status_badge(status, self))
        layout.addLayout(header)
        self.body = QWidget(self)
        self.content = QVBoxLayout(self.body)
        self.content.setContentsMargins(8, 8, 8, 6)
        self.content.setSpacing(6)
        self.body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout.addWidget(self.body)
        self.toggle.toggled.connect(self._set_expanded)
        self.toggle.setChecked(expanded)
        self._set_expanded(expanded)

    def _style_header(self):
        color = "#f4f4f4" if isDarkTheme() else "#202020"
        self.toggle.setStyleSheet(
            "QToolButton { font-size: 14px; font-weight: 600; padding: 6px; border: 0;"
            f" text-align: left; color: {color}; }}"
            "QToolButton:hover, QToolButton:focus {"
            " background: rgba(128, 128, 128, 30); border-radius: 5px; }"
        )

    def _set_expanded(self, expanded):
        self.body.setVisible(expanded)
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)


def add_text(layout, text, parent, *, copy_label=None):
    if not text:
        return
    viewer = TextEdit(parent)
    viewer.setReadOnly(True)
    viewer.setPlainText(text)
    line_height = viewer.fontMetrics().lineSpacing()
    viewer.setFixedHeight(min(160, 18 + max(2, text.count("\n") + 1) * line_height))
    if copy_label:
        container = QWidget(parent)
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(viewer, 1, Qt.AlignmentFlag.AlignTop)
        button = PushButton(copy_label, parent, FluentIcon.COPY)
        button.clicked.connect(lambda: QApplication.clipboard().setText(text))
        row.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addWidget(container)
    else:
        layout.addWidget(viewer)


def node_section(node: ExecutionNode, parent, *, expanded, reopen=None, step=None, last=False):
    title = tr("Started by {name}", name=node.name) if node.status == "triggered" else node.name
    section = DetailSection(title, parent, status=node.status, expanded=expanded)
    if node.description:
        description = plain_label(BodyLabel, node.description, section)
        description.setWordWrap(True)
        section.content.addWidget(description)
    kind = {
        "ManualTrigger": tr("Manual trigger"),
        "AutomaticTrigger": tr("Automatic trigger"),
        "RunCommand": tr("Run command"),
        "CreateBackup": tr("Create backup"),
        "ReplaceText": tr("Replace text"),
        "ReplaceRegex": tr("Replace regular expression"),
        "SetIni": tr("Edit INI"),
        "SetJson": tr("Edit JSON"),
    }.get(node.kind, node.kind)
    identity = plain_label(CaptionLabel, f"{kind}  ·  {node.id}", section)
    identity.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    identity.setWordWrap(True)
    section.content.insertWidget(0, identity)
    if node.status == "failed":
        add_text(
            section.content,
            node.detail or tr("No error message was recorded."),
            section,
            copy_label=tr("Copy error") if node.detail else None,
        )
    elif node.detail:
        result = plain_label(BodyLabel, node.detail, section)
        result.setWordWrap(True)
        result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        section.content.addWidget(result)
    if node.output:
        section.content.addWidget(CaptionLabel(tr("Output preview"), section))
        add_text(section.content, node.output, section, copy_label=tr("Copy output"))
    if reopen:
        terminal = PushButton(tr("Reopen terminal"), section, FluentIcon.COMMAND_PROMPT)
        terminal.clicked.connect(reopen)
        section.content.addWidget(terminal, alignment=Qt.AlignmentFlag.AlignRight)
    if step is None:
        return section, section

    row = QWidget(parent)
    outer = QHBoxLayout(row)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(12)
    rail = QVBoxLayout()
    rail.setContentsMargins(0, 8, 0, 0)
    rail.setSpacing(3)
    number = StrongBodyLabel(str(step), row)
    number.setAlignment(Qt.AlignmentFlag.AlignCenter)
    number.setFixedSize(28, 28)
    number.setStyleSheet("background: rgba(128, 128, 128, 45); border-radius: 14px;")
    rail.addWidget(number)
    if not last:
        line = QFrame(row)
        line.setFixedWidth(1)
        line.setStyleSheet("background: rgba(128, 128, 128, 90);")
        rail.addWidget(line, 1, Qt.AlignmentFlag.AlignHCenter)
    else:
        rail.addStretch()
    outer.addLayout(rail)
    outer.addWidget(section, 1)
    return row, section


ExecutionRecord = ExecutionSummary | ExecutionInspection


def run_appearance(run: ExecutionRecord | None) -> tuple[FluentIcon, AppColor]:
    if run and run.script:
        return script_appearance(run.script)
    return FluentIcon.CODE, AppColor.SCRIPT_NEUTRAL


class ExecutionHistoryDialog(QDialog):
    stop_requested = Signal(str)
    dismiss_requested = Signal(str)
    folder_requested = Signal(str)
    logs_requested = Signal(str)
    recovery_requested = Signal(str)
    terminal_requested = Signal(str, str)
    refresh_requested = Signal()
    page_requested = Signal()
    detail_requested = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        apply_fluent_dialog_theme(self)
        self.setWindowTitle(tr("Execution history"))
        self.resize(1120, 680)
        self.setMinimumSize(720, 420)
        self.runs: tuple[ExecutionRecord, ...] = ()
        self.phases = {}
        self.terminals = set()
        self.detail = None
        self.page_index = 0
        self.page_size = 50
        self.total_count = 0
        self._detail_request_id = None
        self._rows = {}
        self._preferred_id = None
        self._rendered = None
        self._sections = {}
        self.actions_heading = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        self.split = QSplitter(self)
        self.split.setObjectName("executionHistorySplit")
        self.split.setHandleWidth(9)
        self.split.setChildrenCollapsible(False)
        self._style_separator()
        qconfig.themeChanged.connect(self._style_separator)
        split = self.split
        layout.addWidget(split)
        left = QWidget(split)
        left.setMinimumWidth(280)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 12, 0)
        filters = QHBoxLayout()
        self.search = SearchLineEdit(left)
        self.search.setPlaceholderText(tr("Search executions…"))
        self.filter = ComboBox(left)
        self.filter.addItem(tr("All statuses"), userData="")
        for status in (
            "running",
            "preparing",
            "installing_snapshot",
            "stopping",
            "finishing",
            "succeeded",
            "completed_with_errors",
            "failed",
            "cancelled",
            "interrupted",
        ):
            self.filter.addItem(status_label(status), userData=status)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.filter)
        left_layout.addLayout(filters)
        self.run_list = ListWidget(left)
        self.run_list.setAccessibleName(tr("Executions"))
        left_layout.addWidget(self.run_list, 1)
        self.empty = CaptionLabel("", left)
        left_layout.addWidget(self.empty)
        page_controls = QHBoxLayout()
        self.previous_page = PushButton(tr("Previous page"), left)
        self.page_label = CaptionLabel("", left)
        self.next_page = PushButton(tr("Next page"), left)
        page_controls.addWidget(self.previous_page)
        page_controls.addWidget(self.page_label, 1, Qt.AlignmentFlag.AlignCenter)
        page_controls.addWidget(self.next_page)
        left_layout.addLayout(page_controls)
        split.addWidget(left)

        right = QWidget(split)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 0, 0, 0)
        right_layout.setSpacing(10)
        summary = QWidget(right)
        identity = QHBoxLayout(summary)
        identity.setContentsMargins(0, 4, 0, 10)
        identity.setSpacing(12)
        icon, color = run_appearance(None)
        self.script_tile = ScriptIconTile(icon, color, summary)
        identity.addWidget(self.script_tile)
        labels = QWidget(summary)
        identity.addWidget(labels, 1)
        summary_layout = QVBoxLayout(labels)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        summary_layout.setSpacing(4)
        self.title = plain_label(SubtitleLabel, "", summary)
        self.title.setWordWrap(True)
        self.metadata = plain_label(CaptionLabel, "", summary)
        self.metadata.setWordWrap(True)
        heading = QHBoxLayout()
        heading.addWidget(self.title)
        self.heading_badge = QHBoxLayout()
        heading.addLayout(self.heading_badge)
        heading.addStretch()
        summary_layout.addLayout(heading)
        summary_layout.addWidget(self.metadata)
        right_layout.addWidget(summary)
        self.scroll_area = SingleDirectionScrollArea(right)
        self.scroll_area.setWidgetResizable(True)
        host = QWidget(self.scroll_area)
        self.sections = QVBoxLayout(host)
        self.sections.setContentsMargins(0, 4, 8, 4)
        self.sections.setSpacing(8)
        self.sections.addStretch(1)
        self.scroll_area.setWidget(host)
        self.scroll_area.enableTransparentBackground()
        host.setObjectName("executionHistorySections")
        host.setStyleSheet("QWidget#executionHistorySections { background: transparent; }")
        self.scroll_area.viewport().setAutoFillBackground(False)
        host.setAutoFillBackground(False)
        right_layout.addWidget(self.scroll_area, 1)
        actions = QHBoxLayout()
        actions.addStretch()
        self.folder = PushButton(tr("Open folder"), right, FluentIcon.FOLDER)
        self.logs = PushButton(tr("Open logs"), right, FluentIcon.DOCUMENT)
        self.recovery = PushButton(tr("Recovery copies"), right)
        self.copy_errors = PushButton(tr("Copy errors"), right, FluentIcon.COPY)
        self.copy_errors.clicked.connect(self._copy_errors)
        actions.addWidget(self.copy_errors)
        self.dismiss = PushButton(tr("Remove from history"), right)
        self.stop = PushButton(tr("Stop"), right)
        for button, signal in (
            (self.folder, self.folder_requested),
            (self.logs, self.logs_requested),
            (self.recovery, self.recovery_requested),
            (self.dismiss, self.dismiss_requested),
            (self.stop, self.stop_requested),
        ):
            button.clicked.connect(lambda _, requested=signal: self._request(requested))
            actions.addWidget(button)
        right_layout.addLayout(actions)
        split.addWidget(right)
        split.setSizes([365, 735])

        self.search.textChanged.connect(self._query_changed)
        self.filter.currentIndexChanged.connect(self._query_changed)
        self.previous_page.clicked.connect(lambda: self._change_page(-1))
        self.next_page.clicked.connect(lambda: self._change_page(1))
        self.setTabOrder(self.filter, self.run_list)
        self.run_list.currentItemChanged.connect(self._selection_changed)
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self._tick)
        self._update_list()

    def _style_separator(self):
        color = "rgba(255, 255, 255, 46)" if isDarkTheme() else "rgba(0, 0, 0, 48)"
        self.split.setStyleSheet(
            "QSplitter#executionHistorySplit::handle:horizontal {"
            f" background: {color}; margin: 0 4px; }}"
            "QSplitter#executionHistorySplit::handle:horizontal:hover {"
            f" background: {color}; margin: 0 3px; }}"
        )

    def showEvent(self, event):
        super().showEvent(event)
        self.clock.start()

    def hideEvent(self, event):
        self.clock.stop()
        super().hideEvent(event)

    def _tick(self):
        if self.phases or any(run.status == "running" for run in self.runs):
            self._update_list()
        self.refresh_requested.emit()

    def select_execution(self, run_id):
        self._preferred_id = run_id
        self.search.clear()
        self.filter.setCurrentIndex(0)
        self._update_list()

    def update_runs(
        self,
        runs: Sequence[ExecutionRecord],
        phases,
        terminals,
        *,
        total_count=None,
        page_index=None,
        detail=None,
    ):
        self.runs = tuple(runs)
        self.phases = dict(phases)
        self.terminals = set(terminals)
        if total_count is not None:
            self.total_count = total_count
        if page_index is not None:
            self.page_index = page_index
        selected_id = self.requested_selection_id()
        if detail is not None and detail.id == selected_id:
            self.detail = detail
            self._detail_request_id = None
        else:
            self.detail = next(
                (
                    run
                    for run in self.runs
                    if run.id == selected_id and isinstance(run, ExecutionInspection)
                ),
                None,
            )
        self._update_page_controls()
        self._update_list()

    def update_detail(self, detail):
        if detail is not None and detail.id == self.selected_id():
            self.detail = detail
            self._detail_request_id = None
            selected = next((run for run in self.runs if run.id == detail.id), detail)
            self._show_run(selected)

    def _query_changed(self, *_):
        self.page_index = 0
        self._update_list()
        self.page_requested.emit()

    def _change_page(self, amount):
        count = max(1, (self.total_count + self.page_size - 1) // self.page_size)
        page = min(count - 1, max(0, self.page_index + amount))
        if page != self.page_index:
            self.page_index = page
            self._preferred_id = None
            self.run_list.setCurrentItem(None)
            self.page_requested.emit()

    def _update_page_controls(self):
        count = max(1, (self.total_count + self.page_size - 1) // self.page_size)
        previous = self.page_index
        if self.page_index >= count:
            self.page_index = count - 1
        self.page_label.setText(
            tr("Page {page} of {total}", page=self.page_index + 1, total=count)
            if self.total_count
            else tr("No executions yet.")
        )
        self.previous_page.setEnabled(self.page_index > 0)
        self.next_page.setEnabled(self.page_index + 1 < count)
        if self.page_index != previous:
            self.page_requested.emit()

    def _status(self, run):
        phase = self.phases.get(run.id)
        return ("stopping" if phase == "aborting" else phase) if phase else run.status

    def _update_list(self, *_):
        query = self.search.text().strip().casefold()
        status_filter = self.filter.currentData()
        visible = {
            run.id: run
            for run in sorted(
                self.runs,
                key=lambda run: (
                    self._status(run)
                    in {
                        "preparing",
                        "running",
                        "stopping",
                        "finishing",
                        "waiting_input",
                        "snapshot_input",
                        "showing_alert",
                        "installing_snapshot",
                    }
                ),
                reverse=True,
            )
            if (not status_filter or self._status(run) == status_filter)
            and query in f"{run.script_name} {run.script_id} {run.trigger_name} {run.id}".casefold()
        }
        selected = self._preferred_id or self.selected_id()
        if tuple(visible) != tuple(self._rows):
            self.run_list.blockSignals(True)
            self.run_list.clear()
            self._rows.clear()
            for run_id in visible:
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, run_id)
                item.setSizeHint(QSize(0, 60))
                self.run_list.addItem(item)
                row = QWidget(self.run_list)
                outer = QHBoxLayout(row)
                tile = ScriptIconTile(*run_appearance(visible[run_id]), row)
                outer.addWidget(tile)
                labels = QVBoxLayout()
                name = plain_label(StrongBodyLabel, "", row)
                metadata = plain_label(CaptionLabel, "", row)
                labels.addWidget(name)
                labels.addWidget(metadata)
                outer.addLayout(labels, 1)
                badge = QHBoxLayout()
                outer.addLayout(badge)
                self.run_list.setItemWidget(item, row)
                self._rows[run_id] = (item, name, metadata, badge, tile)
            selected_row = next(iter(self._rows.values()), None)
            if selected in self._rows:
                selected_row = self._rows[selected]
            if selected_row:
                self.run_list.setCurrentItem(selected_row[0])
            self.run_list.blockSignals(False)
        if selected in self._rows and selected != self.selected_id():
            self.run_list.setCurrentItem(self._rows[selected][0])
        if self._preferred_id in visible:
            self._preferred_id = None
        for run_id, run in visible.items():
            item, name, metadata, badge, tile = self._rows[run_id]
            appearance = run_appearance(run)
            if appearance != (tile.icon, tile.color):
                tile.set_appearance(*appearance)
            name.setText(run.script_name)
            metadata.setText("  ·  ".join(filter(None, timing(run))))
            status = self._status(run)
            item.setData(
                Qt.ItemDataRole.AccessibleTextRole, f"{run.script_name} — {status_label(status)}"
            )
            parent = name.parentWidget()
            previous = badge.itemAt(0)
            previous_widget = previous.widget() if previous is not None else None
            if previous_widget is None or previous_widget.property("runStatus") != status:
                if previous:
                    if previous_widget is not None:
                        previous_widget.hide()
                    removed = badge.takeAt(0)
                    removed_widget = removed.widget() if removed is not None else None
                    if removed_widget is not None:
                        removed_widget.deleteLater()
                label = status_badge(status, parent)
                label.setProperty("runStatus", status)
                badge.addWidget(label)
        self.empty.setText(tr("No matching executions.") if self.runs else tr("No executions yet."))
        self.empty.setVisible(not visible)
        selected = visible.get(self.selected_id())
        self._show_run(selected)
        if selected is not None and not isinstance(selected, ExecutionInspection):
            if self.detail is None or self.detail.id != selected.id:
                self._request_detail(selected.id)

    def selected_id(self):
        item = self.run_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def requested_selection_id(self):
        """Include a pending deep link that is not on the currently loaded page."""
        return self._preferred_id or self.selected_id()

    def _selection_changed(self, *_):
        self._preferred_id = None
        run = next((run for run in self.runs if run.id == self.selected_id()), None)
        self.detail = run if isinstance(run, ExecutionInspection) else None
        self._show_run(run)
        if run is not None and self.detail is None:
            self._request_detail(run.id)

    def _request_detail(self, run_id):
        if self._detail_request_id != run_id:
            self._detail_request_id = run_id
            self.detail_requested.emit(run_id)

    def _request(self, signal):
        if run_id := self.selected_id():
            signal.emit(run_id)

    def _copy_errors(self):
        selected = next((run for run in self.runs if run.id == self.selected_id()), None)
        run = self.detail or (selected if isinstance(selected, ExecutionInspection) else None)
        if run:
            errors = [
                "\n".join(filter(None, (node.name, node.detail, node.output)))
                for node in run.nodes
                if node.status == "failed"
            ]
            if errors:
                QApplication.clipboard().setText("\n\n".join((run.script_name, *errors)))

    def _show_run(self, run):
        run_id = run.id if run else None
        detail = (
            self.detail
            if run is not None and self.detail is not None and self.detail.id == run_id
            else run
            if isinstance(run, ExecutionInspection)
            else None
        )
        phase = self.phases.get(run_id)
        self.stop.setVisible(phase is not None)
        self.stop.setEnabled(
            phase
            in (
                "running",
                "preparing",
                "waiting_input",
                "snapshot_input",
                "showing_alert",
                "installing_snapshot",
            )
        )
        self.dismiss.setVisible(bool(run and phase is None and run.status != "running"))
        self.recovery.setVisible(bool(run and phase is None and run.status != "running"))
        self.folder.setEnabled(bool(run and run.working_directory))
        self.logs.setEnabled(bool(run and run.log_identifier))
        self.copy_errors.setVisible(
            bool(detail and any(node.status == "failed" for node in detail.nodes))
        )
        self.title.setText(run.script_name if run else tr("Select an execution"))
        self.script_tile.setVisible(run is not None)
        appearance = run_appearance(run)
        if appearance != (self.script_tile.icon, self.script_tile.color):
            self.script_tile.set_appearance(*appearance)
        status = self._status(run) if run else None
        badge = self.heading_badge.itemAt(0)
        badge_widget = badge.widget() if badge is not None else None
        if badge_widget is not None and badge_widget.property("runStatus") != status:
            removed = self.heading_badge.takeAt(0)
            removed_widget = removed.widget() if removed is not None else None
            if removed_widget is not None:
                removed_widget.deleteLater()
            badge = None
        if status and badge is None:
            label = status_badge(status, self.title.parentWidget())
            label.setProperty("runStatus", status)
            self.heading_badge.addWidget(label)
        self.metadata.setText(
            "  ·  ".join(filter(None, (run.trigger_name, *timing(run)))) if run else ""
        )
        terminals = frozenset(node_id for identity, node_id in self.terminals if identity == run_id)
        previous = self._rendered
        if previous == (run, detail, terminals):
            return
        self._rendered = (run, detail, terminals)
        same_run = bool(run and previous and previous[0] and previous[0].id == run_id)
        if not same_run or (detail is not None and previous[1] is None):
            while self.sections.count() > 1:
                item = self.sections.takeAt(0)
                widget = item.widget() if item is not None else None
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
            self._sections.clear()
            self.actions_heading = None
            self.scroll_area.verticalScrollBar().setValue(0)
        if not run:
            return

        if detail is None:
            while self.sections.count() > 1:
                item = self.sections.takeAt(0)
                widget = item.widget() if item is not None else None
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
            self._sections.clear()
            self.actions_heading = None
            self.sections.insertWidget(
                0,
                CaptionLabel(tr("Loading execution details…"), self.scroll_area.widget()),
            )
            return

        triggers = [node for node in detail.nodes if node.status in ("triggered", "not_triggered")]
        actions = [node for node in detail.nodes if node not in triggers]
        if self.actions_heading is not None:
            self.sections.removeWidget(self.actions_heading)
        for index, node in enumerate((*triggers, *actions)):
            can_reopen = node.id in terminals
            current = self._sections.get(node.id)
            if current and current[:2] == (node, can_reopen):
                continue
            expanded = node.status in ("failed", "running", "cancelled")
            if current:
                old_node, _, old, row = current
                expanded |= old.toggle.isChecked() and old_node.status not in ("running", "failed")
                if old_node.status == node.status:
                    expanded = old.toggle.isChecked()
                self.sections.removeWidget(row)
                row.hide()
                row.deleteLater()
            reopen = None
            if can_reopen:
                reopen = partial(self.terminal_requested.emit, run.id, node.id)
            step = index + 1 - len(triggers) if index >= len(triggers) else None
            row, section = node_section(
                node,
                self.scroll_area.widget(),
                expanded=expanded,
                reopen=reopen,
                step=step,
                last=step == len(actions),
            )
            self.sections.insertWidget(index, row)
            self._sections[node.id] = (node, can_reopen, section, row)

        if actions:
            if self.actions_heading is None:
                self.actions_heading = StrongBodyLabel(tr("Actions"), self.scroll_area.widget())
                self.actions_heading.setContentsMargins(0, 12, 0, 2)
            self.sections.insertWidget(len(triggers), self.actions_heading)
