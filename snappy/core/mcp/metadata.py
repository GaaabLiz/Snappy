"""Filters for searching snapshot metadata in a published catalogue view."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from snappy.core.snap import Snapshot


@dataclass(frozen=True)
class SnapshotMetadataFilters:
    query: str | None = None
    platform: str | None = None
    tags: tuple[str, ...] = ()
    author: str | None = None
    created_from: date | None = None
    created_to: date | None = None
    modified_from: date | None = None
    modified_to: date | None = None

    def select(self, snapshots: Iterable[Snapshot]) -> list[Snapshot]:
        """Match every supplied filter and retain the catalogue's snapshot ID order."""
        for start, end in (
            (self.created_from, self.created_to),
            (self.modified_from, self.modified_to),
        ):
            if start is not None and end is not None and start > end:
                raise ValueError("A date range must start on or before its end date.")

        query = self._normalize(self.query)
        platform = self._normalize(self.platform)
        author = self._normalize(self.author)
        tags = {self._normalize(tag) for tag in self.tags}
        if "" in tags:
            raise ValueError("Tags must contain at least one non-whitespace character.")

        def matches(snapshot: Snapshot) -> bool:
            if platform and platform != self._normalize(snapshot.os_created):
                return False
            if author and author not in self._normalize(snapshot.author):
                return False
            if tags and not tags <= {self._normalize(tag) for tag in snapshot.tags}:
                return False
            if query and not any(
                query in self._normalize(value)
                for value in (
                    snapshot.id,
                    snapshot.name,
                    snapshot.desc,
                    snapshot.author,
                    *snapshot.tags,
                )
            ):
                return False
            return self._in_range(
                snapshot.date_created.date(), self.created_from, self.created_to
            ) and self._in_range(
                snapshot.date_modified.date() if snapshot.date_modified else None,
                self.modified_from,
                self.modified_to,
            )

        return [snapshot for snapshot in snapshots if matches(snapshot)]

    @staticmethod
    def _normalize(value: str | None) -> str:
        return (value or "").strip().casefold()

    @staticmethod
    def _in_range(value: date | None, start: date | None, end: date | None) -> bool:
        if start is None and end is None:
            return True
        return (
            value is not None
            and (start is None or value >= start)
            and (end is None or value <= end)
        )
