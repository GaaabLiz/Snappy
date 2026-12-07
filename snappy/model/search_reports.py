"""Collect search matches and completion details from the worker reports."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from pylizlib.core.os.snap import Snapshot, SnapshotSearchReport, SnapshotSearchResult
from pylizlib.qt.handler.operation_core import Operation

from snappy.application.i18n import tr


@dataclass
class SearchOutcome:
    """Cancellation and the display messages for each failed or limited snapshot."""

    cancelled: bool = False
    failures: list[tuple[str, str]] = field(default_factory=list)
    limited: list[tuple[str, str]] = field(default_factory=list)
    file_limit_exceeded: bool = False
    timed_out: bool = False


def operation_search_report(operation: Operation) -> SnapshotSearchReport:
    """Read the single task's search report or return an empty one."""
    results = operation.get_task_results()
    if results and isinstance(results[0], SnapshotSearchReport):
        return results[0]
    return SnapshotSearchReport([])


def collect_search_results(
    operations: Iterable[Operation],
    snapshots: Mapping[str, Snapshot],
    operation_snapshot_ids: Mapping[str, str],
    outcome: SearchOutcome,
) -> list[tuple[Snapshot, list[SnapshotSearchResult]]]:
    """Group matches in runner order and accumulate the outcome as each report is read."""
    groups = []
    for operation in operations:
        snapshot_id = operation_snapshot_ids.get(operation.id)
        snapshot = snapshots.get(snapshot_id)
        snapshot_name = (
            snapshot.name if snapshot is not None else snapshot_id or tr("Unknown snapshot")
        )
        report = operation_search_report(operation)
        if snapshot is not None and report.results:
            groups.append((snapshot, report.results))
        outcome.cancelled |= report.cancelled

        if operation.is_failed():
            cause = (
                str(operation.error).strip()
                if operation.error
                else tr("No error details available.")
            )
            outcome.failures.append((snapshot_name, cause))
        if report.result_limit_exceeded:
            outcome.limited.append(
                (snapshot_name, tr("More matches were found than can be displayed."))
            )
        if report.file_limit_exceeded:
            outcome.file_limit_exceeded = True
            outcome.limited.append(
                (snapshot_name, tr("The file limit was reached. Some files were skipped."))
            )
    return groups
