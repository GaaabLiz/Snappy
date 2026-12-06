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
    DashboardTimeline,
    ResponsiveGrid,
)
from PySide6.QtCore import QDate, QLocale, Qt, Signal
from PySide6.QtWidgets import (
    QBoxLayout,
    QHBoxLayout,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    PushButton,
    StrongBodyLabel,
    SubtitleLabel,
    qconfig,
)

from snappy.application.i18n import get_language, tr
from snappy.application.palette import AppColor
from snappy.model.home import HomeSnapshotSummary
from snappy.view.common.frame import SnappyQFrame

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


def _section(title: str, *cards: QWidget) -> QWidget:
    section = QWidget()
    layout = QVBoxLayout(section)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    heading = SubtitleLabel(title, section)
    heading.setWordWrap(True)
    layout.addWidget(heading)
    for card in cards:
        layout.addWidget(card)
    layout.addStretch()
    return section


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
            tr("Size distribution"),
            parent,
            icon=FluentIcon.PIE_SINGLE,
            colors=AppColor.SCRIPT_BLUE.pair(),
        )
        self.total = DashboardMetric("", self, value_size=29)
        self.body.addWidget(self.total)
        self.bar = QProgressBar(self)
        self.bar.setFixedHeight(12)
        self.bar.setTextVisible(False)
        qconfig.themeChanged.connect(self._style_bar)
        self._style_bar()
        self.bar.setAccessibleName(tr("Share of the largest file"))
        self.body.addWidget(self.bar)
        self.largest_value = self._add_legend(
            FluentIcon.DOCUMENT, tr("Heaviest File"), AppColor.SCRIPT_BLUE
        )
        self.remaining_value = self._add_legend(
            FluentIcon.FOLDER, tr("Other contents"), AppColor.MUTED_LABEL
        )
        self.file_name = _secondary("", self)
        self.body.addWidget(self.file_name)

    def _style_bar(self):
        track = AppColor.INACTIVE_BADGE.css()
        fill = AppColor.SCRIPT_BLUE.css()
        self.bar.setStyleSheet(
            f"QProgressBar {{ border: none; border-radius: 6px; background: {track}; }}"
            f"QProgressBar::chunk {{ border-radius: 6px; background: {fill}; }}"
        )

    def _add_legend(self, icon: FluentIcon, title: str, color: AppColor) -> StrongBodyLabel:
        row = QHBoxLayout()
        row.addWidget(AccentIcon(icon, self, colors=color.pair(), size=14))
        row.addWidget(_secondary(title, self), 1)
        value = StrongBodyLabel(_EMPTY, self)
        row.addWidget(value)
        self.body.addLayout(row)
        return value

    def update_storage(self, stats: SnapshotCatalogueStatistics | None, snapshot_name: str | None):
        largest = stats.largest_file if stats else None
        total = stats.total_size_bytes if stats else 0
        size = largest.size_bytes if largest else 0
        percent = min(100, round(100 * size / total)) if total else 0
        self.total.set_value(_size(total) if stats else _EMPTY)
        self.bar.setValue(percent)
        self.largest_value.setText(f"{_size(size)}  ·  {percent}%" if largest else _EMPTY)
        remaining = _size(max(0, total - size))
        if total:
            remaining = f"{remaining}  ·  {100 - percent}%"
        self.remaining_value.setText(remaining if stats else _EMPTY)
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


class _TimelineCard(DashboardCard):
    def __init__(self, parent: QWidget):
        super().__init__(
            tr("Snapshot timeline"),
            parent,
            icon=FluentIcon.CALENDAR,
            colors=AppColor.SCRIPT_BLUE.pair(),
        )
        dates = QHBoxLayout()
        self.first = self._add_date(dates, tr("First snapshot"), Qt.AlignmentFlag.AlignLeft)
        dates.addStretch()
        self.latest = self._add_date(dates, tr("Latest Snapshot"), Qt.AlignmentFlag.AlignRight)
        self.body.addLayout(dates)
        self.timeline = DashboardTimeline(self, colors=AppColor.SCRIPT_BLUE.pair())
        self.body.addWidget(self.timeline)
        self.interval = _secondary("", self)
        self.body.addWidget(self.interval)

    def _add_date(
        self, row: QHBoxLayout, title: str, alignment: Qt.AlignmentFlag
    ) -> StrongBodyLabel:
        column = QVBoxLayout()
        column.setSpacing(4)
        label = _secondary(title, self)
        label.setAlignment(alignment)
        value = StrongBodyLabel(_EMPTY, self)
        value.setAlignment(alignment)
        column.addWidget(label)
        column.addWidget(value)
        row.addLayout(column, 1)
        return value

    def set_dates(self, first: datetime | None, latest: datetime | None, *, available: bool):
        self.first.setText(_date(first))
        self.latest.setText(_date(latest))
        self.timeline.setVisible(first is not None and latest is not None)
        if first and latest:
            days = (latest.date() - first.date()).days
            status = (
                tr("First and latest snapshots are on the same day.")
                if days == 0
                else (
                    tr("1 day between first and latest snapshot.")
                    if days == 1
                    else tr("{days} days between first and latest snapshot.", days=days)
                )
            )
        else:
            status = tr("No snapshots in the catalogue") if available else tr("Unavailable")
        self.interval.setText(status)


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
        page.setMaximumWidth(1320)
        self.content = QVBoxLayout(page)
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(26)
        scroll.addWidget(page)
        scroll.addStretch()
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._build_catalogue()
        self._build_scripts()
        self.update_statistics(None)
        self.install_scroll_on(self.master_layout)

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
            _section(tr("Catalogue summary"), self.catalogue, self.overview_grid)
        )

        self.storage = _StorageCard(self)
        contents = DashboardCard(tr("Catalogue contents"), self)
        self.content_metrics = self._metrics(contents, ("Files", "Folders", "Average per snapshot"))
        contents.body.addWidget(
            ResponsiveGrid(self.content_metrics, contents, breakpoints=((420, 3), (280, 2)))
        )
        self.timeline = _TimelineCard(self)
        installation = DashboardCard(
            tr("Latest Recorded Installation"),
            self,
            icon=FluentIcon.HISTORY,
            colors=AppColor.SCRIPT_TEAL.pair(),
        )
        self.last_installation = StrongBodyLabel(_EMPTY, installation)
        self.last_installation.setWordWrap(True)
        installation.body.addWidget(self.last_installation)
        latest_backup = DashboardCard(
            tr("Latest backup"), self, icon=FluentIcon.SAVE, colors=AppColor.SCRIPT_PURPLE.pair()
        )
        self.latest_backup_date = StrongBodyLabel(tr("Unavailable"), latest_backup)
        self.latest_backup_date.setWordWrap(True)
        self.latest_backup_name = _secondary("", latest_backup)
        self.latest_backup_name.hide()
        latest_backup.body.addWidget(self.latest_backup_date)
        latest_backup.body.addWidget(self.latest_backup_name)
        self.details_grid = ResponsiveGrid(
            (
                _section(tr("Storage and contents"), self.storage, contents),
                _section(tr("Timeline and activity"), self.timeline, installation, latest_backup),
            ),
            self,
            breakpoints=((780, 2),),
            spacing=26,
        )
        self.content.addWidget(self.details_grid)

    def _build_scripts(self):
        card = DashboardCard(
            tr("Script activity"),
            self,
            icon=FluentIcon.COMMAND_PROMPT,
            colors=AppColor.SCRIPT_PURPLE.pair(),
        )
        self.script_metrics = self._metrics(
            card, ("Enabled automations", "Manual scripts", "Running")
        )
        card.body.addWidget(ResponsiveGrid(self.script_metrics, card, breakpoints=((340, 3),)))
        scripts = PushButton(FluentIcon.COMMAND_PROMPT, tr("Open scripts"), card)
        scripts.clicked.connect(self.scripts_requested)
        history = PushButton(FluentIcon.HISTORY, tr("Execution history"), card)
        history.clicked.connect(self.script_history_requested)
        card.body.addWidget(ResponsiveGrid((scripts, history), card, breakpoints=((340, 2),)))
        self.content.addWidget(_section(tr("Scripts"), card))

    @staticmethod
    def _metrics(parent: QWidget, captions: tuple[str, ...]) -> list[DashboardMetric]:
        return [DashboardMetric(tr(caption), parent) for caption in captions]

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
        self.latest_backup_name.setVisible(bool(name))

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
            available=stats is not None,
        )
        installed = summary.last_installation if summary else None
        self.last_installation.setText(
            _date(installed, with_time=True)
            if installed
            else tr("No installation recorded")
            if summary
            else tr("Unavailable")
        )
