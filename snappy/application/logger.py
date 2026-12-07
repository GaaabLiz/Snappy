"""Configure application logging and bridge standard-library loggers to Loguru."""

import logging
from pathlib import Path
from typing import TextIO

from loguru import logger


class _LoguruInterceptHandler(logging.Handler):
    """Forward standard-library logs to Loguru while keeping their logger name visible."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        logger.opt(exception=record.exc_info).log(
            level, "{} | {}", record.name, record.getMessage()
        )


def configure_logging(
    log_directory: Path,
    stdout: TextIO | None = None,
    *,
    retention_days: int = 30,
    compress: bool = False,
) -> None:
    """Send application and library logs to the configured file and standard output."""
    log_directory.mkdir(parents=True, exist_ok=True)
    logger.remove()
    if stdout is not None:
        logger.add(
            stdout,
            level="DEBUG",
            format="{time:HH:mm:ss} | {level} | {message}",
            colorize=True,
        )
    logger.add(
        str(log_directory / "{time:YYYY-MM-DD}.log"),
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {name}:{function}:{line} - {message}",
        rotation="00:00",
        retention=f"{retention_days} {'day' if retention_days == 1 else 'days'}",
        compression="zip" if compress else None,
    )

    intercept = _LoguruInterceptHandler()
    root_logger = logging.getLogger()
    root_logger.handlers = [intercept]
    root_logger.setLevel(logging.DEBUG)

    # PylizLib uses this named logger. Route it directly so its logs are clearly
    # identifiable and cannot be swallowed by its default NullHandler.
    library_logger = logging.getLogger("PylizLib")
    library_logger.handlers = [intercept]
    library_logger.setLevel(logging.DEBUG)
    library_logger.propagate = False
