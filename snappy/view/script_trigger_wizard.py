"""Guide the user through the event and filters for one automatic trigger."""

from datetime import datetime, timezone
from uuid import uuid4

from pylizlib.qtfw.ui.forms import FormDialog, field
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QListWidgetItem,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon,
    IconWidget,
    LineEdit,
    ListWidget,
    PrimaryPushButton,
    PushButton,
    RadioButton,
    SearchLineEdit,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    TextEdit,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.domain import script_definitions as d
from snappy.model.script_management.validation import validate_structure
from snappy.view.common.script_errors import describe_script_error


class TriggerChoiceCard(SimpleCardWidget):
    """A radio choice presented as an icon, title, explanation, and card."""

    def __init__(self, icon, title: str, description: str, parent: QWidget):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(70)
        self.setMaximumHeight(92)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setBorderRadius(6)
        self._selected = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)
        self.icon = IconWidget(icon, self)
        self.icon.setFixedSize(20, 20)
        self.icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)

        text = QWidget(self)
        text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        text_layout = QVBoxLayout(text)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(3)
        self.title = StrongBodyLabel(title, text)
        self.description = CaptionLabel(description, text)
        self.description.setWordWrap(True)
        text_layout.addWidget(self.title)
        text_layout.addWidget(self.description)
        layout.addWidget(text, 1)

        self.radio = RadioButton(self)
        self.radio.setAccessibleName(f"{title}. {description}")
        self.radio.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)
        layout.addWidget(self.radio, 0, Qt.AlignmentFlag.AlignVCenter)
        self.clicked.connect(lambda: self.radio.setChecked(True))

    def set_selected(self, selected: bool):
        self._selected = selected
        if self.radio.isChecked() != selected:
            self.radio.setChecked(selected)
        self.update()

    def set_choice_enabled(self, enabled: bool, tooltip: str = ""):
        self.setEnabled(enabled)
        self.setToolTip(tooltip)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._selected:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(AppColor.ACCENT.color(), 2))
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)


class SnapshotSelectionDialog(FormDialog):
    """Select snapshot IDs belonging to the chosen catalogue."""

    def __init__(self, parent: QWidget, snapshot_ids, selected=()):
        super().__init__(tr("Select snapshots"), parent, translate=tr)
        self.widget.setMinimumWidth(600)
        self.yesButton.setText(tr("Select"))
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText(tr("Search snapshots"))
        self.snapshots = ListWidget(self)
        self.snapshots.setMinimumHeight(280)
        for snapshot_id in sorted(set(snapshot_ids), key=str.casefold):
            item = QListWidgetItem(snapshot_id)
            item.setData(Qt.ItemDataRole.UserRole, snapshot_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if snapshot_id in selected else Qt.CheckState.Unchecked
            )
            self.snapshots.addItem(item)
        if not snapshot_ids:
            self.snapshots.setEnabled(False)
            self.form().addRow(
                CaptionLabel(tr("No snapshots are available in this catalogue."), self)
            )
        self.form().addRow(self.search)
        self.form().addRow(self.snapshots)
        self.search.textChanged.connect(self._filter)

    def _filter(self, text: str):
        query = text.casefold().strip()
        for index in range(self.snapshots.count()):
            item = self.snapshots.item(index)
            item.setHidden(query not in item.text().casefold())

    def selected_ids(self) -> tuple[str, ...]:
        return tuple(
            self.snapshots.item(index).data(Qt.ItemDataRole.UserRole)
            for index in range(self.snapshots.count())
            if self.snapshots.item(index).checkState() == Qt.CheckState.Checked
        )


class ScriptTriggerWizard(FormDialog):
    """Create or edit an automatic trigger in four guided steps.

    Snapshot IDs are scoped to one catalogue by the script definition format.
    Tag filters can apply to all catalogues or to one chosen catalogue. The
    final activation choice controls the parent script's automatic-start flag.
    """

    EVENTS = (
        (
            d.EventType.SNAPSHOT_INSTALLED,
            FluentIcon.DOWNLOAD,
            "Snapshot installed",
            "Snapshot installed.",
        ),
        (
            d.EventType.SNAPSHOT_CREATED,
            FluentIcon.ADD,
            "Snapshot created",
            "A new snapshot is created.",
        ),
        (
            d.EventType.SNAPSHOT_EDITED,
            FluentIcon.EDIT,
            "Snapshot modified",
            "A snapshot is modified.",
        ),
        (
            d.EventType.SNAPSHOT_DELETED,
            FluentIcon.DELETE,
            "Snapshot deleted",
            "A snapshot is removed.",
        ),
        (
            d.EventType.SNAPSHOT_DUPLICATED,
            FluentIcon.COPY,
            "Snapshot duplicated",
            "A snapshot is duplicated.",
        ),
        (
            d.EventType.LOCAL_FOLDERS_UPDATED,
            FluentIcon.SYNC,
            "Local folders updated",
            "Associated folders change.",
        ),
        (
            d.EventType.BACKUP_CREATED,
            FluentIcon.SAVE,
            "Manual backup created",
            "A manual backup is created.",
        ),
        (
            d.EventType.BACKUP_DELETED,
            FluentIcon.REMOVE,
            "Manual backup deleted",
            "A manual backup is removed.",
        ),
    )

    STEP_TITLES = ("Event", "Scope", "Filter step", "Details", "Summary")
    PAGE_HEADINGS = (
        "Which event should start the script?",
        "Where should it apply?",
        "Which snapshots should activate it?",
        "Configure the trigger",
        "Review the trigger",
    )
    PAGE_DESCRIPTIONS = (
        "Choose an event. The trigger runs after the operation has completed successfully.",
        "Choose all catalogues or limit this trigger to one catalogue.",
        "Add a filter only if the script should react to some snapshots.",
        "Name the trigger and choose whether automatic starts should be enabled.",
        "Review all trigger settings before saving.",
    )

    def __init__(
        self,
        parent: QWidget,
        catalogues=None,
        trigger: d.AutomaticTrigger | None = None,
        *,
        automatic_enabled: bool = True,
    ):
        title = tr("Edit automatic trigger") if trigger is not None else tr("New automatic trigger")
        super().__init__(title, parent, translate=tr)
        self.widget.setMinimumWidth(min(920, max(760, parent.width() - 24)))
        self.widget.setMinimumHeight(min(680, max(600, parent.height() - 24)))
        self.parent_widget = parent
        self.trigger = trigger
        self.catalogues = {
            str(identity): tuple(sorted(set(snapshot_ids), key=str.casefold))
            for identity, snapshot_ids in (catalogues or {}).items()
        }
        self.step = 0
        self.selected_event = trigger.event if trigger else d.EventType.SNAPSHOT_CREATED
        self.scope = trigger.catalogue_scope if trigger else d.CatalogueScope.ALL
        self.filter_mode = (
            "snapshots"
            if trigger and trigger.snapshot_ids
            else "tags"
            if trigger and trigger.snapshot_tags
            else "any"
        )
        self.snapshot_ids = tuple(trigger.snapshot_ids) if trigger else ()
        self.snapshot_tags = tuple(trigger.snapshot_tags) if trigger else ()
        # Older definitions can combine ID and tag filters. The wizard presents
        # one filter choice at a time, so preserve both until the user picks a
        # different filter while editing that existing trigger.
        self._preserve_combined_filters = bool(
            trigger and trigger.snapshot_ids and trigger.snapshot_tags
        )
        self.result_trigger: d.AutomaticTrigger | None = None
        self.automatic_enabled = automatic_enabled
        self._name_tracks_event = trigger is None

        self._build_stepper()
        self.viewLayout.insertSpacing(2, 12)
        self.general_help = CaptionLabel(
            tr("Configure when and on which snapshots this script starts."), self
        )
        self.general_help.setWordWrap(True)
        self.viewLayout.insertWidget(3, self.general_help)
        self.step_heading = SubtitleLabel(self)
        self.viewLayout.insertWidget(4, self.step_heading)
        self.step_help = CaptionLabel(self)
        self.step_help.setWordWrap(True)
        self.viewLayout.insertWidget(5, self.step_help)

        self.pages = SingleDirectionScrollArea(self)
        self.pages.setWidgetResizable(True)
        self.pages.enableTransparentBackground()
        self.pages.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages.setMinimumHeight(310)
        self.pages.setMaximumHeight(430)
        self.page_host = QWidget(self.pages)
        self.page_host.setObjectName("triggerWizardPageHost")
        self.page_host.setStyleSheet("QWidget#triggerWizardPageHost { background: transparent; }")
        self.page_layout = QVBoxLayout(self.page_host)
        self.page_layout.setContentsMargins(1, 1, 1, 1)
        self.page_stack = QStackedWidget(self.page_host)
        self.page_layout.addWidget(self.page_stack)
        self.pages.setWidget(self.page_host)
        self.viewLayout.insertWidget(6, self.pages, 1)

        self._build_event_page()
        self._build_scope_page()
        self._build_filter_page()
        self._build_details_page()
        self._build_summary_page()

        self.yesButton.hide()
        self.cancelButton.hide()
        self.back_button = PushButton(tr("Back"), self.buttonGroup)
        self.back_button.clicked.connect(self._back)
        self.buttonLayout.addWidget(self.back_button)
        self.buttonLayout.addStretch(1)
        self.cancel_action = PushButton(tr("Cancel"), self.buttonGroup)
        self.cancel_action.clicked.connect(self.reject)
        self.buttonLayout.addWidget(self.cancel_action)
        self.forward_button = PrimaryPushButton(tr("Next"), self.buttonGroup)
        self.forward_button.clicked.connect(self._forward)
        self.buttonLayout.addWidget(self.forward_button)

        self._load_trigger()
        self._show_step(0)

    def _build_stepper(self):
        self.stepper = QWidget(self)
        layout = QHBoxLayout(self.stepper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.step_labels = []
        self.step_lines = []
        for index, key in enumerate(self.STEP_TITLES):
            column = QWidget(self.stepper)
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(8)
            label = StrongBodyLabel(column)
            line = QWidget(column)
            line.setFixedHeight(3)
            column_layout.addWidget(label)
            column_layout.addWidget(line)
            layout.addWidget(column, 1)
            self.step_labels.append(label)
            self.step_lines.append(line)
        self.viewLayout.insertWidget(1, self.stepper)

    def _build_event_page(self):
        self.event_page = self._page()
        grid_host = QWidget(self.event_page)
        grid_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.event_cards = {}
        for index, (event, icon, title, description) in enumerate(self.EVENTS):
            card = TriggerChoiceCard(icon, tr(title), tr(description), grid_host)
            card.radio.toggled.connect(
                lambda checked, value=event: self._select_event(value) if checked else None
            )
            self.event_cards[event] = card
            grid.addWidget(card, index // 2, index % 2)
        self.event_page.layout().addWidget(grid_host)

    def _build_scope_page(self):
        self.scope_page = self._page()
        grid_host = QWidget(self.scope_page)
        grid_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scope_cards = {}
        for index, (scope, icon, title, description) in enumerate(
            (
                (
                    d.CatalogueScope.ALL,
                    FluentIcon.GLOBE,
                    "All catalogues",
                    "The trigger listens for events from every available catalogue.",
                ),
                (
                    d.CatalogueScope.SELECTED,
                    FluentIcon.FOLDER,
                    "A specific catalogue",
                    "The trigger starts only for the catalogue you select.",
                ),
            )
        ):
            card = TriggerChoiceCard(icon, tr(title), tr(description), grid_host)
            card.radio.toggled.connect(
                lambda checked, value=scope: self._select_scope(value) if checked else None
            )
            self.scope_cards[scope] = card
            grid.addWidget(card, 0, index)
        self.scope_page.layout().addWidget(grid_host)

        self.catalogue_panel = SimpleCardWidget(self.scope_page)
        self.catalogue_panel.setMaximumHeight(100)
        self.catalogue_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        panel_layout = QVBoxLayout(self.catalogue_panel)
        panel_layout.setContentsMargins(14, 12, 14, 12)
        panel_layout.setSpacing(8)
        panel_layout.addWidget(StrongBodyLabel(tr("Choose a catalogue"), self.catalogue_panel))
        self.catalogue_combo = ComboBox(self.catalogue_panel)
        for identity in sorted(self.catalogues, key=str.casefold):
            self.catalogue_combo.addItem(identity, userData=identity)
        panel_layout.addWidget(self.catalogue_combo)
        self.scope_page.layout().addWidget(self.catalogue_panel)
        self.no_catalogues = CaptionLabel(tr("No catalogues are available."), self.scope_page)
        self.no_catalogues.setVisible(not self.catalogues)
        self.scope_page.layout().addWidget(self.no_catalogues)
        self.catalogue_combo.currentIndexChanged.connect(self._catalogue_changed)

    def _build_filter_page(self):
        self.filter_page = self._page()
        grid_host = QWidget(self.filter_page)
        grid_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.filter_cards = {}
        for index, (value, icon, title, description) in enumerate(
            (
                ("any", FluentIcon.BOOK_SHELF, "Any snapshot", "No additional filter."),
                (
                    "snapshots",
                    FluentIcon.CHECKBOX,
                    "Selected snapshots",
                    "Choose one or more snapshots.",
                ),
                (
                    "tags",
                    FluentIcon.TAG,
                    "Snapshots with tags",
                    "At least one matching tag starts the script.",
                ),
            )
        ):
            card = TriggerChoiceCard(icon, tr(title), tr(description), grid_host)
            card.radio.toggled.connect(
                lambda checked, mode=value: self._select_filter(mode) if checked else None
            )
            self.filter_cards[value] = card
            grid.addWidget(card, 0, index)
        self.filter_page.layout().addWidget(grid_host)

        self.snapshot_panel = SimpleCardWidget(self.filter_page)
        self.snapshot_panel.setMaximumHeight(92)
        self.snapshot_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        snapshot_layout = QHBoxLayout(self.snapshot_panel)
        snapshot_layout.setContentsMargins(14, 10, 14, 10)
        snapshot_layout.setSpacing(12)
        self.snapshot_summary = QWidget(self.snapshot_panel)
        summary_layout = QVBoxLayout(self.snapshot_summary)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        summary_layout.setSpacing(3)
        summary_layout.addWidget(StrongBodyLabel(tr("Snapshots included"), self.snapshot_summary))
        self.snapshot_count = CaptionLabel(self.snapshot_summary)
        summary_layout.addWidget(self.snapshot_count)
        snapshot_layout.addWidget(self.snapshot_summary, 1)
        self.edit_snapshots = PushButton(tr("Edit selection"), self.snapshot_panel)
        self.edit_snapshots.clicked.connect(self._edit_snapshot_selection)
        snapshot_layout.addWidget(self.edit_snapshots)
        self.filter_page.layout().addWidget(self.snapshot_panel)

        self.tags_panel = SimpleCardWidget(self.filter_page)
        self.tags_panel.setMaximumHeight(130)
        self.tags_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        tags_layout = QVBoxLayout(self.tags_panel)
        tags_layout.setContentsMargins(14, 12, 14, 12)
        tags_layout.setSpacing(7)
        tags_layout.addWidget(StrongBodyLabel(tr("Tags"), self.tags_panel))
        self.tags_edit = LineEdit(self.tags_panel)
        self.tags_edit.setPlaceholderText(tr("Tags separated by commas"))
        tags_layout.addWidget(self.tags_edit)
        tags_layout.addWidget(
            CaptionLabel(tr("At least one matching tag starts the script."), self.tags_panel)
        )
        self.filter_page.layout().addWidget(self.tags_panel)
        self.tags_edit.textChanged.connect(self._refresh_summary)

    def _build_details_page(self):
        self.details_page = self._page()
        details = SimpleCardWidget(self.details_page)
        fields = QVBoxLayout(details)
        fields.setContentsMargins(14, 12, 14, 12)
        fields.setSpacing(8)
        fields.addWidget(StrongBodyLabel(tr("Details"), details))
        self.name_edit = LineEdit(details)
        self.name_edit.setMinimumHeight(38)
        self.description_edit = TextEdit(details)
        self.description_edit.setMinimumHeight(90)
        field(fields, tr("Trigger name"), self.name_edit)
        field(fields, tr("Trigger description"), self.description_edit)
        self.details_page.layout().addWidget(details)

        activation = SimpleCardWidget(self.details_page)
        layout = QVBoxLayout(activation)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addWidget(StrongBodyLabel(tr("Activation"), activation))
        choices = QHBoxLayout()
        self.activation_choices = QButtonGroup(activation)
        for enabled, icon, title, description in (
            (
                True,
                FluentIcon.PLAY,
                "Activate this trigger immediately",
                "The script will be ready to start when the configured event occurs.",
            ),
            (
                False,
                FluentIcon.CLOSE,
                "Leave automatic starts disabled",
                "You can enable automatic starts later in the script's execution settings.",
            ),
        ):
            card = TriggerChoiceCard(icon, tr(title), tr(description), activation)
            card.title.setWordWrap(True)
            self.activation_choices.addButton(card.radio, int(enabled))
            card.radio.toggled.connect(card.set_selected)
            choices.addWidget(card, 1)
        layout.addLayout(choices)
        self.details_page.layout().addWidget(activation)
        self.activation_choices.idToggled.connect(self._refresh_summary)

        self.name_edit.textChanged.connect(self._refresh_summary)
        self.name_edit.textEdited.connect(self._custom_name)
        self.description_edit.textChanged.connect(self._refresh_summary)

    def _build_summary_page(self):
        self.summary_page = self._page()
        self.summary_panel = SimpleCardWidget(self.summary_page)
        summary_layout = QVBoxLayout(self.summary_panel)
        summary_layout.setContentsMargins(14, 12, 14, 12)
        summary_layout.setSpacing(8)
        summary_layout.addWidget(StrongBodyLabel(tr("Trigger summary"), self.summary_panel))
        self.summary_values = {}
        summary_grid = QGridLayout()
        summary_grid.setContentsMargins(0, 0, 0, 0)
        summary_grid.setHorizontalSpacing(22)
        summary_grid.setVerticalSpacing(7)
        labels = (
            "Trigger name",
            "Trigger description",
            "Event",
            "Scope",
            "Snapshot filter",
            "Status",
        )
        for row, label in enumerate(labels):
            summary_grid.addWidget(CaptionLabel(tr(label), self.summary_panel), row, 0)
            value = BodyLabel(self.summary_panel)
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setWordWrap(True)
            self.summary_values[label] = value
            summary_grid.addWidget(value, row, 1)
        summary_grid.setColumnStretch(1, 1)
        summary_layout.addLayout(summary_grid)
        self.summary_page.layout().addWidget(self.summary_panel)

    def _load_trigger(self):
        if self.trigger is not None:
            self._select_event(self.trigger.event)
            self.scope = self.trigger.catalogue_scope
            if self.scope is d.CatalogueScope.SELECTED:
                self._select_combo(self.catalogue_combo, self.trigger.catalogue_id)
            self.filter_mode = (
                "snapshots"
                if self.trigger.snapshot_ids
                else "tags"
                if self.trigger.snapshot_tags
                else "any"
            )
            self.snapshot_ids = tuple(self.trigger.snapshot_ids)
            self.snapshot_tags = tuple(self.trigger.snapshot_tags)
            self.name_edit.setText(self.trigger.name)
            self.description_edit.setPlainText(self.trigger.description)
        else:
            self._select_event(self.selected_event)
        self.activation_choices.button(int(self.automatic_enabled)).setChecked(True)
        self._select_scope(self.scope)
        self._select_filter(self.filter_mode)
        self._refresh_summary()

    @staticmethod
    def _select_combo(combo: ComboBox, value: str):
        index = combo.findData(value)
        if index < 0 and value:
            combo.addItem(value, userData=value)
            index = combo.count() - 1
        combo.setCurrentIndex(index)

    @classmethod
    def _event_label(cls, event):
        return tr(
            next((title for value, _, title, _ in cls.EVENTS if value is event), "Automatic start")
        )

    def _custom_name(self, _text):
        self._name_tracks_event = False

    def _select_event(self, event):
        if self.selected_event is event and any(
            card.radio.isChecked() for card in self.event_cards.values()
        ):
            return
        self.selected_event = event
        for value, card in self.event_cards.items():
            card.set_selected(value is event)
        if self._name_tracks_event:
            self.name_edit.setText(self._event_label(event))
        self._refresh_summary()

    def _select_scope(self, scope):
        self.scope = scope
        for value, card in self.scope_cards.items():
            card.set_selected(value is scope)
        specific = scope is d.CatalogueScope.SELECTED
        has_catalogue_choice = self.catalogue_combo.count() > 0
        self.catalogue_panel.setVisible(specific and has_catalogue_choice)
        self.no_catalogues.setVisible(specific and not has_catalogue_choice)
        self._update_filter_availability()
        self._refresh_summary()

    def _catalogue_changed(self, _index):
        self._update_filter_availability()
        self._refresh_summary()

    def _update_filter_availability(self):
        can_select_snapshots = (
            self.scope is d.CatalogueScope.SELECTED
            and bool(self.catalogue_combo.currentData())
            and bool(self._available_snapshot_ids())
        )
        card = self.filter_cards.get("snapshots")
        if card is not None:
            if can_select_snapshots:
                explanation = tr("Choose one or more snapshots.")
            elif self.scope is d.CatalogueScope.ALL:
                explanation = tr("Selected snapshots need one specific catalogue.")
            else:
                explanation = tr("No snapshots are available in this catalogue.")
            card.description.setText(explanation)
            card.set_choice_enabled(can_select_snapshots, explanation)
        if self.scope is d.CatalogueScope.ALL and self.filter_mode == "snapshots":
            self.filter_cards["snapshots"].setEnabled(False)

    def _available_snapshot_ids(self):
        catalogue_id = self.catalogue_combo.currentData()
        available = set(self.catalogues.get(catalogue_id, ()))
        if self.trigger is not None and catalogue_id == self.trigger.catalogue_id:
            available.update(self.trigger.snapshot_ids)
        return tuple(sorted(available, key=str.casefold))

    def _select_filter(self, mode):
        if mode != self.filter_mode:
            self._preserve_combined_filters = False
        self.filter_mode = mode
        for value, card in self.filter_cards.items():
            if value != "snapshots" or self.scope is d.CatalogueScope.SELECTED:
                card.set_selected(value == mode)
            else:
                card.set_selected(False)
        self.snapshot_panel.setVisible(mode == "snapshots")
        self.tags_panel.setVisible(mode == "tags")
        self.tags_edit.setText(
            ", ".join(self.snapshot_tags)
            if mode == "tags" and not self.tags_edit.text()
            else self.tags_edit.text()
        )
        self._refresh_snapshot_count()
        self._refresh_summary()

    def _edit_snapshot_selection(self):
        snapshot_ids = self._available_snapshot_ids()
        if not snapshot_ids:
            self.show_error(tr("No snapshots are available in this catalogue."))
            return
        dialog = SnapshotSelectionDialog(self, snapshot_ids, self.snapshot_ids)
        if dialog.exec():
            self.snapshot_ids = dialog.selected_ids()
            self.show_error("")
            self._refresh_snapshot_count()
            self._refresh_summary()

    def _refresh_snapshot_count(self):
        self.snapshot_count.setText(
            tr("{count} snapshots selected", count=len(self.snapshot_ids))
            if self.snapshot_ids
            else tr("Select one or more snapshots.")
        )

    def _refresh_summary(self, *_):
        if not hasattr(self, "summary_values"):
            return
        self.summary_values["Trigger name"].setText(self.name_edit.text().strip())
        self.summary_values["Trigger description"].setText(
            self.description_edit.toPlainText().strip() or "—"
        )
        self.summary_values["Event"].setText(self._event_label(self.selected_event))
        self.summary_values["Scope"].setText(
            tr("All catalogues")
            if self.scope is d.CatalogueScope.ALL
            else str(self.catalogue_combo.currentData() or tr("Choose a catalogue"))
        )
        if self.filter_mode == "snapshots":
            filter_text = ", ".join(self.snapshot_ids) or tr("Select one or more snapshots.")
            if self._preserve_combined_filters:
                filter_text += tr(" · tags: {tags}", tags=", ".join(self.snapshot_tags))
        elif self.filter_mode == "tags":
            tags = self._parsed_tags()
            filter_text = ", ".join(tags) if tags else tr("Snapshots with tags")
        else:
            filter_text = tr("Any snapshot")
        self.summary_values["Snapshot filter"].setText(filter_text)
        self.summary_values["Status"].setText(
            tr("Enabled") if self.activation_choices.checkedId() == 1 else tr("Disabled")
        )

    def _parsed_tags(self):
        return tuple(
            dict.fromkeys(item.strip() for item in self.tags_edit.text().split(",") if item.strip())
        )

    def _show_step(self, step: int):
        self.step = step
        self.page_stack.setCurrentWidget(
            (
                self.event_page,
                self.scope_page,
                self.filter_page,
                self.details_page,
                self.summary_page,
            )[step]
        )
        self.step_heading.setText(tr(self.PAGE_HEADINGS[step]))
        step_description = self.PAGE_DESCRIPTIONS[step]
        if step == 2 and self.selected_event is d.EventType.SNAPSHOT_DUPLICATED:
            step_description = (
                "For duplicate events, IDs match the source and tags match the new snapshot."
            )
        self.step_help.setText(tr(step_description))
        self.back_button.setEnabled(step > 0)
        self.forward_button.setText(
            tr("Save trigger")
            if step == 4 and self.trigger is not None
            else tr("Add trigger")
            if step == 4
            else tr("Next")
        )
        for index, key in enumerate(self.STEP_TITLES):
            complete = index < step
            self.step_labels[index].setText(("✓ " if complete else f"{index + 1}  ") + tr(key))
            color = AppColor.ACCENT.css() if index <= step else AppColor.MUTED_LABEL.css()
            self.step_labels[index].setStyleSheet(f"color: {color};")
            line_color = AppColor.ACCENT.css() if index <= step else AppColor.CARD_BORDER.css()
            self.step_lines[index].setStyleSheet(f"background-color: {line_color};")
        self.show_error("")

    def _back(self):
        if self.step:
            self._show_step(self.step - 1)

    def _forward(self):
        if not self._validate_step():
            return
        if self.step < 4:
            self._show_step(self.step + 1)
            return
        try:
            trigger = self.get_trigger()
            now = datetime.now(timezone.utc)
            preview = d.Script("trigger-preview", "Trigger preview", "", now, now, (trigger,))
            validate_structure(preview)
        except (ValueError, TypeError) as error:
            self.show_error(describe_script_error(error))
            return
        self.result_trigger = trigger
        self.automatic_enabled = self.activation_choices.checkedId() == 1
        super().accept()

    def _validate_step(self):
        if self.step == 1:
            if self.scope is d.CatalogueScope.SELECTED and not self.catalogue_combo.currentData():
                self.show_error(tr("Select a catalogue before continuing."))
                return False
        elif self.step == 2:
            if self.filter_mode == "snapshots":
                if self.scope is d.CatalogueScope.ALL:
                    self.show_error(tr("Selected snapshots need one specific catalogue."))
                    return False
                if not self.snapshot_ids:
                    self.show_error(tr("Select at least one snapshot."))
                    return False
            if self.filter_mode == "tags" and not self._parsed_tags():
                self.show_error(tr("Enter at least one tag."))
                return False
        elif self.step == 3 and not self.name_edit.text().strip():
            self.show_error(tr("Enter a node name."))
            return False
        self.show_error("")
        return True

    def get_trigger(self) -> d.AutomaticTrigger:
        """Build the trigger from the validated wizard choices."""
        catalogue_id = (
            str(self.catalogue_combo.currentData() or "")
            if self.scope is d.CatalogueScope.SELECTED
            else ""
        )
        if self._preserve_combined_filters:
            snapshot_tags = self.snapshot_tags
        elif self.filter_mode == "tags":
            snapshot_tags = self._parsed_tags()
        else:
            snapshot_tags = ()
        return d.AutomaticTrigger(
            id=self.trigger.id if self.trigger else uuid4().hex,
            name=self.name_edit.text().strip(),
            description=self.description_edit.toPlainText().strip(),
            event=self.selected_event,
            catalogue_scope=self.scope,
            catalogue_id=catalogue_id,
            snapshot_ids=self.snapshot_ids if self.filter_mode == "snapshots" else (),
            snapshot_tags=snapshot_tags,
        )

    def _page(self):
        page = QWidget(self.page_host)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.page_stack.addWidget(page)
        return page
