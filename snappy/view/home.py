from pathlib import PurePosixPath

from pylizlib.core.data.unit import get_normalized_gb_mb_str
from pylizlib.core.os.snap import SnapshotCatalogueStatistics
from pylizlib.qtfw.ui import StatisticCard
from PySide6.QtWidgets import QGridLayout
from qfluentwidgets import FluentIcon

from snappy.application.i18n import tr
from snappy.model.home import HomeSnapshotSummary
from snappy.view.common.frame import SnappyQFrame


class HomeView(SnappyQFrame):
    """
    The main home view frame that displays a dashboard of various statistics
    regarding the application, catalogue, and snapshots.
    """

    def __init__(self, parent=None):
        """
        Initializes the HomeView dashboard.

        Args:
            parent (QWidget, optional): The parent widget. Defaults to None.
        """
        super().__init__(
            name=tr("Home"),
            parent=parent,
            subtitle=tr("Overview of your application statistics and quick data."),
        )
        self.__setup_ui()

    def __setup_ui(self):
        """
        Sets up the user interface elements for the dashboard, including instantiating
        and laying out the various statistical cards in a scrollable grid.
        """
        self.install_label_title()

        self.card_snap_count = StatisticCard(
            FluentIcon.PHOTO,
            tr("Snapshot Count"),
            tr("Shows the total number of snapshots in the catalogue."),
            parent=self,
        )
        self.card_total_size = StatisticCard(
            FluentIcon.CLOUD,
            tr("Total Size"),
            tr("Shows the combined size of all snapshots."),
            parent=self,
        )
        self.card_total_files = StatisticCard(
            FluentIcon.DOCUMENT,
            tr("Total Files"),
            tr("Shows the total number of files across all snapshots."),
            parent=self,
        )
        self.card_total_dirs = StatisticCard(
            FluentIcon.FOLDER,
            tr("Total Folders"),
            tr("Shows the total number of folders across all snapshots."),
            parent=self,
        )
        self.card_heaviest_file = StatisticCard(
            FluentIcon.CALORIES,
            tr("Heaviest File"),
            tr("Displays the largest file found in the catalogue."),
            parent=self,
        )
        self.card_backup_count = StatisticCard(
            FluentIcon.SAVE,
            tr("Backup Count"),
            tr("Shows the number of ZIP archives in the configured backup folder."),
            parent=self,
        )
        self.card_last_snap_date = StatisticCard(
            FluentIcon.CALENDAR,
            tr("Latest Snapshot"),
            tr("Displays the date of the most recently created snapshot."),
            parent=self,
        )
        self.card_oldest_snap_date = StatisticCard(
            FluentIcon.HISTORY,
            tr("Oldest Snapshot"),
            tr("Displays the date of the oldest snapshot in the catalogue."),
            parent=self,
        )
        self.card_avg_size = StatisticCard(
            FluentIcon.PIE_SINGLE,
            tr("Average Snap Size"),
            tr("Shows the average size of a snapshot."),
            parent=self,
        )
        self.card_catalogue_path = StatisticCard(
            FluentIcon.BOOK_SHELF,
            tr("Catalogue Path"),
            tr("Displays the current location of the catalogue folder."),
            parent=self,
        )

        self.card_association_count = StatisticCard(
            FluentIcon.FOLDER,
            tr("Folder Associations"),
            tr("Counts the folders configured as sources across all snapshots."),
            parent=self,
        )
        self.card_last_installation = StatisticCard(
            FluentIcon.HISTORY,
            tr("Latest Recorded Installation"),
            tr("Shows the latest installation date recorded on a snapshot in this catalogue."),
            parent=self,
        )

        grid = QGridLayout()
        grid.setSpacing(16)
        grid.setContentsMargins(16, 16, 16, 16)

        grid.addWidget(self.card_snap_count, 0, 0)
        grid.addWidget(self.card_total_size, 0, 1)
        grid.addWidget(self.card_total_files, 0, 2)

        grid.addWidget(self.card_total_dirs, 1, 0)
        grid.addWidget(self.card_heaviest_file, 1, 1)
        grid.addWidget(self.card_avg_size, 1, 2)

        grid.addWidget(self.card_last_snap_date, 2, 0)
        grid.addWidget(self.card_oldest_snap_date, 2, 1)
        grid.addWidget(self.card_backup_count, 2, 2)

        grid.addWidget(self.card_association_count, 3, 0)
        grid.addWidget(self.card_last_installation, 3, 1, 1, 2)
        grid.addWidget(self.card_catalogue_path, 4, 0, 1, 3)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)

        scroll_layout = self.get_scroll_layout()
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.addLayout(grid)
        scroll_layout.addStretch(1)
        self.install_scroll_on(self.master_layout)

    def update_statistics(
        self,
        stats: SnapshotCatalogueStatistics | None,
        backup_count: int | None = None,
        catalogue_path: str = "",
        summary: HomeSnapshotSummary | None = None,
    ):
        """
        Updates the values displayed on all the stat cards in the home view.

        Args:
            stats (SnapshotCatalogueStatistics | None): Counts and sizes, or None when unavailable.
            backup_count (int | None, optional): The current number of managed backups, or None when
            unavailable.
            catalogue_path (str, optional): The path to the current catalogue. Defaults to "".
            summary (HomeSnapshotSummary | None): Statistics derived from the loaded snapshot list.
        """
        if backup_count is None:
            self.card_backup_count.update_value("—", subtitle=tr("Unavailable"))
        else:
            self.card_backup_count.update_value(str(backup_count))
        self.card_catalogue_path.update_value(catalogue_path or "—")
        self.card_association_count.update_value(str(summary.association_count) if summary else "—")
        last_installation = summary.last_installation if summary else None
        self.card_last_installation.update_value(
            last_installation.strftime("%Y-%m-%d %H:%M") if last_installation else "—",
            subtitle=tr("No installation recorded") if summary and not last_installation else "",
        )
        self.card_heaviest_file.subtitle_label.setToolTip("")

        if stats is None:
            for card in (
                self.card_snap_count,
                self.card_total_size,
                self.card_total_files,
                self.card_total_dirs,
                self.card_last_snap_date,
                self.card_oldest_snap_date,
                self.card_avg_size,
            ):
                card.update_value("—")
            self.card_heaviest_file.update_value("—", subtitle=tr("Unavailable"))
            return

        self.card_snap_count.update_value(str(stats.snapshot_count))
        self.card_total_size.update_value(get_normalized_gb_mb_str(stats.total_size_bytes))
        self.card_total_files.update_value(f"{stats.file_count:,}".replace(",", "."))
        self.card_total_dirs.update_value(f"{stats.directory_count:,}".replace(",", "."))
        self.card_last_snap_date.update_value(
            stats.newest_snapshot_date.strftime("%Y-%m-%d") if stats.newest_snapshot_date else "—"
        )
        self.card_oldest_snap_date.update_value(
            stats.oldest_snapshot_date.strftime("%Y-%m-%d") if stats.oldest_snapshot_date else "—"
        )
        self.card_avg_size.update_value(get_normalized_gb_mb_str(stats.average_snapshot_size_bytes))

        if stats.largest_file is None:
            self.card_heaviest_file.update_value("—", subtitle=tr("No file found"))
        else:
            self.card_heaviest_file.update_value(
                get_normalized_gb_mb_str(stats.largest_file.size_bytes),
                subtitle=PurePosixPath(stats.largest_file.relative_path).name,
            )

            snapshot_name = summary.largest_file_snapshot if summary else None
            self.card_heaviest_file.subtitle_label.setToolTip(
                tr(
                    "Snapshot {snapshot} · Association {folder}\n{path}",
                    snapshot=snapshot_name or stats.largest_file.snapshot_id,
                    folder=stats.largest_file.folder_id,
                    path=stats.largest_file.relative_path,
                )
            )
