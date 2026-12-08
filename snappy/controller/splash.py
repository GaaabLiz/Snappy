import sys

from pylizlib.core.os.snap import SnapshotCatalogue
from pylizlib.qtfw.util.ui import UiUtils
from PySide6.QtCore import QEventLoop, QThread, QTimer, Signal

from snappy.application.i18n import tr
from snappy.model.catalogue_config import catalogue_error_message
from snappy.model.script_management.shells import discover_shells
from snappy.model.splash import SplashModel
from snappy.view.splash import SplashWindow


class _CatalogueVerificationWorker(QThread):
    """Verify the configured catalogue without blocking the splash window."""

    verified = Signal(object)
    failed = Signal(object)

    def __init__(self, model: SplashModel):
        super().__init__()
        self.model = model

    def run(self):
        try:
            self.verified.emit(self.model.open_catalogue())
        except Exception as error:
            self.failed.emit(error)


class SplashController:
    """
    Controller for managing the application's splash screen.

    This controller handles the initial loading sequence of the application,
    including displaying the splash screen and verifying critical startup conditions
    like the availability of the catalogue path.
    """

    def __init__(self):
        """
        Initializes the SplashController.

        Sets up the splash screen model and view.
        """
        self.model = SplashModel()
        self.view = SplashWindow()

    def start(self) -> SnapshotCatalogue | None:
        """
        Starts the splash screen logic:
        1. Shows the splash window.
        2. Discovers shell profiles during the splash display (at least one second).
        3. Checks the existence of the catalogue path.
        4. Shows an error MessageBox if it does not exist.
        5. Closes the splash screen and allows the caller to continue.
        """
        self.view.show_splash()
        QTimer.singleShot(0, discover_shells)

        # Wait for 1 second (same logic as the original view)
        loop = QEventLoop()
        QTimer.singleShot(1000, loop.quit)
        loop.exec()

        self.view.hide_overlay()

        catalogue = self.__check_catalogue()

        self.view.close_splash()
        return catalogue

    def __verify_catalogue(self):
        loop = QEventLoop()
        worker = _CatalogueVerificationWorker(self.model)
        result = []
        failure = []
        worker.verified.connect(lambda prepared: (result.append(prepared), loop.quit()))
        worker.failed.connect(lambda error: (failure.append(error), loop.quit()))
        worker.start()
        loop.exec()
        worker.wait()
        if failure:
            raise failure[0]
        return result[0]

    def __check_catalogue(self) -> SnapshotCatalogue | None:
        """
        Checks the catalogue path and prompts the user on how to proceed if it is invalid.
        """
        while True:
            try:
                prepared = self.__verify_catalogue()
                return prepared.catalogue
            except Exception as error:
                path = self.model.get_catalogue_path_str()
                if self.model.is_remote:
                    configuration = self.model.get_configuration()
                    filesystem, source, catalogue_id = self.model.get_saved_remote_details()
                    expected = catalogue_error_message(error, configuration)
                    retry = self.view.show_remote_catalogue_error_dialog(
                        path,
                        filesystem,
                        source,
                        catalogue_id,
                        expected,
                    )
                else:
                    retry = self.view.show_catalogue_error_dialog(
                        path, catalogue_error_message(error)
                    )

                if not retry:
                    sys.exit(0)
                    return None

                if self.model.is_remote:
                    continue
                try:
                    self.model.set_default_catalogue_path()
                except OSError as setup_error:
                    UiUtils.show_message(
                        tr("Catalogue Error"),
                        tr(
                            "Could not create the default catalogue. {error}",
                            error=str(setup_error),
                        ),
                        self.view,
                    )
                    sys.exit(1)
