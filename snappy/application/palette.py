"""Semantic color roles for the Snappy interface."""

from enum import Enum

from PySide6.QtGui import QColor
from qfluentwidgets import isDarkTheme


class AppColor(Enum):
    ACCENT = ("#2acdb8", "#2acdb8")
    DOCUMENT_BACKGROUND = ("#f9f9f9", "#272727")
    EXECUTION_BACKGROUND = ("#f7f7f8", "#1c1c1e")
    CARD_SURFACE = ("#ffffff", "#252527")
    CARD_BORDER = ("#d9d9df", "#3b3b40")
    CONSOLE_BACKGROUND = ("#f2f2f5", "#141416")
    CONSOLE_TEXT = ("#202026", "#f4f4f5")
    CONSOLE_MUTED = ("#595963", "#a4a4ab")
    MUTED_LABEL = ("#5c5c5c", "#c8c8c8")
    COMMAND_ARGUMENT = ("#e5e9ef", "#3a3836")
    INACTIVE_BADGE = ("#e5e5e9", "#4b4b55")
    SUCCESS = ("#167831", "#6ccb80")
    ERROR = ("#b42335", "#ff99a4")
    STOP = ("#e5484d", "#e5484d")

    SCRIPT_INSPECTOR_HEADER = ("#eef1f7", "#303039")
    SCRIPT_INSPECTOR_BORDER = ("#c8cedb", "#50505b")

    SCRIPT_PURPLE = ("#6337a9", "#bea3ff")
    SCRIPT_BLUE = ("#235b91", "#8cbde8")
    SCRIPT_AMBER = ("#79530b", "#e8bb73")
    SCRIPT_TEAL = ("#096b65", "#70d4c2")
    SCRIPT_RED = ("#a82b48", "#ff9eb2")
    SCRIPT_INDIGO = ("#4354a4", "#a9b5ff")
    SCRIPT_GREEN = ("#27672c", "#9acb85")
    SCRIPT_CYAN = ("#17677c", "#86d9ec")
    SCRIPT_ROSE = ("#923871", "#eaa4d2")
    SCRIPT_ORANGE = ("#904019", "#ffae85")
    SCRIPT_LIME = ("#53660b", "#b9d778")
    SCRIPT_PLUM = ("#813c91", "#e4a6f1")
    SCRIPT_BROWN = ("#704b3a", "#deb6a3")
    SCRIPT_NEUTRAL = ("#525b70", "#c0c9df")

    SCRIPT_PURPLE_TILE = ("#eee4fc", "#342c46")
    SCRIPT_BLUE_TILE = ("#e2effb", "#283746")
    SCRIPT_AMBER_TILE = ("#f9edd8", "#403829")
    SCRIPT_TEAL_TILE = ("#dcf3ee", "#233b37")
    SCRIPT_RED_TILE = ("#fbe7ec", "#482c35")
    SCRIPT_INDIGO_TILE = ("#e9ecff", "#303650")
    SCRIPT_GREEN_TILE = ("#e5f2df", "#2f3c29")
    SCRIPT_CYAN_TILE = ("#dff3fa", "#263b44")
    SCRIPT_ROSE_TILE = ("#fae7f2", "#452f40")
    SCRIPT_ORANGE_TILE = ("#ffecdf", "#482f24")
    SCRIPT_LIME_TILE = ("#eef4d8", "#353d25")
    SCRIPT_PLUM_TILE = ("#f5e6f9", "#432d48")
    SCRIPT_BROWN_TILE = ("#f4e9e3", "#41332e")
    SCRIPT_NEUTRAL_TILE = ("#e9edf4", "#343946")

    def css(self) -> str:
        return self.value[isDarkTheme()]

    def color(self) -> QColor:
        return QColor(self.css())

    def pair(self) -> tuple[QColor, QColor]:
        light, dark = self.value
        return QColor(light), QColor(dark)
