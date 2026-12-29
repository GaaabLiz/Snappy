"""Script definitions and automation rules independent of Qt."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .execution.engine import ExecutionEngine as ExecutionEngine

__all__ = ["ExecutionEngine"]


def __getattr__(name: str):
    """Keep the execution stack unloaded for callers using only script values."""
    if name == "ExecutionEngine":
        from .execution.engine import ExecutionEngine

        return ExecutionEngine
    raise AttributeError(name)
