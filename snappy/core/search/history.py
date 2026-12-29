"""Store local search history and retain the result previews for each run."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import AbstractContextManager, closing, nullcontext, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic
from uuid import uuid4

from loguru import logger

from snappy.core.search.reports import SearchOutcome
from snappy.core.snap import Snapshot, SnapshotSearchResult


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


class SearchHistory:
    """Manage search runs and their SQLite and portable JSON copies."""

    def __init__(
        self,
        path: Path,
        searches_path: Path,
        *,
        removing: Callable[[int, int], AbstractContextManager] | None = None,
    ):
        self._removing = removing or (lambda first, last: nullcontext())
        self.path = path
        self.searches_path = searches_path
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

    def start(self, query: str, parameters: dict[str, object] | None = None):
        self._started_at = monotonic()
        run = SearchRun(
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            query,
            "In progress",
            parameters=dict(parameters) if parameters is not None else None,
        )
        self.runs.insert(0, run)
        self.active = run
        return run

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

        with self._removing(row_index, row_index):
            self.runs.pop(row_index)
        return True

    def clear_all(self) -> None:
        """Delete every saved search and exported result file."""
        if self.active is not None:
            raise RuntimeError("Cannot clear search history while a search is running.")

        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM search_runs")

        if self.runs:
            with self._removing(0, len(self.runs) - 1):
                self.runs.clear()

        for result_file in self.searches_path.glob("*.json"):
            result_file.unlink(missing_ok=True)
