from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget

from snappy.view.common.dialogs import choose_item, choose_three


def test_fluent_prompt_keeps_three_distinct_choices(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    for answer, expected in (("yesButton", 1), ("cancelButton", 0), ("alternate", 2)):
        def click():
            dialog = parent.findChildren(FormDialog)[-1]
            if answer == "alternate":
                dialog.buttonLayout.itemAt(1).widget().click()
            else:
                getattr(dialog, answer).click()
        QTimer.singleShot(50, click)
        assert choose_three(parent, "Title", "Message", "First", "Second") == expected


def test_fluent_item_picker_returns_selected_identity(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    QTimer.singleShot(50, lambda: parent.findChildren(FormDialog)[-1].yesButton.click())
    assert choose_item(parent, "Select", ["id-one", "id-two"]) == "id-one"


def test_fluent_input_prompts_return_value_or_cancel(qtbot):
    from qfluentwidgets import LineEdit, SpinBox

    from snappy.view.common.dialogs import ask_integer, ask_text

    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()

    def fill_text():
        dialog = parent.findChildren(FormDialog)[-1]
        dialog.findChild(LineEdit).setText("client")
        dialog.yesButton.click()

    QTimer.singleShot(50, fill_text)
    assert ask_text(parent, "Title", "Name") == "client"

    def fill_number():
        dialog = parent.findChildren(FormDialog)[-1]
        dialog.findChild(SpinBox).setValue(4567)
        dialog.yesButton.click()

    QTimer.singleShot(50, fill_number)
    assert ask_integer(parent, "Title", "Port", 1234, 1024, 65535) == 4567
    QTimer.singleShot(50, lambda: parent.findChildren(FormDialog)[-1].cancelButton.click())
    assert ask_text(parent, "Title", "Name") is None
