"""Fluent prompts shared by application dialogs.

The three-choice prompt distinguishes cancellation from both explicit answers;
this matters when closing an unsaved draft or changing automatic starts.
"""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog
from qfluentwidgets import (
    BodyLabel,
    ComboBox,
    FluentStyleSheet,
    LineEdit,
    MessageBox,
    PlainTextEdit,
    PushButton,
    SpinBox,
)

from snappy.application.i18n import tr


def apply_fluent_dialog_theme(dialog: QDialog) -> None:
    """Apply the active Fluent dialog style and follow later theme changes."""
    FluentStyleSheet.DIALOG.apply(dialog)


def show_message(parent, title, message):
    if len(message) > 500 or message.count("\n") > 5:
        dialog = FormDialog(title, parent, translate=tr)
        dialog.yesButton.setText(tr("OK"))
        dialog.hideCancelButton()
        text = PlainTextEdit(dialog)
        text.setReadOnly(True)
        text.setPlainText(message)
        text.setMinimumHeight(190)
        dialog.form().addRow(text)
        dialog.exec()
        return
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


def choose_detailed_item(parent, title, details, choices):
    """Show a Fluent review summary beside explicit choices, or return None."""
    dialog = FormDialog(title, parent, translate=tr)
    dialog.yesButton.setText(tr("Continue"))
    label = BodyLabel(details, dialog)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    dialog.form().addRow(label)
    combo = ComboBox(dialog)
    combo.addItems(choices)
    dialog.form().addRow(combo)
    return combo.currentText() if dialog.exec() else None


def ask_text(parent, title, label):
    """Return entered text, or None when the prompt is cancelled."""
    dialog = FormDialog(title, parent, translate=tr)
    dialog.yesButton.setText(tr("OK"))
    field = LineEdit(dialog)
    dialog.form().addRow(label, field)
    return field.text() if dialog.exec() else None


def ask_integer(parent, title, label, value, minimum, maximum):
    """Return a bounded integer, or None when the prompt is cancelled."""
    dialog = FormDialog(title, parent, translate=tr)
    dialog.yesButton.setText(tr("OK"))
    field = SpinBox(dialog)
    field.setRange(minimum, maximum)
    field.setValue(value)
    dialog.form().addRow(label, field)
    return field.value() if dialog.exec() else None
