"""Time Snappy's catalogue operations against a disposable, generated dataset."""

import argparse
import hashlib
import json
import os
import platform
import random
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from pylizlib.core.os.paths.safety import is_critical_system_path

from snappy.core.snap import Snapshot, SnapshotCatalogue, SnapshotSettings

MIB = 1024**2
PROFILES = {"smoke": (128, 8 * MIB), "large": (100_000, 10_000_000_000)}
FILES_PER_DIRECTORY = 100
SEED = 42


@contextmanager
def measure(seconds: dict[str, float], operation: str) -> Iterator[None]:
    start = perf_counter()
    yield
    seconds[operation] = perf_counter() - start


def required_disk_bytes(parent: Path, file_count: int, byte_count: int) -> int:
    # Peak usage includes the source, the published capture and a staged copy.
    # Leave room for per-file allocation, metadata, directories and journals.
    allocation_unit = os.statvfs(parent).f_frsize if hasattr(os, "statvfs") else 64 * 1024
    tree_bytes = byte_count + file_count * (allocation_unit + 4096)
    return 3 * tree_bytes + max(64 * MIB, byte_count // 20)


def generate_source(source: Path, file_count: int, byte_count: int) -> dict[Path, str]:
    rng = random.Random(SEED)
    expected = {}
    base_size, remainder = divmod(byte_count, file_count)
    for index in range(file_count):
        relative = Path(f"group-{index // FILES_PER_DIRECTORY:05d}") / f"file-{index:07d}.bin"
        path = source / relative
        if index % FILES_PER_DIRECTORY == 0:
            path.parent.mkdir(parents=True)
        remaining = base_size + (index < remainder)
        digest = hashlib.sha256()
        with path.open("wb") as stream:
            while remaining:
                data = rng.randbytes(min(remaining, MIB))
                stream.write(data)
                digest.update(data)
                remaining -= len(data)
        expected[relative] = digest.hexdigest()
    return expected


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_tree(root: Path, expected: dict[Path, str]) -> None:
    expected_dirs = {path.parent for path in expected}
    remaining = set(expected)
    if not root.is_dir() or root.is_symlink():
        raise RuntimeError(f"Expected a populated directory at {root}")
    for directory, subdirs, files in root.walk():
        for name in subdirs:
            path = directory / name
            if path.relative_to(root) not in expected_dirs or path.is_symlink():
                raise RuntimeError(f"Unexpected directory at {path}")
        for name in files:
            path = directory / name
            relative = path.relative_to(root)
            if relative not in remaining or not path.is_file() or path.is_symlink():
                raise RuntimeError(f"Unexpected file at {path}")
            if file_digest(path) != expected[relative]:
                raise RuntimeError(f"Content verification failed at {path}")
            remaining.remove(relative)
    if remaining:
        raise RuntimeError(f"Missing {len(remaining)} files under {root}")


def verify_capture(
    catalogue: SnapshotCatalogue, snapshot: Snapshot, expected: dict[Path, str]
) -> None:
    root = catalogue.get_snap_directory_path(snapshot)
    if root is None or len(snapshot.directories) != 1:
        raise RuntimeError(f"Expected one captured folder for {snapshot.id}")
    verify_tree(root / snapshot.directories[0].directory_name, expected)


def benchmark(workspace: Path, file_count: int, byte_count: int) -> dict[str, object]:
    source = workspace / "source"
    destination = workspace / "destination"
    catalogue = SnapshotCatalogue(
        workspace / "catalogue", SnapshotSettings(client_state_directory=workspace / "client")
    )
    expected = generate_source(source, file_count, byte_count)
    seconds: dict[str, float] = {}

    with measure(seconds, "create"):
        snapshot = catalogue.create_snapshot(
            snap_id="benchmark", name="Catalogue benchmark", directory_paths=[source]
        )

    with measure(seconds, "overview"):
        overview = catalogue.get_overview()
    statistics = overview.statistics
    if (
        [item.id for item in overview.snapshots] != [snapshot.id]
        or overview.unreadable_snapshots
        or statistics is None
        or (statistics.snapshot_count, statistics.file_count, statistics.total_size_bytes)
        != (1, file_count, byte_count)
    ):
        raise RuntimeError("Catalogue overview did not match the generated dataset")
    verify_capture(catalogue, snapshot, expected)

    changed = next(iter(expected))
    with (source / changed).open("r+b") as stream:
        first_byte = stream.read(1)[0]
        stream.seek(0)
        stream.write(bytes([first_byte ^ 0xFF]))
    expected[changed] = file_digest(source / changed)

    with measure(seconds, "sync_plan"):
        sync_plan = catalogue.get_sync_plan(snapshot.id)
    with measure(seconds, "sync"):
        catalogue.sync_with_result(snapshot.id, expected_plan=sync_plan)
    updated = catalogue.get_by_id(snapshot.id)
    if updated is None:
        raise RuntimeError("Snapshot is missing after sync")
    verify_capture(catalogue, updated, expected)

    destination.mkdir()
    (destination / "obsolete.bin").write_bytes(b"Previous destination content")
    catalogue.set_client_paths(snapshot.id, {updated.directories[0].folder_id: destination})
    with measure(seconds, "install_plan"):
        install_plan = catalogue.get_installation_plan(snapshot.id, clear_destination=True)
    with measure(seconds, "install"):
        catalogue.install_with_result(
            snapshot.id, clear_destination=True, expected_plan=install_plan
        )
    verify_tree(destination, expected)

    return {
        "dataset": {"files": file_count, "bytes": byte_count, "snapshots": 1, "seed": SEED},
        "seconds": seconds,
        "verified": True,
        "platform": platform.platform(),
        "python": platform.python_version(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "The tool writes JSON to stdout after verifying the captured, synced and installed "
            "files. Timings exclude dataset generation, verification and cleanup."
        ),
    )
    parser.add_argument(
        "--profile",
        choices=PROFILES,
        default="smoke",
        help="dataset preset (smoke: 128 files, 8 MiB; large: 100,000 files, 10 GB)",
    )
    parser.add_argument("--files", type=int, help="override the preset's file count")
    parser.add_argument("--bytes", type=int, help="override the preset's total payload in bytes")
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="existing parent for the disposable workspace (default: repository root)",
    )
    args = parser.parse_args()
    preset_files, preset_bytes = PROFILES[args.profile]
    file_count = args.files if args.files is not None else preset_files
    byte_count = args.bytes if args.bytes is not None else preset_bytes
    if not 0 < file_count <= byte_count:
        parser.error("require at least one file and at least one byte per file")

    parent = args.work_dir.resolve()
    if not parent.is_dir():
        parser.error(f"Workspace parent is not an existing directory: {parent}")
    disk_budget = required_disk_bytes(parent, file_count, byte_count)
    free = shutil.disk_usage(parent).free
    if free < disk_budget:
        parser.error(f"Need {disk_budget:,} free bytes in {parent}; found {free:,}")
    with tempfile.TemporaryDirectory(prefix="snappy-benchmark-", dir=parent) as directory:
        workspace = Path(directory)
        if is_critical_system_path(workspace / "source"):
            parser.error(
                f"Snappy does not allow installs under {parent}. Choose another --work-dir."
            )
        # The registry is shared across client profiles and defaults to the user's home.
        with patch(
            "snappy.core.snap.storage.retained_originals.shared_registry_path",
            new=lambda: workspace / "shared-retained-originals.json",
        ):
            result = benchmark(workspace, file_count, byte_count)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
