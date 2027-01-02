"""Persist the live destinations installed by snapshots in the local catalogue."""

from __future__ import annotations

import json
import stat
from collections.abc import Set
from dataclasses import dataclass, replace
from pathlib import Path

from pylizlib.core.os.filesystem.birthtime import birthtime_ns
from pylizlib.core.os.paths.identity import same_filesystem_entry

from snappy.core.snap.domain import SnapshotSettings
from snappy.core.snap.serializer import SnapshotSerializer
from snappy.core.snap.storage.client_state import client_state_root, stable_identity
from snappy.core.snap.storage.layout import INSTALL_REGISTRY_FILENAME as INSTALL_REGISTRY_FILENAME
from snappy.core.snap.storage.layout import INSTALL_REGISTRY_FORMAT as INSTALL_REGISTRY_FORMAT
from snappy.core.snap.storage.paths import CATALOGUE_ID_FILENAME

INSTALL_REGISTRY_VERSION = 1


@dataclass(frozen=True)
class InstalledCopy:
    """One destination published by a completed snapshot installation.

    Attributes:
        folder_id (str): Stable association identity recorded at install time.
        path (Path): Absolute lexical destination published by the installer.
        state (str): ``installed`` or ``removing``; pending removals are hidden from automatic
            retry.
        installation_id (str): Generation assigned by the completed install, or empty for legacy
            records.
    """

    folder_id: str
    path: Path
    state: str = "installed"
    installation_id: str = ""
    root_identity: tuple[int, int, int | None] | None = None

    def matches_root(self) -> bool:
        """Check that the current root is the original published directory."""
        try:
            return self.root_identity is not None and self.root_identity == installed_root_identity(
                self.path
            )
        except (OSError, ValueError):
            return False


def installed_root_identity(path: Path) -> tuple[int, int, int | None]:
    """Record the device, inode and available birth time of a real directory."""
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"Installation destination is no longer a directory: {path}")
    return info.st_dev, info.st_ino, birthtime_ns(path, info)


class InstalledCopyRegistry:
    """Read and atomically update catalogue-local installation records.

    A missing snapshot entry means the installation history is unknown (legacy
    metadata); an empty list means the history is known and no target is live.
    The registry is outside snapshot trees so its machine-specific paths are
    never copied into snapshot archives or catalogue exports.
    """

    def __init__(self, path_catalogue: Path):
        """Bind the registry to a catalogue directory.

        Args:
            path_catalogue (Path): Catalogue directory storing snapshot metadata and the local
                registry file.

        Returns:
            None: No return value.
        """
        self.path = Path(path_catalogue) / INSTALL_REGISTRY_FILENAME

    @classmethod
    def for_catalogue(
        cls, path_catalogue: Path, settings: SnapshotSettings
    ) -> "InstalledCopyRegistry":
        """Resolve this client's registry under the caller's catalogue lock.

        Explicit client state never falls back to the catalogue's legacy registry.

        Args:
            path_catalogue (Path): Catalogue whose local or profile-specific registry is selected.
            settings (SnapshotSettings): Settings supplying the optional private client state
                directory.

        Returns:
            InstalledCopyRegistry: Registry bound to the selected catalogue and client scope.

        Raises:
            ValueError: The private state or identity path is invalid or redirected.
        """
        state = client_state_root(path_catalogue, settings)
        if state is None:
            return cls(path_catalogue)
        canonical = stable_identity(path_catalogue.resolve() / CATALOGUE_ID_FILENAME)
        directory = state / "catalogues" / canonical
        if directory.resolve() != directory:
            raise ValueError("The client installation registry directory cannot be redirected.")
        return cls(directory)

    def get(self, snapshot_id: str, *, require_unique: bool = False) -> list[InstalledCopy] | None:
        """Read one snapshot's installed destinations, or None when untracked.

        Args:
            snapshot_id (str): Snapshot identity used as the registry key.
            require_unique (bool): Reject ambiguous destinations left by older library versions.

        Returns:
            list[InstalledCopy] | None: Known installed destinations, including an empty list, or
            None if untracked.

        Raises:
            ValueError: The persisted registry has an invalid format or destination entry.
        """
        data = self._read()
        raw_records = data["snapshots"].get(snapshot_id)
        if raw_records is None:
            return None
        records = [
            InstalledCopy(
                record["folder_id"],
                Path(record["path"]),
                record.get("state", "installed"),
                record.get("installation_id", ""),
                tuple(record["root_identity"]) if "root_identity" in record else None,
            )
            for record in raw_records
        ]
        if require_unique:
            for owner, destinations in data["snapshots"].items():
                if owner == snapshot_id:
                    continue
                for destination in destinations:
                    for record in records:
                        if same_filesystem_entry(record.path, destination["path"]):
                            raise ValueError(
                                f"Installed destination '{record.path}' has multiple recorded "
                                "owners. Reinstall the intended snapshot to establish ownership."
                            )
        return records

    def set(self, snapshot_id: str, records: list[InstalledCopy]) -> None:
        """Atomically replace one snapshot's installed destination list.

        Args:
            snapshot_id (str): Snapshot identity used as the registry key.
            records (list[InstalledCopy]): Complete new list of registered destinations.

        Returns:
            None: No return value.

        Raises:
            OSError: The registry cannot be atomically written.
            ValueError: The existing registry has an invalid format or destination entry.
        """
        data = self._read()
        data["snapshots"][snapshot_id] = self._encode(records)
        self._write(data)

    def register(
        self, snapshot_id: str, records: list[InstalledCopy], *, installation_id: str = ""
    ) -> None:
        """Transfer the installed destinations to the snapshot in one registry write.

        Args:
            snapshot_id (str): Snapshot identity used as the registry key.
            records (list[InstalledCopy]): Destinations confirmed by the completed installation.
            installation_id (str): Generation to assign to each registered destination.

        Returns:
            None: No return value.

        Raises:
            OSError: The updated registry cannot be atomically written.
            ValueError: The persisted registry has an invalid format or destination entry.
        """
        data = self._read()
        snapshots = data["snapshots"]
        for owner, destinations in snapshots.items():
            snapshots[owner] = [
                destination
                for destination in destinations
                if not any(
                    same_filesystem_entry(record.path, destination["path"]) for record in records
                )
            ]
        snapshots.setdefault(snapshot_id, []).extend(
            self._encode([replace(record, installation_id=installation_id) for record in records])
        )
        self._write(data)

    def invalidate_paths(self, paths: Set[Path]) -> None:
        """Remove installation generations for exactly the displaced live paths."""
        data = self._read()
        for owner, records in data["snapshots"].items():
            data["snapshots"][owner] = [
                record for record in records if Path(record["path"]) not in paths
            ]
        self._write(data)

    @staticmethod
    def _encode(records: list[InstalledCopy]) -> list[dict[str, object]]:
        """Encode native paths and removal states in the existing JSON format.

        Args:
            records (list[InstalledCopy]): Destinations to persist.

        Returns:
            list[dict[str, object]]: JSON-compatible destination records.
        """
        return [
            {
                "folder_id": record.folder_id,
                "path": record.path.as_posix(),
                "state": record.state,
                **({"root_identity": record.root_identity} if record.root_identity else {}),
                **({"installation_id": record.installation_id} if record.installation_id else {}),
            }
            for record in records
        ]

    def _write(self, data: dict) -> None:
        """Publish the entire registry atomically.

        Args:
            data (dict): Registry document containing all snapshots.

        Returns:
            None: The updated registry was written.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        SnapshotSerializer.write_text(self.path, json.dumps(data, ensure_ascii=False, indent=2))

    def _read(self) -> dict:
        """Load and validate the complete registry; malformed state fails closed.

        Returns:
            dict: Registry document with format, version and snapshot destination records.

        Raises:
            OSError: The registry cannot be read.
            ValueError: The persisted registry has an invalid format or destination entry.
        """
        try:
            contents = SnapshotSerializer.read_text(self.path)
        except FileNotFoundError:
            return {
                "format": INSTALL_REGISTRY_FORMAT,
                "version": INSTALL_REGISTRY_VERSION,
                "snapshots": {},
            }

        data = json.loads(contents)
        if (
            not isinstance(data, dict)
            or data.get("format") != INSTALL_REGISTRY_FORMAT
            or type(data.get("version")) is not int
            or data["version"] != INSTALL_REGISTRY_VERSION
            or not isinstance(data.get("snapshots"), dict)
        ):
            raise ValueError(f"Installed-copy registry '{self.path}' has an invalid format.")

        for snapshot_id, records in data["snapshots"].items():
            if not isinstance(snapshot_id, str) or not isinstance(records, list):
                raise ValueError(
                    f"Installed-copy registry '{self.path}' contains an invalid snapshot entry."
                )
            seen = set()
            for record in records:
                if not isinstance(record, dict):
                    raise ValueError(
                        f"Installed-copy registry '{self.path}' "
                        "contains an invalid destination entry."
                    )
                folder_id, raw_path = record.get("folder_id"), record.get("path")
                if (
                    not isinstance(folder_id, str)
                    or not folder_id
                    or not isinstance(raw_path, str)
                    or not raw_path
                ):
                    raise ValueError(
                        f"Installed-copy registry '{self.path}' "
                        "contains an invalid destination entry."
                    )
                if not isinstance(record.get("installation_id", ""), str):
                    raise ValueError(
                        f"Installed-copy registry '{self.path}' "
                        "contains an invalid installation ID."
                    )
                root = record.get("root_identity")
                if "root_identity" in record and (
                    not isinstance(root, list)
                    or len(root) != 3
                    or any(type(value) is not int for value in root[:2])
                    or (root[2] is not None and type(root[2]) is not int)
                ):
                    raise ValueError("Invalid installed directory identity.")
                path = Path(raw_path)
                state = record.get("state", "installed")
                if not isinstance(state, str) or state not in {"installed", "removing"}:
                    raise ValueError(
                        f"Installed-copy registry '{self.path}' "
                        "contains an invalid destination state."
                    )
                if not path.is_absolute() or "\x00" in raw_path:
                    raise ValueError(
                        f"Installed-copy registry '{self.path}' "
                        "contains an invalid destination path."
                    )
                identity = (folder_id, path)
                if identity in seen:
                    raise ValueError(
                        f"Installed-copy registry '{self.path}' contains duplicate destinations."
                    )
                seen.add(identity)
        return data
