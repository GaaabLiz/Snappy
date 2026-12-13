"""Snappy labels for pylizlib's reusable aligned text diff dialog."""

from collections.abc import Iterable

from pylizlib.qtfw.ui import AlignedTextDiffLine, AlignedTextDiffWindow
from PySide6.QtWidgets import QWidget

from snappy.application.i18n import tr


class SnapshotFileDiffWindow(AlignedTextDiffWindow):
    """Display snapshot and local text in a resizable native window."""

    def __init__(
        self,
        relative_path: str,
        snapshot_lines: Iterable[AlignedTextDiffLine],
        local_lines: Iterable[AlignedTextDiffLine],
        parent: QWidget,
        *,
        load_incrementally: bool = False,
        delete_on_close: bool = False,
    ):
        super().__init__(
            relative_path,
            parent,
            left_lines=snapshot_lines,
            right_lines=local_lines,
            left_heading="Snapshot version",
            right_heading="Local version",
            window_title=tr("File differences — {path}", path=relative_path),
            translate=tr,
            load_incrementally=load_incrementally,
            delete_on_close=delete_on_close,
        )
