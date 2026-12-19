"""Repository sharing creates files together without silently replacing identities."""

from dataclasses import replace

import pytest
from pylizlib.core.os.git import resolve_git

from snappy.domain.script_definitions import Exchange
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_edits import RepositoryEdits
from snappy.model.script_management.repository_exchange import plan_repository_exchange
from snappy.model.script_management.repository_operations import RepositoryOperations
from test.unit.test_script_definitions import CMD, REPO, VAR


def test_repository_exchange_reuses_identical_and_refuses_different_definitions(tmp_path):
    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    original = store.inspect()
    exchange = Exchange(CMD, variables=(VAR,))
    edits = plan_repository_exchange(exchange, original)
    assert len(edits) == 2
    store.save(edits, expected_snapshot=original)
    updated = store.inspect()
    assert plan_repository_exchange(exchange, updated) == ()
    with pytest.raises(ValueError, match="different definition"):
        plan_repository_exchange(Exchange(replace(CMD, text="changed")), updated)
    assert store.inspect() == updated


def test_repository_import_preview_detects_later_changes(tmp_path):
    from snappy.model.script_management.repository_exchange import verify_repository_snapshot

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    preview = store.inspect()
    verify_repository_snapshot(store, preview)
    changes = plan_repository_exchange(Exchange(CMD), preview)
    store.save(changes, expected_snapshot=preview)
    with pytest.raises(ValueError, match="changed after the preview"):
        verify_repository_snapshot(store, preview)
