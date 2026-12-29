from pylizlib.core.data.gen import gen_random_string
from pylizlib.qtfw.widgets.input import MultiSelectionComboBox
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QFormLayout, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, ComboBox, LineEdit, MessageBox

from snappy.application.app import snap_settings
from snappy.application.i18n import tr
from snappy.core.catalogue.custom_fields import CustomField
from snappy.core.snap import Snapshot

FORM_FIELD_WIDTH = 500


class TabDetails(QWidget):
    """
    Widget containing the details form for a snapshot configuration.
    Allows editing properties like name, description, tags, and custom data.
    """

    signal_data_changed = Signal(bool)

    def __init__(
        self,
        payload_data: Snapshot | None = None,
        tags: list[str] = [],
        custom_fields: tuple[CustomField, ...] = (),
    ):
        """
        Initialize the TabDetails widget.

        :param payload_data: Existing snapshot data to populate the form with, if in edit mode.
        :param tags: Available tags for the snapshot.
        :param custom_fields: Local field definitions used to build the form.
        """
        super().__init__()
        self.payload_data: Snapshot | None = payload_data
        self.tags = list(tags)
        if self.payload_data:
            self.tags.extend(tag for tag in (self.payload_data.tags or []) if tag not in self.tags)
        self.content_layout = QVBoxLayout(self)
        self.custom_fields = custom_fields
        self.custom_data_inputs: dict[str, LineEdit | ComboBox] = {}

        # Form layout
        self.form_layout = QFormLayout()
        self.form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.form_layout.setFormAlignment(Qt.AlignmentFlag.AlignCenter)
        self.form_layout.setSpacing(20)

        # Create form fields
        self.__create_fields(self.tags)

        # Add to main layout
        self.content_layout.addLayout(self.form_layout)
        self.content_layout.addStretch()

        # If in edit mode, populate the fields
        if self.payload_data:
            self.__populate_fields()
            self._capture_initial_state()
            self._connect_change_signals()

    def __create_fields(self, tags: list[str]):
        """
        Dynamically create UI fields for the form based on configuration.

        :param tags: A list of tags available for selection.
        """
        # ID Field
        self.form_id_label = BodyLabel(tr("ID:"), self)
        self.form_id_value = LineEdit()
        self.form_id_value.setText(gen_random_string(snap_settings.snap_id_length))
        self.form_id_value.setReadOnly(True)
        self.form_id_value.setFixedWidth(FORM_FIELD_WIDTH)
        self.form_layout.addRow(self.form_id_label, self.form_id_value)

        # Name Field
        self.form_name_label = BodyLabel(tr("Name:"), self)
        self.form_name_input = LineEdit()
        self.form_name_input.setFixedWidth(FORM_FIELD_WIDTH)
        self.form_layout.addRow(self.form_name_label, self.form_name_input)

        # Description Field
        self.form_desc_label = BodyLabel(tr("Description:"), self)
        self.form_desc_input = LineEdit()
        self.form_desc_input.setFixedWidth(FORM_FIELD_WIDTH)
        self.form_layout.addRow(self.form_desc_label, self.form_desc_input)

        # Tags Field
        self.form_tags_label = BodyLabel(tr("Tags:"), self)
        self.form_tags_input = MultiSelectionComboBox(self)
        self.form_tags_input.addItems(tags)
        self.form_tags_input.setFixedWidth(FORM_FIELD_WIDTH)
        self.form_tags_input.setPlaceholderText(tr("Add tag..."))
        self.form_layout.addRow(self.form_tags_label, self.form_tags_input)

        self.form_tags_input.installEventFilter(self)

        # Custom Fields
        for field in self.custom_fields:
            if field.kind == "enum":
                widget = ComboBox()
                widget.addItem(tr("No value"))
                for value in field.values:
                    widget.addItem(value, userData=value)
                old_value = self.payload_data.data.get(field.key) if self.payload_data else None
                if old_value:
                    index = widget.findData(old_value)
                    if index < 0:
                        widget.addItem(
                            tr("Historical value: {value}", value=old_value), userData=old_value
                        )
                        index = widget.count() - 1
                    widget.setCurrentIndex(index)
            else:
                widget = LineEdit()
                if self.payload_data:
                    widget.setText(self.payload_data.data.get(field.key, ""))
            widget.setFixedWidth(FORM_FIELD_WIDTH)
            label = BodyLabel(f"{field.key}:", self)
            label.setTextFormat(Qt.TextFormat.PlainText)
            self.form_layout.addRow(label, widget)
            self.custom_data_inputs[field.key] = widget

    def eventFilter(self, obj, event):
        """
        Event filter to handle specific UI events on widgets, like empty tags feedback.
        """
        if obj == self.form_tags_input and event.type() == QEvent.Type.MouseButtonPress:
            if not self.tags:
                w = MessageBox(
                    tr("No tags"),
                    tr("No tags found. Please create them in the Settings."),
                    self.window(),
                )
                w.setWindowModality(Qt.WindowModality.ApplicationModal)
                w.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
                w.yesButton.hide()
                w.cancelButton.setText(tr("Close"))
                w.exec()
                return True
        return super().eventFilter(obj, event)

    def __populate_fields(self):
        """
        Populate the form fields using the provided payload data.
        """
        if not self.payload_data:
            return
        self.form_id_value.setText(self.payload_data.id)
        self.form_name_input.setText(self.payload_data.name)
        self.form_desc_input.setText(self.payload_data.desc)
        self.form_tags_input.setCheckedItems(self.payload_data.tags)

    def _capture_initial_state(self):
        """
        Capture the initial state of the form fields to determine if modifications occurred.
        """
        self._initial = self._form_state()

    def _connect_change_signals(self):
        """
        Connect value changed signals of inputs to trigger change evaluation.
        """
        self.form_name_input.textChanged.connect(self._on_changed)
        self.form_desc_input.textChanged.connect(self._on_changed)
        self.form_tags_input.selectionChanged.connect(lambda _: self._on_changed())
        for widget in self.custom_data_inputs.values():
            if isinstance(widget, ComboBox):
                widget.currentIndexChanged.connect(self._on_changed)
            else:
                widget.textChanged.connect(self._on_changed)

    def _on_changed(self):
        """
        Evaluate if the current form state differs from the initial one and emit the
        signal_data_changed signal.
        """
        self.signal_data_changed.emit(self._form_state() != self._initial)

    def _form_state(self):
        return (
            self.form_name_input.text(),
            self.form_desc_input.text(),
            set(self.form_tags_input.get_items()),
            self.get_custom_data(),
            self.get_removed_custom_keys(),
        )

    def get_custom_data(self) -> dict[str, str]:
        """Collect text fields and explicitly selected enum values."""
        values = {}
        for key, widget in self.custom_data_inputs.items():
            value = widget.currentData() if isinstance(widget, ComboBox) else widget.text()
            if isinstance(value, str):
                values[key] = value
        return values

    def get_removed_custom_keys(self) -> tuple[str, ...]:
        """Identify stored enum values that the user explicitly cleared."""
        if not self.payload_data:
            return ()
        return tuple(
            key
            for key, widget in self.custom_data_inputs.items()
            if isinstance(widget, ComboBox)
            and widget.currentData() is None
            and self.payload_data.data.get(key)
        )
