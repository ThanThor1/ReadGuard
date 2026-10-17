import pytest

from contractgate.service import Service


@pytest.fixture
def svc(tmp_path):
    s = Service(state_path=tmp_path / "cg_state.sqlite")
    s.reset()
    return s
