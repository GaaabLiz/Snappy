"""Aggregate search outcomes in execution order."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from snappy.core.snap import Snapshot, SnapshotSearchReport, SnapshotSearchResult


@dataclass
class SearchOutcome:
    """Cancellation and the display messages for each failed or limited snapshot."""

    cancelled: bool = False
    failures: list[tuple[str, str]] = field(default_factory=list)
    limited: list[tuple[str, str]] = field(default_factory=list)
    file_limit_exceeded: bool = False
    timed_out: bool = False


@dataclass(frozen=True)
class SearchCompletion:
    snapshot_id: str | None
    report: SnapshotSearchReport
    failure: str | None


def aggregate(
    completions: Iterable[SearchCompletion],
    snapshots: Mapping[str, Snapshot],
    outcome: SearchOutcome,
    tr: Callable[[str], str],
) -> list[tuple[Snapshot, list[SnapshotSearchResult]]]:
    groups = []
    for completion in completions:
        snapshot_id = completion.snapshot_id
        snapshot = snapshots.get(snapshot_id) if snapshot_id is not None else None
        snapshot_name = (
            snapshot.name if snapshot is not None else snapshot_id or tr("Unknown snapshot")
        )
        report = completion.report
        if snapshot is not None and report.results:
            groups.append((snapshot, report.results))
        outcome.cancelled |= report.cancelled

        if completion.failure is not None:
            outcome.failures.append((snapshot_name, completion.failure))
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
