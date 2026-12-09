"""Responsive overview of the catalogue and local script automation."""

from datetime import datetime
from pathlib import Path, PurePosixPath

from pylizlib.core.data.unit import get_normalized_gb_mb_str
from pylizlib.core.os.snap import SnapshotBackupInfo, SnapshotCatalogueStatistics
from pylizlib.qtfw.ui.dashboard import (
    AccentIcon,
    DashboardCard,
    DashboardMetric,
    DashboardMetricCard,
    ResponsiveGrid,
)
from PySide6.QtCore import QDate, QLocale, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QBoxLayout,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    PushButton,
    SubtitleLabel,
)

from snappy.application.i18n import get_language, tr
from snappy.application.palette import AppColor
from snappy.model.home import HomeSnapshotSummary
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.section import SectionWidget

_EMPTY = "—"


def _secondary(text: str, parent: QWidget) -> CaptionLabel:
    label = CaptionLabel(text, parent)
    label.setTextColor(*AppColor.MUTED_LABEL.pair())
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


def _locale() -> QLocale:
    return QLocale("it_IT" if get_language() == "it" else "en_US")


def _size(size: int | float) -> str:
    value, unit = get_normalized_gb_mb_str(size).split()
    return f"{_locale().toString(float(value), 'f', 2)} {unit}"


def _date(value: datetime | None, *, with_time: bool = False) -> str:
    if value is None:
        return _EMPTY
    day = _locale().toString(QDate(value.year, value.month, value.day), "d MMM yyyy")
    return f"{day} · {value:%H:%M}" if with_time else day


class _CatalogueBanner(DashboardCard):
    open_requested = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent=parent)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(
            AccentIcon(
                FluentIcon.BOOK_SHELF,
                self,
                colors=AppColor.SCRIPT_BLUE.pair(),
                background=AppColor.SCRIPT_BLUE_TILE.pair(),
                size=44,
            )
        )
        labels = QVBoxLayout()
        labels.setSpacing(3)
        self.name_label = SubtitleLabel(tr("Catalogue"), self)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setWordWrap(True)
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.path_label = _secondary(_EMPTY, self)
        labels.addWidget(self.name_label)
        labels.addWidget(self.path_label)
        row.addLayout(labels, 1)
        self.header = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.header.setSpacing(10)
        self.header.addLayout(row, 1)
        self.open_button = PushButton(FluentIcon.FOLDER, tr("Open Folder"), self)
        self.open_button.clicked.connect(self.open_requested)
        self.header.addWidget(self.open_button, alignment=Qt.AlignmentFlag.AlignRight)
        self.body.addLayout(self.header)
        self.set_path("")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        direction = (
            QBoxLayout.Direction.TopToBottom
            if event.size().width() < 370
            else QBoxLayout.Direction.LeftToRight
        )
        self.header.setDirection(direction)

    def set_path(self, path: str):
        self.name_label.setText((Path(path).name or path) if path else tr("Catalogue"))
        self.path_label.setText(path or _EMPTY)
        self.path_label.setToolTip(path)
        self.open_button.setEnabled(bool(path))


class _StorageCard(DashboardCard):
    def __init__(self, parent: QWidget):
        super().__init__(
            tr("Heaviest File"),
            parent,
            icon=FluentIcon.DOCUMENT,
            colors=AppColor.SCRIPT_BLUE.pair(),
        )
        self.largest_metric = DashboardMetric("", self)
        self.largest_value = self.largest_metric.value_label
        self.largest_value.setWordWrap(True)
        self.file_name = _secondary("", self)
        self.body.addWidget(self.largest_metric)
        self.body.addWidget(self.file_name)

    def update_storage(self, stats: SnapshotCatalogueStatistics | None, snapshot_name: str | None):
        largest = stats.largest_file if stats else None
        size = largest.size_bytes if largest else 0
        self.largest_value.setText(_size(size) if largest else _EMPTY)
        self.file_name.setText(
            PurePosixPath(largest.relative_path).name
            if largest
            else tr("No file found")
            if stats
            else tr("Unavailable")
        )
        self.file_name.setToolTip(
            tr(
                "Snapshot {snapshot} · Association {folder}\n{path}",
                snapshot=snapshot_name or largest.snapshot_id,
                folder=largest.folder_id,
                path=largest.relative_path,
            )
            if largest
            else ""
        )


class _SnapshotDateCards:
    def __init__(self, parent: QWidget):
        self.first_card = DashboardMetricCard(
            tr("First snapshot"),
            parent,
            icon=FluentIcon.CALENDAR,
            colors=AppColor.SCRIPT_BLUE.pair(),
        )
        self.latest_card = DashboardMetricCard(
            tr("Latest Snapshot"),
            parent,
            icon=FluentIcon.CALENDAR,
            colors=AppColor.SCRIPT_BLUE.pair(),
        )
        self.cards = (self.first_card, self.latest_card)
        self.first = self.first_card.metric_content.value_label
        self.latest = self.latest_card.metric_content.value_label

    def set_dates(self, first: datetime | None, latest: datetime | None):
        self.first.setText(_date(first))
        self.latest.setText(_date(latest))


class HomeView(SnappyQFrame):
    open_catalogue_requested = Signal()
    scripts_requested = Signal()
    script_history_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            name=tr("Home"),
            parent=parent,
            subtitle=tr("Overview of your application statistics and quick data."),
        )
        self.install_label_title()
        scroll = self.get_scroll_layout()
        scroll.setContentsMargins(20, 16, 20, 24)
        page = QWidget(self)
        page.setMinimumWidth(0)
        self.content = QVBoxLayout(page)
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(26)
        scroll.addWidget(page)
        scroll.addStretch()
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._build_catalogue()
        self._build_scripts()
        self._style_metric_values()
        self.update_statistics(None)
        self.install_scroll_on(self.master_layout)

    def _style_metric_values(self):
        """Reduce metric size and weight without changing card headings or captions."""
        for metric in self.findChildren(DashboardMetric):
            font = metric.value_label.font()
            font.setPointSize(22)
            font.setWeight(QFont.Weight.Normal)
            metric.value_label.setFont(font)

    def _build_catalogue(self):
        self.catalogue = _CatalogueBanner(self)
        self.catalogue.open_requested.connect(self.open_catalogue_requested)
        overview = (
            ("Snapshot", FluentIcon.PHOTO, AppColor.SCRIPT_BLUE),
            ("Total Size", FluentIcon.CLOUD, AppColor.SCRIPT_BLUE),
            ("Backup", FluentIcon.SAVE, AppColor.SCRIPT_PURPLE),
            ("Folder Associations", FluentIcon.FOLDER, AppColor.SCRIPT_AMBER),
        )
        self.catalogue_metrics = [
            DashboardMetricCard(tr(title), self, icon=icon, colors=color.pair())
            for title, icon, color in overview
        ]
        self.overview_grid = ResponsiveGrid(self.catalogue_metrics, self)
        self.content.addWidget(
            SectionWidget(
                tr("Catalogue summary"),
                self,
                cards=(self.catalogue, self.overview_grid),
            )
        )

        self.storage = _StorageCard(self)
        self.content_metric_cards = [
            DashboardMetricCard(
                tr("Files"), self, icon=FluentIcon.DOCUMENT, colors=AppColor.SCRIPT_BLUE.pair()
            ),
            DashboardMetricCard(
                tr("Folders"), self, icon=FluentIcon.FOLDER, colors=AppColor.SCRIPT_AMBER.pair()
            ),
            DashboardMetricCard(
                tr("Average per snapshot"),
                self,
                icon=FluentIcon.PIE_SINGLE,
                colors=AppColor.SCRIPT_BLUE.pair(),
            ),
        ]
        self.content_metrics = [card.metric_content for card in self.content_metric_cards]
        self.archive_grid = ResponsiveGrid(
            (*self.content_metric_cards, self.storage), self, breakpoints=((760, 2),)
        )
        self.timeline = _SnapshotDateCards(self)
        latest_backup = DashboardMetricCard(
            tr("Latest backup"), self, icon=FluentIcon.SAVE, colors=AppColor.SCRIPT_PURPLE.pair()
        )
        self.latest_backup_date = latest_backup.metric_content.value_label
        self.latest_backup_date.setText(tr("Unavailable"))
        self.latest_backup_name = _secondary("", latest_backup)
        self.latest_backup_name.hide()
        latest_backup.body.addWidget(self.latest_backup_name)
        installation = DashboardMetricCard(
            tr("Latest Recorded Installation"),
            self,
            icon=FluentIcon.HISTORY,
            colors=AppColor.SCRIPT_TEAL.pair(),
        )
        self.last_installation = installation.metric_content.value_label
        self.last_installation.setWordWrap(True)
        self.activity_grid = ResponsiveGrid(
            (*self.timeline.cards, latest_backup, installation),
            self,
            breakpoints=((760, 2),),
        )
        self.details_grid = ResponsiveGrid(
            (
                SectionWidget(tr("Storage and contents"), self, cards=(self.archive_grid,)),
                SectionWidget(tr("Timeline and activity"), self, cards=(self.activity_grid,)),
            ),
            self,
            breakpoints=((1280, 2),),
            spacing=26,
        )
        self.content.addWidget(self.details_grid)

    def _build_scripts(self):
        script_cards = [
            DashboardMetricCard(
                tr("Enabled automations"),
                self,
                icon=FluentIcon.SYNC,
                colors=AppColor.SCRIPT_PURPLE.pair(),
            ),
            DashboardMetricCard(
                tr("Manual scripts"),
                self,
                icon=FluentIcon.COMMAND_PROMPT,
                colors=AppColor.SCRIPT_PURPLE.pair(),
            ),
            DashboardMetricCard(
                tr("Running"),
                self,
                icon=FluentIcon.HISTORY,
                colors=AppColor.MUTED_LABEL.pair(),
            ),
        ]
        self.script_metrics = [card.metric_content for card in script_cards]
        self.script_cards_grid = ResponsiveGrid(
            script_cards,
            self,
            breakpoints=((860, 3), (520, 2)),
        )
        self.content.addWidget(SectionWidget(tr("Scripts"), self, cards=(self.script_cards_grid,)))

    def set_script_counts(self, automatic: int, manual: int):
        self.script_metrics[0].set_value(_locale().toString(automatic))
        self.script_metrics[1].set_value(_locale().toString(manual))

    def set_running_scripts(self, count: int):
        self.script_metrics[2].set_value(_locale().toString(count))

    def update_latest_backup(self, backup: SnapshotBackupInfo | None, available: bool):
        if backup is not None:
            date = _date(backup.created_at, with_time=True)
        else:
            date = tr("No backups available") if available else tr("Unavailable")
        name = backup.file_name if backup else ""
        self.latest_backup_date.setText(date)
        self.latest_backup_name.setText(name)
        self.latest_backup_name.setToolTip(str(backup.path) if backup else "")
        self.latest_backup_name.hide()
        self.latest_backup_date.setToolTip(f"{name}\n{backup.path}" if backup else "")

    def update_statistics(
        self,
        stats: SnapshotCatalogueStatistics | None,
        backup_count: int | None = None,
        catalogue_path: str = "",
        summary: HomeSnapshotSummary | None = None,
    ):
        def count(value: int | None) -> str:
            return _locale().toString(value) if value is not None else _EMPTY

        self.catalogue.set_path(catalogue_path)
        overview = (
            count(stats.snapshot_count if stats else None),
            _size(stats.total_size_bytes) if stats else _EMPTY,
            count(backup_count),
            count(summary.association_count if summary else None),
        )
        for metric, value in zip(self.catalogue_metrics, overview, strict=True):
            metric.set_value(value)
        contents = (
            count(stats.file_count if stats else None),
            count(stats.directory_count if stats else None),
            _size(stats.average_snapshot_size_bytes) if stats else _EMPTY,
        )
        for metric, value in zip(self.content_metrics, contents, strict=True):
            metric.set_value(value)
        self.storage.update_storage(stats, summary.largest_file_snapshot if summary else None)
        self.timeline.set_dates(
            stats.oldest_snapshot_date if stats else None,
            stats.newest_snapshot_date if stats else None,
        )
        installed = summary.last_installation if summary else None
        self.last_installation.setText(
            _date(installed, with_time=True)
            if installed
            else tr("No installation recorded")
            if summary
            else tr("Unavailable")
        )
