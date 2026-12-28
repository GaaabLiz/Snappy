"""Build filenames for Snappy backup archives."""

from snappy.core.snap.domain import BackupType


def build_backup_filename(
    snapshot_id: str, prefix: str, backup_type: BackupType, timestamp: str, is_export: bool = False
) -> str:
    """Build the existing ZIP name without changing ID, prefix or timestamp grammar.

    The operation validates backup_type before calling this naming function.
    Keeping the timestamp as an input preserves its original acquisition point.

    Args:
        snapshot_id (str): Snapshot ID expected in metadata and used for the destination directory.
        prefix (str): Backup filename prefix recorded unchanged in the archive manifest.
        backup_type (BackupType): Whether to archive live associated directories (AD) or the stored
            snapshot tree
            (SD).
        timestamp (str): Creation timestamp in YYYYMMDD_HHMMSS format using the existing naive/local
            naming
            convention.
        is_export (bool): Whether the backup uses the existing export naming convention.

    Returns:
        str: ZIP basename using the existing ID/prefix/type/timestamp/export grammar.
    """
    backup_type_suffix = ""
    if backup_type == BackupType.ASSOCIATED_DIRECTORIES:
        backup_type_suffix = "_ad"
    elif backup_type == BackupType.SNAPSHOT_DIRECTORY:
        backup_type_suffix = "_sd"
    if is_export:
        return f"{prefix}_{snapshot_id}{backup_type_suffix}_{timestamp}.zip"
    return f"backup_{prefix}_{snapshot_id}{backup_type_suffix}_{timestamp}.zip"
