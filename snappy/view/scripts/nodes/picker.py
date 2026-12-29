"""Modal catalogue of script nodes."""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    FluentIcon,
    SearchLineEdit,
    SingleDirectionScrollArea,
    StrongBodyLabel,
)

from snappy.application.i18n import tr
from snappy.core.scripts import domain as d
from snappy.view.scripts.nodes.choices import TriggerChoiceCard
from snappy.view.scripts.nodes.presentation import ACTION_CHOICES

ACTION_GROUPS = (
    ("Actions · Commands and messages", (d.RunCommand, d.ShowAlert)),
    (
        "Actions · Files and archives",
        (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson, d.ExtractZip, d.ReplaceLocalEntry),
    ),
    ("Actions · Snapshots and backups", (d.InstallSnapshot, d.CreateBackup)),
)


class ScriptNodePicker(FormDialog):
    def __init__(self, parent, *, has_manual_trigger):
        super().__init__(tr("Add a node"), parent, translate=tr)
        self.yesButton.setText(tr("Insert"))
        self.yesButton.setEnabled(False)
        self.choices = QButtonGroup(self)
        self.cards = {}
        self.groups = []
        self.selected = None

        subtitle = BodyLabel(tr("Choose a node to add to the canvas."), self.widget)
        subtitle.setWordWrap(True)
        self.viewLayout.addWidget(subtitle)
        self.search = SearchLineEdit(self.widget)
        self.search.setPlaceholderText(tr("Search nodes"))
        self.viewLayout.addWidget(self.search)

        self.scroll_area = SingleDirectionScrollArea(self.widget)
        self.scroll_area.enableTransparentBackground()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setFixedHeight(max(180, min(430, parent.height() - 230)))
        host = QWidget(self.scroll_area)
        host.setObjectName("scriptNodePickerResults")
        host.setStyleSheet("QWidget#scriptNodePickerResults { background: transparent; }")
        self.results = QVBoxLayout(host)
        self.results.setContentsMargins(0, 0, 9, 0)
        self.results.setSpacing(8)
        self.scroll_area.setWidget(host)
        self.viewLayout.addWidget(self.scroll_area)

        self._add_group(
            "Triggers",
            (
                (
                    d.ManualTrigger,
                    FluentIcon.PLAY,
                    "Manual start",
                    "Start it from the Scripts page.",
                ),
                (
                    d.AutomaticTrigger,
                    FluentIcon.HISTORY,
                    "Automatic start",
                    "Starts on an application event.",
                ),
            ),
        )
        manual = self.cards[d.ManualTrigger]
        manual.setEnabled(not has_manual_trigger)
        if has_manual_trigger:
            manual.setToolTip(tr("This script already has a manual trigger."))
        self._add_group(
            "Inputs",
            (
                (
                    kind,
                    FluentIcon.EDIT,
                    "Local path" if kind is d.NodeValueType.PATH else kind.value.capitalize(),
                    "",
                )
                for kind in d.NodeValueType
            ),
        )
        definitions = {entry[0]: entry for entry in ACTION_CHOICES}
        for title, kinds in ACTION_GROUPS:
            self._add_group(title, (definitions[kind] for kind in kinds))

        self.empty = BodyLabel(tr("No matching nodes."), host)
        self.empty.hide()
        self.results.addWidget(self.empty)
        self.results.addStretch()
        self.search.textChanged.connect(self._filter)
        self.search.setFocus()

    def _add_group(self, title, entries):
        host = self.results.parentWidget()
        if host is None:
            raise RuntimeError("Script node results have no container")
        heading = StrongBodyLabel(tr(title), host)
        self.results.addWidget(heading)
        cards = []
        for kind, icon, name, description in entries:
            card = TriggerChoiceCard(icon, tr(name), tr(description), host)
            card.description.setVisible(bool(description))
            self.choices.addButton(card.radio)
            card.radio.toggled.connect(card.set_selected)
            card.radio.toggled.connect(
                lambda checked, key=kind, label=name: self._select(key, label) if checked else None
            )
            self.results.addWidget(card)
            self.cards[kind] = card
            cards.append(card)
        self.groups.append((heading, cards))

    def _select(self, kind, label):
        self.selected = kind, label
        self.yesButton.setEnabled(self.cards[kind].isEnabled())

    def _filter(self, text):
        terms = text.casefold().split()
        any_match = False
        for heading, cards in self.groups:
            visible = False
            for card in cards:
                content = (
                    f"{heading.text()} {card.title.text()} {card.description.text()}".casefold()
                )
                matches = all(term in content for term in terms)
                card.setVisible(matches)
                visible |= matches
            heading.setVisible(visible)
            any_match |= visible
        self.empty.setVisible(not any_match)
        if self.selected and self.cards[self.selected[0]].isHidden():
            self.choices.setExclusive(False)
            checked = self.choices.checkedButton()
            if checked is not None:
                checked.setChecked(False)
            self.choices.setExclusive(True)
            self.selected = None
            self.yesButton.setEnabled(False)
        self.scroll_area.verticalScrollBar().setValue(0)
