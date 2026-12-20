"""M12: trang theo dõi và nút bấm, trên dữ liệu giả, qua HTTP thật (uvicorn trong một luồng).

Bỏ qua khi chưa cài extra `readguard[web]`. Gửi request bằng urllib của thư viện chuẩn.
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

from readguard.cli import main  # noqa: E402
from readguard.ops import actions as A  # noqa: E402
from readguard.ops.signature import Signature  # noqa: E402
from readguard.web import view as V  # noqa: E402
from readguard.web.app import run  # noqa: E402

INC = "l_returnflag@2"
SIG = Signature("lineitem", "l_returnflag", "new_value", ("X",))
SEEN = {"seen_batch": "3", "seen_values": '["X"]'}  # đúng những gì form ở lô 3 gửi kèm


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


def _inc(values=("X",)) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "batch": b,
                "incident_id": INC,
                "base_id": INC,
                "table_name": "lineitem",
                "column_name": "l_returnflag",
                "drift_type": "new_value",
                "certainty": "exact",
                "start_batch": 2,
                "status": "open",
                "values_json": json.dumps(list(values)),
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
        self.values = ("X",)  # giá trị lạ đang mang cờ ở lô hiện tại (test đổi được giữa chừng)

    def results(self):
        return _res()

    def incidents(self):
        return _inc(self.values)


@pytest.fixture
def web(tmp_path):
    store = A.DuckActions(tmp_path / "a.duckdb")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    source = Source(store)
    server = run(source, "127.0.0.1", port, background=True)
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", store, source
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
        "Đọc cột lỗi · lệch 50% &gt; 0% · bỏ qua sự kiện của 22 dòng nghi lỗi · phần dư 0",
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
    code, _, html = post(f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="  ", **SEEN)
    assert code == 422 and "Cần ghi lý do." in html
    assert store.read() == []


def test_web_giong_cli_va_bam_hai_lan_mot_ban_ghi(web, tmp_path):
    url, store, _ = web
    for _ in range(2):
        code, final, _ = post(f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="mã mới", **SEEN)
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


def test_form_gui_kem_lo_va_gia_tri_da_thay(web):
    url, _, _ = web
    form = get(f"{url}/su-co/{INC}/xac-nhan")
    assert 'name="seen_batch" value="3"' in form
    assert 'name="seen_values" value="[&#34;X&#34;]"' in form


def test_trang_cu_bi_tu_choi_khi_y_xuat_hien(web):
    """Người vận hành mở form khi chỉ có 'X'; trước khi gửi, 'Y' xuất hiện. Gửi form → từ chối, không ghi gì."""
    url, store, source = web
    assert "&#39;X&#39;" in get(f"{url}/su-co/{INC}/xac-nhan")
    source.values = ("X", "Y")
    code, _, html = post(f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="mã mới", **SEEN)
    assert code == 409 and "Trang đã cũ, tải lại để xem thay đổi." in html
    assert store.read() == []
    # Form vừa hiện lại đã có 'Y' và lô, giá trị mới; gửi lại với chúng thì được.
    assert "&#39;X&#39;, &#39;Y&#39;" in html
    seen = {"seen_batch": "3", "seen_values": '["X", "Y"]'}
    code, _, _ = post(f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="cả hai", **seen)
    assert code == 200 and len(store.read()) == 1


def test_trang_cu_bi_tu_choi_khi_sang_lo_moi(web):
    url, store, _ = web
    code, _, html = post(
        f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="x", seen_batch="2", seen_values='["X"]'
    )
    assert code == 409 and store.read() == []


def _accepted_inc(match, other, drift="new_value") -> pd.DataFrame:
    """gate_incidents sau khi xác nhận ở lô 3: sự cố bị bỏ qua, từng lô có `match` dòng 'X' và `other` dòng khác."""
    return pd.DataFrame(
        [
            {
                "batch": b,
                "incident_id": INC,
                "base_id": INC,
                "table_name": "lineitem",
                "column_name": "l_returnflag",
                "drift_type": drift,
                "certainty": "exact",
                "start_batch": 2,
                "status": "accepted",
                "values_json": '["X"]',
                "n_suspect_cur": 50,
                "residual_event": 0,
                "n_suspect_batch": m + o,
                "n_match_batch": m if drift == "new_value" else None,
                "accepted_by": json.dumps([INC]),
            }
            for b, m, o in zip(range(3, 3 + len(match)), match, other, strict=True)
        ]
    )


def _card(inc, sig, tmp_path):
    store = A.DuckActions(tmp_path / "c.duckdb")
    A.request(store, INC, "accept", "Lan", "mã mới")
    A.apply_pending(store, 3, lambda i: sig)
    res = pd.concat([_res()] + [_res().assign(batch=b) for b in range(4, 3 + len(inc))])
    (c,) = [c for c in V.build(res, inc, store.read()).closed_cards if c.status == "accepted"]
    return c


def test_bo_dem_tach_dong_da_xac_nhan_va_dong_khac(tmp_path):
    # 'X' tăng mạnh (đã xác nhận): chỉ là thông tin, không cảnh báo.
    c = _card(_accepted_inc([10, 12, 11, 200], [0, 0, 0, 0]), SIG, tmp_path)
    assert (c.match_count, c.since_count, c.alarm) == (233, 0, "")
    # Dòng nghi lỗi khác tăng vọt: cảnh báo.
    c = _card(_accepted_inc([10, 12, 11, 12], [1, 0, 1, 40]), SIG, tmp_path / "b")
    assert (c.match_count, c.since_count) == (45, 42) and "40 dòng nghi lỗi" in c.alarm


def test_doi_don_vi_giu_mot_so(tmp_path):
    sig = Signature("lineitem", "l_returnflag", "unit")
    c = _card(_accepted_inc([0, 0, 0, 0], [10, 12, 11, 60], drift="unit"), sig, tmp_path)
    assert c.match_count is None and c.since_count == 93 and c.alarm


def test_web_ghi_gia_tri_da_thay_va_bao_gia_tri_moi(web):
    """Form gửi kèm 'X' → dòng yêu cầu ghi đúng 'X'. Dịch vụ áp dụng khi dữ liệu đã có thêm 'Y' → chỉ xác nhận 'X';
    trang hiện "Có giá trị mới sau khi bạn xác nhận"."""
    url, store, source = web
    code, _, _ = post(f"{url}/su-co/{INC}/xac-nhan", actor="Lan", reason="mã mới", **SEEN)
    assert code == 200 and store.read()[0].seen_values_json == '["X"]'
    sig_xy = Signature("lineitem", "l_returnflag", "new_value", ("X", "Y"))
    A.apply_pending(store, 4, lambda i: sig_xy)  # trạng thái lúc áp dụng đã có 'Y'
    assert A.accepted_at(store.read(), 4)[INC].signature.values == ("X",)
    res = pd.concat([_res(), _res()[_res().batch == 3].assign(batch=4)])
    base = _inc(("X", "Y"))
    base = base[base.batch == 3].assign(batch=4, status="accepted", accepted_by=json.dumps([INC]))
    derived = base.assign(
        incident_id=f"{INC}#4", status="open", values_json='["Y"]', accepted_by="[]"
    )
    source.results = lambda: res
    source.incidents = lambda: pd.concat([_inc(), base, derived])
    html = get(url + "/")
    assert "Có giá trị mới sau khi bạn xác nhận: &#39;Y&#39;" in html


# ---- M16: đăng nhập trang theo dõi ---------------------------------------------------------------------
def test_dang_nhap_khi_dat_bien_moi_truong(tmp_path, monkeypatch):
    """Đặt CG_WEB_USER, CG_WEB_PASSWORD: thiếu hoặc sai mật khẩu thì 401, đúng thì vào được; POST cũng bị chặn."""
    import base64

    monkeypatch.setenv("CG_WEB_USER", "lan")
    monkeypatch.setenv("CG_WEB_PASSWORD", "bi-mat")
    store = A.DuckActions(tmp_path / "a.duckdb")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = run(Source(store), "127.0.0.1", port, background=True)
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}"

    def call(path, pw=None, data=None):
        req = urllib.request.Request(url + path, data=data)
        if pw is not None:
            req.add_header(
                "Authorization", "Basic " + base64.b64encode(f"lan:{pw}".encode()).decode()
            )
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    try:
        assert call("/") == 401
        assert call("/", "sai") == 401
        assert call("/", "bi-mat") == 200
        form = urllib.parse.urlencode({"actor": "Lan", "reason": "x", **SEEN}).encode()
        assert call(f"/su-co/{urllib.parse.quote(INC)}/xac-nhan", data=form) == 401
        assert store.read() == []
    finally:
        server.should_exit = True


def test_thieu_extra_bao_cach_cai(monkeypatch, capsys):
    """Thiếu thư viện của một extra: in cách cài, mã thoát 2, không traceback."""
    import readguard.cli as cli

    def boom(_):
        raise ModuleNotFoundError("No module named 'pyiceberg'", name="pyiceberg")

    monkeypatch.setattr(cli, "_incident", boom)
    assert cli.main(["incident", "list"]) == 2
    assert "readguard[trino]" in capsys.readouterr().out


def test_chon_bao_cao_cho_nguoi_xem_khong_chuyen():
    """CG_WEB_REPORTS: chỉ các báo cáo được chọn, dưới tên hiển thị; không đặt thì giữ nguyên."""
    from readguard.web.app import chon_bao_cao

    df = pd.DataFrame(
        {"report_id": ["rev_total", "q1", "line_count"], "mode": ["clean", "clean", "full"]}
    )
    out = chon_bao_cao(df, "rev_total:Doanh thu thuần,line_count:Số dòng đơn hàng")
    assert list(out.report_id) == ["Doanh thu thuần", "Số dòng đơn hàng"]
    assert list(out["mode"]) == ["clean", "full"]
    assert chon_bao_cao(df, "").equals(df)


def test_ten_bao_cao_va_cau_giai_thich():
    """Trang dùng tên trong hợp đồng báo cáo (description, owner) và câu giải thích bằng lời thường; mã kỹ thuật vẫn
    còn ở phần chi tiết."""
    names = {"return_rate": ("Tỷ lệ dòng hàng bị trả", "Phòng chăm sóc khách hàng")}
    p = V.build(_res(), _inc(), [], names)
    r = next(x for x in p.reports if x["report_id"] == "return_rate")
    assert (r["name"], r["owner"]) == names["return_rate"]
    assert r["plain"] == "Đã bỏ 22 dòng nghi lỗi khỏi phép tính"
    assert V.MODES["clean"][0] == "Đã loại dòng nghi lỗi" and V.MODES["pin"][0] == "Tạm giữ số cũ"
    other = next(x for x in p.reports if x["report_id"] == "line_count")
    assert other["name"] == "line_count" and other["plain"] == "Không dùng cột đang có sự cố"


# ---- M19: trang "Mức lệch chấp nhận được" của chủ báo cáo --------------------------------------------------------
class OwnerSource(Source):
    """Nguồn giả có nơi lưu cài đặt và hợp đồng báo cáo; `return_rate` có độ lệch 0,4% và 3% ở hai lô có sự cố."""

    def __init__(self, store, settings) -> None:
        super().__init__(store)
        from readguard.reports.registry import Report

        self.settings = settings
        self.reports = {
            "return_rate": Report("return_rate", "d", "scalar", "SELECT 1", threshold=0.0),
            "line_count": Report("line_count", "d", "scalar", "SELECT 1", threshold=0.0),
        }
        self.names = {"return_rate": ("Tỉ lệ trả hàng", "Phòng kinh doanh")}

    def results(self):
        r = _res()
        r.loc[(r.report_id == "return_rate") & (r.batch == 2), "max_dev"] = 0.004
        r.loc[(r.report_id == "return_rate") & (r.batch == 3), "max_dev"] = 0.03
        return r


@pytest.fixture
def web_owner(tmp_path):
    from readguard.ops import settings as ST

    acts = A.DuckActions(tmp_path / "a.duckdb")
    settings = ST.companion(acts)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = run(OwnerSource(acts, settings), "127.0.0.1", port, background=True)
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", settings
    server.should_exit = True


def test_trang_chinh_co_muc_lech_va_nut_doi(web_owner):
    url, _ = web_owner
    html = get(url + "/")
    assert "Mức lệch cho phép" in html and 'href="/bao-cao/return_rate"' in html


def test_trang_muc_lech_xem_truoc_theo_lo_da_qua(web_owner):
    url, _ = web_owner
    html = get(url + "/bao-cao/return_rate")
    assert "Tỉ lệ trả hàng" in html and "Phòng kinh doanh" in html
    assert "Ước tính trên <b>2</b> lô" in html
    assert "(đang dùng)" in html and "Theo hợp đồng báo cáo" in html
    # 1%: lô lệch 0,4% hiện số mới, lô lệch 3% được bảo vệ; 5%: cả hai hiện số mới
    assert "<td>1 / 2</td><td>1</td><td>0,4%</td>" in html
    assert "<td>2 / 2</td><td>0</td><td>3%</td>" in html


def test_bao_cao_khong_co_la_404(web_owner):
    url, _ = web_owner
    with pytest.raises(urllib.error.HTTPError) as e:
        get(url + "/bao-cao/khong_co")
    assert e.value.code == 404


def test_luu_muc_lech_cho_lo_ke_tiep_va_bam_lai_khong_ghi(web_owner):
    url, settings = web_owner
    form = {"tau": "1", "owner_mode": "auto", "actor": "Lan", "reason": "lệch 1% không sao"}
    code, final, html = post(url + "/bao-cao/return_rate", **form)
    assert code == 200 and final.endswith("da_luu=1")
    assert "Đã ghi" in html and "Đang chờ áp dụng ở lô kế tiếp: 1%" in html
    rows = settings.read()
    assert [(r.threshold, r.owner_mode, r.effective_batch) for r in rows] == [(0.01, "auto", None)]
    code, final, _ = post(url + "/bao-cao/return_rate", **{**form, "actor": "Mai"})
    assert final.endswith("da_luu=khong_doi") and len(settings.read()) == 1


def test_muc_khac_va_chi_canh_bao(web_owner):
    url, settings = web_owner
    post(
        url + "/bao-cao/return_rate",
        tau="0",
        tau_khac="1,5",
        owner_mode="warn",
        actor="Lan",
        reason="x",
    )
    (r,) = settings.read()
    assert abs(r.threshold - 0.015) < 1e-12 and r.owner_mode == "warn"


@pytest.mark.parametrize(
    "form, msg",
    [
        ({"tau": "1", "owner_mode": "auto", "actor": "", "reason": "x"}, "Cần ghi tên"),
        ({"tau": "1", "owner_mode": "auto", "actor": "Lan", "reason": ""}, "Cần ghi lý do"),
        (
            {"tau_khac": "abc", "owner_mode": "auto", "actor": "Lan", "reason": "x"},
            "phải là một số",
        ),
        ({"tau": "150", "owner_mode": "auto", "actor": "Lan", "reason": "x"}, "từ 0% đến 100%"),
    ],
)
def test_form_sai_bao_loi_khong_ghi(web_owner, form, msg):
    url, settings = web_owner
    code, _, html = post(url + "/bao-cao/return_rate", **form)
    assert code == 422 and msg in html
    assert settings.read() == []


def test_hien_bo_phat_hien_va_luat_da_bao_loi(web):
    """Đầu trang ghi bộ phát hiện đang chạy; trang sự cố ghi luật (expectation của GX) đã mở sự cố."""
    url, _, source = web
    assert "Bộ phát hiện:" not in get(url + "/")  # nguồn không khai báo thì không hiện
    source.detector = "gx"
    # Trang đọc `detector` lúc dựng ứng dụng, nên dựng lại trên cùng nguồn.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = run(source, "127.0.0.1", port, background=True)
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        u = f"http://127.0.0.1:{port}"
        assert "Bộ phát hiện: <b>Great Expectations</b>" in get(u + "/")
        page = get(u + "/su-co/" + urllib.parse.quote(INC))
        assert "Luật đã báo lỗi" in page
        assert "UnexpectedRowsExpectation (Great Expectations), luật SQL rows" in page
    finally:
        server.should_exit = True


def test_luat_bang_loi():
    assert V.rule_text("unit", "high", "gx").startswith("UnexpectedRowsExpectation (Great")
    assert V.rule_text("unit", "high", "sql").startswith("DuckDB, luật SQL rows: tỉ số r")
    # bộ phát hiện bên ngoài: chỉ lời mô tả theo kiểu lỗi
    assert V.rule_text("unit", "high", "external").startswith("tỉ số r")
    # sự cố 'low' của đổi đơn vị đến từ luật SQL lot (mức lô)
    assert "luật SQL lot" in V.rule_text("unit", "low", "gx")
    assert V.rule_text("unit", "low", None).startswith("luật mức lô:")


def test_phien_ban_doi_khi_co_thao_tac_va_trang_mang_phien_ban(web):
    """Trang tự cập nhật: `/phien-ban` đổi khi dữ liệu đổi (ở đây: có thao tác mới); trang mang sẵn phiên bản lúc dựng
    và vẫn có làm mới 30 giây cho trình duyệt tắt JavaScript."""
    url, store, _ = web
    v1 = json.loads(get(url + "/phien-ban"))["v"]
    html = get(url + "/")
    assert json.dumps(v1) in html and "<noscript>" in html and "số liệu lúc" in html
    A.request(store, INC, "accept", "Lan", "mã mới")
    assert json.loads(get(url + "/phien-ban"))["v"] != v1


def test_trang_su_co_noi_ro_viec_can_lam(web):
    url, _, _ = web
    html = get(f"{url}/su-co/{INC}")
    assert "Bạn cần quyết định gì?" in html
    assert "chắc chắn, chỉ ra đúng giá trị lạ" in html and "(mã: exact)" in html
    assert (
        "Báo cáo đang bị ảnh hưởng ở lô 3" in html
        and "Đã bỏ 22 dòng nghi lỗi khỏi phép tính" in html
    )
    assert 'id="ct-return_rate"' in get(url + "/")
