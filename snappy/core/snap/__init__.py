"""Public snapshot API, retaining original exports and class identities.

Feature services live in operations. Model implementations live in models.
Storage owns snapshot layout, metadata adapters and journal recovery.
General path, filesystem, Windows, ZIP and text mechanisms live in their dedicated
pylizlib.core packages. Model construction normalizes source paths without a
recursive size scan; Windows mapped-drive normalization can query the OS.
See README.md for architecture and operation-specific recovery boundaries."""

from snappy.core.snap.catalogue import SnapshotCatalogue
from snappy.core.snap.copy_strategy import (
    CopyMetadataMode,
    DirectoryCopyStrategy,
    ExtendedMetadataCopyStrategy,
    ProviderSnapshotCopyStrategy,
    SequentialFileCopyStrategy,
    SourceChangedError,
    SourceSnapshotProvider,
    VerifiedFileCopyStrategy,
)
from snappy.core.snap.domain import (
    BackupType,
    SnapDirAssociation,
    SnapEditAction,
    SnapEditType,
    Snapshot,
    SnapshotAssociationComparison,
    SnapshotBackupInfo,
    SnapshotCatalogueImportReport,
    SnapshotCatalogueStatistics,
    SnapshotCatalogueView,
    SnapshotComparedFile,
    SnapshotComparisonReport,
    SnapshotDiffStatus,
    SnapshotFileComparison,
    SnapshotFileInfo,
    SnapshotInstallationPlan,
    SnapshotModifiedFile,
    SnapshotOperationResult,
    SnapshotRestorePlan,
    SnapshotRestoreTarget,
    SnapshotSettings,
    SnapshotSortKey,
    SnapshotSyncResult,
    SnapshotTextDiffRow,
    SnapshotUpdateResult,
)
from snappy.core.snap.integrity import IntegrityManifest, SnapshotIntegrityError
from snappy.core.snap.manager import SnapshotManager
from snappy.core.snap.operation import (
    SnapshotOperationCancelled,
    SnapshotOperationPhase,
    SnapshotOperationUpdate,
    run_snapshot_operation,
)
from snappy.core.snap.operations.archives import SnapshotIncompleteError
from snappy.core.snap.operations.install import SnapshotInstallMetadataError
from snappy.core.snap.searcher import (
    QueryType,
    SearchTarget,
    SnapshotProgressCallback,
    SnapshotSearcher,
    SnapshotSearchParams,
    SnapshotSearchReport,
    SnapshotSearchResult,
)
from snappy.core.snap.serializer import SnapshotSerializer
from snappy.core.snap.storage.coordination import SnapshotBusyError
from snappy.core.snap.storage.remote import (
    RemoteCatalogueError,
    RemoteCatalogueIdentity,
    RemoteCatalogueMismatch,
    RemoteCatalogueUnavailable,
    RemoteIdentityUnavailable,
    RemoteShareMismatch,
)
from snappy.core.snap.storage.retained_originals import RetainedOriginal
from snappy.core.snap.utils import SnapshotUtils

__all__ = [
    "RemoteCatalogueError",
    "RemoteCatalogueIdentity",
    "RemoteCatalogueMismatch",
    "RemoteCatalogueUnavailable",
    "RemoteIdentityUnavailable",
    "RemoteShareMismatch",
    # domain
    "BackupType",
    "SnapDirAssociation",
    "SnapEditAction",
    "SnapEditType",
    "Snapshot",
    "SnapshotBackupInfo",
    "SnapshotSettings",
    "SnapshotSortKey",
    # copy strategies
    "DirectoryCopyStrategy",
    "SequentialFileCopyStrategy",
    "VerifiedFileCopyStrategy",
    "SourceSnapshotProvider",
    "ProviderSnapshotCopyStrategy",
    "SourceChangedError",
    # integrity
    "IntegrityManifest",
    "SnapshotIntegrityError",
    # serializer
    "SnapshotSerializer",
    # utils
    "SnapshotUtils",
    # manager
    "SnapshotManager",
    # catalogue
    "SnapshotCatalogue",
    # searcher
    "QueryType",
    "SearchTarget",
    "SnapshotProgressCallback",
    "SnapshotSearcher",
    "SnapshotSearchParams",
    "SnapshotSearchResult",
    "SnapshotInstallMetadataError",
    "SnapshotIncompleteError",
    "CopyMetadataMode",
    "ExtendedMetadataCopyStrategy",
    "SnapshotBusyError",
    "SnapshotCatalogueStatistics",
    "SnapshotFileInfo",
    "SnapshotOperationResult",
    "SnapshotSyncResult",
    "SnapshotUpdateResult",
    "SnapshotSearchReport",
    "SnapshotCatalogueImportReport",
    "SnapshotOperationCancelled",
    "SnapshotOperationPhase",
    "SnapshotOperationUpdate",
    "run_snapshot_operation",
    "SnapshotCatalogueView",
    "SnapshotInstallationPlan",
    "SnapshotRestorePlan",
    "SnapshotRestoreTarget",
    "SnapshotAssociationComparison",
    "SnapshotComparedFile",
    "SnapshotComparisonReport",
    "SnapshotDiffStatus",
    "SnapshotModifiedFile",
    "SnapshotFileComparison",
    "SnapshotTextDiffRow",
    "RetainedOriginal",
]
