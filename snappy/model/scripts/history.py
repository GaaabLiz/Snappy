"""Page execution records and retain the selected row."""

from snappy.core.scripts.history.inspection import (
    inspect_execution,
)
from snappy.core.scripts.recovery.publication import ExecutionPublications


def read_execution_history(
    history,
    *,
    page_index=0,
    search="",
    status="",
    selected_id=None,
    phase_ids=None,
    excluded_phase_ids=None,
):
    ExecutionPublications(history)
    entries, total_count = history.entries_page(
        limit=50,
        offset=page_index * 50,
        search=search,
        status=status,
        include_recovery=True,
        phase_ids=phase_ids,
        excluded_phase_ids=excluded_phase_ids,
    )
    if selected_id and not any(entry.id == selected_id for entry in entries):
        offset = history.entry_offset(
            selected_id,
            search=search,
            status=status,
            include_recovery=True,
            phase_ids=phase_ids,
            excluded_phase_ids=excluded_phase_ids,
        )
        if offset is not None:
            page_index = offset // 50
            entries, total_count = history.entries_page(
                limit=50,
                offset=page_index * 50,
                search=search,
                status=status,
                include_recovery=True,
            )
    detail = None
    if selected_id and any(entry.id == selected_id for entry in entries):
        entry = history.entry(selected_id)
        if entry is not None:
            detail = inspect_execution(entry)
    return entries, total_count, detail, page_index
