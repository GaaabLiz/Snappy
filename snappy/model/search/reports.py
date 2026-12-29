"""Collect search matches and completion details from the worker reports."""

from collections.abc import Iterable, Mapping

from pylizlib.qt.handler.operation_core import Operation

from snappy.application.i18n import tr
from snappy.core.search.reports import SearchCompletion, SearchOutcome, aggregate
from snappy.core.snap import Snapshot, SnapshotSearchReport, SnapshotSearchResult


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

    def completions():
        for operation in operations:
            failure = None
            if operation.is_failed():
                failure = (
                    str(operation.error).strip()
                    if operation.error
                    else tr("No error details available.")
                )
            yield SearchCompletion(
                operation_snapshot_ids.get(operation.id),
                operation_search_report(operation),
                failure,
            )

    return aggregate(completions(), snapshots, outcome, tr)
