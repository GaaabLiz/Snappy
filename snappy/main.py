import os
import sys

from PySide6.QtCore import QLocale, QLockFile, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from qfluentwidgets import FluentTranslator

from snappy.application.app import PATH_TEMP, AppSettings, app_settings
from snappy.application.i18n import set_language, tr
from snappy.controller.dashboard import DashboardController
from snappy.controller.splash import SplashController


def main():
    """
    The main entry point for the Snappy application.

    This function initializes the application settings, sets the language,
    and configures the main Qt application instance with necessary
    translators. Finally, it starts the splash and dashboard controllers and
    begins the Qt event loop.

    Returns:
        int: The exit code of the Qt application.
    """
    # Initialize language from settings
    lang = app_settings.get(AppSettings.language)
    set_language(lang)

    # Qt reads the global scale factor when QApplication is created.
    scale = app_settings.get(AppSettings.ui_scale)
    if scale == "system":
        os.environ.pop("QT_SCALE_FACTOR", None)
    else:
        os.environ["QT_SCALE_FACTOR"] = str(scale)

    qt_app = QApplication(sys.argv)

    # Install FluentTranslator for built-in component translations
    locale = (
        QLocale(QLocale.Language.Italian, QLocale.Country.Italy)
        if lang == "it"
        else QLocale(QLocale.Language.English)
    )
    translator = FluentTranslator(locale)
    qt_app.installTranslator(translator)

    from snappy.application.qt_i18n import install_extra_translators

    install_extra_translators(qt_app, locale, lang)

    PATH_TEMP.mkdir(parents=True, exist_ok=True)
    instance_lock = QLockFile(str(PATH_TEMP / "snappy-instance.lock"))
    if not instance_lock.tryLock(0):
        QMessageBox.critical(
            None,
            tr("Snappy is already running"),
            tr("Only one instance of Snappy can be open at a time."),
        )
        return 1

    try:
        splash_controller = SplashController()
        catalogue = splash_controller.start()
        if catalogue is None:
            return 0

        dashboard = DashboardController(catalogue)
        dashboard.start()
        from snappy.core.updates.installer import acknowledge_update_start

        QTimer.singleShot(0, lambda: acknowledge_update_start(sys.argv))
        return qt_app.exec()
    finally:
        instance_lock.unlock()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
