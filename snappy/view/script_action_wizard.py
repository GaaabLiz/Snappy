"""Guide the user through selecting, configuring, and reviewing an action."""

import json

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    InfoBadge,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    StrongBodyLabel,
    SubtitleLabel,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.view.script_node_editor import ScriptNodeForm
from snappy.view.script_trigger_wizard import TriggerChoiceCard

ACTION_CHOICES = (
    (d.RunCommand, FluentIcon.COMMAND_PROMPT, "Run command", "Runs a reusable command."),
    (d.ReplaceText, FluentIcon.EDIT, "Replace text", "Finds and replaces text in a file."),
    (
        d.ReplaceRegex,
        FluentIcon.CODE,
        "Replace text with regex",
        "Finds and replaces a regular expression.",
    ),
    (d.SetIni, FluentIcon.DOCUMENT, "Set INI value", "Sets a key in an INI file."),
    (d.SetJson, FluentIcon.CODE, "Set JSON value", "Sets a key in a JSON file."),
    (d.CreateBackup, FluentIcon.SAVE, "Create backup", "Creates a snapshot backup."),
)


def action_type_label(node: d.Action) -> str:
    """Return the translated action type shown on script cards."""
    return tr(
        next((title for cls, _, title, _ in ACTION_CHOICES if isinstance(node, cls)), "Action")
    )


def action_icon(node: d.Action):
    """Return the Fluent icon associated with an action definition."""
    return next(
        (icon for cls, icon, _, _ in ACTION_CHOICES if isinstance(node, cls)), FluentIcon.CODE
    )


def action_summary(node: d.Action, commands: dict[str, d.Command] | None = None) -> str:
    """Return a short, readable summary of the action's configured values."""
    commands = commands or {}
    if node.description.strip():
        return node.description.strip()
    if isinstance(node, d.RunCommand):
        command = commands.get(node.command_id)
        return command.name if command is not None else node.command_id
    if isinstance(node, (d.ReplaceText, d.ReplaceRegex)):
        path = node.target.path if node.target else ""
        needle = node.find if isinstance(node, d.ReplaceText) else node.pattern
        return _compact(f"{path}  ·  {needle} → {node.replacement}")
    if isinstance(node, d.SetIni):
        path = node.target.path if node.target else ""
        return _compact(f"{path}  ·  [{node.section}] {node.key}={node.value}")
    if isinstance(node, d.SetJson):
        path = node.target.path if node.target else ""
        value = json.dumps(node.value, ensure_ascii=False)
        return _compact(f"{path}  ·  {node.key}={value}")
    if isinstance(node, d.CreateBackup):
        source = tr(node.source.value.replace("_", " ").capitalize())
        backup_type = tr(node.backup_type.value.replace("_", " ").capitalize())
        return _compact(f"{source}  ·  {backup_type}  ·  {node.catalogue_id} {node.snapshot_id}")
    return tr("Action")


def _compact(value: str) -> str:
    value = value.strip(" ·")
    return value if len(value) <= 120 else value[:117].rstrip() + "…"


class ScriptActionWizard(FormDialog):
    """Add an action only after its type, configuration, and review are complete."""

    def __init__(self, parent: QWidget, commands=(), *, catalogues=None):
        super().__init__(tr("Add action"), parent, translate=tr)
        self.widget.setMinimumWidth(820)
        self.widget.setMinimumHeight(680)
        self.commands = tuple(commands)
        self.catalogues = dict(catalogues or {})
        self.step = 0
        self.action_type: type[d.Action] | None = None
        self.action_form: ScriptNodeForm | None = None
        self.configured_type: type[d.Action] | None = None
        self.result_action: d.Action | None = None

        self.stepper = QWidget(self)
        stepper_layout = QHBoxLayout(self.stepper)
        stepper_layout.setContentsMargins(0, 0, 0, 0)
        stepper_layout.setSpacing(10)
        self.step_labels = []
        self.step_lines = []
        for key in ("Type", "Configure", "Review"):
            column = QWidget(self.stepper)
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(8)
            label = StrongBodyLabel(column)
            line = QWidget(column)
            line.setFixedHeight(3)
            column_layout.addWidget(label)
            column_layout.addWidget(line)
            stepper_layout.addWidget(column, 1)
            self.step_labels.append((key, label))
            self.step_lines.append(line)
        self.viewLayout.insertWidget(1, self.stepper)

        self.pages = QStackedWidget(self)
        self._build_type_page()
        self._build_configure_page()
        self._build_review_page()
        self.viewLayout.insertWidget(self.viewLayout.count() - 1, self.pages, 1)

        self.yesButton.hide()
        self.cancelButton.hide()
        self.back_button = PushButton(tr("Back"), self.buttonGroup)
        self.back_button.clicked.connect(self._back)
        self.buttonLayout.addWidget(self.back_button)
        self.buttonLayout.addStretch(1)
        self.cancel_action = PushButton(tr("Cancel"), self.buttonGroup)
        self.cancel_action.clicked.connect(self.reject)
        self.buttonLayout.addWidget(self.cancel_action)
        self.forward_button = PrimaryPushButton(tr("Continue"), self.buttonGroup)
        self.forward_button.clicked.connect(self._forward)
        self.buttonLayout.addWidget(self.forward_button)
        self._show_step(0)

    def _build_type_page(self):
        page = QWidget(self.pages)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(SubtitleLabel(tr("Choose an action type"), page))
        intro = CaptionLabel(
            tr("The wizard guides setup before adding the action to the sequence."), page
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addWidget(StrongBodyLabel(tr("Action"), page))

        host = QWidget(page)
        host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)
        self.type_cards = {}
        for index, (node_type, icon, title, description) in enumerate(ACTION_CHOICES):
            card = TriggerChoiceCard(icon, tr(title), tr(description), host)
            card.radio.toggled.connect(
                lambda checked, value=node_type: self._select_type(value) if checked else None
            )
            self.type_cards[node_type] = card
            grid.addWidget(card, index // 2, index % 2)
        layout.addWidget(host)
        layout.addStretch(1)
        self.pages.addWidget(page)

    def _build_configure_page(self):
        page = QWidget(self.pages)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(SubtitleLabel(tr("Configure the action"), page))
        intro = CaptionLabel(
            tr("Set the name, file, and values. The fields depend on the selected action."), page
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.configure_host = QWidget(page)
        self.configure_layout = QVBoxLayout(self.configure_host)
        self.configure_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.configure_host, 1)
        self.pages.addWidget(page)

    def _build_review_page(self):
        page = QWidget(self.pages)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(SubtitleLabel(tr("Review the action"), page))
        intro = CaptionLabel(
            tr("The action enters the sequence only after you confirm this step."), page
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.review_panel = SimpleCardWidget(page)
        review_layout = QVBoxLayout(self.review_panel)
        review_layout.setContentsMargins(14, 14, 14, 14)
        review_layout.setSpacing(8)
        self.valid_badge = InfoBadge.success(tr("Configuration is valid"), self.review_panel)
        review_layout.addWidget(self.valid_badge, 0, Qt.AlignmentFlag.AlignLeft)
        self.review_title = SubtitleLabel(self.review_panel)
        review_layout.addWidget(self.review_title)
        self.review_type = CaptionLabel(self.review_panel)
        review_layout.addWidget(self.review_type)
        self.review_details = BodyLabel(self.review_panel)
        self.review_details.setWordWrap(True)
        review_layout.addWidget(self.review_details)
        layout.addWidget(self.review_panel)
        note = CaptionLabel(
            tr("After confirmation, the action is added to the end of the sequence."), page
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        self.pages.addWidget(page)

    def _select_type(self, node_type: type[d.Action]):
        self.action_type = node_type
        for value, card in self.type_cards.items():
            card.set_selected(value is node_type)
        self.forward_button.setEnabled(True)

    def _ensure_action_form(self):
        if self.action_type is None:
            return False
        if self.action_type is self.configured_type and self.action_form is not None:
            return True
        if self.action_form is not None:
            self.configure_layout.removeWidget(self.action_form)
            self.action_form.deleteLater()
        self.action_form = ScriptNodeForm(
            self.configure_host,
            self.commands,
            catalogues=self.catalogues,
            allowed_types=(self.action_type,),
        )
        self.configure_layout.addWidget(self.action_form, 1)
        self.configured_type = self.action_type
        return True

    def _forward(self):
        if self.step == 0:
            if not self._ensure_action_form():
                self.show_error(tr("Choose an action type before continuing."))
                return
            self.show_error("")
            self._show_step(1)
            return
        if self.action_form is None or not self.action_form.validate():
            return
        node = self.action_form.get_node()
        if self.step == 1:
            self._show_review(node)
            self._show_step(2)
            return
        self.result_action = node
        super().accept()

    def _show_review(self, node: d.Action):
        command_lookup = {item.id: item for item in self.commands}
        self.review_title.setText(node.name)
        self.review_type.setText(action_type_label(node))
        self.review_details.setText(action_summary(node, command_lookup))

    def _back(self):
        if self.step > 0:
            self._show_step(self.step - 1)

    def _show_step(self, step: int):
        self.step = step
        self.pages.setCurrentIndex(step)
        for index, (key, label) in enumerate(self.step_labels):
            label.setText(("✓ " if index < step else f"{index + 1}  ") + tr(key))
            self.step_lines[index].setStyleSheet(
                "background: #50F3D5;" if index == step else "background: palette(mid);"
            )
        self.back_button.setEnabled(step > 0)
        self.forward_button.setText(
            tr("Add action") if step == 2 else tr("Review") if step == 1 else tr("Continue")
        )
        self.forward_button.setEnabled(step != 0 or self.action_type is not None)
        self.show_error("")
