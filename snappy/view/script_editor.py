"""Create and edit scripts in a Fluent flow workspace."""

from datetime import datetime, timezone
from uuid import uuid4

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    ComboBox,
    DropDownPushButton,
    FluentIcon,
    HorizontalSeparator,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    TextEdit,
    TreeWidget,
    VerticalSeparator,
    isDarkTheme,
    qconfig,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import AutomationChoiceRequired
from snappy.model.script_management.definition_store import (
    DefinitionKind,
    DefinitionValidationError,
    RevisionConflict,
    SnapshotConflict,
)
from snappy.model.script_management.dependencies import DependencyStatus, analyze_dependencies
from snappy.model.script_management.node_data import check_links, inputs, outputs
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.model.script_management.validation import (
    ScriptTemplateValidationError,
    ValidationProblem,
    find_editor_problems,
)
from snappy.view.common.dialogs import (
    apply_fluent_dialog_theme,
    choose_three,
    show_message,
)
from snappy.view.common.script_errors import describe_script_error
from snappy.view.definition_manager import DefinitionManagerDialog
from snappy.view.script_action_presentation import (
    action_icon,
    action_summary,
)
from snappy.view.script_appearance import SCRIPT_COLORS, SCRIPT_ICONS
from snappy.view.script_canvas import CanvasCard, ScriptCanvas
from snappy.view.script_card import ScriptCardIdentity, ScriptIconTile
from snappy.view.script_choices import TriggerChoiceCard, event_label
from snappy.view.script_inspector_section import ScriptInspectorSection
from snappy.view.script_node_editor import ScriptNodeForm
from snappy.view.script_node_picker import ScriptNodePicker


class ScriptNodeCard(CanvasCard):
    """Clickable script node card with a Fluent accent outline when selected."""

    def __init__(self, *, trigger: bool, has_ports=False):
        super().__init__()
        self.has_error = False
        self.trigger = trigger
        self.corner_radius = 36 if trigger else 14
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setMinimumHeight(98 if has_ports else 72)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setBorderRadius(self.corner_radius)
        self._selected = False

    def set_selected(self, selected: bool):
        self._selected = selected
        self.setBackgroundColor(self._normalBackgroundColor())
        self.update()

    def _normalBackgroundColor(self):
        if getattr(self, "_selected", False):
            return QColor("#27272d" if isDarkTheme() else "#eeeef3")
        if isDarkTheme():
            return QColor("#151515")
        return super()._normalBackgroundColor()

    def paintEvent(self, e: QPaintEvent) -> None:
        super().paintEvent(e)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = (
            AppColor.SCRIPT_RED.color()
            if self.has_error
            else QColor("#77777f" if isDarkTheme() else "#9a9aa2")
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 2))
        painter.drawRoundedRect(
            self.rect().adjusted(2, 2, -2, -2), self.corner_radius, self.corner_radius
        )


class ScriptIssueCard(QPushButton):
    """Wrap a complete validation message in a keyboard-accessible card."""

    def __init__(self, message, parent):
        super().__init__(parent)
        self.setAccessibleName(message)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 12, 12, 12)
        row.setSpacing(10)
        icon = QLabel(self)
        icon.setPixmap(FluentIcon.INFO.icon(color=AppColor.SCRIPT_RED.color()).pixmap(18, 18))
        self.message = BodyLabel(message, self)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setMinimumWidth(0)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        arrow = QLabel(self)
        arrow.setPixmap(
            FluentIcon.CHEVRON_RIGHT.icon(color=AppColor.MUTED_LABEL.color()).pixmap(14, 14)
        )
        for widget in (icon, self.message, arrow):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.message, 1)
        row.addWidget(arrow, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setStyleSheet(
            f"ScriptIssueCard {{ background: {AppColor.CARD_SURFACE.css()};"
            f" border: 1px solid {AppColor.CARD_BORDER.css()}; border-radius: 8px; }}"
            f"ScriptIssueCard:hover {{ background: {AppColor.SCRIPT_RED_TILE.css()}; }}"
            f"ScriptIssueCard:focus {{ border-color: {AppColor.ACCENT.css()}; }}"
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = max(1, event.size().width() - 76)
        height = max(18, self.message.heightForWidth(width)) + 24
        self.setMinimumHeight(height)

    def sizeHint(self):
        layout = self.layout()
        return layout.sizeHint() if layout is not None else super().sizeHint()


class ScriptEditor(QDialog):
    """Edit one script on a canvas with a resizable inspector and private draft."""

    saved = Signal()

    def __init__(
        self,
        parent: QWidget,
        session: ScriptEditingSession,
        *,
        shareable=False,
        action_catalogues=(),
    ):
        super().__init__(parent)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        apply_fluent_dialog_theme(self)
        self.session = session
        self.shareable = shareable
        self.action_catalogues = action_catalogues
        self._selected_node_id: str | None = None
        self._node_forms = {}
        self._form_errors = {}
        self._problems = {}
        self.node_menu: RoundMenu | None = None
        self.resize(1320, 760)
        self.setMinimumSize(980, 650)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setObjectName("scriptEditorSplitter")
        self.splitter.setHandleWidth(8)
        self.canvas = ScriptCanvas(self.splitter)
        self.canvas.node_selected.connect(self._select_node)
        self.canvas.node_menu_requested.connect(self._show_node_menu)
        self.canvas.nodes_reordered.connect(self._swap_nodes)
        self.canvas.data_connected.connect(self._connect_data)
        self.canvas.data_remove_requested.connect(self._data_menu)
        self.canvas.data_delete_pressed.connect(self._remove_data_link)
        self.inspector_pages = QStackedWidget(self.splitter)
        self.inspector_pages.setMinimumWidth(310)
        self.inspector_pages.addWidget(self._build_inspector())
        self.node_pages = QStackedWidget(self.inspector_pages)
        self.node_empty = BodyLabel(tr("Select a node on the canvas."), self.node_pages)
        self.node_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.node_empty.setWordWrap(True)
        self.node_pages.addWidget(self.node_empty)
        self.inspector_pages.addWidget(self.node_pages)
        self.issues = SingleDirectionScrollArea(self.inspector_pages)
        self.issues.setWidgetResizable(True)
        self.issues.enableTransparentBackground()
        self.issues.setObjectName("scriptIssues")
        self.issues.viewport().setObjectName("scriptIssuesViewport")
        issues_host = QWidget(self.issues)
        issues_host.setObjectName("scriptIssuesHost")
        self.issues.setStyleSheet(
            "QWidget#scriptIssues, QWidget#scriptIssuesViewport, QWidget#scriptIssuesHost "
            "{ background: transparent; border: 0; }"
        )
        self.issue_layout = QVBoxLayout(issues_host)
        self.issue_layout.setContentsMargins(10, 12, 12, 12)
        self.issue_layout.setSpacing(8)
        self.issues.setWidget(issues_host)
        self.inspector_pages.addWidget(self.issues)
        self.splitter.addWidget(self.inspector_pages)
        self.splitter.addWidget(self.canvas)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([365, 875])
        self._style_splitter()
        layout.addWidget(self._build_header())
        layout.addWidget(HorizontalSeparator(self))
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self._build_rail())
        body.addWidget(VerticalSeparator(self))
        body.addWidget(self.splitter, 1)
        layout.addLayout(body, 1)

        self.name.textChanged.connect(self._fields_changed)
        self.description.textChanged.connect(self._fields_changed)
        self.notes.textChanged.connect(self._fields_changed)
        self.working_directory.textChanged.connect(self._fields_changed)
        self.directory_choices.idToggled.connect(self._directory_toggled)
        self.error_choices.idToggled.connect(self._execution_toggled)
        self.automatic_choices.idToggled.connect(self._execution_toggled)
        self.icon.currentIndexChanged.connect(self._fields_changed)
        self.color.currentIndexChanged.connect(self._fields_changed)
        qconfig.themeChanged.connect(self._theme_changed)
        self._refresh()

    def _build_rail(self):
        rail = QWidget(self)
        rail.setFixedWidth(82)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(5, 12, 5, 8)
        layout.setSpacing(8)
        self.rail_tabs = QButtonGroup(rail)
        self.rail_icons = []
        self.rail_labels = []
        for index, title in enumerate((tr("Script"), tr("Node"), tr("Issues"))):
            button = QToolButton(rail)
            button.setAccessibleName(title)
            button.setCheckable(True)
            button.setFixedSize(72, 65)
            content = QVBoxLayout(button)
            content.setContentsMargins(0, 0, 0, 0)
            content.setSpacing(4)
            content.addStretch()
            glyph = QLabel(button)
            glyph.setFixedSize(24, 24)
            label = QLabel(title, button)
            label.setObjectName("scriptRailLabel")
            for child in (glyph, label):
                child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                content.addWidget(child, 0, Qt.AlignmentFlag.AlignHCenter)
            content.addStretch()
            self.rail_icons.append(glyph)
            self.rail_labels.append(label)
            self.rail_tabs.addButton(button, index)
            layout.addWidget(button)
        issue_tab = self.rail_tabs.button(2)
        self.issue_badge = QLabel(issue_tab)
        self.issue_badge.setObjectName("scriptIssueBadge")
        self.issue_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.issue_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.issue_badge.hide()
        self.rail_tabs.idClicked.connect(self._show_tab)
        self.rail_tabs.button(0).setChecked(True)
        self._style_rail()
        layout.addStretch()
        return rail

    def _style_rail(self):
        selected = "#413a45" if isDarkTheme() else "#ddd7e5"
        hover = "#302b34" if isDarkTheme() else "#eeeaf1"
        foreground = "#f4f4f5" if isDarkTheme() else "#202026"
        for glyph, icon in zip(self.rail_icons, (FluentIcon.DOCUMENT, FluentIcon.CONNECT)):
            glyph.setPixmap(icon.icon(color=QColor(foreground)).pixmap(24, 24))
        for label in self.rail_labels:
            label.setStyleSheet(
                f"QLabel#scriptRailLabel {{ color: {foreground}; background: transparent; }}"
            )
        for button in self.rail_tabs.buttons():
            button.setStyleSheet(
                f"QToolButton {{ color: {foreground}; border: 1px solid transparent; "
                "border-radius: 10px; padding: 5px; }"
                f"QToolButton:hover {{ background: {hover}; }}"
                f"QToolButton:checked {{ background: {selected}; }}"
                f"QToolButton:focus {{ border-color: {AppColor.ACCENT.css()}; }}"
            )
        self.issue_badge.setStyleSheet(
            "QLabel#scriptIssueBadge { background-color: #ac2547; color: white; "
            "border-radius: 9px; padding: 0 3px; font-weight: 600; }"
        )
        self._style_issue_icon()

    def _style_issue_icon(self):
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = AppColor.SCRIPT_RED if getattr(self, "_problem_count", 0) else AppColor.MUTED_LABEL
        painter.setPen(QPen(color.color(), 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        outline = QPainterPath()
        outline.moveTo(12, 3)
        outline.lineTo(22, 21)
        outline.lineTo(2, 21)
        outline.closeSubpath()
        painter.drawPath(outline)
        painter.drawLine(12, 9, 12, 14)
        painter.drawPoint(12, 17)
        painter.end()
        self.rail_icons[2].setPixmap(pixmap)

    def _show_tab(self, index):
        self.rail_tabs.button(index).setChecked(True)
        self.inspector_pages.setCurrentIndex(index)
        if index == 1:
            self._show_node_form()

    def _build_inspector(self):
        scroll = SingleDirectionScrollArea(self)
        scroll.setMinimumWidth(272)
        scroll.setWidgetResizable(True)
        scroll.enableTransparentBackground()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget(scroll)
        host.setObjectName("scriptInspector")
        host.setStyleSheet("QWidget#scriptInspector { background: transparent; }")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(10, 12, 12, 12)
        layout.setSpacing(10)
        script = self.session.script

        self.details_section = ScriptInspectorSection(
            host, tr("Details"), FluentIcon.INFO, expanded=True
        )
        self.name = LineEdit(self.details_section.body)
        self.name.setText(script.name)
        self.name.setPlaceholderText(tr("Enter a script name"))
        self.description = TextEdit(self.details_section.body)
        self.description.setPlainText(script.description)
        self.description.setFixedHeight(86)
        self._field(self.details_section, tr("Script name") + " *", self.name)
        self._field(self.details_section, tr("Description"), self.description)

        self.appearance_section = ScriptInspectorSection(host, tr("Appearance"), FluentIcon.PALETTE)
        self.icon = ComboBox(self.appearance_section.body)
        self.color = ComboBox(self.appearance_section.body)
        for value, (label, glyph) in SCRIPT_ICONS.items():
            self.icon.addItem(tr(label), icon=glyph, userData=value)
        for value, (label, _) in SCRIPT_COLORS.items():
            self.color.addItem(tr(label), userData=value)
        if self.icon.findData(script.icon) < 0:
            self.icon.addItem(str(script.icon), userData=script.icon)
        self.icon.setCurrentIndex(self.icon.findData(script.icon))
        self.icon.setMaxVisibleItems(12)
        self.color.setCurrentIndex(self.color.findData(script.color))
        self._update_color_swatches()
        self._field(self.appearance_section, tr("Icon"), self.icon)
        self._field(self.appearance_section, tr("Color"), self.color)

        preview = SimpleCardWidget(self.appearance_section.body)
        preview_layout = QHBoxLayout(preview)
        preview_layout.setContentsMargins(10, 8, 10, 8)
        self.preview = ScriptCardIdentity(script, preview)
        self.preview_name = self.preview.title
        preview_layout.addWidget(self.preview)
        self._field(self.appearance_section, tr("Preview"), preview)

        self.execution_section = ScriptInspectorSection(host, tr("Execution"), FluentIcon.PLAY)
        self.automatic_choices = self._execution_choices(
            self.execution_section,
            (FluentIcon.CLOSE, tr("Disabled")),
            (FluentIcon.PLAY, tr("Enabled")),
            script.automatic_enabled,
            title=tr("Automatic starts"),
            description=tr("Allow this script to start when one of its automatic triggers fires."),
        )
        self.directory_section = ScriptInspectorSection(
            host, tr("Working directory"), FluentIcon.FOLDER
        )
        self.directory_choices = self._execution_choices(
            self.directory_section,
            (FluentIcon.HISTORY, tr("Automatic folder")),
            (FluentIcon.FOLDER, tr("Manual folder")),
            bool(script.working_directory),
        )
        self.directory_fields = QWidget(self.directory_section.body)
        directory_layout = QVBoxLayout(self.directory_fields)
        directory_layout.setContentsMargins(0, 0, 0, 0)
        directory_layout.setSpacing(6)
        self.working_directory = LineEdit(self.directory_fields)
        self.working_directory.setText(script.working_directory)
        self.working_directory.setAccessibleName(tr("Working directory"))
        directory_layout.addWidget(self.working_directory)
        self.choose_directory = PushButton(
            tr("Choose folder"), self.directory_fields, FluentIcon.FOLDER
        )
        self.choose_directory.clicked.connect(self._choose_working_directory)
        directory_layout.addWidget(self.choose_directory)
        self.directory_fields.setVisible(bool(script.working_directory))
        self.directory_section.fields.addWidget(self.directory_fields)

        self.error_section = ScriptInspectorSection(host, tr("Error handling"), FluentIcon.CANCEL)
        self.error_choices = self._execution_choices(
            self.error_section,
            (FluentIcon.PLAY, tr("Continue after an error")),
            (FluentIcon.CANCEL, tr("Stop after the first error")),
            script.stop_on_error,
        )

        self.notes_section = ScriptInspectorSection(host, tr("Notes"), FluentIcon.EDIT)
        self.notes = TextEdit(self.notes_section.body)
        self.notes.setPlainText(script.notes or "")
        self.notes.setMinimumHeight(190)
        self.notes_section.fields.addWidget(self.notes)
        for section in (
            self.details_section,
            self.appearance_section,
            self.execution_section,
            self.error_section,
            self.directory_section,
            self.notes_section,
        ):
            layout.addWidget(section)
        layout.addStretch(1)
        scroll.setWidget(host)
        return scroll

    def _execution_choices(self, section, off, on, enabled, *, title=None, description=None):
        body = section.body
        choices = QWidget(body)
        layout = QVBoxLayout(choices)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        group = QButtonGroup(choices)
        for value, (icon, label) in enumerate((off, on)):
            card = TriggerChoiceCard(icon, label, "", choices)
            card.title.setWordWrap(True)
            card.description.hide()
            card.setMinimumHeight(60)
            group.addButton(card.radio, value)
            card.radio.toggled.connect(card.set_selected)
            layout.addWidget(card)
        group.button(int(enabled)).setChecked(True)
        if title:
            self._field(section, title, choices, description=description)
        else:
            section.fields.addWidget(choices)
        return group

    def _directory_toggled(self, value, checked):
        if checked:
            self.directory_fields.setVisible(bool(value))
            self._fields_changed()

    def _execution_toggled(self, _value, checked):
        if checked:
            self._fields_changed()

    @staticmethod
    def _field(section, title, field, *, description=None):
        group = QVBoxLayout()
        group.setSpacing(4)
        label = StrongBodyLabel(title, section.body)
        label.setBuddy(field)
        group.addWidget(label)
        if description:
            caption = CaptionLabel(description, section.body)
            caption.setWordWrap(True)
            group.addWidget(caption)
        group.addWidget(field)
        section.fields.addLayout(group)

    def _update_color_swatches(self):
        for index, (_, color) in enumerate(SCRIPT_COLORS.values()):
            pixmap = QPixmap(16, 16)
            pixmap.fill(QColor(color.color()))
            self.color.setItemIcon(index, QIcon(pixmap))

    def _theme_changed(self, *_):
        self._style_splitter()
        self._style_rail()
        self._update_color_swatches()
        self._refresh()

    def _style_splitter(self):
        canvas = AppColor.DOCUMENT_BACKGROUND.css()
        edge_color = AppColor.SCRIPT_INSPECTOR_BORDER.color()
        edge_color.setAlphaF(0.38)
        edge = f"rgba{edge_color.getRgb()}"
        panel = AppColor.CARD_SURFACE.css()
        accent = AppColor.ACCENT.css()
        self.splitter.setStyleSheet(
            "QSplitter#scriptEditorSplitter::handle:horizontal {"
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            f"stop:0 {panel}, stop:0.1 {edge}, stop:0.32 {canvas}, stop:1 {canvas});"
            "}"
            "QSplitter#scriptEditorSplitter::handle:horizontal:hover {"
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            f"stop:0 {canvas}, stop:0.78 {accent}, stop:1 {panel});"
            "}"
        )

    def _build_header(self):
        header = QWidget(self)
        toolbar = QHBoxLayout(header)
        header.setMinimumHeight(72)
        toolbar.setContentsMargins(16, 15, 16, 15)
        toolbar.setSpacing(8)
        identity = QVBoxLayout()
        identity.setSpacing(2)
        self.header_title = SubtitleLabel(header)
        heading = QHBoxLayout()
        heading.setSpacing(8)
        heading.addWidget(self.header_title)
        self.save_status = CaptionLabel(header)
        heading.addWidget(self.save_status, 0, Qt.AlignmentFlag.AlignVCenter)
        heading.addStretch(1)
        identity.addLayout(heading)
        self.header_name = CaptionLabel(header)
        self.header_name.setTextFormat(Qt.TextFormat.PlainText)
        self.header_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        identity.addWidget(self.header_name)
        toolbar.addLayout(identity, 1)

        self.add_node = PushButton(tr("Add"), header, FluentIcon.ADD)
        self.add_node.clicked.connect(self._pick_node)
        toolbar.addWidget(self.add_node)
        toolbar.addWidget(VerticalSeparator(header))

        self.options = DropDownPushButton(tr("Options"), header, FluentIcon.MORE)
        self.options_menu = RoundMenu(parent=self.options)
        variables = Action(FluentIcon.TAG, tr("Manage variables"), self.options_menu)
        commands = Action(FluentIcon.COMMAND_PROMPT, tr("Manage commands"), self.options_menu)
        used = Action(FluentIcon.SEARCH, tr("View used commands and variables"), self.options_menu)
        variables.triggered.connect(lambda: self._manage(DefinitionKind.VARIABLE))
        commands.triggered.connect(lambda: self._manage(DefinitionKind.COMMAND))
        used.triggered.connect(self._show_dependencies)
        self.options_menu.addActions([variables, commands])
        self.options_menu.addSeparator()
        self.options_menu.addAction(used)
        self.options.setMenu(self.options_menu)
        toolbar.addWidget(self.options)
        toolbar.addWidget(VerticalSeparator(header))

        self.cancel_button = PushButton(tr("Cancel"), header)
        self.save_button = PrimaryPushButton(header)
        toolbar.addWidget(self.cancel_button)
        toolbar.addWidget(self.save_button)
        self.cancel_button.clicked.connect(self.close)
        self.save_button.clicked.connect(self.save)
        return header

    def _choose_working_directory(self):
        """Choose an existing working directory; cancelling leaves the draft unchanged."""
        path = QFileDialog.getExistingDirectory(
            self, tr("Working directory"), self.working_directory.text()
        )
        if path:
            self.working_directory.setText(path)

    def _fields_changed(self, *_):
        self.session.update(
            name=self.name.text().strip(),
            description=self.description.toPlainText(),
            notes=self.notes.toPlainText(),
            working_directory=(
                self.working_directory.text().strip() if self.directory_choices.checkedId() else ""
            ),
            stop_on_error=bool(self.error_choices.checkedId()),
            automatic_enabled=bool(self.automatic_choices.checkedId()),
            icon=self.icon.currentData(),
            color=self.color.currentData(),
        )
        self._refresh_problems()
        self._title()

    def _title(self):
        title = tr("Create script") if self.session.is_new else tr("Edit script")
        script = self.session.script
        self.header_title.setText(title)
        self._set_preview_text(self.header_name, script.name)
        self.header_name.setVisible(not self.session.is_new and bool(script.name))
        dirty = self._has_unsaved_changes()
        self.cancel_button.setText(tr("Cancel") if dirty else tr("Close"))
        self.save_status.setText(tr("Unsaved changes") if dirty else tr("Saved"))
        color = AppColor.SCRIPT_AMBER if dirty else AppColor.SCRIPT_GREEN
        background = AppColor.SCRIPT_AMBER_TILE if dirty else AppColor.SCRIPT_GREEN_TILE
        self.save_status.setStyleSheet(
            f"color: {color.css()}; background: {background.css()}; "
            "border-radius: 8px; padding: 3px 8px;"
        )
        self.preview.set_script(script)
        self.setWindowTitle(title + (" *" if dirty else ""))
        self.save_button.setText(tr("Create script") if self.session.is_new else tr("Save script"))
        self.save_button.setEnabled(True)

    def _needs_working_directory(self):
        return self.directory_choices.checkedId() == 1 and not self.working_directory.text().strip()

    def _has_unsaved_changes(self):
        return self.session.dirty or bool(self._form_errors) or self._needs_working_directory()

    @staticmethod
    def _set_preview_text(label, text):
        label.setToolTip(text)
        summary = " ".join(text.split())
        label.setText(
            label.fontMetrics().elidedText(summary, Qt.TextElideMode.ElideRight, label.width())
        )

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is getattr(self, "header_name", None):
            self._set_preview_text(watched, watched.toolTip())
        return super().eventFilter(watched, event)

    @property
    def selected_node_index(self) -> int:
        """Return the selected node's current index, or ``-1`` when none is selected."""
        return next(
            (
                index
                for index, node in enumerate(self.session.script.nodes)
                if node.id == self._selected_node_id
            ),
            -1,
        )

    def _refresh(self, selection=None):
        nodes = self.session.script.nodes
        if isinstance(selection, int):
            selection = nodes[selection].id if 0 <= selection < len(nodes) else None
        if selection is not None:
            self._selected_node_id = selection
        if not any(node.id == self._selected_node_id for node in nodes):
            self._selected_node_id = None

        self._refresh_problems()
        self._refresh_canvas()
        self._title()
        if self.inspector_pages.currentIndex() == 1:
            self._show_node_form()

    def _refresh_canvas(self):
        nodes = self.session.script.nodes
        triggers = tuple(node for node in nodes if isinstance(node, d.Trigger))
        actions = tuple(node for node in nodes if not isinstance(node, d.Trigger))
        commands = {command.id: command for command in self._commands()}
        self.canvas.set_flow(
            [
                (node.id, self._node_card(node, index, commands))
                for index, node in enumerate(triggers)
            ],
            [
                (node.id, self._node_card(node, index, commands))
                for index, node in enumerate(actions)
            ],
            ports=[
                (
                    node.id,
                    tuple(
                        label
                        for label, fields in (("IN", inputs(node)), ("OUT", outputs(node)))
                        if fields
                    ),
                )
                for node in actions
            ],
            links=self.session.script.data_links,
        )

    def _node_card(self, node: d.Node, index: int, commands):
        trigger = isinstance(node, d.Trigger)
        is_input = isinstance(node, d.InputNode)
        accent = (
            AppColor.SCRIPT_PURPLE
            if trigger
            else AppColor.SCRIPT_AMBER
            if is_input
            else AppColor.SCRIPT_TEAL
        )
        card = ScriptNodeCard(
            trigger=trigger,
            has_ports=bool(inputs(node) or outputs(node)),
        )
        card.set_selected(node.id == self._selected_node_id)
        problems = self._problems.get(node.id, ())
        card.has_error = bool(problems)
        if problems:
            card.setAccessibleDescription(tr("Error"))
            card.setToolTip("\n".join(problems))
        layout = QHBoxLayout(card)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        if not trigger:
            number = StrongBodyLabel(str(index + 1), card)
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setMinimumWidth(22)
            number.setFixedHeight(24)
            number_tile = AppColor.SCRIPT_AMBER_TILE if is_input else AppColor.SCRIPT_TEAL_TILE
            number.setStyleSheet(
                f"color: {accent.css()}; background: {number_tile.css()}; "
                "border-radius: 6px; padding: 0 4px;"
            )
            layout.addWidget(number, 0, Qt.AlignmentFlag.AlignVCenter)

        glyph = ScriptIconTile(self._node_icon(node), accent, card)
        layout.addWidget(glyph, 0, Qt.AlignmentFlag.AlignVCenter)

        identity = QWidget(card)
        identity_layout = QVBoxLayout(identity)
        identity_layout.setContentsMargins(0, 0, 0, 0)
        identity_layout.setSpacing(3)
        display_name = (
            tr("Manual start")
            if isinstance(node, d.ManualTrigger) and node.name == "Play"
            else node.name
        )
        name = StrongBodyLabel(display_name, identity)
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setWordWrap(True)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name.setToolTip(display_name)
        summary = self._node_summary(node, commands)
        detail = CaptionLabel(summary, identity)
        detail.setTextFormat(Qt.TextFormat.PlainText)
        detail.setWordWrap(True)
        detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        detail.setToolTip(summary)
        detail.setVisible(bool(summary))
        identity_layout.addWidget(name)
        identity_layout.addWidget(detail)
        badge = CaptionLabel(
            tr("Trigger")
            if trigger
            else tr("Input")
            if isinstance(node, d.InputNode)
            else tr("Action"),
            card,
        )
        badge.setObjectName("nodeKindBadge")
        tile = (
            AppColor.SCRIPT_PURPLE_TILE
            if trigger
            else AppColor.SCRIPT_AMBER_TILE
            if is_input
            else AppColor.SCRIPT_TEAL_TILE
        )
        badge.setStyleSheet(
            f"color: {accent.css()}; background: {tile.css()}; "
            "border-radius: 8px; padding: 3px 8px;"
        )
        badge.ensurePolished()
        if trigger:
            for label in (name, detail):
                label.setWordWrap(False)
                label.setText(
                    label.fontMetrics().elidedText(
                        label.text(), Qt.TextElideMode.ElideRight, 216 - badge.sizeHint().width()
                    )
                )
        layout.addWidget(identity, 1, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)

        return card

    def _show_node_menu(self, node_id, position):
        self._select_node(node_id)
        nodes = self.session.script.nodes
        node = next(node for node in nodes if node.id == node_id)
        trigger = isinstance(node, d.Trigger)
        siblings = [entry.id for entry in nodes if isinstance(entry, d.Trigger) == trigger]
        index = siblings.index(node_id)
        if self.node_menu is not None:
            self.node_menu.close()
            self.node_menu.deleteLater()
        menu = self.node_menu = RoundMenu(parent=self)
        edit_action = Action(FluentIcon.EDIT, tr("Edit"), menu)
        edit_action.triggered.connect(
            lambda _checked=False, identity=node.id: self._edit_node(identity)
        )
        menu.addAction(edit_action)
        for offset, label, icon in (
            (-1, tr("Move up"), FluentIcon.UP),
            (1, tr("Move down"), FluentIcon.DOWN),
        ):
            move = Action(icon, label, menu)
            move.setEnabled(0 <= index + offset < len(siblings))
            move.triggered.connect(
                lambda _checked=False, identity=node.id, step=offset: self._move_node(
                    identity, step
                )
            )
            menu.addAction(move)
        menu.addSeparator()
        remove_action = Action(FluentIcon.DELETE, tr("Remove"), menu)
        remove_action.triggered.connect(
            lambda _checked=False, identity=node.id: self._remove_node(identity)
        )
        menu.addAction(remove_action)

        menu.exec(position)

    @staticmethod
    def _node_icon(node: d.Node):
        if isinstance(node, d.ManualTrigger):
            return FluentIcon.PLAY
        if isinstance(node, d.AutomaticTrigger):
            return FluentIcon.HISTORY
        if isinstance(node, d.Action):
            return action_icon(node)
        return FluentIcon.INFO

    @staticmethod
    def _node_summary(node: d.Node, commands: dict[str, d.Command]) -> str:
        if isinstance(node, d.ManualTrigger):
            return node.description or tr("Start it from the Scripts page.")
        if node.description.strip():
            return node.description.strip()
        if isinstance(node, d.AutomaticTrigger):
            parts = [event_label(node.event)]
            parts.append(
                tr("All catalogues")
                if node.catalogue_scope is d.CatalogueScope.ALL
                else node.catalogue_id
            )
            if node.snapshot_ids:
                parts.append(tr("{count} snapshots selected", count=len(node.snapshot_ids)))
            elif node.snapshot_tags:
                parts.append(tr("Tags: {tags}", tags=", ".join(node.snapshot_tags)))
            return "  ·  ".join(part for part in parts if part)
        if isinstance(node, d.InputNode):
            return node.prompt or tr(node.value_type.value.capitalize())
        if isinstance(node, d.Action):
            return action_summary(node, commands)
        return ""

    def _select_node(self, node_id: str):
        self._selected_node_id = node_id
        for identity, item in self.canvas.cards.items():
            item.widget().set_selected(identity == node_id)
        self._show_tab(1)

    def _show_node_form(self):
        node = next(
            (node for node in self.session.script.nodes if node.id == self._selected_node_id), None
        )
        if node is None:
            self.node_pages.setCurrentWidget(self.node_empty)
            return
        form = self._node_forms.get(node.id)
        if form is None:
            environment = self.session.draft.store.environment
            form = ScriptNodeForm(
                self.node_pages,
                self._commands(),
                node,
                catalogues=self._catalogues(),
                script=self.session.script,
                action_catalogues=self.action_catalogues
                or (environment.action_catalogues if environment else ()),
            )
            form.changed.connect(lambda: self._node_fields_changed(form))
            form.command_requested.connect(lambda: self._choose_node_command(form))
            self._node_forms[node.id] = form
            self.node_pages.addWidget(form)
        form.update_choices(self.session.script, self._commands())
        form.show_error("\n".join(self._problems.get(node.id, ())))
        self.node_pages.setCurrentWidget(form)

    def _choose_node_command(self, form):
        dialog = DefinitionManagerDialog(
            self,
            self.session.draft,
            DefinitionKind.COMMAND,
            save_on_accept=False,
            shareable=self.shareable,
            select_command=True,
            command_id=form.command.currentData(),
        )
        if dialog.exec():
            form.update_choices(self.session.script, self._commands())
            form._select(form.command, dialog.selected_command_id)
        self._refresh()

    def _node_fields_changed(self, form):
        node_id = form.node.id
        node, bindings, errors = form.draft_values()
        if errors:
            self._form_errors[node_id] = errors
        else:
            self._form_errors.pop(node_id, None)
        self.session.update(
            nodes=tuple(node if item.id == node_id else item for item in self.session.script.nodes),
            field_bindings=tuple(
                item for item in self.session.script.field_bindings if item.node_id != node_id
            )
            + bindings,
        )
        self._refresh_problems()
        self._refresh_canvas()
        self._title()

    def _refresh_problems(self):
        resources = self._draft_resources()
        environment = self.session.draft.store.environment
        issues = find_editor_problems(
            self.session.script,
            commands=tuple(item for item in resources if isinstance(item, d.Command)),
            variables=tuple(item for item in resources if isinstance(item, d.Variable)),
            available_shells=environment.shell_profiles if environment is not None else None,
            available_catalogues=environment.catalogues if environment is not None else None,
        )
        if self._needs_working_directory():
            issues += (
                ValidationProblem(
                    "working_directory", self.session.script.id, "Choose a working directory."
                ),
            )
        self._problems = {}
        script_codes = []
        for problem in issues:
            message = describe_script_error(
                DefinitionValidationError(self.session.key, (problem,)),
                resource=self.session.script,
                resources=resources,
            ).removeprefix("• ")
            self._problems.setdefault(problem.node_id, []).append(message)
            if not problem.node_id:
                script_codes.append(problem.code)
        for node_id, errors in self._form_errors.items():
            self._problems.setdefault(node_id, []).extend(errors)
        self._problem_count = sum(len(messages) for messages in self._problems.values())
        issue_button = self.rail_tabs.button(2)
        issue_button.setAccessibleDescription(tr("{count} issues", count=self._problem_count))
        self._style_issue_icon()
        self.issue_badge.setText(str(self._problem_count))
        self.issue_badge.setFixedHeight(18)
        self.issue_badge.setFixedWidth(max(18, self.issue_badge.sizeHint().width()))
        self.issue_badge.move(issue_button.width() - self.issue_badge.width() - 3, 3)
        self.issue_badge.setVisible(bool(self._problem_count))
        while self.issue_layout.count():
            item = self.issue_layout.takeAt(0)
            if item is not None and (widget := item.widget()) is not None:
                widget.hide()
                widget.deleteLater()
        host = self.issues.widget()
        if not self._problem_count:
            self.issue_layout.addWidget(BodyLabel(tr("No issues"), host))
        for identity, title in (
            ("", tr("Script")),
            *((node.id, node.name) for node in self.session.script.nodes),
        ):
            if messages := self._problems.get(identity):
                group = StrongBodyLabel(title or tr("Node"), host)
                group.setTextFormat(Qt.TextFormat.PlainText)
                group.setWordWrap(True)
                self.issue_layout.addWidget(group)
                for index, message in enumerate(messages):
                    card = ScriptIssueCard(message, host)
                    code = "" if identity else script_codes[index]
                    card.clicked.connect(
                        lambda _=False, node_id=identity, reason=code: self._open_issue(
                            node_id, reason
                        )
                    )
                    self.issue_layout.addWidget(card)
        self.issue_layout.addStretch()
        form = self._node_forms.get(self._selected_node_id)
        if form is not None:
            form.show_error("\n".join(self._problems.get(self._selected_node_id, ())))

    def _open_issue(self, identity, code):
        if identity:
            self._select_node(identity)
            if identity in self.canvas.cards:
                self.canvas.ensureVisible(self.canvas.cards[identity], 32, 32)
        else:
            self._show_tab(0)
            if code == "structure":
                self.details_section.set_expanded(True)
                self.name.setFocus()
            elif code == "working_directory":
                self.directory_section.set_expanded(True)
                self.working_directory.setFocus()
            elif code in {"missing_trigger", "missing_action"}:
                self.add_node.setFocus()

    def _draft_resources(self):
        resources = {
            key: item.definition for key, item in self.session.draft.base.definitions.items()
        }
        resources.update(self.session.draft.changes)
        for key in self.session.draft.removals:
            resources.pop(key, None)
        return tuple(resources.values())

    def _commands(self):
        return tuple(item for item in self._draft_resources() if isinstance(item, d.Command))

    def _show_dependencies(self):
        resources = self._draft_resources()
        commands = tuple(item for item in resources if isinstance(item, d.Command))
        variables = tuple(item for item in resources if isinstance(item, d.Variable))
        dependencies = analyze_dependencies(self.session.script, (), (), commands, variables)
        dialog = FormDialog(tr("Used commands and variables"), self, translate=tr)
        dialog.yesButton.hide()
        dialog.cancelButton.setText(tr("Close"))
        tree = TreeWidget(dialog)
        tree.setHeaderLabels([tr("Definition"), tr("Status")])
        tree.setColumnWidth(0, 330)
        tree.setMinimumHeight(260)
        for kind, title in (("variable", tr("Variables")), ("command", tr("Commands"))):
            group = QTreeWidgetItem([title])
            tree.addTopLevelItem(group)
            for dependency in dependencies:
                if dependency.kind != kind:
                    continue
                name = (
                    dependency.local.name
                    if isinstance(dependency.local, d.Command)
                    else dependency.identity
                )
                status = tr("Missing") if dependency.status is DependencyStatus.MISSING else ""
                item = QTreeWidgetItem([name, status])
                item.setToolTip(0, dependency.identity)
                group.addChild(item)
            if not group.childCount():
                empty = QTreeWidgetItem([tr("None")])
                empty.setDisabled(True)
                group.addChild(empty)
        dialog.form().addRow(tree)
        dialog.exec()

    def _catalogues(self):
        environment = self.session.draft.store.environment
        return environment.catalogues if environment is not None else {}

    def _pick_node(self):
        picker = ScriptNodePicker(
            self,
            has_manual_trigger=any(
                isinstance(node, d.ManualTrigger) for node in self.session.script.nodes
            ),
        )
        accepted = picker.exec()
        selection = picker.selected
        picker.deleteLater()
        if not accepted or selection is None:
            return
        kind, label = selection
        if kind is d.ManualTrigger:
            self._add_manual_trigger()
        elif kind is d.AutomaticTrigger:
            self._add_automatic_trigger()
        elif isinstance(kind, d.NodeValueType):
            self._add_input(kind)
        else:
            self._add_action(kind, label)

    def _add_manual_trigger(self):
        """Configure the script’s single manual start."""
        if any(isinstance(node, d.ManualTrigger) for node in self.session.script.nodes):
            return
        node = d.ManualTrigger(
            uuid4().hex, tr("Manual start"), tr("Start it from the Scripts page.")
        )
        self.session.put_node(node)
        self._refresh()

    def _add_automatic_trigger(self):
        self.session.put_node(d.AutomaticTrigger(uuid4().hex, tr("Automatic start")))
        self._refresh()

    def _connect_data(self, source, target):
        link = d.DataLink(source, target)
        links = self.session.script.data_links
        if link in links:
            return
        nodes = list(self.session.script.nodes)
        positions = {node.id: index for index, node in enumerate(nodes)}
        if positions[source] > positions[target] and isinstance(
            nodes[positions[source]], d.InputNode
        ):
            # A newly added Input starts at the end of the sequence. Move it before its consumer.
            nodes.insert(positions[target], nodes.pop(positions[source]))
        try:
            check_links(nodes, (*links, link))
        except ValueError as error:
            show_message(self, tr("Data links"), describe_script_error(error))
            return
        self.session.update(nodes=tuple(nodes), data_links=(*links, link))
        self._refresh(target)

    def _data_menu(self, source, target, position):
        menu = RoundMenu(parent=self)
        action = Action(FluentIcon.DELETE, tr("Remove data link"), menu)
        action.triggered.connect(lambda: self._remove_data_link(source, target))
        menu.addAction(action)
        menu.exec(position)

    def _remove_data_link(self, source, target):
        script = self.session.script
        fields = [
            item.field
            for item in script.field_bindings
            if item.node_id == target
            and any(
                isinstance(part, d.OutputReference) and part.node_id == source
                for part in item.parts
            )
        ]
        if fields:
            show_message(
                self,
                tr("Data links"),
                tr("Update the linked fields first.") + "\n" + ", ".join(fields),
            )
            return
        self.session.update(
            data_links=tuple(
                link for link in script.data_links if link != d.DataLink(source, target)
            )
        )
        self._refresh()

    def _add_input(self, value_type):
        node = d.InputNode(uuid4().hex, tr(value_type.value.capitalize()), value_type=value_type)
        self.session.put_node(node)
        self._refresh()

    def _add_action(self, node_type, label):
        self.session.put_node(node_type(uuid4().hex, tr(label)))
        self._refresh()

    def _edit_node(self, node_id: str):
        self._select_node(node_id)

    def _remove_node(self, node_id: str):
        try:
            self.session.remove_node(node_id)
        except KeyError:
            return
        except ValueError as error:
            show_message(self, tr("Data links"), str(error))
            return
        form = self._node_forms.pop(node_id, None)
        if form is not None:
            self.node_pages.removeWidget(form)
            form.deleteLater()
        self._form_errors.pop(node_id, None)
        self._refresh()

    def _move_node(self, node_id: str, offset: int):
        nodes = self.session.script.nodes
        source = next((node for node in nodes if node.id == node_id), None)
        if source is None:
            return
        trigger = isinstance(source, d.Trigger)
        siblings = [node.id for node in nodes if isinstance(node, d.Trigger) == trigger]
        target_index = siblings.index(node_id) + offset
        if 0 <= target_index < len(siblings):
            self._swap_nodes(node_id, siblings[target_index])

    def _swap_nodes(self, source_id: str, target_id: str):
        nodes = list(self.session.script.nodes)
        positions = {node.id: index for index, node in enumerate(nodes)}
        if source_id not in positions or target_id not in positions or source_id == target_id:
            return
        left, right = positions[source_id], positions[target_id]
        if isinstance(nodes[left], d.Trigger) != isinstance(nodes[right], d.Trigger):
            return
        nodes[left], nodes[right] = nodes[right], nodes[left]
        try:
            check_links(nodes, self.session.script.data_links)
        except ValueError as error:
            show_message(self, tr("Data links"), str(error))
            return
        self.session.update(nodes=tuple(nodes))
        self._refresh(source_id)

    def _manage(self, kind):
        DefinitionManagerDialog(
            self, self.session.draft, kind, save_on_accept=False, shareable=self.shareable
        ).exec()
        self._refresh()

    def _show_save_error(self, error):
        details = describe_script_error(
            error, resource=self.session.script, resources=self._draft_resources()
        )
        name = self.session.script.name
        if isinstance(error, (DefinitionValidationError, ScriptTemplateValidationError)):
            message = tr("Fix these problems before saving “{name}”.", name=name)
        else:
            message = tr("Snappy could not confirm the save for “{name}”.", name=name)
        show_message(self, tr("Could not save script"), f"{message}\n\n{details}")

    def save(self) -> bool:
        """Save all draft changes, keeping the editor open."""
        self._refresh_problems()
        if self._problem_count:
            self._show_tab(2)
            return False
        if not self.session.dirty:
            return True
        try:
            self.session.update(modified_at=datetime.now(timezone.utc))
            self.session.save()
        except AutomationChoiceRequired as error:
            choice = choose_three(
                self,
                tr("Affected scripts"),
                tr("Disable automatic starts for: ") + ", ".join(error.script_ids),
                tr("Yes"),
                tr("No"),
            )
            if choice == 0:
                return False
            try:
                self.session.save(disable_automations=choice == 1)
            except (
                ValueError,
                OSError,
                RuntimeError,
                RevisionConflict,
                SnapshotConflict,
            ) as failure:
                self._show_save_error(failure)
                return False
        except (ValueError, OSError, RuntimeError, RevisionConflict, SnapshotConflict) as error:
            self._show_save_error(error)
            return False
        self._title()
        self.saved.emit()
        return True

    def closeEvent(self, event):
        if self._has_unsaved_changes():
            choice = choose_three(
                self,
                tr("Unsaved changes"),
                tr("Save changes before closing?"),
                tr("Save"),
                tr("Discard"),
            )
            if choice == 0:
                event.ignore()
                return
            if choice == 1:
                if not self.save():
                    event.ignore()
                    return
        event.accept()
        self.done(QDialog.DialogCode.Rejected)

    def reject(self):
        self.close()
