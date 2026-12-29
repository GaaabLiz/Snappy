import re
from pathlib import Path

from pylizlib.qtfw.util.ui import UiUtils
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QVBoxLayout
from qfluentwidgets import FluentStyleSheet, PrimaryPushButton, PushButton

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.snap import Snapshot
from snappy.core.snap.operations.destinations import validate_destructive_destinations
from snappy.domain.data import SnappyData
from snappy.model.catalogue.forms import SnapshotFormData
from snappy.view.catalogue.editing.tabs import DialogConfigTabs


class DialogConfig(QDialog):
    """
    Dialog window for creating or editing a snapshot configuration.
    It contains tabs for detailed information and associated directories.
    """

    signal_payload = Signal(dict, bool)

    def __init__(
        self,
        snappy_data: SnappyData | None,
        edit_mode: bool = False,
        edit_data: Snapshot | None = None,
        parent=None,
        *,
        catalogue_path: Path | None = None,
    ):
        """
        Initialize the DialogConfig window.

        :param snappy_data: The latest dashboard data, when available.
        :param edit_mode: True if editing an existing snapshot, False for creating a new one.
        :param edit_data: The snapshot data to edit, required if edit_mode is True.
        :param parent: The parent widget.
        :param catalogue_path: Current catalogue root for installation destination checks.
        """
        super().__init__(parent)

        # Initialize variables
        self.edit_mode = edit_mode
        self.edit_data: Snapshot | None = edit_data
        self.snappy_data = snappy_data
        self.output_data: SnapshotFormData | None = None
        self.catalogue_path = catalogue_path or Path(app_settings.get(AppSettings.catalogue_path))

        # Global dialog settings
        self.setWindowTitle(self.__get_dialog_text())
        self.resize(900, 550)

        # Global layout settings
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.content_layout.setContentsMargins(50, 0, 50, 50)
        self.content_layout.setSpacing(30)

        # Create widgets
        self.__tabs = DialogConfigTabs(
            self.snappy_data,
            self.edit_data,
            include_unconfigured_fields=not self.edit_mode and self.edit_data is not None,
        )
        self.__btn_layout = self.__get_btn_layout()

        # Track combined modification state
        self._form_modified = False
        self._directories_modified = False

        # Connect signals from tabs
        self.__tabs.tab_details.signal_data_changed.connect(self._on_form_changed)
        self.__tabs.tab_directories.signal_data_changed.connect(self._on_directories_changed)

        # Add widgets to layout
        self.content_layout.addWidget(self.__tabs)
        self.content_layout.addLayout(self.__btn_layout)

        FluentStyleSheet.DIALOG.apply(self)

    def __get_dialog_text(self):
        """
        Determine the appropriate title text for the dialog based on its current mode.

        :return: A localized string for the dialog title.
        """
        if not self.edit_mode:
            return tr("Duplicate configuration") if self.edit_data else tr("Create configuration")
        config_name = self.edit_data.name if self.edit_data else ""
        return tr("Edit a configuration") + (f": {config_name}" if config_name else "")

    def _on_form_changed(self, changed: bool):
        """
        Handle modification state changes from the details form.

        :param changed: True if the form data has been modified.
        """
        self._form_modified = changed
        self._update_button_state()

    def _on_directories_changed(self, changed: bool):
        """
        Handle modification state changes from the directories tab.

        :param changed: True if the directories data has been modified.
        """
        self._directories_modified = changed
        self._update_button_state()

    def _update_button_state(self):
        """
        Update the enabled state of the create/save button based on form and directories
        modifications.
        The button is enabled if there are modifications in either the form OR the directories.
        """
        enabled = not self.edit_mode or self._form_modified or self._directories_modified
        self.btn_create.setEnabled(enabled)

    def __get_btn_layout(self):
        """
        Create and configure the button layout for accepting or rejecting the dialog.

        :return: A QVBoxLayout containing the primary action buttons.
        """
        # Create button layout
        btn_layout = QVBoxLayout()
        btn_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        btn_layout.setSpacing(5)
        # Create accept button
        btn_create_text = tr("CREATE SNAPSHOT") if not self.edit_mode else tr("SAVE CHANGES")
        self.btn_create = PrimaryPushButton(btn_create_text, self)
        self.btn_create.setMaximumWidth(600)
        self.btn_create.setEnabled(False) if self.edit_mode else None
        self.btn_create.clicked.connect(self.__handle_accept)
        btn_layout.addWidget(self.btn_create)
        # Create close button
        btn_close = PushButton(tr("CLOSE"), self)
        btn_close.setMaximumWidth(600)
        btn_layout.addWidget(btn_close)
        btn_close.clicked.connect(self.reject)

        return btn_layout

    def __handle_accept(self):
        """
        Validate input and emit the resulting payload data when the dialog is accepted.
        """
        data = self.__tabs.get_actual_data()
        if data is None:
            UiUtils.show_message(
                tr("Error"), tr("An error occurred while creating the data."), self
            )
            return
        if data["name"].strip() == "":
            UiUtils.show_message(tr("Error"), tr("The 'Name' field cannot be empty."), self)
            return

        invalid_chars = r'[<>:"/\\|?*]'
        if re.search(invalid_chars, data["name"]):
            UiUtils.show_message(
                tr("Error"), tr("The name contains invalid characters for a folder."), self
            )
            return

        if not data["directories"] or len(data["directories"]) == 0:
            UiUtils.show_message(
                tr("Error"),
                tr("At least one folder must be associated with the configuration."),
                self,
            )
            return

        if not self.edit_mode or data["directories_changed"]:
            try:
                validate_destructive_destinations(
                    ((str(number), path) for number, path in enumerate(data["directories"], 1)),
                    catalogue_path=self.catalogue_path,
                    origin_os=self.edit_data.os_created if self.edit_data else None,
                    operation="install snapshot",
                )
            except (OSError, RuntimeError, ValueError) as error:
                UiUtils.show_message(
                    tr("Error"),
                    tr(
                        "The selected folders cannot be used for installation. {error}",
                        error=str(error),
                    ),
                    self,
                )
                return

        self.signal_payload.emit(data, self.edit_mode)
        self.output_data = data
        self.accept()
