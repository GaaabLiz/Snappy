"""Formatting shared by Snappy's view components."""

from PySide6.QtCore import QDateTime, QLocale, Qt


def format_long_datetime(value: str) -> str:
    """Format an ISO datetime using the current Qt locale, preserving invalid input."""
    date = QDateTime.fromString(value, Qt.DateFormat.ISODate)
    return QLocale().toString(date, QLocale.FormatType.LongFormat) if date.isValid() else value
