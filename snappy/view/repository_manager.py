"""Fluent windows and dialogs for managed script repositories."""

from pylizlib.qtfw.ui.forms import FormDialog, ValidationMessage
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QListWidgetItem,
    QSizePolicy,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    CommandBar,
    FluentIcon,
    LineEdit,
    ListWidget,
    PushButton,
    TitleLabel,
    qconfig,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.view.common.table import SnappyTableWidget


def _expand_repository_fields(dialog, *fields):
    """Give repository forms enough room for names, descriptions, and remote URLs."""
    dialog.widget.setMinimumWidth(820)
    for field in fields:
        field.setMinimumWidth(620)
        field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)



class RepositoryInputDialog(FormDialog):
    """Collect metadata for a new repository or the source of a clone."""

    def __init__(self, parent: QWidget, *, clone: bool):
        super().__init__(
            tr("Connect repository") if clone else tr("Create repository"), parent, translate=tr
        )
        self.clone = clone
        form = self.form()
        self.name = LineEdit(self)
        self.description = LineEdit(self)
        self.remote = LineEdit(self)
        self.remote.setPlaceholderText("https://github.com/owner/repository.git")
        self.remote.setClearButtonEnabled(True)
        self.help = CaptionLabel(
            tr(
                "Connect to a remote script repository. Empty remotes are initialized with repo.json."
                if clone
                else "Create locally, or clone an empty remote and initialize repo.json."
            ),
            self,
        )
        self.help.setWordWrap(True)
        form.addRow(self.help)
        if not clone:
            form.addRow(tr("Name"), self.name)
            form.addRow(tr("Description"), self.description)
        form.addRow(tr("Remote URL"), self.remote)
        _expand_repository_fields(self, self.name, self.description, self.remote)
        self.yesButton.setText(tr("Connect") if clone else tr("Create"))

    def validate(self) -> bool:
        if self.clone and not self.remote.text().strip():
            self.show_error(tr("Enter a remote URL."))
            return False
        if (
            not self.clone
            and not self.name.text().strip()
            and not self.remote.text().strip()
        ):
            self.show_error(tr("Enter a repository name."))
            return False
        self.show_error("")
        return True


class RepositoryCommitDialog(FormDialog):
    """Choose changed files and a message without replacing staged changes."""

    def __init__(self, parent: QWidget, files):
        super().__init__(tr("Commit changes"), parent, translate=tr)
        self.yesButton.setText(tr("Commit"))
        form = self.form()
        self.files = ListWidget(self)
        self.files.setMinimumHeight(200)
        for entry in files:
            suffix = tr("Partially staged") if entry.partially_staged else tr("Already staged")
            label = entry.path + (" · " + suffix if entry.staged else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, entry.path)
            if entry.partially_staged:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            else:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
            self.files.addItem(item)
        form.addRow(self.files)
        self.message = LineEdit(self)
        form.addRow(tr("Commit message"), self.message)
        _expand_repository_fields(self, self.message)

    def selected_paths(self):
        return tuple(
            self.files.item(index).data(Qt.ItemDataRole.UserRole)
            for index in range(self.files.count())
            if self.files.item(index).checkState() == Qt.CheckState.Checked
        )

    def validate(self) -> bool:
        if not self.selected_paths():
            self.show_error(tr("Select at least one file."))
            return False
        if not self.message.text().strip():
            self.show_error(tr("Enter a commit message."))
            return False
        self.show_error("")
        return True


class RepositoryRemoteDialog(FormDialog):
    """Set the origin URL without displaying or copying an existing URL."""

    def __init__(self, parent):
        super().__init__(tr("Set repository remote"), parent, translate=tr)
        self.remote = LineEdit(self)
        form = self.form()
        form.addRow(BodyLabel(tr("This replaces the origin remote if one exists."), self))
        form.addRow(tr("Remote URL"), self.remote)
        _expand_repository_fields(self, self.remote)

    def validate(self):
        if not self.remote.text().strip():
            self.show_error(tr("Enter a remote URL."))
            return False
        self.show_error("")
        return True


class RepositoryMetadataDialog(FormDialog):
    """Edit only the name and description of shared repository metadata."""

    def __init__(self, parent, metadata):
        super().__init__(tr("Edit repository metadata"), parent, translate=tr)
        form = self.form()
        self.name = LineEdit(self)
        self.name.setText(metadata.name)
        self.description = LineEdit(self)
        self.description.setText(metadata.description)
        form.addRow(tr("Name"), self.name)
        form.addRow(tr("Description"), self.description)
        _expand_repository_fields(self, self.name, self.description)

    def validate(self):
        if not self.name.text().strip():
            self.show_error(tr("Enter a repository name."))
            return False
        self.show_error("")
        return True


class RepositoryDetailsDialog(FormDialog):
    """Show repository metadata and its shareable definitions separately."""

    metadata_requested = Signal()
    add_resource_requested = Signal(str)
    edit_resource_requested = Signal(str)
    remove_resource_requested = Signal(str)

    def __init__(self, parent: QWidget, entry, snapshot=None):
        super().__init__(tr("Repository details"), parent, translate=tr)
        self.entry = entry
        self.snapshot = snapshot
        self.busy = False
        self.yesButton.setText(tr("Close"))
        self.hideCancelButton()
        form = self.form()
        metadata = entry.content.metadata
        self.metadata = BodyLabel(f"{metadata.name}\n{metadata.description}", self)
        self.metadata.setTextFormat(Qt.TextFormat.PlainText)
        self.metadata.setWordWrap(True)
        form.addRow(self.metadata)
        self.edit_metadata = PushButton(tr("Edit metadata"), self)
        self.edit_metadata.setEnabled(snapshot is not None)
        self.edit_metadata.clicked.connect(self.metadata_requested.emit)
        form.addRow(self.edit_metadata)
        self.filter = ComboBox(self)
        for label, kind in (
            ("All", "all"),
            ("Variables", "variables"),
            ("Commands", "commands"),
            ("Scripts", "scripts"),
        ):
            self.filter.addItem(tr(label), userData=kind)
        form.addRow(tr("Type"), self.filter)
        self.resources = ListWidget(self)
        self.resources.setMinimumHeight(200)
        form.addRow(self.resources)
        actions = QHBoxLayout()
        self.add_variable = PushButton(tr("New variable"), self)
        self.add_command = PushButton(tr("New command"), self)
        self.add_script = PushButton(tr("New script"), self)
        self.edit_resource = PushButton(tr("Edit"), self)
        self.remove_resource = PushButton(tr("Remove"), self)
        for button in (
            self.add_variable,
            self.add_command,
            self.add_script,
            self.edit_resource,
            self.remove_resource,
        ):
            actions.addWidget(button)
        form.addRow(actions)
        self.add_variable.clicked.connect(lambda: self.add_resource_requested.emit("variables"))
        self.add_command.clicked.connect(lambda: self.add_resource_requested.emit("commands"))
        self.add_script.clicked.connect(lambda: self.add_resource_requested.emit("scripts"))
        self.edit_resource.clicked.connect(
            lambda: self._request_resource(self.edit_resource_requested)
        )
        self.remove_resource.clicked.connect(
            lambda: self._request_resource(self.remove_resource_requested)
        )
        self.resources.currentRowChanged.connect(self._resource_selection)
        self.filter.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def set_snapshot(self, entry, snapshot):
        self.entry, self.snapshot = entry, snapshot
        metadata = entry.content.metadata
        self.metadata.setText(f"{metadata.name}\n{metadata.description}")
        self._refresh()

    def set_busy(self, busy):
        self.busy = busy
        self.yesButton.setEnabled(not busy)
        self.edit_metadata.setEnabled(not busy and self.snapshot is not None)
        self.filter.setEnabled(not busy)
        self.resources.setEnabled(not busy)
        self._resource_selection()

    def validate(self):
        return not self.busy

    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            return
        super().closeEvent(event)

    def _resource_selection(self, *_):
        available = not self.busy and self.snapshot is not None
        self.add_variable.setEnabled(available)
        self.add_command.setEnabled(available)
        self.add_script.setEnabled(available)
        item = self.resources.currentItem()
        path = item.data(Qt.ItemDataRole.UserRole) if item else None
        editable = available and path is not None
        self.edit_resource.setEnabled(editable)
        self.remove_resource.setEnabled(editable)

    def _request_resource(self, signal):
        item = self.resources.currentItem()
        path = item.data(Qt.ItemDataRole.UserRole) if item else None
        if path:
            signal.emit(path)

    def _refresh(self, *_):
        current = self.resources.currentItem()
        selected = current.data(Qt.ItemDataRole.UserRole) if current else None
        self.resources.clear()
        content = self.entry.content
        kind = self.filter.currentData()
        for group, label in (
            ("variables", "Variable"),
            ("commands", "Command"),
            ("scripts", "Script"),
        ):
            if kind not in ("all", group):
                continue
            for resource in getattr(content, group):
                name = resource.key if group == "variables" else resource.name
                identity = resource.key if group == "variables" else resource.id
                missing = sum(item.owner == identity for item in content.missing)
                text = f"{name} · {tr(label)}"
                if missing:
                    text += " · " + tr("Missing dependencies: {count}", count=missing)
                item = QListWidgetItem(text)
                if self.snapshot is not None:
                    record = next(
                        (
                            record
                            for record in self.snapshot.files
                            if record.path.startswith(group + "/") and record.definition == resource
                        ),
                        None,
                    )
                    if record:
                        item.setData(Qt.ItemDataRole.UserRole, record.path)
                self.resources.addItem(item)
                if selected is not None and item.data(Qt.ItemDataRole.UserRole) == selected:
                    self.resources.setCurrentItem(item)
        self._resource_selection()


class RepositoryRemovalDialog(FormDialog):
    """Show the exact local checkout and unprotected work before deletion."""

    def __init__(self, parent: QWidget, preview):
        super().__init__(tr("Remove local checkout"), parent, translate=tr)
        self.yesButton.setText(tr("Delete local copy"))
        form = self.form()
        location = BodyLabel(tr("Path: {path}", path=str(preview.path)), self)
        location.setTextFormat(Qt.TextFormat.PlainText)
        location.setWordWrap(True)
        form.addRow(location)
        summary = BodyLabel(
            tr(
                "Local commits not in cached remote refs: {count}", count=preview.local_only_commits
            ),
            self,
        )
        summary.setWordWrap(True)
        form.addRow(summary)
        remote = BodyLabel(
            tr("Remote state has not been verified.")
            if preview.remote_configured
            else tr("No remote is configured; local commits may exist only here."),
            self,
        )
        remote.setWordWrap(True)
        form.addRow(remote)
        form.addRow(BodyLabel(tr("Modified or added files:"), self))
        self.files = ListWidget(self)
        self.files.setMinimumHeight(150)
        for entry in preview.files:
            self.files.addItem(entry.path + (" · " + tr("Already staged") if entry.staged else ""))
        if not preview.files:
            self.files.addItem(tr("No changed files"))
        form.addRow(self.files)


class _RepositoryTableWidget(SnappyTableWidget):
    """Repository table with a list-style row-selection convenience method."""

    def setCurrentRow(self, row: int):
        if row < 0:
            self.setCurrentCell(-1, -1)
        elif row < self.rowCount():
            self.setCurrentCell(row, 0)


class RepositoryManagerWindow(QWidget):
    """Standalone repository workspace with one command bar and a repository table."""

    create_requested = Signal()
    clone_requested = Signal()
    refresh_requested = Signal()
    operation_requested = Signal(str, str)
    commit_requested = Signal(str, object, str)
    disconnect_requested = Signal(str)
    remove_requested = Signal(str)
    details_requested = Signal(str)
    remote_requested = Signal(str)

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(tr("Manage repositories"))
        self.setMinimumSize(960, 520)
        self.resize(1240, 620)
        self.setAutoFillBackground(True)
        self._apply_background()
        qconfig.themeChanged.connect(self._apply_background)

        self.busy = False
        self.entries = ()
        self.status_by_identity = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(8)

        title = TitleLabel(tr("Manage repositories"), self)
        title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        subtitle = CaptionLabel(
            tr("Manage and synchronize reusable script repositories."), self
        )
        subtitle.setWordWrap(True)
        subtitle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        self.command_bar = CommandBar(self)
        self.command_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.command_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.command_bar.setFixedHeight(42)
        self.create_button = PushButton(tr("Create"), self, FluentIcon.ADD)
        self.clone_button = PushButton(tr("Connect"), self, FluentIcon.LINK)
        self.refresh_button = PushButton(tr("Refresh"), self, FluentIcon.SYNC)
        self.details_button = PushButton(tr("Details"), self, FluentIcon.INFO)
        self.disconnect_button = PushButton(tr("Disconnect"), self, FluentIcon.CLOSE)
        self.remove_button = PushButton(tr("Remove local copy"), self, FluentIcon.DELETE)
        self.inspect = PushButton(tr("Inspect status"), self, FluentIcon.SEARCH)
        self.fetch = PushButton(tr("Fetch"), self, FluentIcon.DOWNLOAD)
        self.pull = PushButton(tr("Pull"), self, FluentIcon.DOWN)
        self.push = PushButton(tr("Push"), self, FluentIcon.UP)
        self.commit_button = PushButton(tr("Commit"), self, FluentIcon.SAVE)
        self.remote_button = PushButton(tr("Set remote"), self, FluentIcon.LINK)

        for button in (
            self.create_button,
            self.clone_button,
            self.refresh_button,
            self.details_button,
            self.disconnect_button,
            self.remove_button,
            self.inspect,
            self.fetch,
            self.pull,
            self.push,
            self.commit_button,
            self.remote_button,
        ):
            button.setFixedHeight(34)

        for button in (self.create_button, self.clone_button, self.refresh_button):
            self.command_bar.addWidget(button)
        self.command_bar.addSeparator()
        for button in (self.details_button, self.disconnect_button, self.remove_button):
            self.command_bar.addWidget(button)
        self.command_bar.addSeparator()
        for button in (
            self.inspect,
            self.fetch,
            self.pull,
            self.push,
            self.commit_button,
            self.remote_button,
        ):
            self.command_bar.addWidget(button)
        self.command_bar.setMinimumWidth(self.command_bar.suitableWidth())
        layout.addWidget(self.command_bar)

        self.empty_state = CaptionLabel(
            tr("No repositories yet. Use Create or Connect above to add one."), self
        )
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_state.setWordWrap(True)
        self.empty_state.setMinimumHeight(140)
        self.empty_state.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        layout.addWidget(self.empty_state, 1)

        self.table = _RepositoryTableWidget(
            self, column_weights=(0.18, 0.25, 0.22, 0.13, 0.11, 0.11)
        )
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            [
                tr("Repository"),
                tr("Description"),
                tr("Definitions"),
                tr("Branch"),
                tr("Remote"),
                tr("Working tree"),
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setWordWrap(False)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.table.hide()
        self.table.itemSelectionChanged.connect(self._selection)
        self.table.itemDoubleClicked.connect(lambda *_: self._details())
        self.list = self.table
        layout.addWidget(self.table, 1)

        self.details = BodyLabel("", self)
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.hide()
        layout.addWidget(self.details)
        self.error = ValidationMessage(self)
        layout.addWidget(self.error)

        self.create_button.clicked.connect(self.create_requested.emit)
        self.clone_button.clicked.connect(self.clone_requested.emit)
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.inspect.clicked.connect(lambda: self._request("status"))
        self.fetch.clicked.connect(lambda: self._request("fetch"))
        self.pull.clicked.connect(lambda: self._request("pull"))
        self.push.clicked.connect(lambda: self._request("push"))
        self.commit_button.clicked.connect(self._commit)
        self.remote_button.clicked.connect(self._remote)
        self.details_button.clicked.connect(self._details)
        self.disconnect_button.clicked.connect(self._disconnect)
        self.remove_button.clicked.connect(self._remove)
        self._selection()
        self.resize(max(1240, self.command_bar.suitableWidth() + 56), 620)

    def _apply_background(self):
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, AppColor.DOCUMENT_BACKGROUND.color())
        self.setPalette(palette)

    def set_busy(self, busy: bool):
        self.busy = busy
        for button in (self.create_button, self.clone_button, self.refresh_button):
            button.setEnabled(not busy)
        self.table.setEnabled(not busy)
        self._selection()

    def show_error(self, message: str):
        self.error.show_message(message)

    def show_checkouts(self, result):
        """Replace the table rows while retaining the selected local identity."""
        selected = self._selected()
        self.status_by_identity.clear()
        self.entries = result.ready
        self._refresh_table(selected)
        if result.issues:
            self.show_error(tr("Some repositories are unavailable or busy."))
        else:
            self.show_error("")

    def show_status(self, identity, status):
        """Display status without retaining or exposing a remote URL."""
        self.status_by_identity[identity] = status
        self._refresh_table(self._selected())

    def select_checkout(self, identity: str):
        for row, entry in enumerate(self.entries):
            if entry.identity == identity:
                self.table.setCurrentRow(row)
                return

    @staticmethod
    def _cell(text: str, tooltip: str = "") -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setToolTip(tooltip or text)
        return item

    def _refresh_table(self, selected):
        self.table.blockSignals(True)
        try:
            self.table.clearContents()
            self.table.setRowCount(len(self.entries))
            for row, entry in enumerate(self.entries):
                content = entry.content
                status = self.status_by_identity.get(entry.identity)
                definitions = tr(
                    "{variables} variables · {commands} commands · {scripts} scripts",
                    variables=len(content.variables),
                    commands=len(content.commands),
                    scripts=len(content.scripts),
                )
                values = (
                    content.metadata.name,
                    content.metadata.description or "—",
                    definitions,
                    (status.branch or tr("Detached")) if status else tr("Not inspected"),
                    (
                        tr("Remote configured") if status.remote_configured else tr("No remote")
                    )
                    if status
                    else tr("Not inspected"),
                    (
                        tr("Local changes") if status.modified else tr("No local changes")
                    )
                    if status
                    else tr("Not inspected"),
                )
                for column, value in enumerate(values):
                    tooltip = str(entry.path) if column == 0 else value
                    item = self._cell(value, tooltip)
                    if column == 0:
                        item.setData(Qt.ItemDataRole.UserRole, entry.identity)
                    self.table.setItem(row, column, item)
                self.table.setRowHeight(row, 42)
                if entry.identity == selected:
                    self.table.setCurrentRow(row)
            self.table.setVisible(bool(self.entries))
            self.empty_state.setVisible(not self.entries)
        finally:
            self.table.blockSignals(False)
        self._selection()

    def _selected(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _selection(self, *_):
        identity = self._selected()
        entry = next((item for item in self.entries if item.identity == identity), None)
        available = not self.busy and entry is not None
        for button in (
            self.inspect,
            self.fetch,
            self.pull,
            self.push,
            self.disconnect_button,
            self.remove_button,
            self.details_button,
            self.remote_button,
        ):
            button.setEnabled(available)
        if entry is None:
            self.commit_button.setEnabled(False)
            self.details.clear()
            self.details.hide()
            return
        content = entry.content
        text = f"{content.metadata.description}\n" if content.metadata.description else ""
        text += tr(
            "Variables: {variables} · Commands: {commands} · Scripts: {scripts}",
            variables=len(content.variables),
            commands=len(content.commands),
            scripts=len(content.scripts),
        )
        status = self.status_by_identity.get(identity)
        self.commit_button.setEnabled(
            not self.busy
            and status is not None
            and any(not item.partially_staged for item in status.files)
        )
        if status is not None:
            text += "\n" + tr("Branch: {branch}", branch=status.branch or tr("Detached"))
            text += " · " + (
                tr("Remote configured") if status.remote_configured else tr("No remote")
            )
            text += " · " + (tr("Local changes") if status.modified else tr("No local changes"))
        self.details.show()
        self.details.setText(text)

    def _details(self):
        identity = self._selected()
        if identity:
            self.details_requested.emit(identity)

    def _remote(self):
        identity = self._selected()
        if identity:
            self.remote_requested.emit(identity)

    def _remove(self):
        identity = self._selected()
        if identity:
            self.remove_requested.emit(identity)

    def _disconnect(self):
        identity = self._selected()
        if identity:
            self.disconnect_requested.emit(identity)

    def _commit(self):
        identity = self._selected()
        status = self.status_by_identity.get(identity)
        if status is None:
            return
        dialog = RepositoryCommitDialog(self, status.files)
        if dialog.exec():
            self.commit_requested.emit(identity, dialog.selected_paths(), dialog.message.text())

    def _request(self, operation):
        identity = self._selected()
        if identity:
            self.operation_requested.emit(operation, identity)

    def validate(self) -> bool:
        return not self.busy

    def reject(self):
        if not self.busy:
            self.close()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            return
        super().closeEvent(event)


RepositoryManagerDialog = RepositoryManagerWindow
