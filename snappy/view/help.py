from pylizlib.qtfw.ui import HelpDetailsDialog, HelpTopicCard
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget
from qfluentwidgets import AdaptiveFlowLayout, FluentIcon

from snappy.application.i18n import tr
from snappy.view.common.frame import SnappyQFrame


class HelpGuideCard(HelpTopicCard):
    """Keep Snappy's card name and identifier while reusing the shared layout."""

    def __init__(
        self,
        card_id: str,
        icon: FluentIcon,
        title: str,
        subtitle: str,
        content: str,
        parent: QWidget | None = None,
    ):
        super().__init__(card_id, icon, title, subtitle, content, parent)
        self.card_id = card_id


class HelpDetailDialog(HelpDetailsDialog):
    """Use Snappy translations for the shared help details dialog."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        details: str,
        parent: QWidget | None = None,
    ):
        super().__init__(title, subtitle, details, parent, translate=tr)


class HelpView(SnappyQFrame):
    """
    Main view representing the Help module.
    Displays a grid of help guide cards that users can click to see details.
    """

    signal_card_clicked = Signal(str)

    def __init__(self, parent=None):
        """
        Initialize the HelpView.

        :param parent: Parent widget.
        """
        super().__init__(
            name=tr("Help"),
            parent=parent,
            subtitle=tr("A complete guide to every screen and workflow in Snappy."),
        )
        self.__setup_ui()

    def __setup_ui(self):
        """
        Set up the UI layout.
        """
        self.install_label_title()

        scroll_layout = self.get_scroll_layout()

        self.cards_container = QWidget(self)
        self.cards_layout = AdaptiveFlowLayout(self.cards_container)
        self.cards_layout.setContentsMargins(4, 8, 4, 8)
        self.cards_layout.setHorizontalSpacing(12)
        self.cards_layout.setVerticalSpacing(12)
        self.cards_layout.setWidgetMinimumWidth(320)
        self.cards_layout.setWidgetMaximumWidth(560)

        scroll_layout.addWidget(self.cards_container)
        scroll_layout.addStretch(1)
        self.install_scroll_on(self.master_layout)

    def set_cards(self, cards):
        """
        Populate the UI layout with help guide cards.

        :param cards: List of card tuples.
        """
        for i in reversed(range(self.cards_layout.count())):
            widget = self.cards_layout.itemAt(i).widget()
            if widget:
                widget.setParent(None)

        icon_map = {
            "info": FluentIcon.INFO,
            "home": FluentIcon.HOME,
            "book_shelf": FluentIcon.BOOK_SHELF,
            "search": FluentIcon.SEARCH,
            "setting": FluentIcon.SETTING,
            "history": FluentIcon.HISTORY,
            "save": FluentIcon.SAVE,
            "sync": FluentIcon.SYNC,
            "help": FluentIcon.HELP,
        }

        for card_id, icon_name, title, subtitle, content in cards:
            icon = icon_map.get(icon_name, FluentIcon.INFO)
            card = HelpGuideCard(card_id, icon, title, subtitle, content, self.cards_container)
            card.signal_clicked.connect(self.signal_card_clicked)
            self.cards_layout.addWidget(card)

    def show_details_dialog(self, title: str, subtitle: str, details: str):
        """
        Show the details dialog for the selected help card.

        :param title: The title of the help topic.
        :param subtitle: The subtitle of the help topic.
        :param details: The detailed text of the help topic.
        """
        dialog = HelpDetailDialog(title, subtitle, details, self)
        dialog.exec()
