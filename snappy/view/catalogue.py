from html import escape
from pathlib import Path

from pylizlib.qt.widget.table import (
    apply_column_visibility,
    current_column_order,
    restore_column_order,
)
from PySide6.QtCore import QMargins, QModelIndex, Qt, Signal
from PySide6.QtGui import QActionGroup, QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CheckableMenu,
    CommandBar,
    FluentIcon,
    FluentStyleSheet,
    InfoBar,
    InfoBarIcon,
    InfoBarPosition,
    MenuIndicatorType,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    TitleLabel,
    TransparentDropDownPushButton,
    setFont,
)

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.snap import BackupType, RetainedOriginal, Snapshot, SnapshotSortKey
from snappy.domain.data import DuplicateMode
from snappy.model.catalogue.model import CatalogueModel
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.table import SnappyTableView, SnappyTableWidget


class UnreadableSnapshotsDialog(QDialog):
    """Show the catalogue paths that could not be loaded and their errors."""

    def __init__(self, issues: tuple[tuple[Path, str], ...], parent: QWidget):
        super().__init__(parent)
        title = tr("Snapshots that could not be loaded")
        self.setWindowTitle(title)
        self.resize(800, 420)
        FluentStyleSheet.DIALOG.apply(self)

        table = SnappyTableWidget(self, column_weights=(1, 1))
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels([tr("Snapshot path"), tr("Reason")])
        table.setRowCount(len(issues))
        table.setTextElideMode(Qt.TextElideMode.ElideNone)
        table.setWordWrap(True)
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for row, (path, reason) in enumerate(issues):
            for column, value in enumerate((str(path), reason)):
                item = QTableWidgetItem(value)
                item.setToolTip(f"<qt>{escape(value)}</qt>")
                table.setItem(row, column, item)

        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.accept)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(TitleLabel(title, self))
        layout.addWidget(table, 1)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)


class RetainedOriginalsDialog(QDialog):
    """Review PylizLib copies preserved after snapshot operations."""

    signal_open_requested = Signal(object)
    signal_delete_requested = Signal(object)
    signal_forget_requested = Signal(object)
    signal_refresh_requested = Signal()

    def __init__(self, records: tuple[RetainedOriginal, ...], parent: QWidget):
        super().__init__(parent)
        title = tr("Retained original copies")
        self.setWindowTitle(title)
        self.resize(1120, 480)
        FluentStyleSheet.DIALOG.apply(self)

        description = "\n".join(
            (
                tr(
                    "These copies were kept after snapshot operations "
                    "so later saves can be reviewed. "
                    "They are never deleted automatically."
                ),
                tr("Stale references can be removed without deleting files."),
            )
        )
        self.description = BodyLabel(description, self)
        self.description.setWordWrap(True)
        self.empty_label = BodyLabel(tr("No retained original copies were found."), self)
        self.table = SnappyTableWidget(self, column_weights=(0.7, 0.8, 0.9, 1.9, 1.9, 1.1))
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            [
                tr("Snapshot"),
                tr("Operation"),
                tr("Status"),
                tr("Current destination:"),
                tr("Retained copy path:"),
                tr("Created:"),
            ]
        )
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.itemSelectionChanged.connect(self._selection_changed)

        self.open_button = PushButton(tr("Open folder"), self)
        self.delete_button = PushButton(tr("Delete retained copy"), self)
        self.forget_button = PushButton(tr("Remove registry reference"), self)
        self.refresh_button = PushButton(tr("Refresh status"), self)
        close_button = PushButton(tr("Close"), self)
        self.open_button.clicked.connect(self._open_selected)
        self.delete_button.clicked.connect(self._delete_selected)
        self.forget_button.clicked.connect(self._forget_selected)
        self.refresh_button.clicked.connect(self.signal_refresh_requested.emit)
        close_button.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addWidget(self.open_button)
        buttons.addWidget(self.delete_button)
        buttons.addWidget(self.forget_button)
        buttons.addWidget(self.refresh_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(TitleLabel(title, self))
        layout.addWidget(self.description)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self.set_records(records)

    def set_records(self, records: tuple[RetainedOriginal, ...]):
        """Refresh visible records after a deletion or retry completes."""
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            status = getattr(record, "status", "valid")
            status_label = {
                "valid": tr("Available"),
                "delete_pending": tr("Deletion pending"),
                "missing": tr("Missing"),
                "unavailable": tr("Unavailable"),
                "identity_changed": tr("Identity changed"),
                "conflict": tr("Conflict"),
                "forget_pending": tr("Reference removal pending"),
            }.get(status, tr("Unknown status"))
            values = (
                record.snapshot_id,
                record.operation.replace("_", " ").title(),
                status_label,
                str(record.original_path),
                str(record.retained_path),
                record.created_at,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(f"<qt>{escape(value)}</qt>")
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, record)
                self.table.setItem(row, column, item)
        self.empty_label.setVisible(not records)
        self.table.setVisible(bool(records))
        self._selection_changed()

    def _selected_record(self) -> RetainedOriginal | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _selection_changed(self):
        record = self._selected_record()
        status = getattr(record, "status", "valid") if record is not None else None
        self.open_button.setEnabled(status in {"valid", "delete_pending"})
        self.delete_button.setEnabled(status in {"valid", "delete_pending"})
        self.forget_button.setEnabled(status not in {None, "valid", "delete_pending"})

    def _open_selected(self):
        record = self._selected_record()
        if record is not None and getattr(record, "status", "valid") in {"valid", "delete_pending"}:
            self.signal_open_requested.emit(record)

    def _delete_selected(self):
        record = self._selected_record()
        if record is not None and getattr(record, "status", "valid") in {"valid", "delete_pending"}:
            self.signal_delete_requested.emit(record)

    def _forget_selected(self):
        record = self._selected_record()
        if record is not None and getattr(record, "status", "valid") not in {
            "valid",
            "delete_pending",
        }:
            self.signal_forget_requested.emit(record)


class ClickablePathLabel(BodyLabel):
    """Show a catalogue path with a subtle hover state and click signal."""

    signal_clicked = Signal()

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setText(text)
        setFont(self, 12)
        self._normal_font = QFont(self.font())
        self._pressed = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event):
        hover_font = QFont(self._normal_font)
        hover_font.setUnderline(True)
        self.setFont(hover_font)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setFont(QFont(self._normal_font))
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        self._pressed = event.button() == Qt.MouseButton.LeftButton
        if self._pressed:
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        clicked = (
            self._pressed
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        )
        self._pressed = False
        if clicked:
            self.signal_clicked.emit()
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class SnapshotCatalogueWidget(SnappyQFrame):
    """
    Main widget for displaying and interacting with the snapshot catalogue.
    Features a table view with searching, sorting, and context actions for snapshots.
    """

    signal_create_requested = Signal()
    signal_import_requested = Signal(bool)
    signal_export_catalogue_requested = Signal()
    signal_open_catalogue_folder_requested = Signal()
    signal_sort_requested = Signal(object, bool)
    signal_edit_requested = Signal(Snapshot)
    signal_install_requested = Signal(Snapshot)
    signal_delete_requested = Signal(Snapshot)
    signal_delete_installed_folders_requested = Signal(Snapshot)
    signal_open_folder_requested = Signal(Snapshot)
    signal_open_assoc_folder_requested = Signal(Snapshot, str)
    signal_duplicate_requested = Signal(Snapshot, object)
    signal_search_internal_content_all = Signal()
    signal_search_internal_content_single = Signal(Snapshot)
    signal_export_request_snapshot = Signal(Snapshot)
    signal_export_request_assoc_folders = Signal(Snapshot)
    signal_manual_backup_requested = Signal(Snapshot, object)
    signal_verify_integrity_requested = Signal(Snapshot)
    signal_review_local_requested = Signal(Snapshot)
    signal_retained_originals_requested = Signal()

    def __init__(self, model: CatalogueModel, parent=None):
        """
        Initialize the catalogue widget.

        :param model: The data model providing snapshot items.
        :param parent: Optional parent widget.
        """
        super().__init__(
            name=tr("Catalogue"),
            parent=parent,
            subtitle=tr("Manage all your snapshots, import new ones, or install them."),
        )

        # The model acts as the single source of truth for the table data
        self.model = model
        self._current_sort_key = SnapshotSortKey.NAME
        self._current_sort_reverse = False

        # Add UI widgets
        self.__setup_label()
        self.__setup_load_warning()
        self.__setup_action_bar()
        self.__setup_table()
        self.__setup_footer()

    def __setup_label(self):
        """
        Setup the main title label of the catalogue view.
        """
        self.install_label_title()

    def __setup_load_warning(self):
        self._unreadable_snapshots: tuple[tuple[Path, str], ...] = ()
        self.load_warning = InfoBar(
            InfoBarIcon.ERROR,
            tr("Catalogue partially loaded"),
            tr("One or more snapshots could not be loaded."),
            isClosable=False,
            duration=-1,
            parent=self,
        )
        self.load_warning.hBoxLayout.setStretchFactor(self.load_warning.textLayout, 1)
        details = PushButton(tr("View details"), self.load_warning)
        details.clicked.connect(self._show_load_details)
        self.load_warning.addWidget(details)
        self.load_warning.hide()
        self.master_layout.addWidget(self.load_warning)

    def set_unreadable_snapshots(self, issues: tuple[tuple[Path, str], ...]):
        self._unreadable_snapshots = issues
        self.load_warning.setVisible(bool(issues))

    def _show_load_details(self):
        UnreadableSnapshotsDialog(self._unreadable_snapshots, self).exec()

    def __setup_action_bar(self):
        """
        Setup the top action bar containing the search input and command buttons.
        """
        self.search_line_edit = SearchLineEdit(self)
        self.search_line_edit.textChanged.connect(self.model.filter)

        self.action_create = Action(
            FluentIcon.ADD,
            tr("Create snapshot"),
            triggered=lambda: self.signal_create_requested.emit(),
        )
        catalogue_options = TransparentDropDownPushButton(
            tr("Catalogue options"), self, FluentIcon.SETTING
        )
        catalogue_options.setMenu(self.__get_catalogue_options_menu())
        catalogue_options.setFixedHeight(34)
        self.action_edit = Action(
            FluentIcon.EDIT,
            tr("Edit"),
            enabled=False,
            triggered=lambda: self.signal_edit_requested.emit(),
        )

        menu_combobox_sort = TransparentDropDownPushButton(tr("Sort"), self, FluentIcon.SCROLL)
        menu_combobox_sort.setMenu(self.__get_sort_menu())
        menu_combobox_sort.setFixedHeight(34)

        self.column_menu_button = TransparentDropDownPushButton(
            tr("View columns"), self, FluentIcon.VIEW
        )
        self.column_menu = self.__get_column_menu()
        self.column_menu_button.setMenu(self.column_menu)
        self.column_menu.aboutToShow.connect(self._refresh_column_menu)
        self.column_menu_button.setFixedHeight(34)

        left_command_bar = CommandBar()
        left_command_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        left_command_bar.addAction(self.action_create)
        left_command_bar.addWidget(catalogue_options)
        left_command_bar.addWidget(menu_combobox_sort)
        left_command_bar.addWidget(self.column_menu_button)
        left_command_bar.setMinimumWidth(left_command_bar.suitableWidth())

        lay = QHBoxLayout()
        lay.addWidget(left_command_bar)
        lay.addStretch(1)
        lay.addWidget(self.search_line_edit)

        container = QWidget()
        container.setLayout(lay)

        self.master_layout.addWidget(container)

    def __get_catalogue_options_menu(self) -> RoundMenu:
        menu = RoundMenu(parent=self)
        import_menu = RoundMenu(tr("Import"), menu)
        import_menu.setIcon(FluentIcon.DOWNLOAD)
        self.action_import_snapshot = Action(
            tr("Import snapshot"), triggered=lambda: self.signal_import_requested.emit(True)
        )
        self.action_import_catalogue = Action(
            tr("Import catalogue"), triggered=lambda: self.signal_import_requested.emit(False)
        )
        import_menu.addActions([self.action_import_snapshot, self.action_import_catalogue])

        export_menu = RoundMenu(tr("Export"), menu)
        export_menu.setIcon(FluentIcon.IMAGE_EXPORT)
        export_menu.addAction(
            Action(
                tr("Export catalogue"),
                triggered=lambda checked=False: self.signal_export_catalogue_requested.emit(),
            )
        )

        menu.addMenu(import_menu)
        menu.addMenu(export_menu)
        menu.addAction(
            Action(
                FluentIcon.FOLDER,
                tr("Retained original copies"),
                triggered=lambda checked=False: self.signal_retained_originals_requested.emit(),
            )
        )
        menu.addAction(
            Action(
                FluentIcon.FOLDER,
                tr("Open Folder"),
                triggered=lambda checked=False: self.signal_open_catalogue_folder_requested.emit(),
            )
        )
        return menu

    def __get_sort_menu(self, pos=None):
        """
        Create and return the dropdown menu for sorting options.

        :param pos: Optional screen position to display the menu immediately.
        :return: A RoundMenu containing the sort actions.
        """
        menu = CheckableMenu(parent=self, indicatorType=MenuIndicatorType.RADIO)

        action_order_asc = Action(
            FluentIcon.UP,
            tr("Ascending"),
            checkable=True,
            checked=True,
            triggered=lambda: self._on_sort_direction_changed(False),
        )
        action_order_desc = Action(
            FluentIcon.DOWN,
            tr("Descending"),
            checkable=True,
            triggered=lambda: self._on_sort_direction_changed(True),
        )

        action_order_group = QActionGroup(self)
        action_order_group.addAction(action_order_asc)
        action_order_group.addAction(action_order_desc)

        menu.addActions([action_order_asc, action_order_desc])
        menu.addSeparator()

        action_sort_name = Action(
            FluentIcon.QUICK_NOTE,
            tr("Name"),
            checkable=True,
            checked=True,
            triggered=lambda: self._on_sort_type_changed(SnapshotSortKey.NAME),
        )
        action_sort_author = Action(
            FluentIcon.PEOPLE,
            tr("Author"),
            checkable=True,
            triggered=lambda: self._on_sort_type_changed(SnapshotSortKey.AUTHOR),
        )
        action_sort_date_create = Action(
            FluentIcon.CALENDAR,
            tr("Creation date"),
            checkable=True,
            triggered=lambda: self._on_sort_type_changed(SnapshotSortKey.DATE_CREATED),
        )
        action_sort_date_modify = Action(
            FluentIcon.EDIT,
            tr("Modification date"),
            checkable=True,
            triggered=lambda: self._on_sort_type_changed(SnapshotSortKey.DATE_MODIFIED),
        )
        action_sort_date_dim_mb_assoc = Action(
            FluentIcon.FOLDER,
            tr("Size"),
            checkable=True,
            triggered=lambda: self._on_sort_type_changed(SnapshotSortKey.ASSOC_DIR_MB_SIZE),
        )

        action_sort_group = QActionGroup(self)
        action_sort_group.addAction(action_sort_name)
        action_sort_group.addAction(action_sort_author)
        action_sort_group.addAction(action_sort_date_create)
        action_sort_group.addAction(action_sort_date_modify)
        action_sort_group.addAction(action_sort_date_dim_mb_assoc)

        menu.addActions(
            [
                action_sort_name,
                action_sort_author,
                action_sort_date_create,
                action_sort_date_modify,
                action_sort_date_dim_mb_assoc,
            ]
        )

        if pos is not None:
            menu.exec(pos, ani=True)

        return menu

    def __get_column_menu(self):
        """Create a checkable menu for showing or hiding catalogue columns."""
        menu = CheckableMenu(parent=self, indicatorType=MenuIndicatorType.CHECK)
        self.__populate_column_menu(menu)
        return menu

    def __populate_column_menu(self, menu):
        menu.clear()
        table_model = self.model.table_model
        get_column_keys = getattr(table_model, "column_keys", None)
        if get_column_keys is None:
            return

        column_keys = get_column_keys()
        labels = [
            str(table_model.headerData(index, Qt.Orientation.Horizontal))
            for index in range(len(column_keys))
        ]
        duplicate_labels = {label for label in labels if labels.count(label) > 1}
        hidden_columns = set(app_settings.get(AppSettings.catalogue_hidden_columns) or [])
        base_columns = [
            (index, key) for index, key in enumerate(column_keys) if not key.startswith("custom:")
        ]
        custom_columns = [
            (index, key) for index, key in enumerate(column_keys) if key.startswith("custom:")
        ]

        def add_column_action(index: int, column_key: str):
            label = labels[index]
            if column_key.startswith("custom:") and label in duplicate_labels:
                label = tr("Custom data: {name}", name=label)

            is_name = column_key == "name"
            action = Action(label, menu, checkable=True)
            action.setData(column_key)
            action.setChecked(is_name or column_key not in hidden_columns)
            action.setEnabled(not is_name)
            action.triggered.connect(
                lambda checked, key=column_key: self._on_column_visibility_changed(key, checked)
            )
            menu.addAction(action)

        for index, column_key in base_columns:
            add_column_action(index, column_key)

        if custom_columns:
            menu.addSeparator()
            for index, column_key in custom_columns:
                add_column_action(index, column_key)

    def _refresh_column_menu(self):
        update_headers = getattr(self.model.table_model, "update_headers", None)
        if update_headers is not None:
            update_headers()
        self._apply_column_order()
        self.__populate_column_menu(self.column_menu)
        self._apply_column_visibility()
        self._fit_columns()

    def _apply_column_visibility(self):
        get_column_keys = getattr(self.model.table_model, "column_keys", None)
        if get_column_keys is None:
            return

        hidden_columns = app_settings.get(AppSettings.catalogue_hidden_columns) or []
        apply_column_visibility(
            self.table,
            get_column_keys(),
            hidden_columns,
            always_visible=("name",),
        )

    def _apply_column_order(self):
        get_column_keys = getattr(self.model.table_model, "column_keys", None)
        if get_column_keys is None:
            return

        column_keys = tuple(get_column_keys())
        saved_order = app_settings.get(AppSettings.catalogue_column_order) or []
        restore_column_order(self.table, column_keys, saved_order)

    def _on_column_sections_moved(
        self, _logical_index: int, _old_visual_index: int, _new_visual_index: int
    ):
        get_column_keys = getattr(self.model.table_model, "column_keys", None)
        if get_column_keys is None:
            return
        visual_order = current_column_order(self.table, get_column_keys())
        app_settings.set(AppSettings.catalogue_column_order, list(visual_order))

    def _on_column_visibility_changed(self, column_key: str, visible: bool):
        if column_key == "name":
            self._apply_column_visibility()
            return

        hidden_columns = set(app_settings.get(AppSettings.catalogue_hidden_columns) or [])
        if visible:
            hidden_columns.discard(column_key)
        else:
            hidden_columns.add(column_key)
        app_settings.set(AppSettings.catalogue_hidden_columns, sorted(hidden_columns))

        self._apply_column_visibility()
        self._fit_columns()

    def _on_sort_type_changed(self, sort_key: SnapshotSortKey):
        """
        Handle a change in the selected sorting criterion.

        :param sort_key: The new key to sort by.
        """
        self._current_sort_key = sort_key
        self.signal_sort_requested.emit(self._current_sort_key, self._current_sort_reverse)

    def _on_sort_direction_changed(self, reverse: bool):
        """
        Handle a change in the sorting direction.

        :param reverse: True for descending, False for ascending.
        """
        self._current_sort_reverse = reverse
        self.signal_sort_requested.emit(self._current_sort_key, self._current_sort_reverse)

    def __setup_table(self):
        """
        Configure the main table view for displaying snapshots.
        Sets up styling, selection behavior, and connects context menu signals.
        """
        self.table = SnappyTableView(self)
        self.table.setModel(self.model.table_model)
        self._apply_column_visibility()

        header = self.table.horizontalHeader()
        self._apply_column_order()
        header.sectionMoved.connect(self._on_column_sections_moved)

        self.table.doubleClicked.connect(self._on_table_item_double_clicked)
        self.table.selectionModel().selectionChanged.connect(self._on_item_selection_changed)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)

        self._fit_columns()

        self.master_layout.addWidget(self.table)

    def __setup_footer(self, count: int = 0, size: str = "0"):
        """
        Setup the footer displaying the catalogue path and storage statistics.

        :param count: Total number of snapshots.
        :param size: Formatted total size string.
        """
        lay = QHBoxLayout()
        self.footer_path_label = ClickablePathLabel(
            app_settings.get(AppSettings.catalogue_path), self
        )
        self.footer_path_label.signal_clicked.connect(
            lambda: self.signal_open_catalogue_folder_requested.emit()
        )
        self.footer_path_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.footer_stats_label = BodyLabel(
            tr("Total configurations: {count} ({size})", count=count, size=size), self
        )
        setFont(self.footer_stats_label, 12)
        self.footer_stats_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        lay.addWidget(self.footer_path_label)
        lay.addStretch(1)
        lay.addWidget(self.footer_stats_label)

        lay.setContentsMargins(QMargins(5, 0, 5, 0))

        container = QWidget(self)
        container.setLayout(lay)
        self.master_layout.addWidget(container)

    def _get_export_context_menu(self, snapshot: Snapshot) -> RoundMenu:
        """
        Create the submenu for export actions.

        :param snapshot: The snapshot to export.
        :return: A RoundMenu containing export options.
        """
        submenu = RoundMenu(tr("Export"), self)
        submenu.setIcon(FluentIcon.DOWNLOAD)
        submenu.addActions(
            [
                Action(
                    FluentIcon.DICTIONARY,
                    tr("Snapshot (.zip)"),
                    triggered=lambda: self.signal_export_request_snapshot.emit(snapshot),
                ),
                Action(
                    FluentIcon.FOLDER,
                    tr("Associated folders (.zip)"),
                    triggered=lambda: self.signal_export_request_assoc_folders.emit(snapshot),
                ),
            ]
        )
        return submenu

    def _duplicate_menu(self, snapshot: Snapshot) -> RoundMenu:
        menu = RoundMenu(tr("Duplicate"), self)
        menu.setIcon(FluentIcon.DICTIONARY_ADD)
        for icon, label, mode in (
            (FluentIcon.COPY, tr("With captured snapshot folders"), DuplicateMode.CAPTURED),
            (FluentIcon.FOLDER, tr("With current local folders"), DuplicateMode.LOCAL),
            (
                FluentIcon.EDIT,
                tr("With current local folders (manual)"),
                DuplicateMode.LOCAL_MANUAL,
            ),
        ):
            action = Action(icon, label)
            action.triggered.connect(
                lambda checked=False, selected=mode: self.signal_duplicate_requested.emit(
                    snapshot, selected
                )
            )
            menu.addAction(action)
        return menu

    def _get_backup_context_menu(self, snapshot: Snapshot) -> RoundMenu:
        """Create the submenu for manual snapshot backups."""
        submenu = RoundMenu(tr("Backup"), self)
        submenu.setIcon(FluentIcon.SAVE)
        submenu.addActions(
            [
                Action(
                    FluentIcon.FOLDER,
                    tr("Associated Directories"),
                    triggered=lambda: self.signal_manual_backup_requested.emit(
                        snapshot, BackupType.ASSOCIATED_DIRECTORIES
                    ),
                ),
                Action(
                    FluentIcon.SAVE,
                    tr("Snapshot Directory"),
                    triggered=lambda: self.signal_manual_backup_requested.emit(
                        snapshot, BackupType.SNAPSHOT_DIRECTORY
                    ),
                ),
            ]
        )
        return submenu

    def _get_delete_context_menu(self, snapshot: Snapshot) -> RoundMenu:
        """
        Create the submenu for deletion actions.

        :param snapshot: The snapshot to delete.
        :return: A RoundMenu containing delete options.
        """
        submenu = RoundMenu(tr("Delete"), self)
        submenu.setIcon(FluentIcon.DELETE)
        submenu.addActions(
            [
                Action(
                    FluentIcon.DELETE,
                    tr("Installed folders"),
                    triggered=lambda: self.signal_delete_installed_folders_requested.emit(snapshot),
                ),
                Action(
                    FluentIcon.DELETE,
                    tr("Entire snapshot"),
                    triggered=lambda: self.signal_delete_requested.emit(snapshot),
                ),
            ]
        )
        return submenu

    def _get_open_context_menu(self, snapshot: Snapshot) -> RoundMenu:
        """
        Create the submenu for 'Open' actions (e.g. open in file explorer).

        :param snapshot: The target snapshot.
        :return: A RoundMenu containing open folder options.
        """
        submenu = RoundMenu(tr("Open"), self)
        submenu.setIcon(FluentIcon.VIEW)
        submenu.addActions(
            [
                Action(
                    FluentIcon.FOLDER,
                    tr("Snapshot folder"),
                    triggered=lambda: self.signal_open_folder_requested.emit(snapshot),
                ),
            ]
        )
        for assoc in snapshot.directories:
            submenu.addAction(
                Action(
                    FluentIcon.FOLDER,
                    tr("Associated local folder: {name}", name=Path(assoc.original_path).name),
                    triggered=lambda checked=False, item=assoc: (
                        self.signal_open_assoc_folder_requested.emit(snapshot, item.folder_id)
                    ),
                )
            )
        return submenu

    def _add_copy_action(self, menu: RoundMenu, label: str, value: str):
        """Add an action that copies one snapshot value and confirms the copy."""
        action = Action(
            FluentIcon.COPY,
            label,
            triggered=lambda checked=False, item=label, text=value: self._copy_to_clipboard(
                item, text
            ),
        )
        menu.addAction(action)

    def _copy_to_clipboard(self, label: str, value: str):
        QApplication.clipboard().setText(value)
        InfoBar.success(
            title=tr("Copied"),
            content=tr("{item} copied to clipboard", item=label),
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=5000,
            parent=self,
        )

    def _get_copy_context_menu(self, snapshot: Snapshot) -> RoundMenu:
        """Create a submenu with useful snapshot metadata and folder paths."""
        submenu = RoundMenu(tr("Copy"), self)
        submenu.setIcon(FluentIcon.COPY)

        values = [
            (tr("Snapshot ID"), snapshot.id),
            (tr("Name"), snapshot.name),
            (tr("Description"), snapshot.desc),
            (tr("Author"), snapshot.author),
            (tr("Creation date"), snapshot.date_created),
            (tr("Modification date"), snapshot.date_modified),
            (tr("Last installation in catalogue"), snapshot.date_last_used),
            (tr("Tags"), ", ".join(str(tag) for tag in (snapshot.tags or []))),
        ]
        if snapshot.folder_name:
            catalogue_path = Path(app_settings.get(AppSettings.catalogue_path))
            values.append((tr("Snapshot path"), catalogue_path / snapshot.folder_name))

        for label, value in values:
            if value is not None and value != "":
                self._add_copy_action(submenu, label, str(value))

        custom_data = snapshot.data or {}
        if custom_data:
            custom_data_menu = RoundMenu(tr("Custom data"), self)
            custom_data_menu.setIcon(FluentIcon.DICTIONARY)
            for key, value in custom_data.items():
                if value is not None and value != "":
                    self._add_copy_action(custom_data_menu, str(key), str(value))
            if custom_data_menu.actions():
                submenu.addMenu(custom_data_menu)

        if snapshot.directories:
            folders_menu = RoundMenu(tr("Associated folders"), self)
            folders_menu.setIcon(FluentIcon.FOLDER)
            for association in snapshot.directories:
                folder_path = str(association.original_path)
                self._add_copy_action(folders_menu, folder_path, folder_path)
            submenu.addMenu(folders_menu)

        return submenu

    def _show_context_menu(self, pos):
        """
        Build and display the context menu for a selected row in the table.

        :param pos: The position where the menu was requested.
        """
        index = self.table.indexAt(pos)
        if not index.isValid():
            return

        config = self.model.get_snapshot_at(index.row())
        if not config:
            return

        menu = RoundMenu()
        menu.addAction(
            Action(
                FluentIcon.DOWN,
                tr("Install"),
                triggered=lambda: self.signal_install_requested.emit(config),
            )
        )
        menu.addAction(
            Action(
                FluentIcon.EDIT,
                tr("Edit"),
                triggered=lambda: self.signal_edit_requested.emit(config),
            )
        )
        menu.addAction(
            Action(
                FluentIcon.SEARCH,
                tr("Search content"),
                triggered=lambda: self.signal_search_internal_content_single.emit(config),
            )
        )
        menu.addAction(
            Action(
                FluentIcon.UP,
                tr("Update / Compare"),
                triggered=lambda: self.signal_review_local_requested.emit(config),
            )
        )
        menu.addAction(
            Action(
                FluentIcon.SYNC,
                tr("Verify integrity"),
                triggered=lambda: self.signal_verify_integrity_requested.emit(config),
            )
        )
        menu.addSeparator()
        menu.addMenu(self._get_copy_context_menu(config))
        menu.addMenu(self._duplicate_menu(config))
        menu.addMenu(self._get_backup_context_menu(config))
        menu.addMenu(self._get_open_context_menu(config))
        menu.addMenu(self._get_export_context_menu(config))
        menu.addMenu(self._get_delete_context_menu(config))
        menu.view.setMinimumWidth(menu.view.width() + 24)
        menu.adjustSize()
        global_pos = self.table.viewport().mapToGlobal(pos)
        menu.exec(global_pos)

    def _on_table_item_double_clicked(self, index: QModelIndex):
        """
        Handle a double-click on a table row by opening the snapshot's folder.

        :param index: The model index of the clicked item.
        """
        config = self.model.get_snapshot_at(index.row())
        if config:
            self.signal_open_folder_requested.emit(config)

    def _on_item_selection_changed(self):
        """
        Update the UI state based on table selection changes (e.g. enabling the Edit button).
        """
        index = self.table.currentIndex()
        self.action_edit.setEnabled(
            index.isValid() and self.model.get_snapshot_at(index.row()) is not None
        )

    def _fit_columns(self):
        cols = self.model.table_model.columnCount()
        custom_count = max(0, cols - 11)
        self.table.set_column_weights(
            [
                0.20,
                0.25,
                *([0.10] * custom_count),
                0.10,
                0.18,
                0.14,
                0.14,
                0.14,
                0.12,
                0.17,
                0.10,
                0.12,
            ]
        )

    def sort(self, method: SnapshotSortKey, reverse: bool = False):
        """
        Programmatically sort the table and clear the search filter.

        :param method: The sorting key.
        :param reverse: True for descending order.
        """
        self.search_line_edit.clear()
        self.model.sort(method, reverse)

    def reload_data(self):
        """
        Refresh the footer statistics and adjust UI layout after data reloading.
        """
        self.footer_stats_label.setText(
            tr(
                "Total configurations: {count} ({size})",
                count=self.model.count(),
                size=self.model.get_mb_size(),
            )
        )

        # Aggiorna il path se necessario e le intestazioni della tabella
        new_path = app_settings.get(AppSettings.catalogue_path)
        if self.footer_path_label.text() != new_path:
            self.footer_path_label.setText(new_path)

        self._refresh_column_menu()
