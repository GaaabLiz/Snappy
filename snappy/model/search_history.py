"""Store local search history and retain the result previews for each run."""

import json
import sqlite3
from contextlib import closing, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic
from uuid import uuid4

from loguru import logger
from pylizlib.core.os.snap import Snapshot, SnapshotSearchResult
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from snappy.application.app import HISTORY_DATABASE_FILENAME, PATH_SEARCHES
from snappy.application.i18n import tr
from snappy.model.search_reports import SearchOutcome


@dataclass(frozen=True)
class SearchSnapshot:
    id: str
    name: str


@dataclass
class SearchRun:
    date: str
    query: str
    status: str
    matches: int = 0
    progress: int = 0
    duration: float | None = None
    key: int | None = None
    results: str = ""
    detail: str = ""
    results_file: Path | None = None
    parameters: dict[str, object] | None = None

    @property
    def can_open(self):
        return self.duration is not None and self.status != "Search cancelled"

    @property
    def can_delete(self):
        return self.duration is not None


class SearchHistoryModel(QAbstractTableModel):
    HEADERS = ("Date and time", "Search text", "Status", "Matches", "Progress", "Duration")

    def __init__(self, path: Path | None = None):
        super().__init__()
        if path is None:
            self.path = PATH_SEARCHES / HISTORY_DATABASE_FILENAME
            self.searches_path = PATH_SEARCHES
        else:
            self.path = path
            self.searches_path = self.path.parent / "searches"
        self.runs: list[SearchRun] = []
        self.active: SearchRun | None = None
        self._started_at = 0.0
        try:
            with closing(self._connect()) as db:
                self.runs = [
                    SearchRun(
                        date=row[0],
                        query=row[1],
                        status=row[2],
                        matches=row[3],
                        progress=row[4],
                        duration=row[5],
                        key=row[6],
                        parameters=json.loads(row[7]) if row[7] else None,
                    )
                    for row in db.execute(
                        "SELECT date, query, status, matches, progress, duration, id, parameters "
                        "FROM search_runs ORDER BY id DESC"
                    )
                ]
                for run in self.runs:
                    destination = self.searches_path / f"{run.key}.json"
                    run.results_file = destination
                    if not destination.exists():
                        row = db.execute(
                            "SELECT results FROM search_runs WHERE id = ?", (run.key,)
                        ).fetchone()
                        if row is not None:
                            self._export_run(run, row[0], destination)
        except (OSError, sqlite3.Error):
            logger.exception("Could not load search history")

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=0.1)
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS search_runs (id INTEGER PRIMARY KEY, date TEXT, "
                "query TEXT, status TEXT, matches INTEGER, progress INTEGER, duration REAL, "
                "results TEXT, parameters TEXT)"
            )
            columns = {row[1] for row in db.execute("PRAGMA table_info(search_runs)")}
            if "parameters" not in columns:
                db.execute("ALTER TABLE search_runs ADD COLUMN parameters TEXT")
            db.commit()
        except sqlite3.Error:
            db.close()
            raise
        return db

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.runs)

    def columnCount(self, parent=QModelIndex()):
        return len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return tr(self.HEADERS[section])
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
        ):
            return None
        run = self.runs[index.row()]
        if role == Qt.ItemDataRole.ToolTipRole and index.column() == 2 and run.detail:
            return run.detail
        return (
            run.date,
            run.query,
            tr(run.status),
            run.matches,
            f"{run.progress}%",
            "" if run.duration is None else tr("{seconds:.2f} s", seconds=run.duration),
        )[index.column()]

    def start(self, query: str, parameters: dict[str, object] | None = None):
        self._started_at = monotonic()
        run = SearchRun(
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            query,
            "In progress",
            parameters=dict(parameters) if parameters is not None else None,
        )
        self.beginInsertRows(QModelIndex(), 0, 0)
        self.runs.insert(0, run)
        self.active = run
        self.endInsertRows()

    def set_progress(self, progress: int):
        if self.active is not None and self.active.progress != progress:
            self.active.progress = progress
            self._changed(4, 4)

    def set_detail(self, detail: str):
        if self.active is not None and self.active.detail != detail:
            self.active.detail = detail
            self._changed(2, 2)

    def add_matches(self, matches: int):
        if self.active is not None and matches:
            self.active.matches += matches
            self._changed(3, 3)

    def _changed(self, first: int, last: int):
        self.dataChanged.emit(self.index(0, first), self.index(0, last))

    def finish(
        self, outcome: SearchOutcome, groups: list[tuple[Snapshot, list[SnapshotSearchResult]]]
    ):
        run = self.active
        if run is None:
            return
        self.active = None
        run.detail = ""
        run.duration = monotonic() - self._started_at
        if outcome.timed_out:
            run.status = "Search interrupted by timeout (partial results)"
        elif outcome.cancelled:
            run.status = "Search cancelled"
        elif outcome.failures:
            run.status = "Search completed with errors"
        elif outcome.limited:
            run.status = "Search results are incomplete"
        else:
            run.status = "Completed"
        if not outcome.cancelled:
            run.progress = 100
        run.matches = sum(len(matches) for _, matches in groups)
        run.results = json.dumps(
            [
                [
                    snapshot.id,
                    snapshot.name,
                    [
                        [str(match.file_path), match.line_number, match.line_content]
                        for match in matches
                    ],
                ]
                for snapshot, matches in groups
            ]
        )
        try:
            with closing(self._connect()) as db, db:
                cursor = db.execute(
                    "INSERT INTO search_runs (date, query, status, matches, progress, duration, "
                    "results, parameters) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run.date,
                        run.query,
                        run.status,
                        run.matches,
                        run.progress,
                        run.duration,
                        run.results,
                        json.dumps(run.parameters, ensure_ascii=False)
                        if run.parameters is not None
                        else None,
                    ),
                )
                run.key = cursor.lastrowid
        except (OSError, sqlite3.Error):
            logger.exception("Could not save search history")
        filename = f"{run.key}.json" if run.key is not None else f"{uuid4().hex}.json"
        run.results_file = self.searches_path / filename
        self._export_run(run, run.results, run.results_file)
        if run.key is not None:
            run.results = ""
        self._changed(2, 5)

    def _export_run(self, run: SearchRun, encoded: str, destination: Path):
        """Write a portable copy of the exact results used by the preview."""
        temporary = None
        try:
            self.searches_path.mkdir(parents=True, exist_ok=True)
            data = {
                "date": run.date,
                "query": run.query,
                "status": run.status,
                "matches": run.matches,
                "progress": run.progress,
                "duration_seconds": run.duration,
                "parameters": run.parameters,
                "snapshots": [
                    {
                        "id": snapshot_id,
                        "name": name,
                        "matches": [
                            {"file_path": path, "line_number": line, "line_content": preview}
                            for path, line, preview in matches
                        ],
                    }
                    for snapshot_id, name, matches in json.loads(encoded)
                ],
            }
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.searches_path, delete=False
            ) as stream:
                temporary = Path(stream.name)
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            temporary.replace(destination)
        except (OSError, ValueError):
            logger.exception("Could not export search history to {}", destination)
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)

    def load_results(self, run: SearchRun):
        encoded = run.results
        if run.key is not None:
            with closing(self._connect()) as db:
                row = db.execute(
                    "SELECT results FROM search_runs WHERE id = ?", (run.key,)
                ).fetchone()
            encoded = row[0] if row else "[]"
        return [
            (
                SearchSnapshot(snapshot_id, name),
                [
                    SnapshotSearchResult(Path(path), run.query, name, line, preview)
                    for path, line, preview in matches
                ],
            )
            for snapshot_id, name, matches in json.loads(encoded or "[]")
        ]

    def delete_run(self, run: SearchRun) -> bool:
        """Remove a finished search from the model, database and portable results file."""
        row_index = next((index for index, current in enumerate(self.runs) if current is run), None)
        if row_index is None or not run.can_delete:
            return False

        stored_results = None
        if run.key is not None:
            with closing(self._connect()) as db:
                row = db.execute(
                    "SELECT results FROM search_runs WHERE id = ?", (run.key,)
                ).fetchone()
            if row is not None:
                stored_results = row[0]

        destination = run.results_file
        if destination is None and run.key is not None:
            destination = self.searches_path / f"{run.key}.json"
        if destination is not None:
            destination.unlink(missing_ok=True)

        try:
            if run.key is not None:
                with closing(self._connect()) as db, db:
                    db.execute("DELETE FROM search_runs WHERE id = ?", (run.key,))
        except (OSError, sqlite3.Error):
            if destination is not None and stored_results is not None:
                self._export_run(run, stored_results, destination)
            raise

        self.beginRemoveRows(QModelIndex(), row_index, row_index)
        self.runs.pop(row_index)
        self.endRemoveRows()
        return True

    def clear_all(self) -> None:
        """Delete every saved search and exported result file."""
        if self.active is not None:
            raise RuntimeError(tr("Cannot clear search history while a search is running."))

        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM search_runs")

        if self.runs:
            self.beginRemoveRows(QModelIndex(), 0, len(self.runs) - 1)
            self.runs.clear()
            self.endRemoveRows()

        for result_file in self.searches_path.glob("*.json"):
            result_file.unlink(missing_ok=True)
