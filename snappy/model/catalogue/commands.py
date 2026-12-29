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
    log_action=lambda *args, **kwargs: log_action(*args, **kwargs),
    get_system_username=lambda *args, **kwargs: get_system_username(*args, **kwargs),
    exclude_script_recovery=lambda *args, **kwargs: exclude_script_recovery(*args, **kwargs),
    retained_tree_exclusion_entries=lambda *args, **kwargs: retained_tree_exclusion_entries(
        *args, **kwargs
    ),
    install_confirmed_snapshot=lambda *args, **kwargs: install_confirmed_snapshot(*args, **kwargs),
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
