"""Cổng quyết định (SPEC §8.4): mỗi báo cáo hiển thị kết quả nào ở lô B. Đây là lõi của đề tài.

Năm chế độ, xét theo thứ tự: `full` (không đọc cột lỗi) → `pass` (mọi cách hiểu cho kết quả gần như nhau) → `warn`
(chủ báo cáo chọn chỉ cảnh báo) → `clean` (hiện kết quả trên khung nhìn sạch) → `pin` (hiện số ở lô sạch cuối).

Vì sao thứ tự này: đi từ ít can thiệp tới nhiều can thiệp. Báo cáo không bị ảnh hưởng thì để yên (full); bị ảnh hưởng
mà kết quả không đổi dù hiểu giá trị lỗi thế nào thì vẫn hiện số mới (pass); chỉ khi kết quả thật sự phụ thuộc vào
giá trị lỗi mới thay số: bằng số đã hoàn tác nếu chắc chắn biết dòng lỗi (clean), không thì lùi về lô sạch (pin).

`decide` theo đặc tả nhận kết quả dạng DataFrame. `decide_core` là cùng luật nhưng nhận một hàm lấy kết quả
(dạng dòng chuẩn hóa) và hàm độ lệch, để replay (§11) và Trino (§14) dùng lại mà không phải dựng DataFrame.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from readguard.detect.base import Incident
from readguard.gate import deviation as dv
from readguard.gate.guarantee import range_guaranteed
from readguard.gate.hypotheses import Hypothesis, describe, report_hypotheses
from readguard.gate.lineage import columns_read_cached

# v2 (C2): mặc định không có hạn giữ. Benchmark áp hạn giữ ở replay, như nhau cho mọi chiến lược (§11.1).
N_MAX_HOLD: int | None = None


@dataclass
class Decision:
    """Kết quả của cổng cho một báo cáo ở một lô: hiện gì (`mode`), dữ liệu lô nào (`read_batch`), nhãn cho người
    xem, và khoảng [min, max] qua mọi cách hiểu (chế độ pass, clean)."""

    report_id: str
    batch: int
    mode: str  # full | pass | clean | pin | warn
    read_batch: int  # lô dữ liệu thực sự được hiển thị
    max_dev: float | None  # độ lệch lớn nhất giữa các cách hiểu và `full`
    range_min: str | None  # JSON
    range_max: str | None  # JSON
    label: str
    incidents: list[str] = field(default_factory=list)  # sự cố làm báo cáo bị ảnh hưởng
    # Lý do đọc được bằng máy khi khác lối mặc định: "no_alternative_hypothesis" (SPEC §8.4, chốt khóa luận),
    # "range_wider_than_contract" (khoảng rộng hơn `max_range_rel` của hợp đồng báo cáo, §21.1)
    reason: str = ""
    # M14: khung nhìn sạch của chế độ clean (`revert_event` | `drop` | `revert`); "" ở chế độ khác (§21.2)
    clean_variant: str = ""
    # M14: khoảng độ nhạy có bảo đảm bao trọn đáp án khi nghĩa của dòng lỗi hỗn hợp không (§21.4); None khi full
    range_guaranteed: bool | None = None


NO_ALTERNATIVE = "no_alternative_hypothesis"
RANGE_TOO_WIDE = "range_wider_than_contract"
# Hậu tố của nhãn pass khi khoảng không bảo đảm bao trọn (§21.3, §21.4).
NOT_GUARANTEED = " (giả định mọi dòng lỗi cùng một nghĩa)"


def trivial(h: Hypothesis) -> bool:
    """Giả thuyết tầm thường: cho đúng kết quả như giữ nguyên (`keep`, hoặc phép biến đổi đồng nhất `div:k` với k
    làm tròn ra 1). Chạy báo cáo dưới nó không cho thêm thông tin gì."""
    if h.kind == "keep":
        return True
    return h.kind == "transform" and h.name.startswith("div:") and h.name[4:] == "1"


def _fmt(x) -> str:
    """Số cho nhãn theo cách viết Việt Nam (§21.3): phân cách nghìn bằng dấu chấm, thập phân bằng dấu phẩy; số nguyên
    in đủ, số lẻ 6 chữ số có nghĩa (từ một triệu trở lên: 2 chữ số thập phân). Ví dụ 864.000.000; 0,04; 0,0408163."""
    if not isinstance(x, (int, float)) or isinstance(x, bool):
        return str(x)
    if float(x).is_integer() and abs(x) < 1e15:
        s = f"{int(round(x)):,}"
    elif abs(x) >= 1e6:
        s = f"{x:,.2f}"
    else:
        s = f"{x:,.6g}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def _range_text(env, rep) -> str | None:
    """Khoảng [min; max] dạng chữ cho nhãn: báo cáo một số thì in số; nhiều ô thì nói "theo từng ô"; không có khoảng
    (topk) thì None."""
    if not env:
        return None
    lo, hi = env
    if rep.kind == "scalar" and lo and hi:
        nums = [c for c, v in lo[0].items() if isinstance(v, (int, float))]
        if len(nums) == 1:
            return f"[{_fmt(lo[0][nums[0]])}; {_fmt(hi[0][nums[0]])}]"
    return "[min theo từng ô; max theo từng ô]"


def clean_label(view: str, n: int, cols: str, rng: str | None, detail: str | None = None) -> str:
    """Nhãn chế độ clean (§21.10): số tính trên dữ liệu nào (bỏ qua sự kiện nghi lỗi, loại dòng, hoàn tác theo cột),
    rồi kết quả nếu không làm thế mà hiểu các dòng nghi lỗi theo từng cách (`detail`, §21.9) hoặc khoảng (`rng`)."""
    if view == "drop":
        so = f"{n} dòng nghi lỗi" if n else "các dòng nghi lỗi"
        head = f"Số trên dữ liệu hiện tại, loại hẳn {so} ở {cols} khỏi phép tính."
        lead = "Nếu giữ lại và hiểu các dòng đó theo từng cách"
    elif view == "revert":
        so = f"{n} dòng nghi lỗi" if n else "các dòng nghi lỗi"
        head = f"Số trên dữ liệu hiện tại, trả cột {cols} của {so} về giá trị trước đó (hoàn tác theo cột)."
        lead = "Nếu không hoàn tác mà hiểu các dòng đó theo từng cách"
    else:
        so = f" ({n} dòng)" if n else ""
        head = (
            f"Số trên dữ liệu hiện tại, bỏ qua các sự kiện nghi lỗi ở {cols}{so}: dòng bị cập nhật giữ giá trị trước "
            "sự kiện, dòng mới chưa được tính."
        )
        lead = "Nếu không bỏ qua mà hiểu các dòng đó theo từng cách"
    if detail:
        return f"{head} {lead}: {detail}."
    if rng:
        return f"{head} {lead}, kết quả nằm trong {rng}."
    return head


def pass_label(
    cols: str, rng: str | None, guaranteed: bool, detail: str | None = None, n: int = 0
) -> str:
    """Nhãn chế độ pass (§21.10): số trên dữ liệu hiện tại, GỒM CẢ dòng nghi lỗi, vì mọi cách hiểu các dòng đó cho kết
    quả lệch không quá mức cho phép; kèm kết quả theo từng cách hiểu hoặc khoảng; không bảo đảm bao trọn thì hậu tố."""
    suffix = "" if guaranteed else NOT_GUARANTEED
    so = f"{n} dòng nghi lỗi" if n else "các dòng nghi lỗi"
    head = (
        f"Số trên dữ liệu hiện tại, gồm cả {so} ở {cols}: mọi cách hiểu các dòng đó cho kết quả lệch không quá "
        "mức cho phép."
    )
    if detail:
        return f"{head} Kết quả theo từng cách hiểu: {detail}" + suffix
    if rng is None:
        return head
    return f"{head} Khoảng độ nhạy: {rng}" + suffix


def warn_label(cols: str, n: int, why: str) -> str:
    """Nhãn chế độ warn (§21.10): số trên dữ liệu hiện tại, chưa xử lý dòng nghi lỗi, và vì sao."""
    so = f"{n} dòng nghi lỗi" if n else "các dòng nghi lỗi"
    return f"Số trên dữ liệu hiện tại, chưa xử lý {so} ở {cols}, vì {why}."


def pin_label(rb: int, cols: str, why: list[str], still_open: str = "") -> str:
    """Nhãn chế độ pin (§21.10): số của lô sạch cuối, và vì sao chưa hiện số mới.

    `cols`: cột của sự cố quyết định lô `rb` (có thể đã đóng). `still_open`: cột của các sự cố khác vẫn đang mở
    (rỗng nếu không có), ghi thêm "sự cố ở ... vẫn đang mở" để người đọc biết vì sao số chưa được thả."""
    lydo = "; ".join(dict.fromkeys(why)) or "không đủ điều kiện bỏ qua sự kiện nghi lỗi"
    mo = f"; sự cố ở {still_open} vẫn đang mở" if still_open else ""
    return (
        f"Số của lô {rb}, lô cuối trước khi sự cố ở {cols} bắt đầu{mo}. Chưa hiện số mới vì {lydo}."
    )


def _safe_batch(
    hit: list[Incident], history: list[Incident] | None, read_cols: set[tuple[str, str]]
) -> tuple[int, list[Incident]]:
    """Lô an toàn và các sự cố quyết định nó (xem `safe_batch`)."""
    past = [
        j
        for j in history or []
        if j.end_batch is not None
        and j.end_batch > j.start_batch
        and (j.table, j.column) in read_cols
    ]
    rb = min(i.start_batch for i in hit) - 1
    while True:
        new = rb
        for j in past:
            # Sự cố j sai ở các lô start..end-1 (ở lô end dữ liệu đã sạch, DECISIONS.md): ảnh chụp lô `new` còn lỗi.
            if j.start_batch <= new < j.end_batch:
                new = j.start_batch - 1
        if new == rb:
            break
        rb = new
    cause = [i for i in (*hit, *past) if i.start_batch == rb + 1]
    return rb, cause


def safe_batch(
    hit: list[Incident], history: list[Incident] | None, read_cols: set[tuple[str, str]]
) -> int:
    """Lô mà chế độ pin hiển thị: lô sạch cuối trước sự cố sớm nhất *từng* ảnh hưởng báo cáo trong chuỗi hiện tại.

    Mục đích: lấy `min(start_batch) - 1` trên sự cố đang mở thì sai khi một sự cố đã đóng mà sự cố khác vẫn mở:
    ví dụ A trên cột a mở lô 10, đóng lô 15; B trên cột b mở lô 13, còn mở. Từ lô 15 chỉ còn B, công thức cũ cho lô
    12, nhưng ảnh chụp lô 12 còn giá trị lỗi của A (A sai ở lô 10..14). Hàm lặp tới điểm bất động: bắt đầu từ lô
    trước sự cố mở sớm nhất; nếu lô đó còn nằm trong khoảng sai của một sự cố đã đóng thì lùi về trước sự cố ấy.
    Kết quả ví dụ trên: lô 9, giữ tới khi B đóng. Tính lại ở mỗi lô, không lưu trạng thái giữa các lô.

    Vào:
    - `hit`: sự cố đang mở mà báo cáo đọc (không rỗng);
    - `history`: các sự cố đã đóng (có `end_batch`), đã bỏ những sự cố người vận hành xác nhận là hợp lệ
      (`ops/override.py::Overrides.history`); None nghĩa là không có;
    - `read_cols`: tập (bảng, cột) báo cáo đọc; sự cố đã đóng ở cột khác không tính.
    Ra: số lô. Với một sự cố duy nhất kết quả đúng bằng `start_batch - 1` như trước.
    """
    return _safe_batch(hit, history, read_cols)[0]


def _pin_label_for(rb: int, cause: list[Incident], hit: list[Incident], why: list[str]) -> str:
    """Nhãn pin nêu đúng sự cố quyết định lô `rb`; các sự cố mở khác (cột không trùng) ghi là vẫn đang mở."""
    cause_cols = sorted({i.column for i in cause})
    others = sorted({i.column for i in hit} - set(cause_cols))
    return pin_label(rb, ", ".join(cause_cols), why, ", ".join(others))


def _pin_why(hit: list[Incident], stats: dict) -> list[str]:
    """Điều kiện clean (§8.4) nào không đạt, theo từng sự cố, bằng lời."""
    out = []
    for i in hit:
        widespread, _, residual = _stat(stats, i)
        if i.certainty not in ("exact", "high"):
            out.append("không xác định chắc dòng nào lỗi")
        elif widespread:
            out.append("lỗi lan ra hơn nửa số dòng")
        elif residual:
            out.append(f"bộ phát hiện còn sót {residual} dòng lỗi")
    return out


def _only_number(rep, rows: list[dict] | None) -> str | None:
    """Tên cột số duy nhất của kết quả scalar; None nếu báo cáo không phải scalar một cột số (§21.9)."""
    if rep.kind != "scalar" or not rows or len(rows) != 1:
        return None
    nums = [
        c for c, v in rows[0].items() if isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    return nums[0] if len(nums) == 1 else None


def per_hypothesis_text(rep, full: list[dict] | None, named, hit) -> str | None:
    """Danh sách "nếu <cách hiểu>: <số>" cho nhãn (§21.9), từ đúng các kết quả của phép thử độ nhạy (`named`: các bộ
    (sự cố, giả thuyết, dòng)), không chạy lại báo cáo. Chỉ cho báo cáo scalar một cột số; còn lại None (giữ nhãn cũ).

    Khoảng của cổng gồm cả `full`, nên khi không cách hiểu nào là `keep` thì thêm mục "giữ nguyên dữ liệu hiện có"."""
    col = _only_number(rep, full)
    if col is None or not named:
        return None

    def val(rows) -> str:
        v = rows[0].get(col) if rows else None
        return "trống" if v is None else _fmt(v)

    many = len({i.column for i in hit}) > 1
    items = [
        f"{i.column + ': ' if many else ''}nếu {describe(h)}: {val(rows)}" for i, h, rows in named
    ]
    if not any(h.kind == "keep" for _, h, _ in named):
        items.append(f"nếu giữ nguyên dữ liệu hiện có: {val(full)}")
    return " · ".join(items)


def decide_core(
    rep,
    B: int,
    incidents: list[Incident],
    get: Callable[[str], list[dict] | None],
    held_since: int | None,
    tau: float,
    schema: dict,
    hyp_filter: Callable[[Hypothesis], bool] = lambda h: True,
    stats: dict[str, tuple] | None = None,
    dev: Callable[[list[dict], list[dict]], float] | None = None,
    hyps: Callable[[Incident, object], list[Hypothesis]] | None = None,
    with_envelope: bool = True,
    max_hold: int | None = N_MAX_HOLD,
    clean_view: str = "revert_event",
    history: list[Incident] | None = None,
) -> Decision:
    """Luật §8.4: báo cáo `rep` ở lô B hiển thị gì. Đọc từ trên xuống, nấc đầu tiên khớp là kết quả.

    Hàm không biết dữ liệu nằm ở đâu: nó hỏi kết quả qua `get(variant)` (sản phẩm chạy SQL trên DuckDB hoặc Trino;
    benchmark đọc từ log đã ghi). Nhờ vậy một luật dùng chung cho `ReadGuard.decide`, `TrinoGate` và replay.

    Vào:
    - `get(variant)`: kết quả báo cáo trên một biến thể (`views.py`), None nếu không có;
    - `tau`: ngưỡng độ lệch coi là "gần như nhau" (0 = phải bằng nhau);
    - `stats[incident_id]` = (widespread, n_suspect_cur, residual) của khung nhìn sạch sẽ dùng; thiếu residual thì
      coi là 0;
    - `held_since`, `max_hold`: hạn giữ (benchmark áp hạn giữ ở replay, nên thường là None);
    - `hyp_filter`, `hyps`, `dev`, `with_envelope`: chỗ cắm cho benchmark (bỏ giả thuyết đúng, ghi nhớ độ lệch);
    - `clean_view`: khung nhìn sạch mà chế độ clean sẽ hiện (`gate/policy.py`, §21.2); `stats` phải là phần dư của
      đúng khung nhìn đó. Chỉ đổi nhãn và `Decision.clean_variant`;
    - `history`: sự cố đã đóng, đã bỏ sự cố được xác nhận hợp lệ; chỉ chế độ pin dùng, để chọn lô an toàn (`safe_batch`).
      None = không có lịch sử, kết quả như khi chỉ xét sự cố đang mở.
    Ra: `Decision`.
    """
    stats = stats or {}
    dev = dev or (lambda a, b: dv.deviation_rows(a, b, rep.kind, rep.keys))
    hyps = hyps or (lambda i, r: report_hypotheses(i, r))

    # 1. full: báo cáo không đọc cột nào của sự cố đang mở (lineage).
    read = columns_read_cached(rep.sql, schema)
    hit = [i for i in incidents if (i.table, i.column) in read]
    if not hit:
        return Decision(rep.id, B, "full", B, None, None, None, "")
    ids = [i.incident_id for i in hit]
    cols = ", ".join(sorted({i.column for i in hit}))
    guaranteed = range_guaranteed(rep.sql, schema, [(i.table, i.column, i.drift_type) for i in hit])

    # 2. pass: mọi cách hiểu (giả thuyết) cho kết quả lệch `full` không quá tau.
    full = get("full")
    named = _hypothesis_results(rep, hit, get, hyps, hyp_filter)
    outs = [rows for _, _, rows in named]
    max_dev = max((dev(o, full) for o in outs), default=0.0)
    env = dv.envelope_rows([full, *outs], rep.kind, rep.keys) if with_envelope else None
    rmin = dv.to_json(env[0]) if env else None
    rmax = dv.to_json(env[1]) if env else None
    # Tập giả thuyết rỗng nghĩa: có sự cố mà mọi cách hiểu của nó (sau hypothesis_overrides) đều trùng giữ nguyên.
    # "Không đổi qua các cách hiểu" khi đó là hiển nhiên, không phải bằng chứng: không được pass, xử lý như "không
    # biết" (DECISIONS.md, chốt khóa luận). Xét trên tập của sản phẩm, trước `hyp_filter` của benchmark.
    empty = [i for i in hit if all(trivial(h) for h in hyps(i, rep))]
    rng = _range_text(env, rep)

    def detail() -> str | None:
        # Chỉ dựng khi thật sự in nhãn pass/clean (replay của benchmark gọi hàm này rất nhiều lần).
        return per_hypothesis_text(rep, full, named, hit)

    if empty:
        d = _no_alternative(
            rep,
            B,
            hit,
            empty,
            stats,
            max_dev,
            rmin,
            rmax,
            cols,
            ids,
            held_since,
            max_hold,
            rng,
            clean_view,
            detail,
            history,
            read,
        )
        d.range_guaranteed = guaranteed
        return d
    # Hợp đồng báo cáo (§21.1): khoảng rộng hơn `max_range_rel` thì chủ báo cáo không muốn hiện số kèm khoảng.
    mrr = getattr(rep, "max_range_rel", None)
    too_wide = False
    if mrr is not None and env is not None:
        w = dv.width_rel(env, full, rep.keys)
        too_wide = w is not None and not dv.le(w, mrr)
    reason = RANGE_TOO_WIDE if too_wide else ""
    if dv.le(max_dev, tau) and not too_wide:
        n_sus = sum(_stat(stats, i)[1] for i in hit)
        label = pass_label(cols, rng, guaranteed, detail(), n_sus)
        return Decision(
            rep.id, B, "pass", B, max_dev, rmin, rmax, label, ids, range_guaranteed=guaranteed
        )

    # 3. warn: chủ báo cáo chọn chỉ cảnh báo, hoặc đã giữ quá hạn.
    expired = max_hold is not None and held_since is not None and B - held_since >= max_hold
    if rep.owner_mode == "warn" or expired:
        why = (
            "chủ báo cáo chọn chỉ cảnh báo"
            if rep.owner_mode == "warn"
            else f"đã giữ số cũ {B - held_since} lô, quá hạn giữ"
        )
        label = warn_label(cols, sum(_stat(stats, i)[1] for i in hit), why)
        return Decision(
            rep.id,
            B,
            "warn",
            B,
            max_dev,
            None,
            None,
            label,
            ids,
            reason,
            range_guaranteed=guaranteed,
        )

    # 4. clean: biết chắc dòng nào lỗi (v2, C5: khung nhìn sạch không còn dòng vi phạm, phần dư = 0).
    if all(_clean_allowed(i, stats) for i in hit):
        n = sum(_stat(stats, i)[1] for i in hit)
        label = clean_label(clean_view, n, cols, rng, detail())
        return Decision(
            rep.id, B, "clean", B, max_dev, rmin, rmax, label, ids, reason, clean_view, guaranteed
        )

    # 5. pin: còn lại thì hiện kết quả ở lô sạch cuối cùng, trước sự cố sớm nhất.
    rb, cause = _safe_batch(hit, history, read)
    label = _pin_label_for(rb, cause, hit, _pin_why(hit, stats))
    return Decision(
        rep.id, B, "pin", rb, max_dev, None, None, label, ids, reason, range_guaranteed=guaranteed
    )


def _no_alternative(
    rep,
    B,
    hit,
    empty,
    stats,
    max_dev,
    rmin,
    rmax,
    cols,
    ids,
    held_since,
    max_hold,
    rng,
    view,
    detail=lambda: None,
    history=None,
    read=frozenset(),
):
    """Nhánh sau phép thử pass khi tập giả thuyết rỗng nghĩa: như khi phép thử thất bại (warn → clean → pin), cộng một
    điều kiện: chỉ clean khi khung nhìn sạch thật sự loại được dòng nghi lỗi (bộ phát hiện có đánh dấu dòng), không thì
    pin. Nhãn ghi rõ lý do. `detail`: hàm dựng danh sách kết quả theo từng cách hiểu cho nhãn clean (§21.9)."""
    why = "Không có cách hiểu thay thế" + (
        " (hệ số ước = 1)" if any(i.drift_type == "unit" for i in empty) else ""
    )
    expired = max_hold is not None and held_since is not None and B - held_since >= max_hold
    if rep.owner_mode == "warn" or expired:
        vi = (
            "chủ báo cáo chọn chỉ cảnh báo"
            if rep.owner_mode == "warn"
            else f"đã giữ số cũ {B - held_since} lô, quá hạn giữ"
        )
        label = f"{warn_label(cols, sum(_stat(stats, i)[1] for i in hit), vi)} · {why}"
        return Decision(rep.id, B, "warn", B, max_dev, None, None, label, ids, NO_ALTERNATIVE)
    marked = all(_stat(stats, i)[1] > 0 for i in hit)
    if marked and all(_clean_allowed(i, stats) for i in hit):
        n = sum(_stat(stats, i)[1] for i in hit)
        label = f"{clean_label(view, n, cols, rng, detail())} · {why}"
        return Decision(
            rep.id, B, "clean", B, max_dev, rmin, rmax, label, ids, NO_ALTERNATIVE, view
        )
    rb, cause = _safe_batch(hit, history, read)
    why_pin = [why[0].lower() + why[1:]] + (_pin_why(hit, stats) if marked else [])
    label = _pin_label_for(rb, cause, hit, why_pin)
    return Decision(rep.id, B, "pin", rb, max_dev, None, None, label, ids, NO_ALTERNATIVE)


def _hypothesis_results(
    rep, hit, get, hyps, hyp_filter
) -> list[tuple[Incident, Hypothesis, list[dict]]]:
    """Kết quả của báo cáo dưới mọi giả thuyết của các sự cố mà nó đọc (biến thể chưa chạy thì bỏ qua), mỗi kết quả
    kèm sự cố và giả thuyết sinh ra nó (nhãn theo từng cách hiểu, §21.9). Là đầu vào của phép thử pass: nếu mọi kết
    quả này gần `full`, giá trị lỗi không làm đổi báo cáo."""
    outs = []
    for i in hit:
        for h in hyps(i, rep):
            if hyp_filter(h):
                # v2 (C8): biến thể đặt tên theo cột; tên cũ `hyp:<tên>` vẫn nhận khi không có tên mới.
                o = get(f"hyp:{i.column}:{h.name}")
                if o is None:
                    o = get(f"hyp:{h.name}")
                if o is not None:
                    outs.append((i, h, o))
    return outs


def _stat(stats: dict, i: Incident) -> tuple[bool, int, int]:
    """(lan rộng, số dòng nghi lỗi, phần dư) của sự cố; không có thống kê thì coi như sạch."""
    s = tuple(stats.get(i.incident_id, (False, 0, 0)))
    return (bool(s[0]), int(s[1]), int(s[2]) if len(s) > 2 else 0)


def _clean_allowed(i: Incident, stats: dict) -> bool:
    """Điều kiện clean của một sự cố: mức chắc chắn exact/high, không lan rộng, phần dư bằng 0.

    Ý nghĩa: chỉ hiện số đã hoàn tác khi biết chắc dòng nào lỗi. `low`/`approx` (ví dụ NULL tăng vọt, giá lệch nhẹ)
    thì không biết dòng nào sai; lan rộng thì hoàn tác gần như là quay về dữ liệu cũ; phần dư > 0 thì bộ phát hiện
    bỏ sót dòng lỗi, khung nhìn sạch vẫn còn sai. Một trong ba điều đó xảy ra thì lùi về pin.
    """
    widespread, _, residual = _stat(stats, i)
    return i.certainty in ("exact", "high") and not widespread and residual == 0


def decide(
    rep,
    B,
    incidents,
    results: dict[str, pd.DataFrame],
    held_since: int | None,
    tau: float,
    hyp_filter: Callable[[Hypothesis], bool] = lambda h: True,
    schema: dict | None = None,
    stats: dict | None = None,
    max_hold: int | None = N_MAX_HOLD,
) -> Decision:
    """Hàm theo chữ ký của đặc tả §8.4: như `decide_core` nhưng nhận kết quả sẵn dạng DataFrame.

    `results` có các khóa 'full', 'revert', 'drop' và 'hyp:<cột>:<name>' (hoặc 'hyp:<name>'). `schema` là schema
    sqlglot cho lineage (mặc định suy ra từ cột của các DataFrame không đủ, nên phải truyền)."""
    keys = tuple(rep.keys)
    rows = {k: dv.df_rows(v, keys) for k, v in results.items()}
    return decide_core(
        rep,
        B,
        incidents,
        rows.get,
        held_since,
        tau,
        schema or {},
        hyp_filter,
        stats,
        max_hold=max_hold,
    )


def envelope_json(d: Decision):
    """Khoảng [min, max] của quyết định, đọc lại từ JSON; None nếu chế độ không có khoảng."""
    if d.range_min is None:
        return None
    return json.loads(d.range_min), json.loads(d.range_max)
