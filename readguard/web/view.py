"""Dữ liệu cho trang theo dõi, chỉ đọc ba bảng mà ReadGuard đã ghi:

    report_results     quyết định từng báo cáo ở từng lô, kèm lý do (tau, max_dev, n_suspect, residual, …)
    gate_incidents     sự cố mà cổng dùng ở từng lô (open, accepted), bộ đếm dòng nghi lỗi của lô
    incident_actions   nhật ký thao tác của người vận hành

File này không quyết định gì: mọi chế độ, lô, nhãn lấy nguyên từ bảng; ở đây chỉ chọn dòng, đếm, và viết thành chữ.
Không import fastapi: test được khi chưa cài extra `readguard[web]`.
"""

from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass, field

import pandas as pd

from readguard.ops import actions as A
from readguard.ops.signature import DRIFT_TEXT

# Bộ phát hiện đang chạy (`detector` của cấu hình) → tên hiển thị ở đầu trang.
DETECTOR_TEXT = {"gx": "Great Expectations", "sql": "luật SQL chạy trên DuckDB"}

# Kiểu lỗi → luật đã báo lỗi, bằng lời. Với gx/sql, mọi luật là câu SQL của khối `checks` trong readguard.yaml
# (readguard/detect/checks.py), chạy bằng công cụ ghi ở `RUNNER_TEXT`; ghi kèm tên luật (rows, lot).
GX_EXPECTATION = "UnexpectedRowsExpectation (Great Expectations)"
RUNNER_TEXT = {"gx": GX_EXPECTATION, "sql": "DuckDB"}
_RULE = {
    "new_value": "giá trị phải thuộc tập giá trị đã thấy ở lô 0",
    "unit": "tỉ số r = giá trị ÷ đơn vị tính ÷ giá đơn vị chuẩn của nhóm phải nhỏ hơn ngưỡng (mặc định 5 lần)",
    "null_spike": "ô không được trống khi tỉ lệ ô trống tăng vọt so với lô 0",
}
_LOT = "trung vị r của cả lô vượt 1,05 hai lô liên tiếp (không chỉ ra được dòng nào lỗi)"


def rule_text(drift_type: str, certainty: str, detector: str | None) -> str:
    """Luật nào đã mở sự cố, bằng lời. Sự cố 'low' của kiểu đổi đơn vị đến từ luật SQL `lot` (mức lô, không chỉ ra
    dòng nào). Bộ phát hiện bên ngoài (external) chỉ có lời mô tả theo kiểu lỗi."""
    runner = RUNNER_TEXT.get(detector or "")
    if drift_type == "unit" and certainty == "low":
        return f"{runner}, luật SQL lot: {_LOT}" if runner else f"luật mức lô: {_LOT}"
    text = _RULE.get(drift_type, drift_type)
    if runner and drift_type in _RULE:
        return f"{runner}, luật SQL rows: {text}"
    return text


# Chế độ → (tên hiển thị bằng lời thường, màu nền, màu chữ). Mã chế độ vẫn hiện ở phần chi tiết và khi
# rê chuột; người vận hành đọc tên hiển thị.
MODES = {
    "full": ("Bình thường", "#E9ECEF", "#374151"),
    "pass": ("Bình thường, có dữ liệu lạ", "#DDEFEA", "#1F6B5F"),
    "clean": ("Đã loại dòng nghi lỗi", "#FFE7D1", "#9A4A12"),
    "pin": ("Tạm giữ số cũ", "#E8E3F3", "#5B4391"),
    "warn": ("Cần kiểm tra", "#FDE2E2", "#991B1B"),
}
BOXES = ["full", "pass", "clean", "pin", "warn"]
PROTECTED = [
    "clean",
    "pin",
    "warn",
]  # chế độ mà số hiển thị khác số tính thẳng trên dữ liệu hiện tại
# Nghĩa của từng chế độ bằng lời thường (hiện ở chú giải, ô tổng quan, và khi rê chuột).
MODE_HELP = {
    "full": "Không dính dữ liệu lỗi: hiện số mới nhất.",
    "pass": "Có dòng nghi lỗi nhưng mọi cách hiểu chỉ lệch trong mức cho phép: vẫn hiện số mới.",
    "clean": "Đã bỏ qua các dòng nghi lỗi rồi mới tính số.",
    "pin": "Chưa biết chắc dòng nào sai: tạm giữ số của lô trước sự cố.",
    "warn": "Hiện số chưa xử lý, kèm cảnh báo.",
}
# Độ chắc chắn của bộ phát hiện (`certainty`) → lời thường; mã gốc vẫn hiện trong ngoặc cho kỹ sư.
CERTAINTY_TEXT = {
    "exact": "chắc chắn, chỉ ra đúng giá trị lạ",
    "high": "cao, chỉ ra được từng dòng sai",
    "low": "thấp, chỉ thấy cả lô bất thường, chưa chỉ ra dòng nào",
    "approx": "ước lượng",
}


def certainty_text(c: str | None) -> str:
    return CERTAINTY_TEXT.get(c or "", c or "—")


RECENT = 10  # "đã đóng gần đây": trong 10 lô
SPIKE = 3.0  # bộ đếm bất thường: lô mới nhất gấp 3 lần trung vị các lô trước (kể từ lô hiệu lực)
SPIKE_MIN = 10  # và ít nhất 10 dòng


def pct(x: float) -> str:
    """0.021 → "2,1%", 0.5 → "50%" (dấu phẩy thập phân)."""
    v = round(float(x) * 100, 1)
    s = f"{v:.0f}" if v == int(v) else f"{v:.1f}".replace(".", ",")
    return s + "%"


def ids(s) -> list[str]:
    return json.loads(s) if isinstance(s, str) and s else []


def reason(r, any_incident: bool) -> str:
    """Lý do bằng lời thường, ghép từ các cột của `report_results` (không tính lại gì)."""
    if r.get("reason") == "no_alternative_hypothesis":
        why = "Không có cách hiểu thay thế" + (
            " (hệ số ước = 1)" if "hệ số ước = 1" in (r.get("label") or "") else ""
        )
        if r["mode"] == "pin":
            return f"{why} · chưa hiện số mới, giữ số lô {int(r['read_batch'])}"
        if r["mode"] == "clean":
            return f"{why} · bỏ qua sự kiện của {int(r['n_suspect'] or 0)} dòng nghi lỗi"
        return f"{why} · số chưa xử lý, kèm cảnh báo"
    if r["mode"] == "full":
        if ids(r.get("accepted_incidents")):
            return "Cột lỗi đã được xác nhận hợp lệ"
        return "Không đọc cột lỗi" if any_incident else "Không có sự cố"
    dev, tau = r.get("max_dev"), r.get("tau")
    has = dev is not None and not pd.isna(dev) and tau is not None and not pd.isna(tau)
    if r["mode"] == "pass":
        return (
            f"Đọc cột lỗi · mọi cách hiểu lệch tối đa {pct(dev)} ≤ mức cho phép {pct(tau)} · số gồm cả dòng nghi lỗi"
            if has
            else "Đọc cột lỗi"
        )
    if r["mode"] == "clean":
        head = f"Đọc cột lỗi · lệch {pct(dev)} > {pct(tau)}" if has else "Đọc cột lỗi"
        return (
            f"{head} · bỏ qua sự kiện của {int(r['n_suspect'] or 0)} dòng nghi lỗi · phần dư "
            f"{int(r['residual'] or 0)}"
        )
    if r["mode"] == "pin":
        return f"Đọc cột lỗi · chưa hiện số mới, giữ số lô {int(r['read_batch'])}"
    return "Đọc cột lỗi · số chưa xử lý, kèm cảnh báo"


def plain(r, any_incident: bool) -> str:
    """Một câu ngắn cho người vận hành: báo cáo đang hiện gì và vì sao (chi tiết kỹ thuật ở `reason`)."""
    if r["mode"] == "full":
        if ids(r.get("accepted_incidents")):
            return "Thay đổi ở nguồn đã được xác nhận hợp lệ"
        return "Không dùng cột đang có sự cố" if any_incident else "Không có sự cố"
    if r["mode"] == "pass":
        return "Có dòng nghi lỗi nhưng kết quả chỉ lệch trong mức cho phép"
    if r["mode"] == "clean":
        return f"Đã bỏ {int(r.get('n_suspect') or 0):,} dòng nghi lỗi khỏi phép tính".replace(
            ",", "."
        )
    if r["mode"] == "pin":
        return f"Chưa biết chắc dòng nào sai, tạm hiện số của lô {int(r['read_batch'])}"
    return "Số chưa xử lý, kèm cảnh báo"


@dataclass
class Card:
    incident_id: str
    column: str
    drift: str
    values: list[str]
    start: int
    n_suspect: int | None
    n_reports: int
    status: str  # open | accepted | resolved
    pending: list[A.Action] = field(default_factory=list)
    accepted: A.Accepted | None = None
    # accepted: dòng nghi lỗi từ lô hiệu lực (giá trị lạ: chỉ dòng khác chữ ký; vào luật cảnh báo)
    since_count: int = 0
    alarm: str = ""  # accepted: cảnh báo nổi bật
    closed_at: int | None = None
    match_count: int | None = None  # accepted, giá trị lạ: dòng khớp chữ ký (chỉ để thông tin)
    table: str = ""  # bảng của cột (để hiện `<bảng>.<cột>`)


@dataclass
class Page:
    batch: int
    counts: dict[str, int]
    open_cards: list[Card]
    closed_cards: list[Card]
    reports: list[dict]
    batches: list[int]
    grid: dict[str, dict[int, dict]]
    marks: dict[int, list[str]]
    pending: list[A.Action]
    names: dict[str, tuple[str, str]] = field(default_factory=dict)


def _table(r) -> str:
    """Bảng của một dòng gate_incidents (dòng ghi trước M13 không có cột này)."""
    t = getattr(r, "table_name", None) if not isinstance(r, dict) else r.get("table_name")
    return t if isinstance(t, str) else ""


def current_batch(res: pd.DataFrame) -> int:
    return int(res.batch.max()) if len(res) else -1


def _affected(res_b: pd.DataFrame, iid: str) -> list[str]:
    return sorted(r.report_id for r in res_b.itertuples() if iid in ids(r.incident_ids))


def _alarm(counts: list[int], derived_vals: list[str]) -> str:
    if derived_vals:
        vals = ", ".join(f"'{v}'" for v in derived_vals)
        return (
            f"Có giá trị mới sau khi bạn xác nhận: {vals}. Giá trị này chưa được xác nhận, đang được xử lý "
            "như lỗi mới."
        )
    if len(counts) >= 3:
        last, before = counts[-1], statistics.median(counts[:-1])
        if last >= SPIKE_MIN and last > SPIKE * max(before, 1):
            return (
                f"Lô mới nhất có {last} dòng nghi lỗi, gấp {last / max(before, 1):.0f} lần bình thường. "
                "Có thể là lỗi mới trên cùng cột: cân nhắc mở lại."
            )
    return ""


def build(
    res: pd.DataFrame,
    inc: pd.DataFrame,
    actions: list[A.Action],
    names: dict[str, tuple[str, str]] | None = None,
) -> Page:
    """Mọi thứ trang chính cần, từ ba bảng."""
    B = current_batch(res)
    res_b = res[res.batch == B]
    inc_b = inc[inc.batch == B] if len(inc) else inc
    pend = A.pending(actions)
    acc = A.accepted_at(actions, B) if B >= 0 else {}

    open_cards = []
    for r in inc_b[inc_b.status == "open"].itertuples() if len(inc_b) else []:
        open_cards.append(
            Card(
                r.incident_id,
                r.column_name,
                DRIFT_TEXT.get(r.drift_type, r.drift_type),
                ids(r.values_json),
                int(r.start_batch),
                None if pd.isna(r.n_suspect_cur) else int(r.n_suspect_cur),
                len(_affected(res_b, r.incident_id)),
                "open",
                [p for p in pend if p.incident_id == r.incident_id],
                table=_table(r),
            )
        )

    closed = []
    for a in acc.values():
        rows = (
            inc[inc.accepted_by.apply(lambda s, i=a.incident_id: i in ids(s))] if len(inc) else inc
        )
        rows = rows[rows.batch >= a.since] if len(rows) else rows
        # Từng lô kể từ N: tổng số sự kiện nghi lỗi ở cột, và số mang giá trị khớp chữ ký đã xác nhận (giá trị lạ).
        # Luật cảnh báo chỉ xét phần còn lại; đổi đơn vị, ô trống tăng không tách được nên xét cả tổng.
        span = range(a.since, B + 1) if B >= a.since else range(0)
        tot = rows.groupby("batch").n_suspect_batch.sum() if len(rows) else pd.Series(dtype=int)
        tot = tot.reindex(span, fill_value=0)
        split = a.signature.drift_type == "new_value" and "n_match_batch" in rows
        match = (
            rows.groupby("batch").n_match_batch.sum().reindex(span, fill_value=0)
            if split and len(rows)
            else tot * 0
        )
        other = tot - match if split else tot
        base = a.incident_id.split("#")[0]
        der = inc_b[(inc_b.base_id == base) & (inc_b.status == "open")] if len(inc_b) else inc_b
        new_vals = [v for d in der.itertuples() for v in ids(d.values_json)]
        new_vals = [v for v in dict.fromkeys(new_vals) if v not in a.signature.values]
        c = Card(
            a.incident_id,
            a.signature.column,
            DRIFT_TEXT.get(a.signature.drift_type, a.signature.drift_type),
            list(a.signature.values),
            a.since,
            None,
            len(_affected_acc(res_b, a.incident_id)),
            "accepted",
            [p for p in pend if p.incident_id == a.incident_id],
            a,
            int(other.sum()),
            _alarm([int(x) for x in other.tolist()], new_vals),
            match_count=int(match.sum()) if split else None,
            table=a.signature.table,
        )
        closed.append(c)
    # Đóng theo dữ liệu (resolved): có ở lô trước, không còn ở lô hiện tại, không phải do xác nhận.
    if len(inc):
        seen = inc.groupby("incident_id").batch.max()
        for iid, last in seen.items():
            if last < B and B - last <= RECENT and iid not in acc:
                r = inc[(inc.incident_id == iid) & (inc.batch == last)].iloc[0]
                if r.status == "accepted":
                    continue
                closed.append(
                    Card(
                        iid,
                        r.column_name,
                        DRIFT_TEXT.get(r.drift_type, r.drift_type),
                        ids(r.values_json),
                        int(r.start_batch),
                        None,
                        0,
                        "resolved",
                        closed_at=int(last) + 1,
                        table=_table(r),
                    )
                )

    any_inc = bool(len(open_cards)) or any(ids(x) for x in res_b.incident_ids)
    reports = []
    for r in res_b.to_dict("records"):
        hit = bool(ids(r["incident_ids"])) or bool(ids(r.get("accepted_incidents")))
        name, owner = (names or {}).get(r["report_id"], (r["report_id"], ""))
        reports.append(
            {
                **r,
                "reason": reason(r, any_inc),
                "plain": plain(r, any_inc),
                "hit": hit,
                "mode_info": MODES[r["mode"]],
                "name": name,
                "owner": owner,
            }
        )
    reports.sort(key=lambda r: (not r["hit"], r["owner"], r["name"]))

    counts = {m: int((res_b["mode"] == m).sum()) for m in MODES}
    batches = sorted(int(b) for b in res.batch.unique())
    grid: dict[str, dict[int, dict]] = {}
    any_by_batch = {b: bool(any(ids(x) for x in g.incident_ids)) for b, g in res.groupby("batch")}
    for r in res.to_dict("records"):
        b = int(r["batch"])
        grid.setdefault(r["report_id"], {})[b] = {
            "mode": r["mode"],
            "info": MODES[r["mode"]],
            "reason": reason(r, any_by_batch.get(b, False))
            + (f" · {r['label']}" if r["label"] else ""),
        }
    return Page(
        B,
        counts,
        open_cards,
        closed,
        reports,
        batches,
        grid,
        marks(inc, actions),
        pend,
        names or {},
    )


def _affected_acc(res_b: pd.DataFrame, accept_id: str) -> list[str]:
    return sorted(r.report_id for r in res_b.itertuples() if accept_id in ids(r.accepted_incidents))


def marks(inc: pd.DataFrame, actions: list[A.Action]) -> dict[int, list[str]]:
    """Đánh dấu trên lưới lịch sử: lô bắt đầu sự cố (▲), lô xác nhận (✓), lô mở lại (↺)."""
    out: dict[int, list[str]] = {}
    if len(inc):
        for iid, start in inc.groupby("incident_id").start_batch.min().items():
            out.setdefault(int(start), []).append(f"▲ {iid} bắt đầu")
    for r in A.applied(actions).values():
        if r.outcome == "applied":
            sym = "✓ xác nhận" if r.action == "accept" else "↺ mở lại"
            out.setdefault(int(r.effective_batch), []).append(f"{sym} {r.incident_id} ({r.actor})")
    return out


def incident_detail(
    res: pd.DataFrame,
    inc: pd.DataFrame,
    actions: list[A.Action],
    iid: str,
    names=None,
    detector: str | None = None,
):
    """Trang chi tiết: dòng gate_incidents mới nhất của sự cố, báo cáo bị ảnh hưởng qua các lô, nhật ký thao tác."""
    B = current_batch(res)
    rows = inc[inc.incident_id == iid] if len(inc) else inc
    info = rows.sort_values("batch").iloc[-1].to_dict() if len(rows) else None
    acc = A.accepted_at(actions, B).get(iid) if B >= 0 else None
    touched = {
        r.report_id
        for r in res.itertuples()
        if iid in ids(r.incident_ids) or iid in ids(r.accepted_incidents)
    }
    reps = sorted(touched)
    base = iid.split("#")[0]
    log = sorted(
        (a for a in actions if a.incident_id == iid or a.incident_id.split("#")[0] == base),
        key=lambda a: (a.requested_at, a.effective_batch is not None),
    )
    page = build(res, inc, actions, names)
    grid = {r: page.grid.get(r, {}) for r in reps}
    # Báo cáo mà sự cố đang chạm ở lô hiện tại, kèm tình trạng và câu giải thích (như bảng của trang chính).
    now = [
        r
        for r in page.reports
        if iid in ids(r.get("incident_ids")) or iid in ids(r.get("accepted_incidents"))
    ]
    return {
        "now": now,
        "certainty": certainty_text(info["certainty"]) if info else "",
        "B": B,
        "info": info,
        "accepted": acc,
        "pending": [p for p in A.pending(actions) if p.incident_id == iid],
        "reports": reps,
        "grid": grid,
        "batches": page.batches,
        "marks": page.marks,
        "log": log,
        "vals": ids(info["values_json"]) if info else [],
        "drift": DRIFT_TEXT.get(info["drift_type"], "") if info else "",
        "table": _table(info) if info else "",
        "names": names or {},
        "rule": rule_text(info["drift_type"], info["certainty"], detector) if info else "",
    }


def confirm(res: pd.DataFrame, inc: pd.DataFrame, iid: str) -> dict:
    """Nội dung form xác nhận: báo cáo sẽ về bình thường, câu cảnh báo với lô hiệu lực dự kiến."""
    B = current_batch(res)
    res_b = res[res.batch == B]
    rows = inc[(inc.incident_id == iid) & (inc.batch == B)] if len(inc) else inc
    r = rows.iloc[0].to_dict() if len(rows) else None
    N = B + 1
    if r is not None and r["drift_type"] == "new_value":
        vals = ", ".join(f"'{v}'" for v in ids(r["values_json"]))
        warn = f"Từ lô {N}, giá trị {vals} được coi là hợp lệ."
    elif r is not None:
        warn = (
            f"Từ lô {N}, thay đổi ở {r['column_name']} "
            f"({DRIFT_TEXT.get(r['drift_type'], r['drift_type'])}) được coi là hợp lệ."
        )
    else:
        warn = f"Từ lô {N}, lỗi này được coi là hợp lệ."
    warn += " Các báo cáo dưới đây sẽ hiện số chưa hoàn tác. Hãy kiểm tra SQL của chúng."
    vals = ids(r["values_json"]) if r is not None else []
    return {
        "B": B,
        "N": N,
        "info": r,
        "values": vals,
        "seen_values": json.dumps(sorted(vals), ensure_ascii=False),
        "reports": _affected(res_b, iid),
        "warning": warn,
    }


STALE = "Trang đã cũ, tải lại để xem thay đổi."


def stale(c: dict, seen_batch: str, seen_values: str) -> bool:
    """Form xác nhận gửi kèm lô và tập giá trị lạ người vận hành đã thấy; khác hiện tại thì trang đã cũ (ví dụ 'Y'
    vừa xuất hiện, hoặc dịch vụ đã xử lý thêm lô): không ghi, bắt tải lại để không xác nhận thứ chưa nhìn thấy."""
    try:
        values = sorted(json.loads(seen_values))
    except (ValueError, TypeError):
        return True
    return seen_batch.strip() != str(c["B"]) or values != sorted(c["values"])


# ---- mức lệch chấp nhận được của chủ báo cáo (M19, readguard/ops/settings.py) -------------------------------------------
PRESETS = (0.0, 0.005, 0.01, 0.02, 0.05, 0.10)  # các mức gợi ý trên trang, dạng tỉ lệ
MODE_CHOICES = {
    "auto": (
        "Tự bảo vệ số liệu (khuyên dùng)",
        "Khi lệch quá mức cho phép, ReadGuard bỏ dòng nghi lỗi hoặc tạm giữ số cũ.",
    ),
    "warn": (
        "Chỉ cảnh báo",
        "Luôn hiện số mới nhất kèm cảnh báo; không bao giờ thay số.",
    ),
}


def pct_fine(x: float) -> str:
    """Như `pct` nhưng giữ được độ lệch nhỏ: 0.00034 → "0,03%", 0 → "0%"."""
    v = float(x) * 100
    if v == 0:
        return "0%"
    if abs(v) < 0.1:
        return f"{v:.2f}".replace(".", ",") + "%"
    return pct(x)


def parse_pct(text: str) -> float:
    """Chữ người dùng gõ, theo %, → tỉ lệ: "1,5" → 0.015, "2 %" → 0.02. Sai định dạng thì ValueError."""
    t = text.strip().replace("%", "").replace(",", ".").strip()
    if not t:
        raise ValueError("Chưa nhập mức lệch")
    try:
        return float(t) / 100
    except ValueError:
        raise ValueError(f"Mức lệch phải là một số, ví dụ 1 hoặc 0,5: {text!r}") from None


def settings_page(
    res: pd.DataFrame,
    rid: str,
    default: tuple[float, str] | None,
    rows: list,
    names: dict[str, tuple[str, str]] | None = None,
) -> dict:
    """Dữ liệu cho trang "Mức lệch chấp nhận được" của một báo cáo.

    `res`: `report_results` (mã báo cáo gốc); `default`: (τ, cách xử lý) theo hợp đồng báo cáo, None thì lấy τ ở lô
    mới nhất của `res`; `rows`: nhật ký `report_settings`. Phần xem trước dùng `max_dev` của các lô đã thử các cách
    hiểu: đặt τ thì lô nào có độ lệch ≤ τ sẽ hiện số mới.
    """
    from readguard.ops import settings as ST

    mine = res[res.report_id == rid] if len(res) else res
    B = current_batch(res)
    last = mine[mine.batch == mine.batch.max()].iloc[0].to_dict() if len(mine) else None
    if default is None:
        tau0 = float(last["tau"]) if last is not None and pd.notna(last.get("tau")) else 0.0
        default = (tau0, "auto")
    now = ST.current(rows).get(rid)
    tau, mode = (now.threshold, now.owner_mode) if now else default
    pend = [p for p in ST.pending(rows) if p.report_id == rid]
    devs = []
    modes_hit: dict[str, int] = {}
    if len(mine):
        for r in mine.to_dict("records"):
            d = r.get("max_dev")
            if d is None or pd.isna(d) or not math.isfinite(float(d)):
                continue
            devs.append(float(d))
            modes_hit[r["mode"]] = modes_hit.get(r["mode"], 0) + 1
    shown_tau = pend[-1].threshold if pend else tau
    shown_mode = pend[-1].owner_mode if pend else mode
    choices = []
    for t in sorted(set(PRESETS) | {round(tau, 9)}):
        pv = ST.preview(devs, t)
        choices.append(
            {
                "value": f"{t * 100:g}",
                "text": pct_fine(t),
                "current": abs(t - tau) <= 1e-12,
                "checked": abs(t - shown_tau) <= 1e-12,
                "n_new": pv.n_new,
                "n_prot": pv.n_lots - pv.n_new,
                "worst": pct_fine(pv.worst) if pv.worst is not None else "—",
            }
        )
    custom = "" if any(c["checked"] for c in choices) else f"{shown_tau * 100:g}".replace(".", ",")
    name, owner = (names or {}).get(rid, (rid, ""))
    return {
        "rid": rid,
        "name": name,
        "owner": owner,
        "known": last is not None or default is not None,
        "B": B,
        "N": B + 1,
        "tau": tau,
        "tau_text": pct_fine(tau),
        "mode": mode,
        "mode_text": MODE_CHOICES[mode][0],
        "default_text": f"{pct_fine(default[0])} · {MODE_CHOICES[default[1]][0]}",
        "now": now,
        "pending": [
            {"p": p, "tau": pct_fine(p.threshold), "mode": MODE_CHOICES[p.owner_mode][0]}
            for p in pend
        ],
        "history": [
            {"s": s, "tau": pct_fine(s.threshold), "mode": MODE_CHOICES[s.owner_mode][0]}
            for s in ST.history(rows, rid)
        ],
        "last": last,
        "n_lots": len(devs),
        "modes_hit": modes_hit,
        "choices": choices,
        "custom": custom,
        "checked_mode": shown_mode,
    }
