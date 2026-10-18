"""Dong nghi loi cua ho so va kiem lai sau khi nguon sua (SPEC 3.2 muc 8.1, buoc B5 va B8).

Nam ngoai bo luat da dong bang (drift.py gan nhan cho CA LO; o day xet TUNG DONG cua lo do).

- B5 `suspect_rows`: dong nao trong lo mang dau hieu loi -> incidents.row_keys. Lo tron chi dua dong
  loi vao; dong binh thuong cung lo khong bi dua vao.
- B8 `check_rows` / `all_clean`: o snapshot moi, moi dong trong row_keys hoac da bi xoa, hoac da sach
  -> ho so tu dong. KHONG dua vao viec "snapshot moi sach": phan thay doi cua S sach chi noi cac dong
  moi cua S khong co drift, khong noi cac dong loi cu da duoc sua.

Hai cho khac nguyen van bang muc 8.1 voi unit_change (do tren du lieu bo sinh,
ghi trong NOTES.md):
- Nghi loi: `r = gia_tri / median` gan muc k hon muc 1 theo thang log (r > sqrt(k), hoac r < sqrt(k)
  khi k < 1). Nguong +-25% quanh k chi bat 38-55% so don bi nhan 1000 vi gia trai rong 50-2000.
- Da sach: gia tri o S bang gia tri luc loi chia k (+-25%). Nguong theo median coi ~3% don binh
  thuong (giam gia nho, 1/r ~ 10) la chua sach, ho so co the khong bao gio tu dong.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from contractgate.core.drift import UNIT_TOLERANCE
from contractgate.core.model import ColumnProfile, Contract, DriftLabel, DriftType, Incident


def key_column(contract: Contract) -> str:
    keys = contract.by_kind("key")
    if not keys:
        raise ValueError(f"Contract {contract.table} không khai báo cột khóa (kind: key)")
    return keys[0].name


def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def _allowed(col: str, profiles: dict[str, ColumnProfile], contract: Contract) -> set[str]:
    spec = contract.columns.get(col)
    prof = profiles.get(col)
    return set(spec.allowed if spec else ()) | set(prof.categories if prof else ())


def _suspect_value(v, label: DriftLabel, prof: ColumnProfile | None, allowed: set[str]) -> bool:
    if label.drift_type is DriftType.UNIT_CHANGE:
        x, k = _num(v), label.k
        if x is None or x == 0 or not k or k == 1 or prof is None or not prof.median:
            # 0 nhan hay chia k van la 0: dong khong mang thong tin ve don vi.
            return False
        r = x / prof.median
        return r > math.sqrt(k) if k > 1 else r < math.sqrt(k)
    if label.drift_type is DriftType.NEW_VALUE:
        return v is not None and str(v) not in allowed
    if label.drift_type is DriftType.NULL_SPIKE:
        return v is None
    return False  # structural: khong chon dong


def suspect_rows(
    rows: list[dict],
    labels: list[DriftLabel],
    profiles: dict[str, ColumnProfile],
    contract: Contract,
) -> list[int]:
    """B5: order_id cac dong thay doi cua lo mang dau hieu loi theo it nhat mot nhan cua ho so."""
    key = key_column(contract)
    out: set = set()
    for lb in labels:
        if lb.column is None or lb.drift_type is DriftType.STRUCTURAL:
            continue
        prof = profiles.get(lb.column)
        allowed = _allowed(lb.column, profiles, contract)
        out |= {r[key] for r in rows if _suspect_value(r.get(lb.column), lb, prof, allowed)}
    return sorted(out)


def recheck_sql(incident: Incident, contract: Contract) -> str:
    """Cau SQL B8 doc lai dung cac dong cua ho so (`FROM <bang>`: adapter doc bang tai snapshot)."""
    key = key_column(contract)
    for c in incident.columns:
        if c not in contract.columns:
            raise ValueError(f"Cột {c} không có trong contract")
    cols = ", ".join([key, *incident.columns])
    ids = ", ".join(str(int(i)) for i in incident.row_keys)
    return f"SELECT {cols} FROM {contract.table} WHERE {key} IN ({ids})"


@dataclass
class RowCheck:
    ok: bool
    clean: list = field(default_factory=list)
    deleted: list = field(default_factory=list)
    dirty: list = field(default_factory=list)
    reason: str = ""  # vi sao khong the tu dong (structural, row_keys rong)

    @property
    def summary(self) -> str:
        if self.reason:
            return self.reason
        n = len(self.clean) + len(self.deleted) + len(self.dirty)
        s = f"{len(self.clean)}/{n} dòng đã sạch, {len(self.deleted)} dòng đã bị xóa ở nguồn"
        if self.dirty:
            s += f", {len(self.dirty)} dòng vẫn lỗi (vd {', '.join(map(str, self.dirty[:5]))})"
        return s


def _unit_fixed(v_then, v_now, k: float) -> bool:
    then = _num(v_then)
    if then is None:
        return True  # luc loi la NULL: cot nay khong mang thong tin ve don vi
    now = _num(v_now)
    if now is None:
        return False
    want = then / k
    if want == 0:
        return now == 0
    return abs(now - want) <= UNIT_TOLERANCE * abs(want)


def check_rows(
    incident: Incident,
    rows_now: list[dict],
    profiles: dict[str, ColumnProfile],
    contract: Contract,
    rows_then: list[dict] | None = None,
) -> RowCheck:
    """B8: tung dong trong row_keys o snapshot moi - da xoa, da sach, hay van loi.

    rows_now: cac dong do doc tai snapshot moi (dong khong con thi khong co trong danh sach).
    rows_then: cac dong do tai snapshot cua ho so (can cho unit_change: so voi gia tri luc loi).
    """
    if incident.drift_type is DriftType.STRUCTURAL:
        return RowCheck(False, reason="Drift cấu trúc không tự đóng (chỉ Thả hoặc hết hạn)")
    if not incident.row_keys:
        return RowCheck(
            False,
            reason="Hồ sơ không có dòng nghi lỗi nào: không tự đóng (chỉ Thả hoặc hết hạn)",
        )
    key = key_column(contract)
    now = {r[key]: r for r in rows_now}
    then = {r[key]: r for r in rows_then or []}
    res = RowCheck(True)
    for rid in incident.row_keys:
        row = now.get(rid)
        if row is None:
            res.deleted.append(rid)
            continue
        if incident.drift_type is DriftType.UNIT_CHANGE:
            k = float(incident.params["k"])
            old = then.get(rid, {})
            ok = all(_unit_fixed(old.get(c), row.get(c), k) for c in incident.columns)
        elif incident.drift_type is DriftType.NEW_VALUE:
            ok = all(
                row.get(c) is not None and str(row.get(c)) in _allowed(c, profiles, contract)
                for c in incident.columns
            )
        else:  # null_spike
            ok = all(row.get(c) is not None for c in incident.columns)
        (res.clean if ok else res.dirty).append(rid)
    res.ok = not res.dirty
    return res


def all_clean(
    incident: Incident,
    rows_now: list[dict],
    profiles: dict[str, ColumnProfile],
    contract: Contract,
    rows_then: list[dict] | None = None,
) -> bool:
    """Moi order_id trong row_keys hoac khong con o S, hoac da sach (muc 8.1, B8)."""
    return check_rows(incident, rows_now, profiles, contract, rows_then).ok
