from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QHeaderView, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    FluentIcon,
    PushButton,
    RoundMenu,
    SubtitleLabel,
    TreeView,
    qconfig,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.model.search.results import RESULT_FILE_PATH_ROLE, SearchResultsTreeModel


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
