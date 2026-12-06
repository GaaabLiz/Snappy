"""Searchable picker for command environment variables."""

from collections.abc import Iterable

from PySide6.QtCore import QProcessEnvironment, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStackedWidget, QWidget
from qfluentwidgets import FluentIcon, ListView, SearchLineEdit, SegmentedWidget, isDarkTheme

from snappy.application.i18n import tr
from snappy.view.script_management.editors import ScriptDialog


class VariablePicker(ScriptDialog):
    def __init__(self, available: Iterable[str], passed: Iterable[str], parent: QWidget):
        super().__init__(tr("Insert variable"), parent)
        self.yesButton.setText(tr("Insert"))
        self.yesButton.setEnabled(False)
        self.selected: str | None = None

        self.tabs = SegmentedWidget(self)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText(tr("Filter options…"))
        self.pages = QStackedWidget(self)
        self.pages.setMinimumHeight(245)
        self.filters: list[QSortFilterProxyModel] = []
        form = self.form()
        form.addRow(self.tabs)
        form.addRow(self.search)
        form.addRow(self.pages)

        passed_keys = set(passed)
        snappy = [(f"SNAPPY_VAR_{key}", key in passed_keys) for key in available]
        system = sorted(
            (
                key
                for key in QProcessEnvironment.systemEnvironment().keys()
                if not key.upper().startswith("SNAPPY_VAR_")
            ),
            key=str.casefold,
        )
        self._add_tab("snappy", tr("Snappy variables"), snappy)
        self._add_tab("system", tr("System environment"), [(key, None) for key in system])
        self.tabs.setCurrentItem("snappy")
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.yesButton.click)
        self.pages.currentChanged.connect(self._update_selection)

    def _add_tab(self, key: str, title: str, entries: Iterable[tuple[str, bool | None]]):
        view = ListView(self.pages)
        model = QStandardItemModel(view)
        for name, passed in entries:
            item = QStandardItem(name)
            item.setEditable(False)
            if passed is not None:
                color = (
                    ("#6ccb80" if isDarkTheme() else "#167831")
                    if passed
                    else ("#ff99a4" if isDarkTheme() else "#b42335")
                )
                icon = FluentIcon.ACCEPT if passed else FluentIcon.CLOSE
                item.setIcon(icon.icon(color=QColor(color)))
                status = tr("Passed to the command") if passed else tr("Not passed to the command")
                item.setToolTip(status)
                item.setAccessibleDescription(status)
            model.appendRow(item)

        filtered = QSortFilterProxyModel(view)
        filtered.setSourceModel(model)
        filtered.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        view.setModel(filtered)
        self.filters.append(filtered)
        self.pages.addWidget(view)
        view.selectionModel().currentChanged.connect(self._update_selection)
        view.doubleClicked.connect(lambda _: self.yesButton.click())
        self.tabs.addItem(
            key, title, onClick=lambda _checked=False: self.pages.setCurrentWidget(view)
        )

    def _filter(self, value: str):
        for index, filtered in enumerate(self.filters):
            filtered.setFilterFixedString(value)
            view = self.pages.widget(index)
            if isinstance(view, ListView):
                view.setCurrentIndex(filtered.index(0, 0))
        self._update_selection()

    def _update_selection(self, *_):
        view = self.pages.currentWidget()
        self.yesButton.setEnabled(isinstance(view, ListView) and view.currentIndex().isValid())

    def validate(self) -> bool:
        view = self.pages.currentWidget()
        if not isinstance(view, ListView) or not view.currentIndex().isValid():
            return False
        self.selected = view.currentIndex().data()
        return True
