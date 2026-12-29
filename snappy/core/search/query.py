"""Prepare literal and regular expression searches and their history parameters."""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from snappy.core.snap import QueryType, SearchTarget, SnapshotSearcher, SnapshotSearchParams


class InvalidRegexError(ValueError):
    """The regex query could not be compiled."""


def prepare_query(
    text: str,
    query_type: QueryType,
    search_target: SearchTarget,
    extensions: list[str],
    ignore_case: bool,
    match_whole_word: bool,
    *,
    include_hidden: bool,
    max_results: int,
    regex_timeout_seconds: float,
) -> tuple[SnapshotSearchParams, dict[str, object]]:
    is_text_query = query_type == QueryType.TEXT
    history_parameters: dict[str, object] = {
        "query_type": query_type.name,
        "search_target": search_target.name,
        "extensions": list(extensions),
        "ignore_case": ignore_case if is_text_query else False,
        "match_whole_word": match_whole_word if is_text_query else False,
    }
    effective_query = text
    effective_query_type = query_type
    effective_ignore_case = ignore_case if is_text_query else False
    if is_text_query and match_whole_word:
        escaped_query = re.escape(text)
        if ignore_case:
            escaped_query = f"(?fi:{escaped_query})"
        effective_query = rf"(?<!\w){escaped_query}(?!\w)"
        effective_query_type = QueryType.REGEX
        effective_ignore_case = False

    params = SnapshotSearchParams(
        query=effective_query,
        query_type=effective_query_type,
        search_target=search_target,
        extensions=extensions,
        ignore_case=effective_ignore_case,
        include_hidden=include_hidden,
        max_results=max_results,
        regex_timeout_seconds=regex_timeout_seconds,
    )
    return params, history_parameters


def expanded_query(params: SnapshotSearchParams) -> SnapshotSearchParams:
    return replace(params, max_files=params.max_files * 2)


def validate_query(params: SnapshotSearchParams) -> None:
    try:
        SnapshotSearcher.validate_query(params)
    except ValueError as error:
        raise InvalidRegexError(str(error)) from error


@dataclass(frozen=True)
class SavedQuery:
    query_type: QueryType
    search_target: SearchTarget
    extensions: list[str]
    ignore_case: bool
    match_whole_word: bool
    snapshot_ids: set[str] | None


def restore_query(parameters: dict, tr: Callable[[str], str]) -> SavedQuery:
    """Validate persisted options before applying any of them to the current scope."""
    query_type = QueryType[parameters["query_type"]]
    search_target = SearchTarget[parameters["search_target"]]
    extensions = parameters["extensions"]
    snapshot_ids = parameters["snapshot_ids"]
    ignore_case = parameters.get("ignore_case", False)
    match_whole_word = parameters.get("match_whole_word", False)
    if not isinstance(extensions, list) or not all(
        isinstance(extension, str) for extension in extensions
    ):
        raise ValueError(tr("Invalid extension filters"))
    if not isinstance(ignore_case, bool):
        raise ValueError(tr("Invalid case-insensitive search setting"))
    if not isinstance(match_whole_word, bool):
        raise ValueError(tr("Invalid whole-word search setting"))
    if snapshot_ids is not None and (
        not isinstance(snapshot_ids, list)
        or not all(isinstance(snapshot_id, str) for snapshot_id in snapshot_ids)
    ):
        raise ValueError(tr("Invalid snapshot selection"))
    return SavedQuery(
        query_type,
        search_target,
        extensions,
        ignore_case,
        match_whole_word,
        None if snapshot_ids is None else set(snapshot_ids),
    )
