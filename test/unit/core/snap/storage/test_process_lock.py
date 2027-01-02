"""Measure the legacy catalogue gate across independent OS processes."""

from multiprocessing import get_context

import pytest

from snappy.core.snap import SnapshotBusyError
from snappy.core.snap.storage.coordination import catalogue_access


def _hold_catalogue(root, ready, release):
    with catalogue_access(root):
        ready.set()
        if not release.wait(60):
            raise TimeoutError("Parent never released the catalogue owner")


@pytest.mark.parametrize("crash", [False, True], ids=["normal-close", "owner-killed"])
def test_catalogue_exclusion_and_release(tmp_path, crash):
    """Neither readers nor writers can enter until the legacy owner exits."""
    context = get_context("spawn")
    ready, release = context.Event(), context.Event()
    owner = context.Process(target=_hold_catalogue, args=(tmp_path / "catalogue", ready, release))
    owner.start()
    try:
        assert ready.wait(30), "Child failed to acquire the catalogue"
        for write in (False, True):
            with (
                pytest.raises(SnapshotBusyError),
                catalogue_access(tmp_path / "catalogue", write=write),
            ):
                pytest.fail("Second process entered the locked catalogue")
        with catalogue_access(tmp_path / "independent"):
            pass
        if crash:
            owner.kill()
        else:
            release.set()
        owner.join(15)
        assert owner.exitcode is not None
        assert (owner.exitcode != 0) == crash
        with catalogue_access(tmp_path / "catalogue"):
            pass
    finally:
        if owner.is_alive():
            owner.kill()
            owner.join(15)
        owner.close()
