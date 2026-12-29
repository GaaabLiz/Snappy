"""Public release and installer API."""

from snappy.core.updates.domain import ReleaseUpdate as ReleaseUpdate
from snappy.core.updates.domain import UpdateError as UpdateError
from snappy.core.updates.installer import launch_update as launch_update
from snappy.core.updates.releases import GitHubReleaseUpdater as GitHubReleaseUpdater
