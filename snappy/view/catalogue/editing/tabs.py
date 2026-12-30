from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.qtfw.util.ui import UiUtils
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import SegmentedWidget

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.catalogue.custom_fields import CustomField
from snappy.core.snap import Snapshot

if TYPE_CHECKING:
    from snappy.model.dashboard import SnappyData
from snappy.model.catalogue.forms import SnapshotFormData
from snappy.view.catalogue.editing.details import TabDetails
from snappy.view.catalogue.editing.directories import TabDirectories


class DialogConfigTabs(QWidget):
    """
    A widget that provides a tabbed interface for configuring a snapshot.
    It contains two main tabs: 'Details' for snapshot metadata and 'Folders' for directory
    selection.
    """

    def __init__(
        self,
        snappy_data: SnappyData | None,
        payload_data: Snapshot | None = None,
        *,
        include_unconfigured_fields: bool = False,
    ):
        """
        Initializes the DialogConfigTabs widget.

        Args:
            snappy_data (SnappyData | None): The latest dashboard data, when available.
            payload_data (Snapshot | None, optional): An existing snapshot to edit.
                If None, the dialog acts in creation mode. Defaults to None.
            include_unconfigured_fields (bool): Expose historical keys as text fields.
        """
        super().__init__()
        self.payload_data: Snapshot | None = payload_data

        # struttura principale
        self.pivot = SegmentedWidget(self)
        self.stackedWidget = QStackedWidget(self)
        self.vBoxLayout = QVBoxLayout(self)

        # Creo i tabs
        custom_fields = app_settings.get(AppSettings.snap_custom_data)
        if payload_data is not None and include_unconfigured_fields:
            configured = {field.key for field in custom_fields}
            custom_fields = (
                *custom_fields,
                *(CustomField(key) for key in payload_data.data if key not in configured),
            )
        self.tab_details = TabDetails(
            self.payload_data,
            app_settings.get(AppSettings.config_tags),
            custom_fields,
        )
        self.tab_directories = TabDirectories(
            self.payload_data, app_settings.get(AppSettings.starred_dirs)
        )

        # Aggiungo i tabs al pivot
        self.__add_sub_interface(self.tab_details, "details", tr("Details"))
        self.__add_sub_interface(self.tab_directories, "directories", tr("Folders"))

        # Aggiungo tutto al layout principale
        self.vBoxLayout.addWidget(self.pivot)
        self.vBoxLayout.addWidget(self.stackedWidget)
        self.vBoxLayout.setContentsMargins(30, 10, 30, 30)

        # Impostazioni globali del pivot
        self.stackedWidget.setCurrentWidget(self.tab_details)
        self.pivot.setCurrentItem(self.tab_details.objectName())
        self.pivot.currentItemChanged.connect(self._switch_tab)

    def _switch_tab(self, key: str):
        page = self.findChild(QWidget, key)
        if page is not None:
            self.stackedWidget.setCurrentWidget(page)

    def __add_sub_interface(self, widget: QWidget, objectName, text):
        """
        Helper method to add a new tab to the stacked widget and the segmented control pivot.

        Args:
            widget (QWidget): The widget to be added as a tab.
            objectName (str): The object name which acts as the route key for the pivot.
            text (str): The display text for the tab in the pivot.
        """
        widget.setObjectName(objectName)
        self.stackedWidget.addWidget(widget)
        self.pivot.addItem(routeKey=objectName, text=text)

    def get_actual_data(self) -> SnapshotFormData | None:
        """Collect the form values from both tabs, or return None on failure."""
        try:
            return {
                "id": self.tab_details.form_id_value.text(),
                "name": self.tab_details.form_name_input.text(),
                "desc": self.tab_details.form_desc_input.text(),
                "tags": self.tab_details.form_tags_input.get_items(),
                "custom_data": self.tab_details.get_custom_data(),
                "custom_data_remove": self.tab_details.get_removed_custom_keys(),
                "directories": [d.__str__() for d in self.tab_directories.directories],
                "folder_ids": self.tab_directories.folder_ids,
                "directories_changed": self.tab_directories.directories_changed,
            }
        except Exception as e:
            logger.error(e)
            UiUtils.show_message(
                tr("Error"), tr("An error occurred while collecting the data."), self
            )
            return None
