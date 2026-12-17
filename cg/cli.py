"""Lệnh của sản phẩm: `python -m cg <lệnh>` (SPEC §19.5).

    serve [--web-port P]                     dịch vụ chạy liên tục trên Trino + Iceberg (kèm trang theo dõi)
    web --port P                             chỉ trang theo dõi (cần extra `cg[web]`)
    incident accept <mã> --by … --reason …   "Xác nhận không phải lỗi": hiệu lực từ lô kế tiếp dịch vụ xử lý
    incident reopen <mã> --by … --reason …   "Mở lại": hủy một lần xác nhận, hiệu lực từ lô kế tiếp
    incident list                            nhật ký thao tác
    contract check --config … --reports …    kiểm hợp đồng báo cáo (M14, SPEC §21.1); có lỗi thì mã thoát 1

`serve` cần file cấu hình `readguard.yaml` (`--config`, hoặc biến CG_CONFIG): bảng, cột giám sát, bộ phát hiện
(SPEC §20). Thao tác lưu ở bảng Iceberg `incident_actions` (biến môi trường như `engines/trino.py`); `--store <file.duckdb>`
dùng một file DuckDB thay vì Iceberg. Trang web gọi đúng các hàm mà lệnh ở đây gọi (`cg/ops/actions.py`).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from cg.ops.override import LABEL_BATCHES


def open_store(path: str | None):
    """Nơi lưu thao tác: file DuckDB nếu có `path`, không thì bảng Iceberg của namespace hiện tại."""
    if path:
        from cg.ops.actions import DuckActions

        return DuckActions(path)
    from cg.ops.iceberg import IcebergActions

    return IcebergActions()


def _serve(a) -> int:
    from cg import config, schema
    from cg.ops.service import serve
    from cg.reports.registry import load_reports

    cfg = schema.use(config.load(a.config))
    kind = a.detector or cfg.detector
    print(
        f"Cấu hình {a.config}: giám sát {cfg.monitored_table} ({', '.join(m.column for m in cfg.monitors)}); "
        f"bộ phát hiện: {kind}",
        flush=True,
    )

    if a.web_port:
        # Trang theo dõi chạy trong một luồng của cùng tiến trình (SPEC §19.5).
        from cg.web.app import IcebergSource, run

        run(IcebergSource(load_reports(a.reports), kind), a.web_host, a.web_port, background=True)
        print(f"Trang theo dõi: http://{a.web_host}:{a.web_port}/", flush=True)
    serve(
        load_reports(a.reports),
        Path(a.state),
        until=a.until,
        once=a.once,
        poll=a.poll,
        reset=a.reset,
        label_batches=a.label_batches,
        store=open_store(a.store) if a.store else None,
        detector=make_detector(kind),
    )
    return 0


def make_detector(kind: str):
    """Bộ phát hiện chạy trong dịch vụ theo `detector` của cấu hình; None = external (đọc từ Iceberg)."""
    if kind == "rules":
        from cg.detect.rules import RulesDetector

        return RulesDetector()
    if kind == "gx":
        from cg.detect.gx import GXDetector  # thiếu thư viện thì báo "cần cài cg[gx]"

        return GXDetector()
    if kind == "sql":
        from cg.detect.checks import SqlDetector

        return SqlDetector()
    return None


def _web(a) -> int:
    from cg.web.app import IcebergSource, run

    run(IcebergSource(), a.host, a.port)
    return 0


def _incident(a) -> int:
    from cg.ops.actions import describe, request

    store = open_store(a.store)
    if a.op == "list":
        for r in sorted(store.read(), key=lambda r: (r.requested_at, r.effective_batch or -1)):
            print(describe(r))
        return 0
    try:
        seen = None
        if a.op == "accept":
            # Ghi kèm đúng các giá trị lạ đang thấy, để dịch vụ không xác nhận giá trị xuất hiện sau (SPEC §19.4).
            if a.values is not None:
                seen = [v.strip() for v in a.values.split(",") if v.strip()]
            elif not a.store:
                from cg.ops.iceberg import shown_values

                seen = shown_values(a.incident_id)
            if seen is not None:
                print(
                    "Giá trị lạ được xác nhận: "
                    + (", ".join(f"'{v}'" for v in seen) or "(không có)")
                )
        act, created = request(store, a.incident_id, a.op, a.by, a.reason, seen_values=seen)
    except ValueError as e:
        print(f"Lỗi: {e}")
        return 2
    print(("Đã ghi: " if created else "Đã có sẵn, không ghi thêm: ") + describe(act))
    return 0


def _contract(a) -> int:
    from cg import config
    from cg.reports import contract

    try:
        cfg = config.load(a.config)
    except (OSError, config.ConfigError) as e:
        print(f"Lỗi cấu hình {a.config}: {e}")
        return 1
    return contract.main(cfg, a.reports)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m cg", description="ReadGuard")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="Dịch vụ: xử lý từng lô mới trên Trino + Iceberg")
    s.add_argument("--reports", required=True, help="mẫu đường dẫn file YAML báo cáo")
    s.add_argument(
        "--config",
        default=os.environ.get("CG_CONFIG", "readguard.yaml"),
        help="file cấu hình: bảng, cột giám sát, bộ phát hiện (mặc định CG_CONFIG hoặc ./readguard.yaml)",
    )
    s.add_argument(
        "--detector",
        choices=["rules", "gx", "sql", "external"],
        help="ghi đè `detector` của cấu hình: rules (luật chạy trong dịch vụ) | gx (luật SQL của khối checks "
        "chạy bằng Great Expectations, cần cg[gx]) | sql (cùng luật đó chạy thẳng trên DuckDB) | external "
        "(đọc từ Iceberg)",
    )
    default_state = Path(os.environ.get("CG_STATE_DIR", "cg_state")) / "serve_state.duckdb"
    s.add_argument("--state", default=str(default_state), help="file sổ sách cục bộ của cổng")
    s.add_argument("--until", type=int, help="dừng sau lô B")
    s.add_argument("--once", action="store_true", help="xử lý các lô đang chờ rồi dừng")
    s.add_argument("--poll", type=float, default=10.0, help="giây chờ giữa hai lần xem lô mới")
    s.add_argument(
        "--reset", action="store_true", help="bỏ sổ sách và report_results, chạy lại từ lô 0"
    )
    s.add_argument("--label-batches", type=int, default=LABEL_BATCHES, help="K lô giữ nhãn")
    s.add_argument("--store", help="file DuckDB lưu thao tác (mặc định: Iceberg)")
    s.add_argument("--web-port", type=int, help="chạy kèm trang theo dõi ở cổng này")
    s.add_argument("--web-host", default="0.0.0.0")
    s.set_defaults(fn=_serve)

    w = sub.add_parser("web", help="Chỉ chạy trang theo dõi (đọc Iceberg)")
    w.add_argument("--host", default="0.0.0.0")
    w.add_argument("--port", type=int, default=8090)
    w.set_defaults(fn=_web)

    inc = sub.add_parser("incident", help="Thao tác của người vận hành trên một sự cố")
    isub = inc.add_subparsers(dest="op", required=True)
    for op, text in (("accept", "Xác nhận không phải lỗi"), ("reopen", "Mở lại")):
        x = isub.add_parser(op, help=text)
        x.add_argument("incident_id")
        x.add_argument("--by", required=True, help="tên người thao tác")
        x.add_argument("--reason", required=True, help="lý do (bắt buộc)")
        x.add_argument("--store", help="file DuckDB lưu thao tác (mặc định: Iceberg)")
        if op == "accept":
            x.add_argument(
                "--values",
                help="giá trị lạ được xác nhận, cách nhau dấu phẩy (mặc định: giá trị trang theo dõi đang hiện)",
            )
        x.set_defaults(fn=_incident)
    ls = isub.add_parser("list", help="Nhật ký thao tác")
    ls.add_argument("--store")
    ls.set_defaults(fn=_incident)

    ct = sub.add_parser("contract", help="Hợp đồng báo cáo (file YAML của báo cáo)")
    csub = ct.add_subparsers(dest="op", required=True)
    ck = csub.add_parser("check", help="Kiểm kiểu trường, SQL, cột lineage, tên giả thuyết, ngưỡng")
    ck.add_argument(
        "--config",
        default=os.environ.get("CG_CONFIG", "readguard.yaml"),
        help="file cấu hình readguard.yaml",
    )
    ck.add_argument("--reports", required=True, help="mẫu đường dẫn file YAML báo cáo")
    ck.set_defaults(fn=_contract)
    return p


# Thư viện của từng extra: thiếu thì báo cách cài, không in traceback (M16, SPEC §23.3).
EXTRAS = {
    "trino": "trino",
    "pyiceberg": "trino",
    "fastapi": "web",
    "uvicorn": "web",
    "jinja2": "web",
    "starlette": "web",
    "great_expectations": "gx",
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except ModuleNotFoundError as e:
        extra = EXTRAS.get((e.name or "").split(".")[0])
        if extra is None:
            raise
        print(
            f"Lỗi: lệnh này cần thư viện `{e.name}`. Cài thêm: pip install 'cg[{extra}]' "
            "(lệnh incident dùng được không cần Iceberg khi thêm --store <file.duckdb>)."
        )
        return 2
