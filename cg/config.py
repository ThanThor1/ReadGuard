"""Cấu hình của một nơi triển khai ReadGuard (SPEC §20): file `readguard.yaml`.

ReadGuard không biết trước dữ liệu của bạn có bảng nào, cột nào. Mọi tên bảng, cột, khóa, luật giám sát đến từ file
này; code của `cg/` không chứa tên nào của một bộ dữ liệu cụ thể. Ví dụ đầy đủ: `bench/readguard.yaml` (TPC-H của
benchmark); một bộ dữ liệu khác: `tests/cg/shop/readguard.yaml`.

```yaml
tables:                      # bảng nguồn có nhật ký CDC, theo thứ tự đánh _lsn ở lô 0
  <bảng>:
    key: [<cột khóa>, ...]
    columns: {<cột>: <kiểu SQL>, ...}     # đúng thứ tự cột của bảng
static_tables: [<bảng>, ...]  # bảng tĩnh báo cáo có thể đọc (không có nhật ký), nằm sẵn trong schema main
monitor:
  table: <bảng>               # bảng có cột giám sát (một bảng)
  columns:                    # thứ tự này là thứ tự cờ _sus_<cột>
    <cột>: {rule: new_value}
    <cột>: {rule: unit, per: <cột mẫu số>, group: <cột nhóm>,
            reference: {table: <bảng tĩnh>, key: <cột>, column: <cột giá tham chiếu>}}   # reference: tùy chọn
    <cột>: {rule: null_spike}
detector: rules               # rules: luật chạy trong ReadGuard; gx: luật SQL của khối checks chạy bằng Great
                              # Expectations (cg[gx]); sql: cùng luật đó chạy thẳng trên DuckDB; external: đọc sự
                              # cố từ ngoài
checks:                       # chỉ cần khi detector là gx hoặc sql (SPEC §7.5): luật do đội dữ liệu viết bằng SQL
  setup: [<SQL>, ...]         # tùy chọn: chạy một lần sau lô 0, ví dụ tạo bảng mốc
  rules:
    <cột>:
      rows: <SQL>             # trả các dòng vi phạm của {batch} (giữ mọi cột: b.*); new_value, unit, null_spike
      lot: <SQL>              # trả ≥ 1 dòng khi cả lô bất thường; {batch} là toàn bộ nhật ký; unit (tùy chọn),
                              # null_spike (bắt buộc)
      table: <SQL>            # trả ≥ 1 dòng khi cả bảng còn bất thường (đóng sự cố); null_spike (bắt buộc)
clean_policy:                 # tùy chọn (M14, SPEC §21.2): khung nhìn sạch của chế độ clean theo kiểu lỗi
  new_value: drop             # revert_event | drop; kiểu không ghi (hoặc thiếu cả khối) = revert_event
  unit: revert_event
```

Trong SQL của khối checks: `{batch}` là dữ liệu đang kiểm (lớp chạy luật thay vào: GX hoặc DuckDB), `{log}` là
nhật ký của bảng giám sát, `{lot}` là số lô. Quy ước để luật chạy được trên cả hai lớp (theo GX): câu không có JOIN
thì không đặt bí danh cho `{batch}`; có JOIN thì phải đặt. Luật `rows` của unit phải có cột `factor` (tỉ số so với mốc của từng dòng); luật `lot`
của unit trả cột `factor` (tỉ số trung vị của lô).

Tham số tùy chọn của luật (mặc định trong ngoặc): unit `ratio` (5), `batch_median` (1.05); null_spike `margin`
(0.10, mở sự cố), `close_margin` (0.01, đóng sự cố).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

RULES = ("new_value", "unit", "null_spike")
# Luật SQL của khối checks mà mỗi kiểu lỗi cần (bắt buộc, tùy chọn); xem `_checks_block`.
CHECK_KEYS = {
    "new_value": (("rows",), ("table",)),
    "unit": (("rows",), ("lot", "table")),
    "null_spike": (("rows", "lot", "table"), ()),
}
CLEAN_VIEWS = ("revert_event", "drop")  # giá trị của clean_policy (§21.2)
DEFAULTS = {
    "new_value": {},
    "unit": {"ratio": 5.0, "batch_median": 1.05},
    "null_spike": {"margin": 0.10, "close_margin": 0.01},
}
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Monitor:
    """Một cột giám sát và luật phát hiện drift của nó."""

    column: str
    rule: str  # new_value | unit | null_spike
    params: dict = field(default_factory=dict, hash=False, compare=False)

    def p(self, name: str):
        """Tham số của luật (lấy mặc định nếu file cấu hình không ghi)."""
        return self.params.get(name, DEFAULTS[self.rule].get(name))


@dataclass(frozen=True)
class Config:
    tables: dict[str, list[tuple[str, str]]]  # bảng nguồn → [(cột, kiểu)], theo thứ tự trong file
    keys: dict[str, list[str]]
    static_tables: list[str]
    monitored_table: str
    monitors: list[Monitor]
    detector: str = "rules"  # rules | gx | sql | external
    path: str | None = None
    # Kiểu lỗi → khung nhìn sạch của chế độ clean (§21.2); rỗng = revert_event cho mọi kiểu (hành vi trước M14)
    clean_policy: dict = field(default_factory=dict, hash=False, compare=False)
    # Luật SQL của bộ phát hiện gx/sql (§7.5): {"setup": [SQL], "rules": {cột: {"rows"|"lot"|"table": SQL}}}
    checks: dict = field(default_factory=dict, hash=False, compare=False)


class ConfigError(ValueError):
    pass


def _name(x, what: str) -> str:
    if not isinstance(x, str) or not _NAME.match(x):
        raise ConfigError(f"{what} không hợp lệ: {x!r} (chỉ chữ, số, dấu _)")
    return x


def from_dict(d: dict, path: str | None = None) -> Config:
    """Nội dung YAML → `Config`, kiểm từng chỗ có thể sai và báo lỗi bằng lời."""
    if not isinstance(d, dict) or "tables" not in d or "monitor" not in d:
        raise ConfigError("Cấu hình phải có `tables` và `monitor`")
    tables, keys = {}, {}
    for t, spec in d["tables"].items():
        _name(t, "Tên bảng")
        cols = [(_name(c, f"Cột của {t}"), str(typ).upper()) for c, typ in spec["columns"].items()]
        if not cols:
            raise ConfigError(f"Bảng {t} không có cột nào")
        key = list(spec.get("key") or [])
        if not key or any(k not in dict(cols) for k in key):
            raise ConfigError(f"Khóa của {t} phải là các cột của bảng: {key}")
        tables[t], keys[t] = cols, key
    static = [_name(t, "Bảng tĩnh") for t in d.get("static_tables") or []]
    mon = d["monitor"]
    mt = mon.get("table")
    if mt not in tables:
        raise ConfigError(f"monitor.table phải là một bảng trong `tables`: {mt!r}")
    names = dict(tables[mt])
    monitors = []
    for c, spec in (mon.get("columns") or {}).items():
        spec = dict(spec or {})
        rule = spec.pop("rule", None)
        if c not in names:
            raise ConfigError(f"Cột giám sát {c} không có trong bảng {mt}")
        if rule not in RULES:
            raise ConfigError(f"{c}: rule phải là một trong {RULES}, không phải {rule!r}")
        if rule == "unit":
            for k in ("per", "group"):
                if spec.get(k) not in names:
                    raise ConfigError(f"{c}: luật unit cần `{k}` là một cột của {mt}")
            ref = spec.get("reference")
            if ref is not None and (
                ref.get("table") not in static or not ref.get("key") or not ref.get("column")
            ):
                raise ConfigError(f"{c}: `reference` cần table (bảng tĩnh), key, column")
        monitors.append(Monitor(c, rule, spec))
    if not monitors:
        raise ConfigError("Chưa có cột giám sát nào (monitor.columns)")
    detector = d.get("detector", "rules")
    if detector not in ("rules", "gx", "sql", "external"):
        raise ConfigError(f"detector phải là rules, gx, sql hoặc external, không phải {detector!r}")
    policy = d.get("clean_policy") or {}
    if not isinstance(policy, dict):
        raise ConfigError("clean_policy phải là ánh xạ <kiểu lỗi>: <khung nhìn>")
    for k, v in policy.items():
        if k not in RULES:
            raise ConfigError(f"clean_policy: kiểu lỗi phải là một trong {RULES}, không phải {k!r}")
        if v not in CLEAN_VIEWS:
            raise ConfigError(
                f"clean_policy.{k}: phải là một trong {CLEAN_VIEWS}, không phải {v!r}"
            )
    if "gx" in d:
        raise ConfigError(
            "Khối `gx` đã đổi tên thành `checks` (luật không thuộc riêng công cụ nào, SPEC §7.5)"
        )
    # Thiếu khối mà chạy detector gx/sql: CheckDetector báo lỗi khi tạo.
    checks = _checks_block(d.get("checks"), monitors)
    return Config(tables, keys, static, mt, monitors, detector, path, dict(policy), checks)


def _checks_block(raw, monitors: list[Monitor]) -> dict:
    """Khối `checks` → {"setup": [SQL], "rules": {cột: {khóa: SQL}}}; rỗng khi không có khối. Mỗi cột giám sát phải có
    đủ luật mà kiểu lỗi của nó cần (`CHECK_KEYS`); SQL của luật phải có `{batch}`."""
    if raw is None:
        return {}
    if not isinstance(raw, dict) or not isinstance(raw.get("rules"), dict):
        raise ConfigError("checks phải có `rules`: <cột>: {rows: <SQL>, ...}")
    setup = raw.get("setup") or []
    setup = [setup] if isinstance(setup, str) else list(setup)
    if not all(isinstance(x, str) for x in setup):
        raise ConfigError("checks.setup phải là một câu SQL hoặc danh sách câu SQL")
    rules = {}
    for m in monitors:
        spec = raw["rules"].get(m.column)
        need, opt = CHECK_KEYS[m.rule]
        if not isinstance(spec, dict):
            raise ConfigError(
                f"checks.rules.{m.column}: thiếu luật cho cột giám sát ({m.rule} cần {need})"
            )
        for k in spec:
            if k not in need + opt:
                raise ConfigError(
                    f"checks.rules.{m.column}.{k}: kiểu {m.rule} chỉ nhận {need + opt}"
                )
        for k in need:
            if k not in spec:
                raise ConfigError(f"checks.rules.{m.column}: kiểu {m.rule} cần luật `{k}`")
        for k, sql in spec.items():
            if not isinstance(sql, str) or "{batch}" not in sql:
                raise ConfigError(f"checks.rules.{m.column}.{k}: phải là câu SQL có {{batch}}")
        rules[m.column] = dict(spec)
    extra = set(raw["rules"]) - {m.column for m in monitors}
    if extra:
        raise ConfigError(f"checks.rules: cột không được giám sát: {sorted(extra)}")
    return {"setup": setup, "rules": rules}


def load(path: str | Path) -> Config:
    """Đọc file `readguard.yaml`."""
    p = Path(path)
    with open(p, encoding="utf-8") as f:
        return from_dict(yaml.safe_load(f), str(p))
