"""Private per-run logs and lossless exports of the original stream bytes."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import copyfileobj, rmtree
from tempfile import NamedTemporaryFile, mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile

from loguru import logger

STREAMS = ("stdin", "stdout", "stderr")


@contextmanager
def capture_logs(root: Path):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="run-", dir=root))
    logger.debug("Created script stream logs run_id={}", directory.name)
    with capture_streams(directory) as streams:
        yield directory.name, streams


@contextmanager
def capture_streams(directory: Path):
    with ExitStack() as stack:
        yield {
            name: stack.enter_context((directory / f"{name}.log").open("xb", buffering=0))
            for name in STREAMS
        }


def remove_run_logs(root: Path, identifier: str) -> bool:
    paths = log_paths(root, identifier)
    if not paths or root.is_symlink() or root.is_junction():
        return False
    directory = paths["stdout"].parent
    if directory.is_symlink() or directory.is_junction():
        return False
    try:
        rmtree(directory)
    except FileNotFoundError:
        pass
    return True


def log_paths(root: Path, identifier: str, command_index: int | None = None) -> dict[str, Path]:
    if not identifier.startswith("run-") or not identifier[4:].replace("_", "").isalnum():
        return {}
    directory = root / identifier
    if command_index is not None:
        directory = directory / str(command_index)
    return {name: directory / f"{name}.log" for name in STREAMS}


def export_logs(logs: dict[str, Path], destination: Path, stream: str | None) -> None:
    target = destination.resolve()
    if any(target.is_relative_to(path.parent.parent.resolve()) for path in logs.values()):
        raise OSError("Choose a destination outside Snappy's execution logs.")
    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, delete=False) as output:
            temporary = Path(output.name)
            if stream is None:
                with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
                    for name, path in logs.items():
                        archive.write(path, f"{name}.log")
            else:
                with logs[stream].open("rb") as source:
                    copyfileobj(source, output)
        temporary.replace(destination)
        logger.info("Script logs exported scope={}", stream or "all")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
