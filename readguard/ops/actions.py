"""Thao tác của người vận hành (SPEC §19): "Xác nhận không phải lỗi" (`accept`) và "Mở lại" (`reopen`).

Nhật ký thao tác là một bảng chỉ-ghi-thêm `incident_actions` (cột ở `ACTION_COLS`). Một thao tác có hai dòng cùng
`action_id`:

    dòng yêu cầu   người vận hành ghi (lệnh `python -m readguard incident ...` hoặc trang web), `effective_batch` rỗng
    dòng áp dụng   dịch vụ ghi ở đầu lô N kế tiếp: `effective_batch` = N, `outcome`, chữ ký lỗi đã xác nhận

Dịch vụ là nơi duy nhất đóng dấu lô hiệu lực, nên quyết định của lô N luôn đã tính thao tác, và quyết định của các lô
trước N không bao giờ đổi. Bảng chưa có hoặc rỗng nghĩa là không có thao tác nào (benchmark luôn như vậy).

Nơi lưu (cùng cột, cùng hàm đọc/ghi ở file này):
- `readguard/ops/iceberg.py::IcebergActions`: bảng Iceberg `<namespace>.incident_actions`: dịch vụ trên Trino, lệnh, web;
- `DuckActions`: bảng `incident_actions` trong một file DuckDB riêng: đường DuckDB trong tiến trình, và test.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

from readguard import schema as S
from readguard.ops.signature import Signature

ACTIONS = ("accept", "reopen")
ACTION_COLS: list[tuple[str, str]] = [
    ("action_id", "VARCHAR"),
    ("incident_id", "VARCHAR"),
    ("action", "VARCHAR"),  # accept | reopen
    ("actor", "VARCHAR"),  # tên người thao tác, chữ tự do (chưa có đăng nhập)
    ("reason", "VARCHAR"),
    ("requested_at", "VARCHAR"),  # ISO 8601, UTC, tới micro giây
    ("effective_batch", "INTEGER"),  # rỗng ở dòng yêu cầu; lô hiệu lực ở dòng áp dụng
    ("outcome", "VARCHAR"),  # dòng áp dụng: applied | noop | unknown_incident
    ("signature_json", "VARCHAR"),  # dòng áp dụng: chữ ký lỗi được xác nhận (hoặc được mở lại)
    # Dòng yêu cầu xác nhận: JSON các giá trị lạ người thao tác đã thấy khi bấm (kiểu giá trị lạ). Dịch vụ xác nhận
    # đúng tập này; giá trị xuất hiện sau đó vẫn là lỗi. NULL: không ghi (lệnh CLI không chỉ ra giá trị).
    ("seen_values_json", "VARCHAR"),
]
ACTION_SCHEMA = S.arrow_schema(ACTION_COLS)
MAX_TRIES = 5  # số lần thử khi nhiều tiến trình cùng ghi (xung đột commit)


@dataclass(frozen=True)
class Action:
    """Một dòng của `incident_actions`."""

    action_id: str
    incident_id: str
    action: str
    actor: str
    reason: str
    requested_at: str
    effective_batch: int | None = None
    outcome: str | None = None
    signature_json: str | None = None
    seen_values_json: str | None = None

    @property
    def signature(self) -> Signature | None:
        return Signature.from_json(self.signature_json) if self.signature_json else None


@dataclass(frozen=True)
class Accepted:
    """Một sự cố đang ở trạng thái `accepted` tại một lô: chữ ký lỗi, lô hiệu lực N, ai, vì sao."""

    incident_id: str
    signature: Signature
    since: int
    actor: str
    reason: str


class Conflict(Exception):
    """Ghi thất bại vì tiến trình khác vừa ghi (commit conflict, file đang bị khóa): đọc lại rồi thử lại."""


# ---- đọc nhật ký --------------------------------------------------------------------------------------------------
def _order(a: Action) -> tuple[str, str]:
    return (a.requested_at, a.action_id)


def requests(rows: list[Action]) -> list[Action]:
    """Dòng yêu cầu, theo thứ tự thời gian."""
    return sorted((r for r in rows if r.effective_batch is None), key=_order)


def applied(rows: list[Action]) -> dict[str, Action]:
    """action_id → dòng áp dụng."""
    return {r.action_id: r for r in rows if r.effective_batch is not None}


def pending(rows: list[Action]) -> list[Action]:
    """Yêu cầu chưa được dịch vụ áp dụng, theo thứ tự thời gian (trang web hiện "đang chờ áp dụng ở lô kế tiếp")."""
    done = applied(rows)
    return [r for r in requests(rows) if r.action_id not in done]


def accepted_at(rows: list[Action], B: int) -> dict[str, Accepted]:
    """Sự cố đang `accepted` ở lô B: phát lại các thao tác đã áp dụng có lô hiệu lực ≤ B, theo thứ tự áp dụng."""
    done = sorted(
        (r for r in applied(rows).values() if r.outcome == "applied" and r.effective_batch <= B),
        key=lambda r: (r.effective_batch, *_order(r)),
    )
    state: dict[str, Accepted] = {}
    for r in done:
        if r.action == "accept":
            state[r.incident_id] = Accepted(
                r.incident_id, r.signature, r.effective_batch, r.actor, r.reason
            )
        else:
            state.pop(r.incident_id, None)
    return state


# ---- ghi: yêu cầu (lệnh, web) và áp dụng (dịch vụ) -----------------------------------------------------------------
def request(
    store,
    incident_id: str,
    action: str,
    actor: str,
    reason: str,
    now: datetime | None = None,
    seen_values: list[str] | None = None,
) -> tuple[Action, bool]:
    """Ghi một yêu cầu thao tác; trả (dòng yêu cầu, có ghi mới không). Lệnh CLI và trang web cùng gọi hàm này.

    `seen_values` (xác nhận sự cố giá trị lạ): các giá trị lạ người thao tác đang thấy. Dịch vụ chỉ xác nhận đúng
    các giá trị này, kể cả khi giá trị khác xuất hiện trước lúc áp dụng (SPEC §19.4).

    Idempotent: nếu thao tác gần nhất của sự cố (đang chờ hoặc đã áp dụng) đã là `action` thì không ghi gì, trả lại
    dòng đó. Bấm "Xác nhận" hai lần chỉ có một bản ghi. Mở lại một sự cố chưa từng được xác nhận là lỗi.
    """
    if action not in ACTIONS:
        raise ValueError(f"Thao tác không hợp lệ: {action}")
    incident_id, actor, reason = incident_id.strip(), actor.strip(), reason.strip()
    if not incident_id:
        raise ValueError("Thiếu mã sự cố")
    if not actor:
        raise ValueError("Thiếu tên người thao tác")
    if not reason:
        raise ValueError("Thiếu lý do")
    at = (now or datetime.now(UTC)).isoformat(timespec="microseconds")
    out: dict[str, tuple[Action, bool]] = {}

    def plan(rows: list[Action]) -> list[Action]:
        done = applied(rows)
        mine = [
            r
            for r in requests(rows)
            if r.incident_id == incident_id
            and done.get(r.action_id, r).outcome != "unknown_incident"
        ]
        if mine and mine[-1].action == action:
            out["r"] = (mine[-1], False)
            return []
        if not mine and action == "reopen":
            raise ValueError(f"Sự cố {incident_id} chưa được xác nhận, không có gì để mở lại")
        key = f"{incident_id}|{action}|{actor}|{reason}|{at}"
        seen = (
            json.dumps(sorted(set(seen_values)), ensure_ascii=False)
            if seen_values is not None and action == "accept"
            else None
        )
        a = Action(
            hashlib.sha1(key.encode()).hexdigest()[:16],
            incident_id,
            action,
            actor,
            reason,
            at,
            seen_values_json=seen,
        )
        out["r"] = (a, True)
        return [a]

    store.append_planned(plan)
    return out["r"]


def apply_pending(store, B: int, resolve: Callable[[str], Signature | None]) -> list[Action]:
    """Dịch vụ, đầu lô B: áp dụng mọi yêu cầu đang chờ, theo thứ tự thời gian, hiệu lực từ lô B; trả dòng áp dụng.

    `resolve(incident_id)` cho chữ ký lỗi của sự cố theo trạng thái cuối lô B − 1 (None nếu không có sự cố đó).
    Xác nhận một sự cố đang `accepted`, hay mở lại một sự cố không `accepted`, ghi `noop`. Cả xác nhận lẫn mở lại
    trước cùng một lô thì áp dụng cả hai theo thứ tự, ghi đủ cả hai.
    """
    out: list[Action] = []

    def plan(rows: list[Action]) -> list[Action]:
        waiting = pending(rows)
        if not waiting:
            return []
        state = accepted_at(rows, B)
        new = []
        for p in waiting:
            sig: Signature | None = None
            if p.action == "accept":
                if p.incident_id in state:
                    outcome, sig = "noop", state[p.incident_id].signature
                else:
                    sig = _only_seen(resolve(p.incident_id), p)
                    outcome = "applied" if sig is not None else "unknown_incident"
                    if sig is not None:
                        state[p.incident_id] = Accepted(p.incident_id, sig, B, p.actor, p.reason)
            elif p.incident_id in state:
                outcome, sig = "applied", state.pop(p.incident_id).signature
            else:
                outcome = "noop"
            new.append(
                replace(
                    p,
                    effective_batch=B,
                    outcome=outcome,
                    signature_json=sig.to_json() if sig else None,
                )
            )
        out[:] = new
        return new

    store.append_planned(plan)
    return out


def _only_seen(sig: Signature | None, p: Action) -> Signature | None:
    """Chữ ký giá trị lạ chỉ gồm đúng các giá trị người thao tác đã thấy (nếu yêu cầu có ghi)."""
    if sig is None or sig.drift_type != "new_value" or p.seen_values_json is None:
        return sig
    return replace(sig, values=tuple(json.loads(p.seen_values_json)))


def with_retry(fn: Callable[[], object], tries: int = MAX_TRIES, wait: float = 0.05):
    """Chạy `fn`; gặp `Conflict` thì chờ (tăng dần) rồi chạy lại, tối đa `tries` lần, quá thì ném lỗi."""
    for i in range(tries):
        try:
            return fn()
        except Conflict:
            if i == tries - 1:
                raise
            time.sleep(wait * 2**i)
    return None


def to_arrow(rows: list[Action]) -> pa.Table:
    return pa.Table.from_pylist([asdict(r) for r in rows], schema=ACTION_SCHEMA)


def from_records(recs: list[dict]) -> list[Action]:
    """Dòng đọc từ bảng → `Action`; bảng tạo trước khi có một cột thì cột đó là NULL."""
    return [Action(**{c: r.get(c) for c, _ in ACTION_COLS}) for r in recs]


def describe(a: Action) -> str:
    """Một dòng chữ cho người đọc (lệnh CLI in ra)."""
    sig = a.signature
    what = f" ({sig.text()})" if sig else ""
    when = (
        f"hiệu lực từ lô {a.effective_batch} [{a.outcome}]"
        if a.effective_batch is not None
        else "đang chờ áp dụng ở lô kế tiếp"
    )
    return f"{a.action} {a.incident_id}{what} bởi {a.actor}: {a.reason}; {when}"


# ---- nơi lưu trong một file DuckDB --------------------------------------------------------------------------------
class DuckActions:
    """`incident_actions` trong một file DuckDB riêng (không phải file trạng thái của cổng). Mỗi lần đọc/ghi mở
    rồi đóng kết nối, để lệnh CLI và cổng ở hai tiến trình dùng chung được; file đang bị khóa thì thử lại.

    Lớp con đổi `TABLE`, `COLS`, `decode`, `encode` để lưu một nhật ký chỉ-ghi-thêm khác trong cùng file
    (`readguard/ops/settings.py::DuckSettings`)."""

    TABLE = "incident_actions"
    COLS = ACTION_COLS
    decode = staticmethod(from_records)
    encode = staticmethod(to_arrow)

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _connect(self, read_only: bool):
        try:
            return duckdb.connect(str(self.path), read_only=read_only)
        except duckdb.IOException as e:  # tiến trình khác đang giữ file
            raise Conflict(str(e)) from e

    def read(self) -> list[Action]:
        if not self.path.exists():
            return []

        def go():
            con = self._connect(read_only=True)
            try:
                if not con.execute(
                    "SELECT 1 FROM information_schema.tables WHERE table_name = ?", [self.TABLE]
                ).fetchall():
                    return []
                cur = con.execute(f"SELECT * FROM {self.TABLE}")
                names = [d[0] for d in cur.description]
                return self.decode([dict(zip(names, r, strict=True)) for r in cur.fetchall()])
            finally:
                con.close()

        return with_retry(go)

    def append_planned(self, plan: Callable[[list[Action]], list[Action]]) -> None:
        """Đọc nhật ký, để `plan` quyết định ghi thêm dòng nào, rồi ghi, trong cùng một kết nối giữ khóa file."""

        def go():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            con = self._connect(read_only=False)
            try:
                body = ", ".join(f"{c} {t}" for c, t in self.COLS)
                con.execute(f"CREATE TABLE IF NOT EXISTS {self.TABLE} ({body})")
                for c, t in self.COLS:  # bảng tạo bằng phiên bản cũ: thêm cột mới vào cuối
                    con.execute(f"ALTER TABLE {self.TABLE} ADD COLUMN IF NOT EXISTS {c} {t}")
                cur = con.execute(f"SELECT * FROM {self.TABLE}")
                names = [d[0] for d in cur.description]
                rows = self.decode([dict(zip(names, r, strict=True)) for r in cur.fetchall()])
                new = plan(rows)
                if new:
                    con.register("_new_actions", self.encode(new))
                    con.execute(f"INSERT INTO {self.TABLE} SELECT * FROM _new_actions")
                    con.unregister("_new_actions")
            finally:
                con.close()

        with_retry(go)
