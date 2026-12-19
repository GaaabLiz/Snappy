"""Prepare a separate local script from a reviewed repository template."""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

from snappy.domain import script_definitions as d


def copy_template(script: d.Script, repository: str, revision: str) -> d.Script:
    """Create an unsaved copy with its origin recorded and automatic starts off.

    This only makes an editor draft: the caller must resolve dependencies and
    local paths and validate the script before publishing it. Changes to the
    source template cannot mutate the returned script.
    """
    if not isinstance(script, d.Script):
        raise TypeError("Expected a script template")
    if not repository.strip() or not revision.strip():
        raise ValueError("Template origin and revision are required")
    now = datetime.now(timezone.utc)
    return replace(
        deepcopy(script),
        id=uuid4().hex,
        created_at=now,
        modified_at=now,
        automatic_enabled=False,
        provenance=d.Provenance(repository, script.id, revision),
    )
