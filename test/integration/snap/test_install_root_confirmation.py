import pytest

from .test_delayed_install_safety import setup_catalogue


@pytest.mark.parametrize("clear", [True, False])
def test_root_swap_before_install(snapshot_workspace, clear):
    c, s, p = setup_catalogue(snapshot_workspace)
    plan = c.get_installation_plan(s.id, clear_destination=clear)
    p.rename(p.parent / "former")
    p.mkdir()
    (p / "data").write_text("unrelated")
    try:
        c.install_with_result(s.id, clear_destination=clear, expected_plan=plan)
    except ValueError:
        pass
    assert (p / "data").read_text() == "unrelated"


@pytest.mark.parametrize("clear", [True, False])
@pytest.mark.parametrize("initially_present", [True, False])
def test_installation_confirmation_binds_absence(snapshot_workspace, clear, initially_present):
    c, s, path = setup_catalogue(snapshot_workspace)
    former = path.with_name("former")
    if not initially_present:
        path.rename(former)
    plan = c.get_installation_plan(s.id, clear_destination=clear)
    if initially_present:
        path.rename(former)
    else:
        path.mkdir()
        (path / "data").write_text("unrelated")
    with pytest.raises(ValueError, match="destinations changed"):
        c.install_with_result(s.id, clear_destination=clear, expected_plan=plan)
    if initially_present:
        assert not path.exists()
    else:
        assert (path / "data").read_text() == "unrelated"
