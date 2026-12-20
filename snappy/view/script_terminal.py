"""Non-modal terminal for an active shell command."""

import sys

import pyte
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout
from qfluentwidgets import PlainTextEdit, PushButton

from snappy.application.i18n import tr
from snappy.view.common.dialogs import apply_fluent_dialog_theme
from snappy.view.common.script_font import script_text_font

_TERMINAL_CONTROL = (
    Qt.KeyboardModifier.MetaModifier
    if sys.platform == "darwin"
    else Qt.KeyboardModifier.ControlModifier
)

_KEYS = {
    Qt.Key.Key_Return: "\r",
    Qt.Key.Key_Enter: "\r",
    Qt.Key.Key_Backspace: "\x7f",
    Qt.Key.Key_Tab: "\t",
    Qt.Key.Key_Escape: "\x1b",
    Qt.Key.Key_Up: "\x1b[A",
    Qt.Key.Key_Down: "\x1b[B",
    Qt.Key.Key_Right: "\x1b[C",
    Qt.Key.Key_Left: "\x1b[D",
    Qt.Key.Key_Delete: "\x1b[3~",
    Qt.Key.Key_Home: "\x1b[H",
    Qt.Key.Key_End: "\x1b[F",
}


class _TerminalScreen(PlainTextEdit):
    def __init__(self, session, parent):
        super().__init__(parent)
        self.session = session
        self.setReadOnly(True)
        self.setLineWrapMode(self.LineWrapMode.NoWrap)
        self.setFont(script_text_font())

    def keyPressEvent(self, event: QKeyEvent):
        if self.session.finished.is_set() or (
            event.matches(QKeySequence.StandardKey.Copy) and self.textCursor().hasSelection()
        ):
            super().keyPressEvent(event)
            return
        if event.matches(QKeySequence.StandardKey.Paste):
            self.session.send(QApplication.clipboard().text())
            return
        key = event.key()
        if event.modifiers() & _TERMINAL_CONTROL and Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            self.session.send(chr(key - Qt.Key.Key_A + 1))
            return
        if value := _KEYS.get(key, event.text()):
            self.session.send(value)


class ScriptTerminal(QDialog):
    def __init__(self, session, parent, *, keep_running=False, on_stop=None):
        super().__init__(parent)
        apply_fluent_dialog_theme(self)
        self.session = session
        self.keep_running = keep_running
        self.on_stop = on_stop
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(tr("Script terminal"))
        self.resize(800, 480)
        self._terminal_screen = pyte.Screen(80, 24)
        self.stream = pyte.ByteStream(self._terminal_screen)
        self.console = _TerminalScreen(session, self)
        self.console.setTabChangesFocus(False)
        layout = QVBoxLayout(self)
        layout.addWidget(self.console, 1)
        self.close_button = PushButton(tr("Close"), self)
        self.close_button.clicked.connect(self.close)
        layout.addWidget(self.close_button, alignment=Qt.AlignmentFlag.AlignRight)
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self._refresh)
        self.timer.start()
        self.console.setFocus()

    def _refresh(self):
        changed = False
        for chunk in self.session.drain_output():
            self.stream.feed(chunk)
            changed = True
        if changed:
            self.console.setPlainText("\n".join(self._terminal_screen.display))
        if self.session.finished.is_set():
            self.timer.stop()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if not self.session.finished.is_set() and self.keep_running:
            # Keep draining terminal output while hidden, so reopening retains
            # the same screen and does not fill the session's output queue.
            event.ignore()
            self.hide()
            return
        if not self.session.finished.is_set():
            from qfluentwidgets import MessageBox

            box = MessageBox(
                tr("Stop script?"),
                tr("Closing the terminal will cancel the running script."),
                self,
            )
            if not box.exec():
                event.ignore()
                return
            if self.on_stop is not None:
                self.on_stop()
            else:
                self.session.stop()
        super().closeEvent(event)
