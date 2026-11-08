"""Dòng nghi lỗi của hồ sơ và kiểm lại sau khi nguồn sửa (SPEC 3.2 mục 8.1, bước B5 và B8).

Nằm ngoài bộ luật đã đóng băng (drift.py gắn nhãn cho CẢ LÔ; ở đây xét TỪNG DÒNG của lô đó).

- B5 `suspect_rows`: dòng nào trong lô mang dấu hiệu lỗi -> incidents.row_keys. Lô trộn chỉ đưa dòng
  lỗi vào; dòng bình thường cùng lô không bị đưa vào.
- B8 `check_rows` / `all_clean`: ở snapshot mới, mọi dòng trong row_keys hoặc đã bị xóa, hoặc đã sạch
  -> hồ sơ tự đóng. KHÔNG dựa vào việc "snapshot mới sạch": phần thay đổi của S sạch chỉ nói các dòng
  mới của S không có drift, không nói các dòng lỗi cũ đã được sửa.

Hai chỗ khác nguyên văn bảng mục 8.1 với unit_change (đo trên dữ liệu bộ sinh,
ghi trong NOTES.md):
- Nghi lỗi: `r = gia_tri / median` gần mức k hơn mức 1 theo thang log (r > sqrt(k), hoặc r < sqrt(k)
  khi k < 1). Ngưỡng +-25% quanh k chỉ bắt 38-55% số đơn bị nhân 1000 vì giá trải rộng 50-2000.
- Đã sạch: giá trị ở S bằng giá trị lúc lỗi chia k (+-25%). Ngưỡng theo median coi ~3% đơn bình
  thường (giảm giá nhỏ, 1/r ~ 10) là chưa sạch, hồ sơ có thể không bao giờ tự đóng.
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
            # 0 nhân hay chia k vẫn là 0: dòng không mang thông tin về đơn vị.
            return False
        r = x / prof.median
        return r > math.sqrt(k) if k > 1 else r < math.sqrt(k)
    if label.drift_type is DriftType.NEW_VALUE:
        return v is not None and str(v) not in allowed
    if label.drift_type is DriftType.NULL_SPIKE:
        return v is None
    return False  # structural: không chọn dòng


def suspect_rows(
    rows: list[dict],
    labels: list[DriftLabel],
    profiles: dict[str, ColumnProfile],
    contract: Contract,
) -> list[int]:
    """B5: order_id các dòng thay đổi của lô mang dấu hiệu lỗi theo ít nhất một nhãn của hồ sơ."""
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
    """Câu SQL B8 đọc lại đúng các dòng của hồ sơ (`FROM <bang>`: adapter đọc bảng tại snapshot)."""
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
    reason: str = ""  # vì sao không thể tự đóng (structural, row_keys rỗng)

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
        return True  # lúc lỗi là NULL: cột này không mang thông tin về đơn vị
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
    """B8: từng dòng trong row_keys ở snapshot mới - đã xóa, đã sạch, hay vẫn lỗi.

    rows_now: các dòng đó đọc tại snapshot mới (dòng không còn thì không có trong danh sách).
    rows_then: các dòng đó tại snapshot của hồ sơ (cần cho unit_change: so với giá trị lúc lỗi).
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
    """Mọi order_id trong row_keys hoặc không còn ở S, hoặc đã sạch (mục 8.1, B8)."""
    return check_rows(incident, rows_now, profiles, contract, rows_then).ok
