from snappy.domain.data import SnappySnapshotData
from snappy.domain.scripts import ScriptConfiguration
from snappy.model.home import HomeModel
from snappy.view.home import HomeView


class HomeController:
    """
    Controller for the application's home screen.

    This class orchestrates the HomeModel and HomeView, connecting
    their signals and methods to maintain the MVC architecture.
    """

    def __init__(self):
        """
        Initializes the HomeController.

        Creates the associated HomeModel and HomeView instances,
        and sets up the signal-slot connections between them.
        """
        self.model = HomeModel()
        self.view = HomeView()

        # MVC: Connect model signals to view slots
        self.model.statistics_updated.connect(self.view.update_statistics)
        self.model.latest_backup_updated.connect(self.view.update_latest_backup)

    def update_data(self, snapshot_data: SnappySnapshotData):
        """Publish the statistics loaded by the latest dashboard refresh."""
        self.model.emit_statistics(snapshot_data)

    def update_script_definitions(self, scripts):
        """Count manual and enabled automatic starts independently for mixed scripts."""
        from snappy.domain import script_definitions as definitions

        automatic = sum(
            script.automatic_enabled
            and any(isinstance(node, definitions.AutomaticTrigger) for node in script.nodes)
            for script in scripts
        )
        manual = sum(
            any(isinstance(node, definitions.ManualTrigger) for node in script.nodes)
            for script in scripts
        )
        self.view.set_script_counts(automatic, manual)

    def update_scripts(self, config: ScriptConfiguration):
        automatic = sum(script.trigger is not None and script.enabled for script in config.scripts)
        manual = sum(script.trigger is None for script in config.scripts)
        self.view.set_script_counts(automatic, manual)
