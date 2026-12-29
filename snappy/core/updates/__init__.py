"""Public release and installer API."""

from snappy.core.updates.domain import ReleaseUpdate as ReleaseUpdate
from snappy.core.updates.domain import UpdateError as UpdateError
from snappy.core.updates.installer import (
    install_location_is_writable as install_location_is_writable,
)
from snappy.core.updates.installer import install_target as install_target
from snappy.core.updates.installer import launch_update as launch_update
from snappy.core.updates.releases import CheckSchedule as CheckSchedule
from snappy.core.updates.releases import GitHubReleaseUpdater as GitHubReleaseUpdater
from snappy.core.updates.releases import platform_asset_name as platform_asset_name
