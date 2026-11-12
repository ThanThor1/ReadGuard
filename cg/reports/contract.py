"""Kiểm một bộ hợp đồng báo cáo (SPEC §21.1): `python -m cg contract check --config … --reports '<mẫu>'`.

Hợp đồng báo cáo là file YAML của báo cáo (`reports/registry.py`). Lệnh này bắt lỗi trước khi triển khai, thay vì để
cổng gặp lỗi giữa chừng: trường sai kiểu, SQL không phân tích được, báo cáo đọc cột không có trong `contractgate.yaml`,
`hypothesis_overrides` nêu tên giả thuyết không bao giờ được sinh ra, ngưỡng âm. Mọi lỗi in bằng tiếng Việt; có lỗi
thì mã thoát khác 0.

Giới hạn: tên giả thuyết `as:<giá trị>` của luật `new_value` chỉ kiểm được dạng, vì tập giá trị biết được khi đã có
dữ liệu lô 0; cột của bảng tĩnh không kiểm được vì cấu hình không khai báo cột bảng tĩnh.
"""

from __future__ import annotations

import glob
import re
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp

from cg.config import Config
from cg.gate.lineage import columns_read
from cg.reports.registry import CLEAN_CHOICES, KINDS, OWNER_MODES

FIELDS = {
    "id",
    "dashboard",
    "kind",
    "keys",
    "sql",
    "threshold",
    "owner_mode",
    "hypothesis_overrides",
    "owner",
    "description",
    "clean_variant",
    "max_range_rel",
}
_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Hai cách sqlglot báo cột không có trong schema (cột có ghi bảng / không ghi bảng).
_UNKNOWN_COL = re.compile(r"^Unknown column: (\S+)|^Column '([^']+)' could not be resolved")
# Tên giả thuyết có thể sinh ra theo luật của cột (gate/hypotheses.py, §8.2).
_HYP = {
    "new_value": re.compile(r"^(as:.+|drop)$"),
    "unit": re.compile(r"^(div:[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?|keep)$"),
    "null_spike": re.compile(r"^(p05|p95|keep)$"),
}
_HYP_TEXT = {
    "new_value": "as:<giá trị ở lô 0> hoặc drop",
    "unit": "div:<hệ số> hoặc keep",
    "null_spike": "p05, p95 hoặc keep",
}


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_fields(d) -> list[str]:
    """Lỗi về trường và kiểu của một hợp đồng (nội dung YAML), không cần cấu hình."""
    if not isinstance(d, dict):
        return ["nội dung file phải là một ánh xạ trường: giá trị"]
    err = []
    for k in sorted(set(d) - FIELDS):
        err.append(f"trường không biết: `{k}` (các trường hợp lệ: {', '.join(sorted(FIELDS))})")
    for k in ("id", "dashboard", "kind", "sql"):
        if k not in d:
            err.append(f"thiếu trường bắt buộc `{k}`")
    rid = d.get("id")
    if rid is not None and (not isinstance(rid, str) or not _ID.match(rid)):
        err.append(f"`id` phải là tên định danh (chữ, số, dấu _): {rid!r}")
    for k in ("dashboard", "sql", "owner", "description"):
        if k in d and not isinstance(d[k], str):
            err.append(f"`{k}` phải là chữ, không phải {type(d[k]).__name__}")
    kind = d.get("kind")
    if "kind" in d and kind not in KINDS:
        err.append(f"`kind` phải là một trong {', '.join(KINDS)}: {kind!r}")
    keys = d.get("keys", [])
    if keys is not None and (
        not isinstance(keys, list) or not all(isinstance(x, str) for x in keys)
    ):
        err.append("`keys` phải là danh sách tên cột")
    elif kind in ("grouped", "topk") and not keys:
        err.append(f"`keys` không được rỗng khi kind = {kind}")
    if "threshold" in d:
        t = d["threshold"]
        if not _num(t):
            err.append(f"`threshold` phải là số: {t!r}")
        elif t < 0:
            err.append(f"`threshold` phải lớn hơn hoặc bằng 0: {t}")
    if "owner_mode" in d and d["owner_mode"] not in OWNER_MODES:
        err.append(f"`owner_mode` phải là một trong {', '.join(OWNER_MODES)}: {d['owner_mode']!r}")
    if "clean_variant" in d and d["clean_variant"] not in CLEAN_CHOICES:
        err.append(
            f"`clean_variant` phải là một trong {', '.join(CLEAN_CHOICES)}: {d['clean_variant']!r}"
        )
    if d.get("max_range_rel") is not None:
        m = d["max_range_rel"]
        if not _num(m):
            err.append(f"`max_range_rel` phải là số hoặc null: {m!r}")
        elif m < 0:
            err.append(f"`max_range_rel` phải lớn hơn hoặc bằng 0: {m}")
    ov = d.get("hypothesis_overrides")
    if ov is not None and (
        not isinstance(ov, dict)
        or not all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in ov.values())
    ):
        err.append("`hypothesis_overrides` phải có dạng {<bảng>.<cột>: [tên giả thuyết, …]}")
    return err


def check_against(d: dict, cfg: Config) -> list[str]:
    """Lỗi khi đối chiếu hợp đồng với `contractgate.yaml`: SQL, cột lineage đọc, tên giả thuyết."""
    err = []
    sql = d.get("sql")
    if isinstance(sql, str):
        try:
            tree = sqlglot.parse_one(sql, dialect="duckdb")
        except sqlglot.errors.ParseError as e:
            return [f"SQL không phân tích được: {str(e).splitlines()[0]}"]
        ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        known = {t.lower() for t in cfg.tables} | {t.lower() for t in cfg.static_tables}
        for t in sorted({t.name.lower() for t in tree.find_all(exp.Table)} - ctes - known):
            err.append(
                f"SQL đọc bảng `{t}` không có trong contractgate.yaml (tables, static_tables)"
            )
        if not err:
            schema = {t: dict(cols) for t, cols in cfg.tables.items()}
            try:
                read = columns_read(sql, schema)
            except Exception as e:  # noqa: BLE001 - mọi lỗi phân tích đều báo bằng lời
                msg = str(e).splitlines()[0] if str(e) else type(e).__name__
                m = _UNKNOWN_COL.search(msg)
                if m:
                    col = m.group(1) or m.group(2)
                    return err + [f"SQL đọc cột `{col}` không có trong contractgate.yaml"]
                return err + [f"không xác định được cột báo cáo đọc (lineage): {msg}"]
            cols = {t.lower(): {c.lower() for c, _ in cs} for t, cs in cfg.tables.items()}
            for t, c in sorted(read):
                if t in cols and c not in cols[t]:
                    err.append(f"SQL đọc cột `{t}.{c}` không có trong contractgate.yaml")
    rules = {f"{cfg.monitored_table}.{m.column}": m.rule for m in cfg.monitors}
    for key, names in (d.get("hypothesis_overrides") or {}).items():
        if key not in rules:
            err.append(
                f"hypothesis_overrides: `{key}` không phải cột giám sát (các cột: {', '.join(rules)})"
            )
            continue
        rule = rules[key]
        for n in names if isinstance(names, list) else []:
            if not isinstance(n, str) or not _HYP[rule].match(n):
                err.append(
                    f"hypothesis_overrides.{key}: `{n}` không phải tên giả thuyết có thể sinh ra cho "
                    f"luật {rule} ({_HYP_TEXT[rule]})"
                )
    return err


def check(cfg: Config, pattern: str) -> tuple[int, dict[str, list[str]]]:
    """Kiểm mọi file khớp `pattern`. Trả (số file, {file: [lỗi]}) chỉ gồm file có lỗi; không file nào khớp là lỗi."""
    paths = sorted(glob.glob(pattern))
    out: dict[str, list[str]] = {}
    if not paths:
        return 0, {pattern: ["không có file nào khớp mẫu"]}
    seen: dict[str, str] = {}
    for p in paths:
        try:
            d = yaml.safe_load(Path(p).read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            out[p] = [f"YAML không đọc được: {str(e).splitlines()[0]}"]
            continue
        err = check_fields(d)
        if not err:
            err = check_against(d, cfg)
        rid = d.get("id") if isinstance(d, dict) else None
        if isinstance(rid, str):
            if rid in seen:
                err.append(f"`id` {rid!r} trùng với {seen[rid]}")
            seen.setdefault(rid, p)
        if err:
            out[p] = err
    return len(paths), out


def main(cfg: Config, pattern: str) -> int:
    """In kết quả kiểm; trả mã thoát (0 hợp lệ, 1 có lỗi)."""
    n, errors = check(cfg, pattern)
    for p, errs in errors.items():
        print(f"{p}:")
        for e in errs:
            print(f"  - {e}")
    if errors:
        print(
            f"Hợp đồng báo cáo KHÔNG hợp lệ: {sum(map(len, errors.values()))} lỗi ở {len(errors)} file."
        )
        return 1
    print(f"Hợp đồng báo cáo hợp lệ: {n} báo cáo.")
    return 0
