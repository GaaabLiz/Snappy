"""Present script input requests in order on the application's Qt thread."""

import json
import math
from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d


class ScriptInteractions(QObject):
    def __init__(self, service, view, catalogues):
        super().__init__(view)
        self.service = service
        self.view = view
        self.catalogues = catalogues
        self.pending = deque()
        self.current = None
        service.input_requested.connect(self.enqueue, Qt.ConnectionType.QueuedConnection)
        service.alert_requested.connect(self.alert, Qt.ConnectionType.QueuedConnection)
        service.interaction_closed.connect(self.close_run)

    def enqueue(self, run_id, node):
        if self.service.interaction_pending(run_id, node.id, "waiting_input"):
            self.pending.append((run_id, node))
            self._show_next()

    def _show_next(self):
        if self.current is not None or not self.pending:
            return
        run_id, node = self.pending.popleft()
        if not self.service.interaction_pending(run_id, node.id, "waiting_input"):
            self._show_next()
            return
        dialog = QInputDialog(QApplication.activeModalWidget() or self.view.window())
        dialog.setWindowTitle(tr("Script input") + " — " + self.service.script_name(run_id))
        dialog.setLabelText(node.prompt or node.name)
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        choices = {}
        if node.value_type is d.NodeValueType.BOOLEAN:
            choices = {tr("True"): True, tr("False"): False}
        elif node.value_type is d.NodeValueType.SNAPSHOT:
            choices = {
                f"{item.name} — {item.id}": (catalogue.id, item.id)
                for catalogue in self.catalogues()
                for item in catalogue.snapshots
            }
            if not choices:
                dialog.setLabelText(tr("The current catalogue has no snapshots."))
                dialog.setOkButtonText(tr("Close"))
        if choices:
            dialog.setComboBoxItems(list(choices))
        self.current = (run_id, dialog)

        def finish(result):
            if self.current != (run_id, dialog):
                return
            self.current = None
            try:
                if not result or (node.value_type is d.NodeValueType.SNAPSHOT and not choices):
                    self.service.stop(run_id)
                    return
                raw = dialog.textValue()
                if choices:
                    value = choices[raw]
                elif node.value_type is d.NodeValueType.NUMBER:
                    value = json.loads(raw)
                    if type(value) not in (int, float) or (
                        type(value) is float and not math.isfinite(value)
                    ):
                        raise ValueError(tr("Enter a finite number."))
                elif node.value_type is d.NodeValueType.PATH:
                    if not Path(raw).is_absolute() or "\0" in raw:
                        raise ValueError(tr("Enter an absolute local path."))
                    value = raw
                else:
                    value = raw
                self.service.respond_to_input(run_id, node.id, value)
            except ValueError:
                dialog.setLabelText(tr("Enter a valid value.") + "\n" + (node.prompt or node.name))
                self.current = (run_id, dialog)
                dialog.show()
            finally:
                if self.current != (run_id, dialog):
                    dialog.deleteLater()
                    self._show_next()

        def destroyed():
            if self.current == (run_id, dialog):
                self.current = None
                self.service.stop(run_id)
                self._show_next()

        dialog.destroyed.connect(destroyed)
        dialog.finished.connect(finish)
        dialog.show()

    def close_run(self, run_id):
        self.pending = deque(item for item in self.pending if item[0] != run_id)
        if self.current is not None and self.current[0] == run_id:
            _, dialog = self.current
            self.current = None
            dialog.close()
            dialog.deleteLater()
        self._show_next()

    def alert(self, run_id, node, text):
        if not self.service.interaction_pending(run_id, node.id, "showing_alert"):
            return
        dialog = QMessageBox(QApplication.activeModalWidget() or self.view.window())
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle(node.name)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(text)
        dialog.show()
        self.service.acknowledge_alert(run_id, node.id)
