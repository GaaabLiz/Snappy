"""Qt and QFluentWidgets Italian translator helpers for Snappy."""

from __future__ import annotations

from PySide6.QtCore import QLibraryInfo, QLocale, QObject, QTranslator

_QFW_IT_CONTEXT_TRANSLATIONS: dict[tuple[str, str], str] = {
    ("SwitchButton", "On"): "Attivo",
    ("SwitchButton", "Off"): "Disattivo",
    ("SwitchSettingCard", "On"): "Attivo",
    ("SwitchSettingCard", "Off"): "Disattivo",
    ("NavigationPanel", "Back"): "Indietro",
    ("NavigationPanel", "Open Navigation"): "Apri navigazione",
    ("NavigationPanel", "Close Navigation"): "Chiudi navigazione",
    ("PipsPager", "Next Page"): "Pagina successiva",
    ("PipsPager", "Previous Page"): "Pagina precedente",
    ("PlayButton", "Play"): "Riproduci",
    ("PlayButton", "Pause"): "Pausa",
    ("VolumeView", "Mute"): "Disattiva audio",
    ("VolumeView", "Unmute"): "Riattiva audio",
    ("CalendarPicker", "Pick a date"): "Seleziona una data",
    ("ColorDialog", "Edit Color"): "Modifica colore",
    ("ColorDialog", "Red"): "Rosso",
    ("ColorDialog", "Green"): "Verde",
    ("ColorDialog", "Blue"): "Blu",
    ("ColorDialog", "Opacity"): "Opacità",
    ("ColorPickerButton", "Choose "): "Scegli ",
    ("CustomColorSettingCard", "Choose color"): "Scegli colore",
    ("CustomColorSettingCard", "Custom color"): "Colore personalizzato",
    ("CustomColorSettingCard", "Default color"): "Colore predefinito",
    ("FolderListDialog", "Done"): "Fatto",
    ("FolderListDialog", "Choose folder"): "Scegli cartella",
    ("FolderListSettingCard", "Add folder"): "Aggiungi cartella",
    ("FolderListSettingCard", "Choose folder"): "Scegli cartella",
    ("AMTimePicker", "hour"): "ora",
    ("AMTimePicker", "minute"): "minuto",
    ("AMTimePicker", "second"): "secondo",
    ("TimePicker", "hour"): "ora",
    ("TimePicker", "minute"): "minuto",
    ("TimePicker", "second"): "secondo",
    ("DatePicker", "day"): "giorno",
    ("DatePicker", "month"): "mese",
    ("DatePicker", "year"): "anno",
}

_QFW_IT_COMMON_TRANSLATIONS: dict[str, str] = {
    "OK": "OK",
    "Cancel": "Annulla",
    "Copy": "Copia",
    "Cut": "Taglia",
    "Paste": "Incolla",
    "Select all": "Seleziona tutto",
    "On": "Attivo",
    "Off": "Disattivo",
    "Choose folder": "Scegli cartella",
    "Add folder": "Aggiungi cartella",
    "Are you sure you want to delete the folder?": "Sei sicuro di voler eliminare la cartella?",
    "If you delete the ": "Se elimini ",
    (
        " folder and remove it from the list, the folder will no longer appear in the list, "
        "but will not be deleted."
    ): (
        " e la rimuovi dall'elenco, la cartella non apparirà più nell'elenco, "
        "ma non verrà eliminata."
    ),
}


class _QFluentWidgetsItalianTranslator(QTranslator):
    """Provides Italian translations for built-in QFluentWidgets controls."""

    def translate(
        self,
        context: str,
        sourceText: str,
        disambiguation: str | None = None,
        n: int = -1,
    ) -> str:
        translated = _QFW_IT_CONTEXT_TRANSLATIONS.get((context, sourceText))
        if translated is not None:
            return translated
        common = _QFW_IT_COMMON_TRANSLATIONS.get(sourceText)
        if common is not None:
            return common
        return super().translate(context, sourceText, disambiguation, n) or ""


def install_extra_translators(qt_app, locale: QLocale, lang: str) -> None:
    """Install Qt base and QFluentWidgets Italian translators when Italian is active."""
    if lang != "it" or not isinstance(locale, QLocale):
        return

    parent = qt_app if isinstance(qt_app, QObject) else None
    qt_translator = QTranslator(parent)
    translations_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if qt_translator.load(locale, "qtbase", "_", translations_path):
        qt_app.installTranslator(qt_translator)

    qfw_it_translator = _QFluentWidgetsItalianTranslator(parent)
    qt_app.installTranslator(qfw_it_translator)
