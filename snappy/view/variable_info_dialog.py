"""Read-only details for a shared script variable."""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, SegmentedWidget, SingleDirectionScrollArea

from snappy.application.i18n import tr
from snappy.domain.script_definitions import Variable, VariableType


class VariableInfoDialog(FormDialog):
    """Show the current definition and previous values on separate tabs."""

    def __init__(self, parent: QWidget, variable: Variable):
        super().__init__(tr("Script variable information"), parent, translate=tr)
        width = min(620, max(300, parent.width() - 48))
        self.widget.setFixedWidth(width)
        self.yesButton.hide()
        self.cancelButton.setText(tr("Close"))

        self.tabs = SegmentedWidget(self)
        self.pages = QStackedWidget(self)
        self.pages.setFixedHeight(min(340, max(120, parent.height() - 200)))
        form = self.form()
        form.addRow(self.tabs)
        form.addRow(self.pages)

        details = self._add_page("details", tr("Details"))
        type_names = {
            VariableType.STRING: tr("String"),
            VariableType.NUMBER: tr("Number"),
            VariableType.PATH: tr("Path"),
        }
        value = tr("Variable value is not set") if variable.value is None else str(variable.value)
        for label, text in (
            (tr("Key"), variable.key),
            (tr("Type"), type_names[variable.type]),
            (tr("Value"), value),
            (tr("Description"), variable.description or "—"),
            (tr("Author"), variable.author),
            (tr("Creation date"), self._timestamp(variable.created_at)),
            (tr("Modification date"), self._timestamp(variable.modified_at)),
        ):
            self._add_value(details, label, text)

        history = self._add_page("history", tr("Previous values"))
        for entry in variable.history:
            self._add_value(history, self._timestamp(entry.changed_at), str(entry.value))
        if not variable.history:
            history.addWidget(CaptionLabel(tr("No previous values.")))
        self.tabs.setCurrentItem("details")

    def _add_page(self, key: str, title: str) -> QVBoxLayout:
        scroll = SingleDirectionScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.enableTransparentBackground()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(scroll)
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 8, 14, 8)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(content)
        self.pages.addWidget(scroll)
        self.tabs.addItem(key, title, onClick=lambda: self.pages.setCurrentWidget(scroll))
        return layout

    @staticmethod
    def _timestamp(value):
        return value.astimezone().isoformat(sep=" ", timespec="seconds")

    @staticmethod
    def _add_value(layout: QVBoxLayout, label: str, value: str):
        group = QVBoxLayout()
        group.setSpacing(2)
        group.addWidget(CaptionLabel(label))
        widget = BodyLabel(value)
        widget.setTextFormat(Qt.TextFormat.PlainText)
        widget.setWordWrap(True)
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        group.addWidget(widget)
        layout.addLayout(group)
