from dataclasses import replace

import pytest

from contractgate.service import Service


@pytest.fixture
def svc_no_group(tmp_path):
    """Cau hinh khong khai bao nhom nhat quan (P3a cua SPEC v2)."""
    s = Service(state_path=tmp_path / "cg_state.sqlite")
    s.reports = [replace(r, group_id=None) for r in s.reports]
    s.groups = []
    s.reset()
    return s


@pytest.fixture
def svc(tmp_path):
    s = Service(state_path=tmp_path / "cg_state.sqlite")
    s.reset()
    return s
