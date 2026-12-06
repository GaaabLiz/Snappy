"""Apply the notification lifetime used by Snappy scripts."""

from pylizlib.qtfw.ui.notifications import notify as fluent_notify
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBar, InfoBarIcon


class ScriptNotifications:
    @staticmethod
    def notify(parent: QWidget, icon: InfoBarIcon, title: str, message: str) -> InfoBar:
        return fluent_notify(
            parent, icon, title, message, duration=-1 if icon == InfoBarIcon.ERROR else 6000
        )
