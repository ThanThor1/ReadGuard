"""M12 (SPEC §19.5): trang theo dõi và nút bấm, trên dữ liệu giả, qua HTTP thật (uvicorn trong một luồng).

Bỏ qua khi chưa cài extra `cg[web]`. Gửi request bằng urllib của thư viện chuẩn.
"""

import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("uvicorn")

from cg.cli import main  # noqa: E402
from cg.ops import actions as A  # noqa: E402
from cg.ops.signature import Signature  # noqa: E402
from cg.web import view as V  # noqa: E402
from cg.web.app import run  # noqa: E402

INC = "l_returnflag@2"
SIG = Signature("lineitem", "l_returnflag", "new_value", ("X",))


def _res() -> pd.DataFrame:
    rows = []
    for b in range(4):
        hit = b >= 2
        rows += [
            {
                "report_id": "return_rate",
                "batch": b,
                "mode": "clean" if hit else "full",
                "read_batch": b,
                "label": "Đã hoàn tác 22 dòng nghi lỗi ở l_returnflag về giá trị trước đó"
                if hit
                else "",
                "max_dev": 0.5 if hit else None,
                "tau": 0.0,
                "incident_ids": json.dumps([INC] if hit else []),
                "n_suspect": 22 if hit else None,
                "residual": 0 if hit else None,
                "accepted_incidents": "[]",
            },
            {
                "report_id": "line_count",
                "batch": b,
                "mode": "full",
                "read_batch": b,
                "label": "",
                "max_dev": None,
                "tau": 0.0,
                "incident_ids": "[]",
                "n_suspect": None,
                "residual": None,
                "accepted_incidents": "[]",
            },
        ]
    return pd.DataFrame(rows)


def _inc() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "batch": b,
                "incident_id": INC,
                "base_id": INC,
                "column_name": "l_returnflag",
                "drift_type": "new_value",
                "certainty": "exact",
                "start_batch": 2,
                "status": "open",
                "values_json": '["X"]',
                "n_suspect_cur": 22,
                "residual_event": 0,
                "n_suspect_batch": 11,
                "accepted_by": "[]",
            }
            for b in (2, 3)
        ]
    )


class Source:
    def __init__(self, store) -> None:
        self.store = store

    def results(self):
        return _res()

    def incidents(self):
        return _inc()


@pytest.fixture
def web(tmp_path):
    store = A.DuckActions(tmp_path / "a.duckdb")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = run(Source(store), "127.0.0.1", port, background=True)
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", store, tmp_path / "a.duckdb"
    server.should_exit = True


def get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode("utf-8")


def post(url: str, **form) -> tuple[int, str, str]:
    data = urllib.parse.urlencode(form).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=10) as r:
            return r.status, r.geturl(), r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, url, e.read().decode("utf-8")


def test_trang_chinh(web):
    url, _, _ = web
    html = get(url + "/")
    for s in (
        "Lô hiện tại",
        "Sự cố đang mở",
        "lineitem.l_returnflag",
        "giá trị lạ 'X'",
        "Đọc cột lỗi · lệch 50% &gt; 0% · hoàn tác 22 dòng · phần dư 0",
        "Không đọc cột lỗi",
        "#FFE7D1",
        "Xác nhận không phải lỗi",
        'http-equiv="refresh" content="30"',
    ):
        assert s in html, s
    # Báo cáo bị ảnh hưởng lên đầu.
    assert html.index("return_rate") < html.index("line_count")


def test_form_trong_bao_loi_khong_ghi(web):
    url, store, _ = web
    form = get(f"{url}/su-co/{INC}/xac-nhan")
    assert "Từ lô 4, giá trị &#39;X&#39; được coi là hợp lệ." in form
    assert "Hãy kiểm tra SQL của chúng." in form and "return_rate" in form
    code, _, html = post(f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="  ")
    assert code == 422 and "Cần ghi lý do." in html
    assert store.read() == []


def test_web_giong_cli_va_bam_hai_lan_mot_ban_ghi(web, tmp_path):
    url, store, _ = web
    for _ in range(2):
        code, final, _ = post(f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="mã mới")
        assert code == 200 and urllib.parse.unquote(final).endswith(f"/su-co/{INC}")
    (w,) = store.read()
    cli = tmp_path / "cli.duckdb"
    argv = ["incident", "accept", INC, "--by", "Lan", "--reason", "mã mới", "--store", str(cli)]
    assert main(argv) == 0 and main(argv) == 0
    (c,) = A.DuckActions(cli).read()
    fields = ("incident_id", "action", "actor", "reason", "effective_batch", "outcome")
    assert [getattr(w, f) for f in fields] == [getattr(c, f) for f in fields]
    assert "Đang chờ áp dụng ở lô kế tiếp" in get(url + "/")


def test_sau_khi_ap_dung_co_nut_mo_lai(web):
    url, store, _ = web
    A.request(store, INC, "accept", "Lan", "mã mới")
    A.apply_pending(store, 3, lambda i: SIG)
    html = get(url + "/")
    assert "Đã xác nhận không phải lỗi" in html and "Mở lại" in html
    detail = get(f"{url}/su-co/{INC}")
    assert "Nhật ký thao tác" in detail and "từ lô 3 (đã áp dụng)" in detail
    code, _, _ = post(f"{url}/su-co/{INC}/mo-lai", actor="Minh", reason="nhầm")
    assert code == 200 and [p.action for p in A.pending(store.read())] == ["reopen"]


def test_bo_dem_canh_bao_khi_tang_bat_thuong():
    assert V._alarm([10, 12, 11, 60], []) != ""
    assert V._alarm([10, 12, 11, 13], []) == ""
    assert "'Y'" in V._alarm([1, 1], ["Y"])
    assert V.pct(0.021) == "2,1%" and V.pct(0.5) == "50%" and V.pct(0.05) == "5%"
