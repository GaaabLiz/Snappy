"""Fluent dialogs for inspecting and adding managed script repositories."""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QListWidgetItem, QWidget
from qfluentwidgets import BodyLabel, LineEdit, ListWidget, PushButton

from snappy.application.i18n import tr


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
        if not clone:
            form.addRow(tr("Name"), self.name)
            form.addRow(tr("Description"), self.description)
        form.addRow(tr("Remote URL"), self.remote)
        self.yesButton.setText(tr("Connect") if clone else tr("Create"))

    def validate(self) -> bool:
        if self.clone and not self.remote.text().strip():
            self.show_error(tr("Enter a remote URL."))
            return False
        if not self.clone and not self.name.text().strip():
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
            label = entry.path + (" · " + tr("Already staged") if entry.staged else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, entry.path)
            if entry.staged:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            else:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
            self.files.addItem(item)
        form.addRow(self.files)
        self.message = LineEdit(self)
        form.addRow(tr("Commit message"), self.message)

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


class RepositoryManagerDialog(FormDialog):
    """Display ready repositories and forward user actions to the controller.

    Filesystem and Git operations must remain outside this dialog and the GUI
    thread. Busy state prevents closing while a request is still in progress.
    """

    create_requested = Signal()
    clone_requested = Signal()
    refresh_requested = Signal()
    operation_requested = Signal(str, str)
    commit_requested = Signal(str, object, str)
    disconnect_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(self, parent: QWidget):
        super().__init__(tr("Manage repositories"), parent, translate=tr)
        self.widget.setMinimumWidth(660)
        self.busy = False
        self.entries = ()
        self.status_by_identity = {}
        self.yesButton.setText(tr("Close"))
        self.hideCancelButton()
        form = self.form()
        self.list = ListWidget(self)
        self.list.setMinimumHeight(200)
        form.addRow(self.list)
        self.details = BodyLabel("", self)
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(self.details)
        add_row = QHBoxLayout()
        self.create_button = PushButton(tr("Create"), self)
        self.clone_button = PushButton(tr("Connect"), self)
        self.refresh_button = PushButton(tr("Refresh"), self)
        self.disconnect_button = PushButton(tr("Disconnect"), self)
        self.remove_button = PushButton(tr("Remove local copy"), self)
        for button in (
            self.create_button,
            self.clone_button,
            self.refresh_button,
            self.disconnect_button,
            self.remove_button,
        ):
            add_row.addWidget(button)
        form.addRow(add_row)
        operations = QHBoxLayout()
        self.inspect = PushButton(tr("Inspect status"), self)
        self.fetch = PushButton(tr("Fetch"), self)
        self.pull = PushButton(tr("Pull"), self)
        self.push = PushButton(tr("Push"), self)
        self.commit_button = PushButton(tr("Commit"), self)
        for button in (self.inspect, self.fetch, self.pull, self.push, self.commit_button):
            operations.addWidget(button)
        form.addRow(operations)
        self.create_button.clicked.connect(self.create_requested.emit)
        self.clone_button.clicked.connect(self.clone_requested.emit)
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self.inspect.clicked.connect(lambda: self._request("status"))
        self.fetch.clicked.connect(lambda: self._request("fetch"))
        self.pull.clicked.connect(lambda: self._request("pull"))
        self.push.clicked.connect(lambda: self._request("push"))
        self.commit_button.clicked.connect(self._commit)
        self.disconnect_button.clicked.connect(self._disconnect)
        self.remove_button.clicked.connect(self._remove)
        self.list.currentRowChanged.connect(self._selection)
        self._selection(-1)

    def set_busy(self, busy: bool):
        self.busy = busy
        for button in (self.create_button, self.clone_button, self.refresh_button, self.yesButton):
            button.setEnabled(not busy)
        self.list.setEnabled(not busy)
        self._selection(self.list.currentRow())

    def show_checkouts(self, result):
        """Replace the displayed snapshot and keep the selected local ID."""
        selected = self._selected()
        # Git state may have changed outside Snappy since the last inspection.
        self.status_by_identity.clear()
        self.entries = result.ready
        self.list.clear()
        for entry in self.entries:
            item = QListWidgetItem(entry.content.metadata.name)
            item.setData(Qt.ItemDataRole.UserRole, entry.identity)
            self.list.addItem(item)
            if entry.identity == selected:
                self.list.setCurrentItem(item)
        if result.issues:
            self.show_error(tr("Some repositories are unavailable or busy."))
        else:
            self.show_error("")
        self._selection(self.list.currentRow())

    def show_status(self, identity, status):
        """Display status without retaining or exposing a remote URL."""
        self.status_by_identity[identity] = status
        self._selection(self.list.currentRow())

    def _selected(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _selection(self, _):
        identity = self._selected()
        entry = next((item for item in self.entries if item.identity == identity), None)
        for button in (
            self.inspect,
            self.fetch,
            self.pull,
            self.push,
            self.disconnect_button,
            self.remove_button,
        ):
            button.setEnabled(not self.busy and entry is not None)
        if entry is None:
            self.commit_button.setEnabled(False)
            self.details.clear()
            return
        content = entry.content
        text = f"{content.metadata.description}\n" + tr(
            "Variables: {variables} · Commands: {commands} · Scripts: {scripts}",
            variables=len(content.variables),
            commands=len(content.commands),
            scripts=len(content.scripts),
        )
        status = self.status_by_identity.get(identity)
        self.commit_button.setEnabled(
            not self.busy and status is not None and any(not item.staged for item in status.files)
        )
        if status is not None:
            text += "\n" + tr("Branch: {branch}", branch=status.branch or tr("Detached"))
            text += " · " + (
                tr("Remote configured") if status.remote_configured else tr("No remote")
            )
            text += " · " + (tr("Local changes") if status.modified else tr("No local changes"))
        self.details.setText(text)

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
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            return
        super().closeEvent(event)
