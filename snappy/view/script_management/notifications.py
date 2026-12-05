"""Fluent notifications shared by script views and their controller."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBar, InfoBarIcon, InfoBarPosition


def notify(parent: QWidget, icon: InfoBarIcon, title: str, message: str) -> InfoBar:
    bar = InfoBar(
        icon,
        title,
        message,
        orient=Qt.Orientation.Vertical,
        isClosable=True,
        duration=-1 if icon == InfoBarIcon.ERROR else 6000,
        position=InfoBarPosition.TOP_RIGHT,
        parent=parent,
    )
    bar.titleLabel.setTextFormat(Qt.TextFormat.PlainText)
    bar.contentLabel.setTextFormat(Qt.TextFormat.PlainText)
    bar.show()
    return bar
