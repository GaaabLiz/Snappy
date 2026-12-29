"""Manage interactive terminals by execution and action identity."""

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from snappy.view.scripts.execution.terminal import ScriptTerminal


class TerminalManager(QObject):
    """Open and reopen a run's live terminal without affecting other runs.

    ``keep_running`` hides the same terminal on close; otherwise closing an
    active terminal asks for confirmation and requests Stop for that run.
    """

    def __init__(self, service, parent: QWidget, *, keep_running: bool = False):
        super().__init__(parent)
        self.service = service
        self.parent_window = parent
        self.keep_running = keep_running
        self.windows = {}
        service.terminal_requested.connect(self.open)
        service.finished.connect(self._finished)

    def open(self, run_id: str, node_id: str, session) -> None:
        """Display a new terminal session on the GUI thread."""
        key = (run_id, node_id)
        terminal = ScriptTerminal(
            session,
            self.parent_window,
            keep_running=self.keep_running,
            on_stop=lambda: self.service.stop(run_id),
        )
        self.windows[key] = terminal
        terminal.destroyed.connect(lambda: self.windows.pop(key, None))
        terminal.showNormal()
        terminal.raise_()
        terminal.activateWindow()

    def reopen(self, run_id: str, node_id: str) -> bool:
        """Show a hidden live terminal if it is still available."""
        terminal = self.windows.get((run_id, node_id))
        if terminal is None:
            return False
        terminal.showNormal()
        terminal.raise_()
        terminal.activateWindow()
        return True

    def _finished(self, run_id: str, result) -> None:
        for key in tuple(self.windows):
            if key[0] == run_id and not self.windows[key].isVisible():
                self.windows[key].close()
