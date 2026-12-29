"""Bind catalogue services to the current application profile."""

from pylizlib.core.os.system import get_system_username

from snappy.application.i18n import tr
from snappy.core.catalogue.commands import CatalogueCommands
from snappy.core.scripts.recovery.sources import exclude_script_recovery
from snappy.core.scripts.recovery.tree_versions import (
    retained_tree_exclusion_entries,
)
from snappy.model.catalogue.associations import (
    delete_associated_folders,
    install_confirmed_snapshot,
)
from snappy.model.history import log_action

_service = CatalogueCommands(
    tr=lambda *args, **kwargs: tr(*args, **kwargs),
    log_action=lambda category, action, details: log_action(category, action, details),
    get_system_username=lambda: get_system_username(),
    exclude_script_recovery=exclude_script_recovery,
    retained_tree_exclusion_entries=lambda locks: retained_tree_exclusion_entries(locks),
    install_confirmed_snapshot=install_confirmed_snapshot,
    delete_associated_folders=lambda *args, **kwargs: delete_associated_folders(*args, **kwargs),
)
create_snapshot = _service.create_snapshot
edit_snapshot = _service.edit_snapshot
delete_snapshot = _service.delete_snapshot
create_manual_backup = _service.create_manual_backup
local_duplicate_form = _service.local_duplicate_form
duplicate_snapshot = _service.duplicate_snapshot
install_snapshot = _service.install_snapshot
remove_installed_folders = _service.remove_installed_folders
sync_snapshot = _service.sync_snapshot
