"""Font selection shared by the shell command editor and execution console."""

from PySide6.QtGui import QFont, QFontDatabase

from snappy.application.app import AppSettings, app_settings


def script_text_font() -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPointSize(app_settings.get(AppSettings.script_font_size))
    return font
