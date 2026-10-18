"""Nguoi duyet (SPEC 3.2 muc 11).

Nguoi van hanh la data engineer, KHONG co quyen ghi vao database cua ung dung nguon, nen ContractGate
khong ghi gi vao Postgres nguon. Loi that thi doi nguon tu sua o nguon; B8 tu kiem lai dung cac dong
nghi loi cua ho so (row_keys) va tu tha (gate.py). Module nay chi ghi so sach SQLite cua ContractGate.
"""

from __future__ import annotations

from collections.abc import Callable

from contractgate.core.model import Incident
from contractgate.gate import Gate


class ReviewError(Exception):
    pass


class Reviewer:
    def __init__(self, gate: Gate, allowed: Callable[[str], list[str]]):
        self.gate = gate
        self.state = gate.state
        self.adapter = gate.adapter
        self.table = gate.table
        self.allowed = allowed

    def _get(self, incident_id: int) -> Incident:
        inc = self.state.get_incident(incident_id)
        if inc is None:
            raise ReviewError(f"Không có hồ sơ #{incident_id}")
        return inc
