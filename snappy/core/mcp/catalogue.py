"""Read the active catalogue independently of the search screen."""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import monotonic

import regex

from snappy.core.mcp.metadata import SnapshotMetadataFilters
from snappy.core.snap import (
    RemoteCatalogueIdentity,
    Snapshot,
    SnapshotBackupInfo,
    SnapshotCatalogue,
    SnapshotIntegrityError,
    SnapshotOperationUpdate,
    SnapshotSearchParams,
    SnapshotSettings,
)
from snappy.core.snap.searcher import QueryType, SearchTarget
from snappy.core.snap.storage.coordination import SnapshotBusyError

MAX_SEARCH_OFFSET = 10_000


@dataclass(frozen=True)
class CatalogueContext:
    path: Path
    settings: SnapshotSettings
    remote_identity: RemoteCatalogueIdentity | None
    snapshots: tuple[Snapshot, ...]
    unreadable_ids: tuple[str, ...]
    regex_timeout: float
    max_results: int
    backups: tuple[SnapshotBackupInfo, ...] | None = None
    refreshed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @classmethod
    def capture(
        cls,
        catalogue: SnapshotCatalogue,
        snapshots: Iterable[Snapshot],
        unreadable_paths: Iterable[Path],
        *,
        regex_timeout: float,
        max_results: int,
        backups: Iterable[SnapshotBackupInfo] | None = None,
    ) -> "CatalogueContext":
        """Keep pagination stable and isolate settings from later profile changes."""
        return cls(
            catalogue.path_catalogue,
            copy(catalogue.settings),
            copy(catalogue.remote_identity),
            tuple(sorted(snapshots, key=lambda snapshot: snapshot.id)),
            tuple(sorted({path.name for path in unreadable_paths})),
            regex_timeout,
            max_results,
            tuple(copy(backup) for backup in backups) if backups is not None else None,
        )


InstallRequest = Callable[[str, Callable[[], bool]], dict]


def _metadata(snapshot: Snapshot) -> dict:
    return {
        "id": snapshot.id,
        "name": snapshot.name,
        "description": snapshot.desc,
        "author": snapshot.author,
        "tags": list(snapshot.tags),
        "platform": snapshot.os_created,
        "created_at": snapshot.date_created.isoformat(),
        "modified_at": snapshot.date_modified.isoformat() if snapshot.date_modified else None,
        "last_installed_at": snapshot.date_last_used.isoformat()
        if snapshot.date_last_used
        else None,
        "folder_count": len(snapshot.directories),
        "last_synced_at": snapshot.date_last_modified.isoformat()
        if snapshot.date_last_modified
        else None,
    }


def _backup_metadata(backup: SnapshotBackupInfo) -> dict:
    return {
        "filename": backup.file_name,
        "snapshot_id": backup.snapshot_id,
        "backup_type": backup.backup_type.name.lower() if backup.backup_type else None,
        "created_at": backup.created_at.isoformat() if backup.created_at else None,
    }


class CatalogueReader:
    def __init__(
        self, install: InstallRequest | None = None, *, refresh: Callable[[], dict] | None = None
    ):
        self._refresh = refresh
        self._install = install
        self._context: CatalogueContext | None = None
        self._lock = Lock()
        self._search_limit = 1
        self._active_searches = 0
        self._operation: dict | None = None

    def start_operation(self, description: str) -> None:
        with self._lock:
            self._operation = {
                "description": description,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "phase": None,
                "progress": None,
            }

    def update_operation(self, update: SnapshotOperationUpdate) -> None:
        with self._lock:
            if self._operation is not None:
                self._operation.update(phase=update.phase.value, progress=update.progress)

    def finish_operation(self) -> None:
        with self._lock:
            self._operation = None

    def get_active_operations(self) -> dict:
        with self._lock:
            operations = [dict(self._operation)] if self._operation is not None else []
        return {"operations": operations}

    def set_search_limit(self, limit: int):
        if limit < 1:
            raise ValueError("At least one search is required.")
        with self._lock:
            self._search_limit = limit

    def update(self, context: CatalogueContext | None):
        with self._lock:
            self._context = context

    def _active(self) -> CatalogueContext:
        with self._lock:
            if self._context is None:
                raise ValueError("The catalogue is not ready. Refresh Snappy and try again.")
            return self._context

    def refresh_catalogue(self) -> dict:
        if self._refresh is None:
            raise ValueError("Catalogue refresh requires the Snappy dashboard.")
        return self._refresh()

    def install_snapshot(self, snapshot_id: str) -> dict:
        if self._install is None:
            raise ValueError("Snapshot installation requires the Snappy dashboard.")
        context = self._active()
        self._snapshot(context, snapshot_id)

        def is_current() -> bool:
            with self._lock:
                return self._context is context

        return self._install(snapshot_id, is_current)

    def get_health(self) -> dict:
        context = self._active()
        last_refresh = {
            "refreshed_at": context.refreshed_at.isoformat(),
            "readable_snapshot_count": len(context.snapshots),
            "unreadable_snapshot_ids": list(context.unreadable_ids),
            "backup_inventory_available": context.backups is not None,
        }
        live: dict
        try:
            if not context.path.is_dir():
                raise FileNotFoundError
            catalogue = SnapshotCatalogue(
                context.path, context.settings, remote_identity=context.remote_identity
            )
            count, unreadable = catalogue.inspect_snapshot_metadata()
        except SnapshotBusyError:
            live = {"status": "busy"}
        except (OSError, ValueError, RuntimeError) as error:
            live = {"status": "unavailable", "error_type": type(error).__name__}
        else:
            live = {
                "status": "degraded" if unreadable else "ok",
                "readable_snapshot_count": count,
                "unreadable_snapshot_ids": list(unreadable),
            }
        if self._active() is not context:
            raise ValueError("The catalogue changed during the health check. Try again.")
        live["checked_at"] = datetime.now(timezone.utc).isoformat()
        return {"live": live, "last_refresh": last_refresh, "partial": live["status"] != "ok"}

    def list_snapshots(self, offset: int, limit: int) -> dict:
        context = self._active()
        return self._snapshot_page(context, context.snapshots, offset, limit)

    @staticmethod
    def _ranked_tags(snapshots: Iterable[Snapshot]) -> list[dict]:
        counts: Counter[str] = Counter()
        labels: dict[str, str] = {}
        for snapshot in snapshots:
            snapshot_tags = set()
            for value in snapshot.tags:
                label = value.strip()
                if label:
                    key = label.casefold()
                    labels.setdefault(key, label)
                    snapshot_tags.add(key)
            counts.update(snapshot_tags)

        ranked = sorted(counts, key=lambda key: (-counts[key], key))
        return [{"tag": labels[key], "snapshot_count": counts[key]} for key in ranked]

    def list_tags(self, offset: int, limit: int) -> dict:
        context = self._active()
        tags = self._ranked_tags(context.snapshots)
        return {
            "tags": tags[offset : offset + limit],
            "total": len(tags),
            "next_offset": offset + limit if offset + limit < len(tags) else None,
            "partial": bool(context.unreadable_ids),
            "unreadable_snapshot_ids": list(context.unreadable_ids),
        }

    def get_summary(self, tag_limit: int, backup_limit: int) -> dict:
        context = self._active()
        backups = [backup for backup in context.backups or () if backup.is_identified_backup]
        return {
            "snapshot_count": len(context.snapshots),
            "unreadable_snapshot_ids": list(context.unreadable_ids),
            "top_tags": self._ranked_tags(context.snapshots)[:tag_limit],
            "backup_count": len(backups) if context.backups is not None else None,
            "recent_backups": [_backup_metadata(backup) for backup in backups[:backup_limit]],
            "partial": bool(context.unreadable_ids) or context.backups is None,
        }

    def list_snapshot_backups(self, snapshot_id: str, offset: int, limit: int) -> dict:
        context = self._active()
        matches = [
            backup for backup in context.backups or () if backup.snapshot_id == snapshot_id
        ]
        return {
            "snapshot_id": snapshot_id,
            "backups": [
                {**_backup_metadata(backup), "is_export": backup.is_export}
                for backup in matches[offset : offset + limit]
            ],
            "total": len(matches) if context.backups is not None else None,
            "next_offset": offset + limit if offset + limit < len(matches) else None,
            "partial": context.backups is None,
        }

    def search_metadata(self, filters: SnapshotMetadataFilters, offset: int, limit: int) -> dict:
        context = self._active()
        return self._snapshot_page(context, filters.select(context.snapshots), offset, limit)

    @staticmethod
    def _snapshot_page(
        context: CatalogueContext, snapshots: Sequence[Snapshot], offset: int, limit: int
    ) -> dict:
        return {
            "snapshots": [_metadata(item) for item in snapshots[offset : offset + limit]],
            "total": len(snapshots),
            "next_offset": offset + limit if offset + limit < len(snapshots) else None,
            "partial": bool(context.unreadable_ids),
            "unreadable_snapshot_ids": list(context.unreadable_ids),
        }

    @staticmethod
    def _snapshot(context: CatalogueContext, snapshot_id: str) -> Snapshot:
        if snapshot_id in context.unreadable_ids:
            raise ValueError(
                "The snapshot exists but its metadata could not be loaded."
            )
        snapshot = next(
            (item for item in context.snapshots if item.id == snapshot_id), None
        )
        if snapshot is None:
            raise ValueError("Snapshot ID not found in the active catalogue.")
        return snapshot

    def get_snapshot(self, snapshot_id: str) -> dict:
        snapshot = self._snapshot(self._active(), snapshot_id)
        return {
            **_metadata(snapshot),
            "custom_fields": dict(snapshot.data),
            "folders": [
                {
                    "id": folder.folder_id,
                    "original_path": str(folder.original_path),
                    "stored_name": folder.directory_name,
                }
                for folder in snapshot.directories
            ],
        }

    @contextmanager
    def _catalogue_read(self, context: CatalogueContext) -> Iterator[SnapshotCatalogue]:
        """Bind a filesystem query to the active catalogue and report contention."""
        if not context.path.is_dir():
            raise ValueError("The active catalogue is unavailable.")
        catalogue = SnapshotCatalogue(
            context.path, context.settings, remote_identity=context.remote_identity
        )
        try:
            yield catalogue
        except SnapshotBusyError:
            raise ValueError("The catalogue is busy. Try again shortly.") from None
        if self._active() is not context:
            raise ValueError("The catalogue changed during the request. Try again.")

    def find_empty_or_unavailable_snapshots(self, offset: int, limit: int) -> dict:
        with self._catalogue_read(self._active()) as catalogue:
            issues = catalogue.inspect_stored_snapshot_contents()
        counts = Counter(issue["status"] for issue in issues)
        return {
            "snapshots": issues[offset : offset + limit],
            "counts": {"empty": counts["empty"], "unavailable": counts["unavailable"]},
            "total": len(issues),
            "next_offset": offset + limit if offset + limit < len(issues) else None,
        }

    def find_missing_sources(self, snapshot_id: str | None, offset: int, limit: int) -> dict:
        context = self._active()
        with self._catalogue_read(context) as catalogue:
            issues, checked, unreadable = catalogue.inspect_source_folders(snapshot_id)
        return {
            "issues": issues[offset : offset + limit],
            "checked_association_count": checked,
            "total": len(issues),
            "next_offset": offset + limit if offset + limit < len(issues) else None,
            "partial": bool(unreadable),
            "unreadable_snapshot_ids": unreadable,
        }

    def verify_snapshot_integrity(self, snapshot_id: str) -> dict:
        context = self._active()
        self._snapshot(context, snapshot_id)
        with self._catalogue_read(context) as catalogue:
            try:
                missing = catalogue.check_snapshot_integrity(snapshot_id)
            except SnapshotIntegrityError as error:
                raise ValueError(str(error)[:2000]) from None
        return {
            "snapshot_id": snapshot_id,
            "status": "readable_without_complete_manifests" if missing else "verified",
            "associations_without_manifest": missing,
            "partial": bool(missing),
        }

    def list_snapshot_files(self, snapshot_id: str, offset: int, limit: int) -> dict:
        context = self._active()
        self._snapshot(context, snapshot_id)
        with self._catalogue_read(context) as catalogue:
            entries, total = catalogue.list_snapshot_files(snapshot_id, offset, limit)
        return {
            "snapshot_id": snapshot_id,
            "entries": [{"relative_path": path, "type": kind} for path, kind in entries],
            "total": total,
            "next_offset": offset + limit if offset + limit < total else None,
        }

    def compare_snapshot_to_source(self, snapshot_id: str, offset: int, limit: int) -> dict:
        context = self._active()
        with self._catalogue_read(context) as catalogue:
            report = catalogue.compare_snapshot_with_local(snapshot_id, include_text_previews=False)

        counts = dict.fromkeys(("added", "removed", "modified"), 0)
        changes = []
        issues = []
        total = 0
        for folder in report.associations:
            if folder.error is not None:
                issues.append({"folder_id": folder.folder_id, "error": folder.error})
                continue
            for kind, files in (
                ("added", folder.added),
                ("removed", folder.removed),
                ("modified", folder.modified),
            ):
                counts[kind] += len(files)
                start = max(0, offset - total)
                stop = max(0, offset + limit - total)
                changes.extend(
                    {
                        "folder_id": folder.folder_id,
                        "relative_path": file.relative_path,
                        "type": kind,
                    }
                    for file in files[start:stop]
                )
                total += len(files)

        return {
            "snapshot_id": report.snapshot_id,
            "counts": counts,
            "changes": changes,
            "issues": issues,
            "partial": bool(issues),
            "next_offset": offset + limit if offset + limit < total else None,
        }

    def compare_snapshot(
        self, before: str, after: str, include_diff: bool, offset: int, limit: int
    ) -> dict:
        with self._catalogue_read(self._active()) as catalogue:
            return catalogue.compare_backups(before, after, include_diff, offset, limit)

    def search(
        self, query: str, mode: str, target: str, ids: list[str], offset: int, limit: int
    ) -> dict:
        if not query.strip():
            raise ValueError("Enter a non-empty search query.")
        if mode == "regex":
            try:
                regex.compile(query)
            except regex.error:
                raise ValueError("Invalid regular expression.") from None
        with self._lock:
            if self._active_searches >= self._search_limit:
                raise ValueError("Another MCP search is running.")
            self._active_searches += 1
        try:
            return self._search(query, mode, target, ids, offset, limit)
        finally:
            with self._lock:
                self._active_searches -= 1

    def _search(
        self, query: str, mode: str, target: str, ids: list[str], offset: int, limit: int
    ) -> dict:
        context = self._active()
        selected = set(ids)
        if not selected <= {item.id for item in context.snapshots}:
            raise ValueError("One or more selected snapshots are unavailable.")
        if not context.path.is_dir():
            raise ValueError("The active catalogue is unavailable.")
        catalogue = SnapshotCatalogue(
            context.path,
            context.settings,
            remote_identity=context.remote_identity,
        )
        deadline = monotonic() + 30
        limit = min(limit, context.max_results)
        params = SnapshotSearchParams(
            query=query,
            query_type=QueryType(mode),
            search_target=SearchTarget(target),
            regex_timeout_seconds=context.regex_timeout,
            max_line_preview_chars=500,
        )
        results = []
        problems = (
            []
            if selected
            else [{"snapshot_id": key, "reason": "unreadable"} for key in context.unreadable_ids]
        )
        remaining_skip = offset
        stopped = False
        for snapshot in context.snapshots:
            if selected and snapshot.id not in selected:
                continue
            if monotonic() >= deadline:
                stopped = True
                break
            try:
                root = catalogue.get_snap_directory_path(snapshot)
                if root is None:
                    raise FileNotFoundError
                page = catalogue.search_snapshot(
                    snapshot.id,
                    replace(
                        params, result_offset=remaining_skip, max_results=limit + 1 - len(results)
                    ),
                    on_progress=lambda *_: monotonic() < deadline,
                )
            except (OSError, ValueError, TimeoutError, RuntimeError) as error:
                problems.append({"snapshot_id": snapshot.id, "reason": type(error).__name__})
                continue
            remaining_skip = page.offset_remaining
            for match in page.results:
                if not match.file_path.is_relative_to(root):
                    continue
                results.append(
                    {
                        "snapshot_id": snapshot.id,
                        "snapshot_name": snapshot.name,
                        "relative_path": match.file_path.relative_to(root).as_posix(),
                        "line": match.line_number,
                        "preview": match.line_content,
                    }
                )
            if page.file_limit_exceeded:
                problems.append({"snapshot_id": snapshot.id, "reason": "file_limit"})
            if page.cancelled:
                stopped = True
                break
            if len(results) > limit:
                break
        page_limit_reached = len(results) > limit and offset + limit > MAX_SEARCH_OFFSET
        if self._active().path != context.path:
            raise ValueError("The catalogue changed during the search. Try again.")
        return {
            "matches": results[:limit],
            "next_offset": offset + limit
            if len(results) > limit and not page_limit_reached
            else None,
            "partial": bool(problems) or stopped or page_limit_reached,
            "page_limit_reached": page_limit_reached,
            "deadline_reached": stopped,
            "issues": problems,
        }
