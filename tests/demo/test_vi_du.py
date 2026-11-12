"""M14 (SPEC §21.7): ảnh chụp bảng số liệu ví dụ cửa hàng của slide. Không cần Docker.

Số trên slide lấy từ `python -m demo vi-du`; test này giữ bảng không đổi. Đổi số có chủ đích thì sinh lại ảnh chụp
(`python -m demo vi-du --out tests/demo/snapshots/vi_du.md`) và ghi lý do vào DECISIONS.md.
"""

from pathlib import Path

from demo.cli import main
from demo.vi_du import markdown, scenario

SNAP = Path(__file__).parent / "snapshots" / "vi_du.md"


def test_bang_vi_du_khop_anh_chup():
    assert markdown() == SNAP.read_text(encoding="utf-8")


def test_vi_du_a_dung_so_cua_de_bai():
    """60 đơn trả hàng ghi sai trên 3.000 đơn: tỉ lệ hoàn tiền thật 6%, hoàn tác cho 4%, loại dòng 120/2.940."""
    r = {x["id"]: x for x in scenario("a")}
    assert r["so_don"]["truth"] == 3000
    assert r["ti_le_hoan_tien"]["truth"] == 0.06
    assert abs(r["ti_le_hoan_tien"]["gate_revert_event"] - 0.04) < 1e-12
    assert abs(r["ti_le_hoan_tien"]["gate_policy"] - 120 / 2940) < 1e-12
    assert r["ti_le_hoan_tien"]["mode"] == "clean"
    assert r["khach_moi"]["mode"] == "full" and r["so_don"]["mode"] == "full"


def test_lenh_vi_du(tmp_path, capsys):
    out = tmp_path / "x.md"
    assert main(["vi-du", "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == SNAP.read_text(encoding="utf-8")
