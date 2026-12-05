"""Private per-run logs and lossless exports of the original stream bytes."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile, mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile

STREAMS = ("stdin", "stdout", "stderr")


@contextmanager
def capture_logs(root: Path):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="run-", dir=root))
    with ExitStack() as stack:
        streams = {
            name: stack.enter_context((directory / f"{name}.log").open("xb")) for name in STREAMS
        }
        yield directory.name, streams


def log_paths(root: Path, identifier: str) -> dict[str, Path]:
    if not identifier.startswith("run-") or not identifier[4:].replace("_", "").isalnum():
        return {}
    directory = root / identifier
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
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
