from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.qtfw.util.ui import UiUtils

from snappy.application.i18n import tr
from snappy.controller.client_paths import ensure_client_paths
from snappy.core.scripts.domain import EventType as Trigger
from snappy.core.snap import Snapshot, SnapshotInstallationPlan
from snappy.model.catalogue import commands as catalogue_commands
from snappy.model.catalogue.associations import (
    get_installation_plan,
)
from snappy.model.scripts.events import (
    CatalogueEventRequest as ScriptEvent,
)
from snappy.model.scripts.events import (
    with_catalogue_event as with_script_event,
)
from snappy.view.util.confirmation import ConfirmationSection

if TYPE_CHECKING:
    from snappy.controller.catalogue import CatalogueController


@dataclass
class InstallationController:
    catalogue: "CatalogueController"
    active: bool = field(default=False, init=False)

    def install_snapshot(
        self, snap: Snapshot, *, on_done=None, is_active=lambda: True, script_chain=()
    ):
        """Map this profile's folders, then prepare the installation confirmation."""
        if not is_active():
            if on_done:
                on_done(None, cancelled=True)
            return
        if self.active:
            error = ValueError(tr("Another snapshot installation is already in progress."))
            if on_done:
                on_done(error)
            else:
                UiUtils.show_message(tr("Installation error"), str(error))
            return

        catalogue = self.catalogue.dash_model.snap_catalogue
        self.active = True
        finished = False

        def complete(error=None, *, cancelled=False):
            nonlocal finished
            if finished:
                return
            finished = True
            self.active = False
            if on_done:
                if cancelled:
                    on_done(None, cancelled=True)
                else:
                    on_done(error)

        def incomplete(error):
            complete(error, cancelled=error is None)

        def run_step(func, *args, **kwargs):
            try:
                func(*args, **kwargs)
            except Exception as error:
                if finished:
                    raise
                complete(error)
                UiUtils.show_message(tr("Installation error"), str(error))

        def prepare(_paths):
            if is_active():
                run_step(
                    self._prepare_snapshot_install,
                    snap,
                    catalogue,
                    complete,
                    is_active,
                    script_chain,
                    run_step,
                )
            else:
                incomplete(None)

        run_step(
            ensure_client_paths,
            self.catalogue.dash_model,
            self.catalogue.view,
            snap,
            prepare,
            on_incomplete=incomplete,
            is_active=is_active,
        )

    def _prepare_snapshot_install(
        self, snap: Snapshot, catalogue, complete, is_active, script_chain, run_step
    ):
        """Read and validate the mapped destinations before confirming installation."""
        logger.debug(f"Installation requested for {snap.name}")

        def incomplete(error):
            complete(error, cancelled=error is None)

        def confirm(confirmed: SnapshotInstallationPlan):
            if not is_active():
                incomplete(None)
                return
            if self.catalogue.dash_model.snap_catalogue is not catalogue:
                error = ValueError(tr("The selected catalogue changed while waiting"))
                incomplete(error)
                UiUtils.show_message(tr("Installation error"), str(error))
                return
            if confirmed.clear_destination:
                heading = tr("Replace folders")
                effect = tr("The snapshot will replace the entire contents of these folders.")
            else:
                heading = tr("Merge folders")
                effect = tr(
                    "Matching files and folders at the top level will be replaced. "
                    "Other contents will be kept."
                )
            if (
                not self.catalogue.confirm(
                    self.catalogue.view,
                    tr("Install snapshot"),
                    tr(
                        "You are about to install the snapshot “{name}” on this computer.",
                        name=snap.name,
                    ),
                    tr("Install"),
                    [
                        self.catalogue.automatic_backup_section(
                            catalogue.settings.bck_before_install_enabled, local=True
                        ),
                        ConfirmationSection(heading, confirmed.paths, effect),
                    ],
                )
                or not is_active()
            ):
                incomplete(None)
                return

            self.catalogue.dash_model.run_heavy_operation(
                tr("Install configuration"),
                tr("Installing configuration"),
                with_script_event(
                    self.catalogue.scripts,
                    catalogue,
                    ScriptEvent(
                        Trigger.SNAPSHOT_INSTALLED,
                        catalogue.path_catalogue,
                        snap.id,
                        snap.name,
                        confirmed.associations,
                        script_chain=script_chain,
                    ),
                    partial(catalogue_commands.install_snapshot, catalogue, snap, confirmed),
                ),
                success_msg_title=tr("Configuration installed"),
                success_msg=tr("The configuration has been installed successfully."),
                error_msg_title=tr("Installation error"),
                on_result=lambda _: complete(),
                on_incomplete=incomplete,
                is_cancelled=lambda: not is_active(),
            )

        self.catalogue.dash_model.run_heavy_operation(
            tr("Install configuration"),
            tr("Checking associated folders..."),
            lambda: get_installation_plan(catalogue, snap.id),
            on_result=lambda plan: run_step(confirm, plan),
            on_incomplete=incomplete,
            is_cancelled=lambda: not is_active(),
            update_dashboard=False,
            error_msg_title=tr("Installation error"),
            error_msg_template=tr("Check the installation destinations and try again.\n\n{error}"),
        )
