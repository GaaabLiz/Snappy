from pylizlib.core.os.snap import QueryType, SearchTarget
from PySide6.QtCore import QAbstractItemModel, QModelIndex, QPoint, Qt, Signal
from PySide6.QtGui import QActionGroup, QPalette
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    CheckableMenu,
    CommandBar,
    FluentIcon,
    FluentStyleSheet,
    LineEdit,
    PushButton,
    RoundMenu,
    SubtitleLabel,
    TransparentDropDownPushButton,
    TransparentToolButton,
    TreeView,
    qconfig,
)

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.model.search_results import RESULT_FILE_PATH_ROLE, SearchResultsTreeModel
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.table import SnappyTableView


class CatalogueSearcherView(SnappyQFrame):
    """Search controls and the local history of search runs."""

    signal_search_run_opened = Signal(int)
    signal_search_run_delete_requested = Signal(object)
    signal_search_parameters_requested = Signal(object)
    signal_snapshot_filter_changed = Signal(object)

    def __init__(self, parent=None):
        """
        Initializes the CatalogueSearcherView.

        Args:
            parent (QWidget, optional): The parent widget. Defaults to None.
        """
        super().__init__(
            name=tr("Search"),
            parent=parent,
            subtitle=tr("Search through the content and files of your snapshots."),
        )

        self.install_label_title()

        content_widget = QWidget(self)
        self.master_layout.addWidget(content_widget)

        # Main layout
        self.main_layout = QVBoxLayout(content_widget)
        self.main_layout.setContentsMargins(10, 10, 10, 10)
        self.main_layout.setSpacing(10)

        # CommandBar
        self.command_bar = CommandBar(self)
        self.action_start = Action(FluentIcon.SEARCH, tr("Start"), self)
        self.action_stop = Action(FluentIcon.POWER_BUTTON, tr("Stop"), self, enabled=False)

        self.target_button = TransparentDropDownPushButton(tr("Target"), self, FluentIcon.TILES)
        self.target_button.setMenu(self.__create_target_menu())

        self.query_type_button = TransparentDropDownPushButton(
            tr("Search type"), self, FluentIcon.FONT
        )
        self.query_type_button.setMenu(self.__create_query_type_menu())
        self.search_options_menu = CheckableMenu(parent=self)
        self.action_case_sensitive = Action(tr("Case sensitive"), self, checkable=True)
        self.action_case_sensitive.setChecked(True)
        self.action_match_whole_word = Action(tr("Match whole word"), self, checkable=True)
        self.search_options_menu.addAction(self.action_case_sensitive)
        self.search_options_menu.addAction(self.action_match_whole_word)
        self.search_options_button = TransparentToolButton(FluentIcon.SETTING, self)
        self.search_options_button.setAccessibleName(tr("Search settings"))
        self.search_options_button.setToolTip(tr("Search settings"))
        self.search_options_button.clicked.connect(self._show_search_options_menu)

        self.extensions_button = TransparentDropDownPushButton(
            tr("Extensions"), self, FluentIcon.FILTER
        )
        self.extensions_button.setMenu(self.__create_extensions_menu())
        AppSettings.search_extensions.valueChanged.connect(self._on_search_extensions_changed)

        self.snapshot_button = TransparentDropDownPushButton(
            tr("Snapshot"), self, FluentIcon.FOLDER
        )
        self.snapshot_menu = CheckableMenu(parent=self)
        self._snapshot_actions = {}
        self._snapshot_action_order = []
        self.action_all_snapshots = Action(tr("All Snapshots"), self.snapshot_menu, checkable=True)
        self.action_all_snapshots.triggered.connect(self._on_all_snapshots_triggered)
        self.snapshot_menu.addAction(self.action_all_snapshots)
        self.snapshot_menu.addSeparator()
        self.snapshot_button.setMenu(self.snapshot_menu)

        self.command_bar.addAction(self.action_start)
        self.command_bar.addAction(self.action_stop)
        self.command_bar.addSeparator()
        self.command_bar.addWidget(self.target_button)
        self.command_bar.addWidget(self.query_type_button)
        self.command_bar.addWidget(self.extensions_button)
        self.command_bar.addWidget(self.snapshot_button)

        # Search bar
        self.search_widget = QWidget(self)
        self.search_layout = QHBoxLayout(self.search_widget)
        self.search_layout.setContentsMargins(0, 0, 0, 0)
        self.search_bar = LineEdit(self)
        self.search_bar.setPlaceholderText(tr("Enter the text to search..."))
        self.search_layout.addWidget(self.search_bar, 1)
        self.search_layout.addWidget(self.search_options_button, 0, Qt.AlignmentFlag.AlignRight)

        self.results_table = SnappyTableView(
            self, column_weights=(0.17, 0.26, 0.24, 0.11, 0.11, 0.11)
        )
        self.results_table.doubleClicked.connect(
            lambda index: self.signal_search_run_opened.emit(index.row())
        )
        self.results_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.results_table.customContextMenuRequested.connect(self._show_search_run_context_menu)
        self.main_layout.addWidget(self.command_bar)
        self.main_layout.addWidget(self.search_widget)
        self.main_layout.addWidget(self.results_table, 1)
        self.search_bar.returnPressed.connect(self.action_start.trigger)

        # Apply Fluent Design stylesheet
        FluentStyleSheet.DIALOG.apply(content_widget)

        # Set initial placeholder
        self._update_search_bar_placeholder()

    def _show_search_options_menu(self) -> None:
        """Show search settings below the icon without a native menu-arrow overlay."""
        self.search_options_menu.adjustSize()
        menu_width = self.search_options_menu.sizeHint().width()
        position = self.search_options_button.mapToGlobal(
            QPoint(
                self.search_options_button.width() - menu_width,
                self.search_options_button.height(),
            )
        )
        self.search_options_menu.exec(position)

    def __create_extensions_menu(self):
        """Create the checkable menu from the configured file extensions."""
        self._extension_menu = CheckableMenu(parent=self)
        self.action_ext_any = Action(tr("Any extension"), self, checkable=True)
        self.action_ext_any.triggered.connect(self._on_any_extension_triggered)
        self._extension_actions: dict[str, Action] = {}
        self._extension_action_group = None
        self._extension_options_initialized = False
        self._update_extension_options(app_settings.get(AppSettings.search_extensions))
        return self._extension_menu

    def _on_search_extensions_changed(self, *_):
        """Rebuild the extension menu when Settings changes the available options."""
        self._update_extension_options(app_settings.get(AppSettings.search_extensions))

    def _update_extension_options(self, extensions: list[str]):
        """Rebuild the menu while retaining valid selections and selecting new options."""
        options = list(
            dict.fromkeys(extension.strip() for extension in extensions if extension.strip())
        )
        initialized = self._extension_options_initialized
        previous_any = self.action_ext_any.isChecked() if initialized else False
        previous_selected = set(self.get_selected_extensions()) if initialized else set()
        added_options = set(options).difference(self._extension_actions)

        self._extension_menu.clear()
        for action in self._extension_actions.values():
            action.deleteLater()
        if self._extension_action_group is not None:
            self._extension_action_group.deleteLater()

        self._extension_action_group = QActionGroup(self)
        self._extension_action_group.setExclusive(False)
        self._extension_action_group.addAction(self.action_ext_any)
        self._extension_menu.addAction(self.action_ext_any)
        self._extension_menu.addSeparator()
        self._extension_actions = {}
        for extension in options:
            action = Action(extension, self, checkable=True)
            self._extension_action_group.addAction(action)
            action.triggered.connect(self._on_specific_extension_triggered)
            self._extension_menu.addAction(action)
            self._extension_actions[extension] = action

        if not initialized:
            selected = set(options)
            self.action_ext_any.setChecked(not selected)
            self.action_ext_any.setEnabled(True)
        elif previous_any:
            selected = set()
            self.action_ext_any.setChecked(True)
            self.action_ext_any.setEnabled(True)
        else:
            selected = (previous_selected & set(options)) | added_options
            any_selected = not selected
            self.action_ext_any.setChecked(any_selected)
            self.action_ext_any.setEnabled(True)

        for extension, action in self._extension_actions.items():
            action.setChecked(extension in selected)
        self._extension_options_initialized = True

    def _on_any_extension_triggered(self, checked: bool) -> None:
        for action in self._extension_actions.values():
            action.setChecked(not checked)
        self.action_ext_any.setEnabled(True)

    def _on_specific_extension_triggered(self, _checked: bool) -> None:
        if any(action.isChecked() for action in self._extension_actions.values()):
            self.action_ext_any.setChecked(False)
            self.action_ext_any.setEnabled(True)
        else:
            self.action_ext_any.setChecked(True)
            self.action_ext_any.setEnabled(True)

    def __create_target_menu(self):
        """
        Creates the checkable menu for selecting the search target.

        Returns:
            CheckableMenu: The configured menu for the target button.
        """
        menu = CheckableMenu(parent=self)
        action_group = QActionGroup(self)
        action_group.setExclusive(True)

        self.action_target_map = {}
        target_names = {
            SearchTarget.FILE_NAME: tr("File name"),
            SearchTarget.FILE_NAME_OR_PATH: tr("File name or relative path"),
            SearchTarget.FILE_CONTENT: tr("File content"),
        }
        for target in SearchTarget:
            action = Action(
                target_names.get(target, target.name.replace("_", " ").title()),
                self,
                checkable=True,
            )
            action.setData(target)
            action.triggered.connect(self._update_search_bar_placeholder)
            self.action_target_map[target] = action
            action_group.addAction(action)
            menu.addAction(action)

        # Set default
        self.action_target_map[SearchTarget.FILE_CONTENT].setChecked(True)
        menu.view.adjustSize()
        menu.view.setMinimumWidth(max(menu.view.width(), menu.view.sizeHint().width()) + 24)
        menu.adjustSize()
        return menu

    def __create_query_type_menu(self):
        """
        Creates the checkable menu for selecting the query type.

        Returns:
            CheckableMenu: The configured menu for the query type button.
        """
        menu = CheckableMenu(parent=self)
        action_group = QActionGroup(self)
        action_group.setExclusive(True)

        self.action_query_type_map = {}
        query_type_names = {
            QueryType.TEXT: tr("Text"),
            QueryType.REGEX: tr("Regex"),
        }
        for query_type in QueryType:
            action = Action(
                query_type_names.get(query_type, query_type.name.title()), self, checkable=True
            )
            action.setData(query_type)
            action.triggered.connect(self._update_search_bar_placeholder)
            self.action_query_type_map[query_type] = action
            action_group.addAction(action)
            menu.addAction(action)

        # Set default
        self.action_query_type_map[QueryType.TEXT].setChecked(True)
        return menu

    def _update_search_bar_placeholder(self):
        """Updates the search bar's placeholder text based on the selected search options."""
        target = self.get_selected_search_target()
        query_type = self.get_selected_query_type()
        self._update_search_settings_state()

        if target == SearchTarget.FILE_CONTENT and query_type == QueryType.TEXT:
            self.search_bar.setPlaceholderText(tr("Search the content of a file"))
        elif target == SearchTarget.FILE_CONTENT and query_type == QueryType.REGEX:
            self.search_bar.setPlaceholderText(tr("Search the content of a file using a regex"))
        elif target == SearchTarget.FILE_NAME and query_type == QueryType.TEXT:
            self.search_bar.setPlaceholderText(tr("Search the name of a file"))
        elif target == SearchTarget.FILE_NAME and query_type == QueryType.REGEX:
            self.search_bar.setPlaceholderText(tr("Search the name of a file using a regex"))
        elif target == SearchTarget.FILE_NAME_OR_PATH and query_type == QueryType.TEXT:
            self.search_bar.setPlaceholderText(tr("Search the file name or its relative path"))
        elif target == SearchTarget.FILE_NAME_OR_PATH and query_type == QueryType.REGEX:
            self.search_bar.setPlaceholderText(
                tr("Search the file name or its relative path using a regex")
            )

    def get_selected_extensions(self) -> list[str]:
        """
        Retrieves the list of currently selected file extensions.

        Returns:
            list[str]: A list of selected extension strings (e.g., ['.txt', '.log']).
        """
        if self.action_ext_any.isChecked():
            return []

        return [
            extension for extension, action in self._extension_actions.items() if action.isChecked()
        ]

    def get_selected_query_type(self) -> QueryType:
        """
        Retrieves the currently selected query type.

        Returns:
            QueryType: The selected QueryType enum member.
        """
        for query_type, action in self.action_query_type_map.items():
            if action.isChecked():
                return query_type
        return QueryType.TEXT  # Default fallback

    def _update_search_settings_state(self) -> None:
        """Enable literal-search options only when the query type is text."""
        is_text_query = self.get_selected_query_type() == QueryType.TEXT
        self.action_case_sensitive.setEnabled(is_text_query)
        self.action_match_whole_word.setEnabled(is_text_query)

    def get_ignore_case(self) -> bool:
        """Return whether the current literal text query ignores letter case."""
        return (
            self.get_selected_query_type() == QueryType.TEXT
            and not self.action_case_sensitive.isChecked()
        )

    def get_match_whole_word(self) -> bool:
        """Return whether literal text searches require word boundaries."""
        return (
            self.get_selected_query_type() == QueryType.TEXT
            and self.action_match_whole_word.isChecked()
        )

    def get_selected_search_target(self) -> SearchTarget:
        """
        Retrieves the currently selected search target.

        Returns:
            SearchTarget: The selected SearchTarget enum member.
        """
        for target, action in self.action_target_map.items():
            if action.isChecked():
                return target
        return SearchTarget.FILE_CONTENT  # Default fallback

    def set_search_parameters(
        self,
        query: str,
        query_type: QueryType,
        search_target: SearchTarget,
        extensions: list[str],
        ignore_case: bool = False,
        match_whole_word: bool = False,
    ) -> None:
        """Restore the text, target, query mode, extension filters and text-match options.

        The saved values are applied to the corresponding search controls.
        """
        self.search_bar.setText(query)
        for value, action in self.action_query_type_map.items():
            action.setChecked(value == query_type)
        for value, action in self.action_target_map.items():
            action.setChecked(value == search_target)
        self.action_case_sensitive.setChecked(
            not ignore_case if query_type == QueryType.TEXT else True
        )
        self.action_match_whole_word.setChecked(
            match_whole_word and query_type == QueryType.TEXT
        )

        selected_extensions = set(extensions).intersection(self._extension_actions)
        for extension, action in self._extension_actions.items():
            action.setChecked(extension in selected_extensions)
        self.action_ext_any.setChecked(not selected_extensions)
        self.action_ext_any.setEnabled(True)
        self._update_search_bar_placeholder()

    def set_operation_status(self, active: bool):
        """Sets the UI state based on whether a search operation is active."""
        is_enabled = not active
        self.search_bar.setEnabled(is_enabled)
        for button in (
            self.extensions_button,
            self.target_button,
            self.query_type_button,
            self.snapshot_button,
            self.search_options_button,
        ):
            button.setEnabled(is_enabled)
            menu = button.menu()
            if menu:
                menu.setEnabled(is_enabled)
        self._update_search_settings_state()

    def setModel(self, model: QAbstractItemModel):
        """
        Sets the model for the results table.

        Args:
            model (QAbstractItemModel): The table model to set.
        """
        self.results_table.setModel(model)
        self.results_table.fit_columns()

    def update_snapshot_menu(self, snapshots, selected_snapshot_ids: set[str] | None = None):
        """
        Updates the snapshot dropdown menu with the available snapshots.
        It rebuilds the menu if the available snapshots have changed, and updates
        the checked state of each snapshot action according to selected_snapshot_ids.

        Args:
            snapshots (list): A list of available snapshot objects.
            selected_snapshot_ids (set[str] | None): IDs to mark checked, or None for the entire
            catalogue.
        """

        snapshot_names = {snapshot.id: snapshot.name for snapshot in snapshots}

        snapshot_ids = [snapshot.id for snapshot in snapshots]
        current_snapshot_ids = set(self._snapshot_actions)
        new_snapshot_ids = set(snapshot_ids)

        for snap_id in current_snapshot_ids - new_snapshot_ids:
            action = self._snapshot_actions.pop(snap_id)
            self.snapshot_menu.removeAction(action)
            action.setParent(None)
            action.deleteLater()

        for snapshot in snapshots:
            action = self._snapshot_actions.get(snapshot.id)
            if action is None:
                action = Action(snapshot.name, self.snapshot_menu, checkable=True)
                action.triggered.connect(
                    lambda checked=False, snap_id=snapshot.id: self._on_single_snapshot_triggered(
                        snap_id
                    )
                )
                self._snapshot_actions[snapshot.id] = action

            action.setText(snapshot.name)

        if self._snapshot_action_order != snapshot_ids:
            for snap_id in snapshot_ids:
                action = self._snapshot_actions[snap_id]
                self.snapshot_menu.removeAction(action)
                self.snapshot_menu.addAction(action)
            self._snapshot_action_order = snapshot_ids

        # Update checked states silently
        self.action_all_snapshots.blockSignals(True)
        self.action_all_snapshots.setChecked(selected_snapshot_ids is None)
        self.action_all_snapshots.blockSignals(False)

        for snap_id, action in self._snapshot_actions.items():
            action.blockSignals(True)
            action.setText(snapshot_names[snap_id])
            action.setChecked(
                selected_snapshot_ids is not None and snap_id in selected_snapshot_ids
            )
            action.blockSignals(False)

    def _on_all_snapshots_triggered(self):
        """
        Handles the event when the 'All Snapshots' option is toggled.
        Unchecks all individual snapshot options and emits a signal with an empty list
        to indicate that all snapshots should be searched.
        """
        # If "All" is clicked, uncheck all individual and emit None/empty
        for action in self._snapshot_actions.values():
            action.setChecked(False)
        self.action_all_snapshots.setChecked(True)
        self.signal_snapshot_filter_changed.emit([])

    def _on_single_snapshot_triggered(self, toggled_id: str):
        """
        Handles the event when a single snapshot option is toggled.
        Gathers all currently checked individual snapshots and emits them.
        Updates the 'All Snapshots' option state accordingly.

        Args:
            toggled_id (str): The ID of the snapshot that was toggled.
        """
        # Gather all checked individual snapshots
        selected_ids = []
        for snap_id, action in self._snapshot_actions.items():
            if action.isChecked():
                selected_ids.append(snap_id)

        # Uncheck "All" if anything is selected, else check it
        if selected_ids:
            self.action_all_snapshots.setChecked(False)
        else:
            self.action_all_snapshots.setChecked(True)

        self.signal_snapshot_filter_changed.emit(selected_ids)

    def _show_search_run_context_menu(self, pos):
        index = self.results_table.indexAt(pos)
        if not index.isValid():
            return

        model = self.results_table.model()
        runs = getattr(model, "runs", ())
        if index.row() >= len(runs):
            return
        run = runs[index.row()]
        self.results_table.selectRow(index.row())

        menu = RoundMenu(parent=self)
        open_action = Action(
            FluentIcon.SEARCH,
            tr("Open"),
            triggered=lambda checked=False: self.signal_search_run_opened.emit(index.row()),
        )
        open_action.setEnabled(run.can_open)
        menu.addAction(open_action)

        parameters_action = Action(
            FluentIcon.SETTING,
            tr("Set search parameters"),
            triggered=lambda checked=False: self.signal_search_parameters_requested.emit(run),
        )
        parameters_action.setEnabled(run.can_delete and bool(getattr(run, "parameters", None)))
        menu.addAction(parameters_action)

        delete_action = Action(
            FluentIcon.DELETE,
            tr("Delete search result"),
            triggered=lambda checked=False: self.signal_search_run_delete_requested.emit(run),
        )
        delete_action.setEnabled(run.can_delete)
        menu.addAction(delete_action)
        menu.exec(self.results_table.viewport().mapToGlobal(pos))


class SearchResultsWindow(QWidget):
    """Independent window showing the saved results of a search."""

    signal_file_double_clicked = Signal(str)
    signal_tree_open_parent_folder = Signal(str)

    def __init__(self, query: str, parent: QWidget, results: SearchResultsTreeModel):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(tr("Search results"))
        self.resize(950, 650)
        self.setAutoFillBackground(True)
        self._apply_background()
        qconfig.themeChanged.connect(self._apply_background)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        title = SubtitleLabel(query, self)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        layout.addWidget(title)

        self._results = results
        self.tree_view = TreeView(self)
        self.tree_view.setModel(results.model)
        layout.setSpacing(12)
        layout.addWidget(BodyLabel(results.model.horizontalHeaderItem(0).text(), self))
        self.tree_view.setHeaderHidden(True)
        self.tree_view.header().setStretchLastSection(False)
        self.tree_view.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tree_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tree_view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tree_view.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.tree_view.setUniformRowHeights(True)
        self.tree_view.setIndentation(22)
        self.tree_view.setBorderVisible(True)
        self.tree_view.setBorderRadius(8)
        self.tree_view.doubleClicked.connect(self._on_tree_view_double_clicked)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self._show_tree_context_menu)
        self.tree_view.expanded.connect(lambda _index: self.tree_view.resizeColumnToContents(0))
        for row in range(results.model.rowCount()):
            snapshot_index = results.model.index(row, 0)
            self.tree_view.expand(snapshot_index)
            if results.model.rowCount(snapshot_index) == 1:
                self.tree_view.expand(results.model.index(0, 0, snapshot_index))
        self.tree_view.resizeColumnToContents(0)
        layout.addWidget(self.tree_view, 1)

        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.close)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)

    def _apply_background(self):
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, AppColor.DOCUMENT_BACKGROUND.color())
        self.setPalette(palette)

    def _on_tree_view_double_clicked(self, index: QModelIndex):
        """
        Handles the double-click event on the results tree view within the dialog.
        Emits signal_file_double_clicked if a valid file path item is clicked.

        Args:
            index (QModelIndex): The model index of the clicked item.
        """
        file_path = index.data(RESULT_FILE_PATH_ROLE)
        if file_path:
            self.signal_file_double_clicked.emit(file_path)

    def _show_tree_context_menu(self, pos):
        """
        Shows a context menu for items in the dialog's results tree.
        Provides actions to open the file or its parent folder.

        Args:
            pos (QPoint): The position where the context menu was requested.
        """
        index = self.tree_view.indexAt(pos)
        if not index.isValid():
            return
        file_path = index.data(RESULT_FILE_PATH_ROLE)
        if file_path:
            menu = RoundMenu(parent=self)

            action_open_folder = Action(FluentIcon.FOLDER, tr("Open parent folder"))
            action_open_folder.triggered.connect(
                lambda: self.signal_tree_open_parent_folder.emit(file_path)
            )
            menu.addAction(action_open_folder)

            action_open_file = Action(FluentIcon.DOCUMENT, tr("Open file"))
            action_open_file.triggered.connect(
                lambda: self.signal_file_double_clicked.emit(file_path)
            )
            menu.addAction(action_open_file)

            menu.exec(self.tree_view.viewport().mapToGlobal(pos))
