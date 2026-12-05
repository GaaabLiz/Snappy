"""Fluent controls for the replacement settings in step four."""

from collections.abc import Sequence

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CheckBox, FluentIcon, LineEdit, PlainTextEdit

from snappy.application.i18n import tr
from snappy.model.script_management.domain import (
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplacementRule,
)
from snappy.view.script_management.cards import CardChoices, CardOption
from snappy.view.script_management.editors import field, paragraph


class _TextFields(QWidget):
    def __init__(self, labels: Sequence[str], parent: QWidget):
        super().__init__(parent)
        self.fields: list[PlainTextEdit] = []
        columns = QHBoxLayout(self)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        for label in labels:
            editor = PlainTextEdit(self)
            editor.setFixedHeight(120)
            column = QVBoxLayout()
            field(column, label, editor)
            column.addStretch()
            columns.addLayout(column, 1)
            self.fields.append(editor)


class _FormatterFields(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.layout_root = QVBoxLayout(self)
        self.layout_root.setContentsMargins(0, 0, 0, 0)
        self.layout_root.setSpacing(9)
        self.formats = CardChoices(
            (
                CardOption("ini", "INI (.ini)", FluentIcon.DOCUMENT),
                CardOption("json", "JSON (.json)", FluentIcon.CODE),
            ),
            self,
            columns=2,
        )
        field(self.layout_root, tr("File format"), self.formats)
        self.section = LineEdit(self)
        self.section_row = QWidget(self)
        section_layout = QVBoxLayout(self.section_row)
        section_layout.setContentsMargins(0, 0, 0, 0)
        field(section_layout, tr("INI section"), self.section)
        self.layout_root.addWidget(self.section_row)
        self.key = LineEdit(self)
        field(self.layout_root, tr("Key"), self.key)
        self.ini_value = LineEdit(self)
        self.ini_panel = QWidget(self)
        ini_layout = QVBoxLayout(self.ini_panel)
        ini_layout.setContentsMargins(0, 0, 0, 0)
        field(ini_layout, tr("Replacement value"), self.ini_value)
        self.layout_root.addWidget(self.ini_panel)

        self.json_panel = QWidget(self)
        json_layout = QVBoxLayout(self.json_panel)
        json_layout.setContentsMargins(0, 0, 0, 0)
        self.json_value = PlainTextEdit(self.json_panel)
        self.json_value.setFixedHeight(105)
        field(json_layout, tr("JSON value"), self.json_value)
        json_layout.addWidget(
            paragraph(
                tr('Use a root-level key and a JSON value, such as "text", 42 or true.'), self
            )
        )
        self.layout_root.addWidget(self.json_panel)
        self.formats.changed.connect(self._show_fields)
        self.formats.select("ini")

    def _show_fields(self, format_key: str):
        ini = format_key == "ini"
        self.section_row.setVisible(ini)
        self.ini_panel.setVisible(ini)
        self.json_panel.setVisible(not ini)

    def rule(self) -> IniReplacement | JsonReplacement:
        if self.formats.value() == "ini":
            return IniReplacement(
                self.section.text().strip(), self.key.text().strip(), self.ini_value.text()
            )
        return JsonReplacement(self.key.text(), self.json_value.toPlainText())

    def load(self, rule: IniReplacement | JsonReplacement):
        self.key.setText(rule.key)
        if isinstance(rule, IniReplacement):
            self.formats.select("ini")
            self.section.setText(rule.section)
            self.ini_value.setText(rule.value)
        else:
            self.formats.select("json")
            self.json_value.setPlainText(rule.value)


class ReplacementEditor(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        self.modes = CardChoices(
            (
                CardOption("literal", tr("Simple replacement"), FluentIcon.FONT),
                CardOption("regex", tr("Regular expression"), FluentIcon.CODE),
                CardOption("formatter", tr("Custom formatter"), FluentIcon.DOCUMENT),
            ),
            self,
            columns=3,
        )
        field(layout, tr("Replacement mode"), self.modes)
        self.literal = _TextFields((tr("Text to find"), tr("Replacement")), self)
        layout.addWidget(self.literal)
        self.literal_note = paragraph(tr("The text to replace must appear exactly once."), self)
        layout.addWidget(self.literal_note)
        self.regex_panel = QWidget(self)
        regex_layout = QVBoxLayout(self.regex_panel)
        regex_layout.setContentsMargins(0, 0, 0, 0)
        self.regex = _TextFields(
            (tr("Search pattern"), tr("Replacement template")), self.regex_panel
        )
        regex_layout.addWidget(self.regex)
        self.first_only = CheckBox(tr("Replace the first match only"), self.regex_panel)
        self.first_only.setChecked(True)
        regex_layout.addWidget(self.first_only)
        regex_layout.addWidget(
            paragraph(
                tr(r"Use \1 or \g<name> to reuse captured text. Uncheck to replace all matches."),
                self.regex_panel,
            )
        )
        layout.addWidget(self.regex_panel)
        self.formatter = _FormatterFields(self)
        layout.addWidget(self.formatter)
        self.modes.changed.connect(self._show_mode)
        self.modes.select("literal")

    def _show_mode(self, mode: str):
        self.literal.setVisible(mode == "literal")
        self.literal_note.setVisible(mode == "literal")
        self.regex_panel.setVisible(mode == "regex")
        self.formatter.setVisible(mode == "formatter")

    def rule(self) -> ReplacementRule:
        mode = self.modes.value()
        if mode == "formatter":
            return self.formatter.rule()
        if mode == "regex":
            pattern, template = self.regex.fields
            return RegexReplacement(
                pattern.toPlainText(), template.toPlainText(), self.first_only.isChecked()
            )
        find, replacement = self.literal.fields
        return LiteralReplacement(find.toPlainText(), replacement.toPlainText())

    def load(self, rule: ReplacementRule):
        if isinstance(rule, (IniReplacement, JsonReplacement)):
            self.modes.select("formatter")
            self.formatter.load(rule)
        elif isinstance(rule, RegexReplacement):
            self.modes.select("regex")
            self.regex.fields[0].setPlainText(rule.pattern)
            self.regex.fields[1].setPlainText(rule.replacement)
            self.first_only.setChecked(rule.first_only)
        else:
            self.modes.select("literal")
            self.literal.fields[0].setPlainText(rule.find)
            self.literal.fields[1].setPlainText(rule.replacement)


def replacement_details(rule: ReplacementRule) -> list[tuple[str, str]]:
    if isinstance(rule, IniReplacement):
        return [
            (tr("File format"), "INI"),
            (tr("INI section"), rule.section),
            (tr("Key"), rule.key),
            (tr("Replacement value"), rule.value),
        ]
    if isinstance(rule, JsonReplacement):
        return [(tr("File format"), "JSON"), (tr("Key"), rule.key), (tr("JSON value"), rule.value)]
    replacement = rule.replacement or tr("Remove the matching text")
    if isinstance(rule, RegexReplacement):
        count = tr("First match") if rule.first_only else tr("All matches")
        return [
            (tr("Replacement mode"), tr("Regular expression")),
            (tr("Search pattern"), rule.pattern),
            (tr("Replacement template"), replacement),
            (tr("Occurrences"), count),
        ]
    return [(tr("Text to find"), rule.find), (tr("Replacement"), replacement)]
