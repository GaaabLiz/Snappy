from collections import defaultdict
from pathlib import Path

from pylizlib.core.data.text.encoding import EncodingDetector

from snappy.core.snap import SnapshotSearchResult


def _read_full_lines(path: Path, line_numbers: set[int]) -> dict[int, str]:
    """Read requested original lines for previews bounded by the search engine."""
    if not line_numbers:
        return {}

    decision = EncodingDetector().detect(path, preferred_encoding=None)
    if decision.binary:
        return {}

    def read_lines(encoding: str, errors: str) -> dict[int, str]:
        lines = {}
        with path.open("r", encoding=encoding, errors=errors, newline=None) as stream:
            for number, line in enumerate(stream, 1):
                if number in line_numbers:
                    lines[number] = line.removesuffix("\n")
                    if len(lines) == len(line_numbers):
                        break
        return lines

    strict_encodings = {"utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32"}
    errors = "strict" if decision.encoding in strict_encodings else "replace"
    try:
        return read_lines(decision.encoding, errors)
    except UnicodeDecodeError:
        if decision.encoding in {"utf-8", "utf-8-sig"}:
            return read_lines("cp1252", "replace")
        raise


def read_truncated_result_lines(
    results: list[SnapshotSearchResult],
) -> dict[tuple[str, int], str]:
    """Recover full lines only when a stored search preview contains truncation markers."""
    requested: defaultdict[Path, set[int]] = defaultdict(set)
    for result in results:
        if result.line_number is not None and "…" in (result.line_content or ""):
            requested[Path(result.file_path)].add(result.line_number)

    full_lines = {}
    for path, line_numbers in requested.items():
        try:
            full_lines.update(
                {
                    (str(path), number): line
                    for number, line in _read_full_lines(path, line_numbers).items()
                }
            )
        except (OSError, UnicodeError, ValueError):
            continue
    return full_lines
