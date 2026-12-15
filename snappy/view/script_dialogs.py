"""Fluent prompts shared by the script editors and workspace.

The three-choice prompt distinguishes cancellation from both explicit answers;
this matters when closing an unsaved draft or changing automatic starts.
"""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Qt
from qfluentwidgets import BodyLabel, ComboBox, MessageBox, PushButton

from snappy.application.i18n import tr


def show_message(parent, title, message):
    box = MessageBox(title, message, parent)
    box.contentLabel.setTextFormat(Qt.TextFormat.PlainText)
    box.yesButton.setText(tr("OK"))
    box.cancelButton.hide()
    box.exec()


def confirm(parent, title, message):
    box = MessageBox(title, message, parent)
    box.contentLabel.setTextFormat(Qt.TextFormat.PlainText)
    return bool(box.exec())


def choose_three(parent, title, message, first, second):
    """Return 1 or 2 for an explicit choice, and 0 for cancellation."""
    dialog = FormDialog(title, parent, translate=tr)
    label = BodyLabel(message, dialog)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    dialog.form().addRow(label)
    dialog.yesButton.setText(first)
    dialog.cancelButton.setText(tr("Cancel"))
    alternate = PushButton(second, dialog.buttonGroup)
    dialog.buttonLayout.insertWidget(1, alternate, 1)
    alternate.clicked.connect(lambda: dialog.done(2))
    return dialog.exec()


def choose_item(parent, title, choices):
    """Choose from available identities; return None if the user cancels."""
    dialog = FormDialog(title, parent, translate=tr)
    dialog.yesButton.setText(tr("Select"))
    combo = ComboBox(dialog)
    combo.addItems(choices)
    dialog.form().addRow(combo)
    return combo.currentText() if dialog.exec() else None
