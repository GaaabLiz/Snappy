"""Formatting shared by Snappy's view components."""

from PySide6.QtCore import QDateTime, QLocale, Qt

from snappy.application.i18n import get_language


def format_long_datetime(value: str) -> str:
    """Format an ISO datetime using the active app language locale, preserving invalid input."""
    date = QDateTime.fromString(value, Qt.DateFormat.ISODate)
    if not date.isValid():
        return value
    locale = (
        QLocale(QLocale.Language.Italian, QLocale.Country.Italy)
        if get_language() == "it"
        else QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
    )
    return locale.toString(date, QLocale.FormatType.LongFormat)
