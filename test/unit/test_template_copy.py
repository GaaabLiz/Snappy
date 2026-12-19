"""Repository templates become separate, initially inactive local drafts."""

from dataclasses import replace

import pytest

from snappy.model.script_management.template_copy import copy_template
from test.unit.test_script_definitions import SCRIPT


def test_template_copy_has_new_identity_and_disabled_automation():
    source = replace(SCRIPT, automatic_enabled=True)
    result = copy_template(source, "repository-id", "revision")
    assert result.id != source.id
    assert result.nodes == source.nodes
    assert result.automatic_enabled is False
    assert (
        result.provenance.repository,
        result.provenance.template_id,
        result.provenance.revision,
    ) == ("repository-id", source.id, "revision")
    assert source.automatic_enabled is True


def test_template_copy_requires_reviewed_origin():
    with pytest.raises(ValueError):
        copy_template(SCRIPT, "", "revision")
