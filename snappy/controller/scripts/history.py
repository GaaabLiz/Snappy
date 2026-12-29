"""Coordinate history selection, dismissal and log navigation."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from snappy.application.i18n import tr
from snappy.core.scripts.recovery.publication import ExecutionPublications


class HistoryController:
    def __init__(self, *, history, service, view, submit, refresh, show_error):
        self.history = history
        self.service = service
        self.view = view
        self.submit = submit
        self.refresh = refresh
        self.show_error = show_error

    def dismiss(self, run_id):
        if run_id in self.service.active_ids():
            self.show_error(tr("An active execution cannot be removed."))
            return

        def dismiss_finished():
            if ExecutionPublications(self.history).has_unresolved(run_id):
                raise ValueError(tr("Review the recovery copies before removing this execution."))
            return self.history.dismiss_finished(run_id)

        self.submit(dismiss_finished, self._dismissed)

    def _dismissed(self, removed):
        if not removed:
            self.show_error(tr("This execution is active or no longer available."))
        self.refresh()

    def detail(self, run_id):
        self.view.open_history(run_id)
        self.refresh()

    def open_run_folder(self, run_id):
        run = next((run for run in self.view.runs if run.id == run_id), None)
        if run and run.working_directory:
            QDesktopServices.openUrl(QUrl.fromLocalFile(run.working_directory))

    def open_run_logs(self, run_id):
        run = next((run for run in self.view.runs if run.id == run_id), None)
        if run and run.log_identifier:
            paths = self.service.logs.paths(run.log_identifier)
            if paths:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths["stdout"].parent)))
            else:
                self.show_error(tr("Logs are no longer available for this execution."))

    def show_history(self):
        """Open execution history from the dashboard or Scripts command bar."""
        self.view.open_history()
        self.refresh()
