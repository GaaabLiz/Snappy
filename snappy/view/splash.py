from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from qfluentwidgets import MessageBox, SplashScreen
from qfluentwidgets.components.widgets.frameless_window import FramelessWindow

from snappy.application.app import RESOURCE_ID_LOGO, app
from snappy.application.i18n import tr

# Import registers the Qt resources used by the application icons and logos.
from snappy.application.resources import resources_rc  # noqa: F401


class SplashWindow(FramelessWindow):
    """
    Splash screen window displayed during application startup.
    Provides a frameless window with the application logo.
    """

    def __init__(self):
        """
        Initialize the splash window, configuring size, title, icon, and the splash screen widget.
        """
        super().__init__()
        self.resize(700, 600)
        self.setWindowTitle(app.name)
        self.setWindowIcon(QIcon(RESOURCE_ID_LOGO))

        # 1. Create a splash screen
        self.splashScreen = SplashScreen(self.windowIcon(), self)
        self.splashScreen.setIconSize(QSize(102, 102))

    def show_splash(self):
        """
        Display the splash screen window.
        """
        self.show()

    def hide_overlay(self):
        """
        Hide the splash screen overlay, signaling that the loading phase is finished.
        """
        self.splashScreen.finish()

    def close_splash(self):
        """
        Close the splash screen window completely.
        """
        self.close()

    def show_catalogue_error_dialog(self, catalogue_path_str: str, error_message: str = "") -> bool:
        """
        Shows an error dialog regarding the invalid catalogue path.
        Returns True if the user wants to use the default catalogue, False otherwise.
        """
        msg_box = MessageBox(
            tr("Catalogue Error"),
            tr(
                (
                    "The local catalogue could not be opened:\n{path}\n\n{error}\n\nDo you "
                    "want to use the default catalogue or close the program?"
                ),
                path=catalogue_path_str,
                error=error_message,
            ),
            self,
        )
        msg_box.yesButton.setText(tr("Use default catalogue"))
        msg_box.cancelButton.setText(tr("Close"))

        return bool(msg_box.exec())

    def show_remote_catalogue_error_dialog(
        self,
        catalogue_path: str,
        filesystem: str,
        source: str,
        catalogue_id: str,
        error_message: str,
    ) -> bool:
        """Explain which remote share is expected and let the user retry after remounting."""
        msg_box = MessageBox(
            tr("Remote catalogue unavailable"),
            tr(
                "Snappy kept the saved catalogue selection.\n\nExpected share: {filesystem} · "
                "{source}\nCatalogue folder: {path}\nCatalogue UUID: {catalogue_id}\n\n"
                "{error}\n\nMount or correct the expected share, then retry.",
                filesystem=filesystem or tr("Unknown filesystem"),
                source=source or tr("Unknown share"),
                path=catalogue_path,
                catalogue_id=catalogue_id or tr("Unknown identity"),
                error=error_message,
            ),
            self,
        )
        msg_box.yesButton.setText(tr("Retry"))
        msg_box.cancelButton.setText(tr("Close"))
        return bool(msg_box.exec())
