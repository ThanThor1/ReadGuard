"""Chup dashboard Superset "Báo cáo bán hàng" o 3 trang thai, tren he thong that (Docker phai dang chay).

    .venv/bin/python demo/docs/anh/chup_man_hinh.py [--chrome /usr/bin/google-chrome]

1_binh_thuong.png        sau reset: moi bao cao Binh thuong
2_tam_giu.png            sau lo doi don vi + kiem: Doanh thu Tam giu (kem ly do), So don giu theo nhom,
                         Don gia tri cao Canh bao
3_canh_bao_het_han.png   khong ai xu ly, them N = 10 lo: ca nhom chuyen Canh bao do het han giu
4_sau_khi_sua.png        sau Sua o Postgres nguon + kiem: tu ve Binh thuong
Can Playwright (`pip install -e "demo[anh]"`), dung Chrome co san tren may (khong tai trinh duyet).
Dieu khien qua cong cu demo (Reset, gui lo, doi nguon) va HTTP API cua ContractGate (Chay buoc kiem),
nhu nguoi trinh bay. Chay xong thi demo o trang thai sau khi sua; bam Reset neu can trinh bay lai.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from cgdemo import dieu_khien

OUT = Path(__file__).parent
URL = "http://localhost:8088/superset/dashboard/bao-cao-ban-hang/?standalone=2"


def shoot(page, name: str) -> None:
    page.goto(URL, wait_until="networkidle", timeout=120_000)
    # Bieu do nap theo khi cuon toi; cuon het trang roi cho bang du lieu hien du.
    for _ in range(6):
        page.mouse.wheel(0, 1500)
        page.wait_for_timeout(700)
    page.wait_for_function(
        "document.querySelectorAll('table').length >= 5", timeout=60_000, polling=500
    )
    # Thanh tieu de dinh (sticky) bi in de giua anh khi chup ca trang: dat ve vi tri tinh.
    page.add_style_tag(
        content="* { position: static !important; } .dashboard-header { display: none; }"
    )
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / name), full_page=True)
    print("đã chụp", OUT / name)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()
    cg = dieu_khien.ContractGate()
    dieu_khien.reset_toan_bo(cg.khoi_tao)

    def kiem():
        cg.c.post("/api/check-step").raise_for_status()

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome, headless=True)
        page = b.new_page(viewport={"width": 1400, "height": 1000}, locale="vi-VN")
        page.goto("http://localhost:8088/login/", timeout=120_000)
        page.fill("input[name=username], #username", "admin")
        page.fill("input[name=password], #password", "admin")
        page.keyboard.press("Enter")
        page.wait_for_url("**/superset/welcome/**", timeout=60_000)

        shoot(page, "1_binh_thuong.png")
        dieu_khien.gui_lo("unit_change", wait=True)
        kiem()
        shoot(page, "2_tam_giu.png")
        # Khong ai xu ly: qua N lo (mac dinh 10) thi Tam giu -> Canh bao (muc 11.1, B8b).
        n = int(float(os.environ.get("CG_HOLD_MAX_BATCHES", "10")))
        for _ in range(n):
            dieu_khien.gui_lo("normal", wait=True)
            kiem()
        shoot(page, "3_canh_bao_het_han.png")
        (inc,) = cg.state()["incidents"]
        dieu_khien.sua_nguon(inc["id"], "sua", cg, wait=True)
        kiem()
        shoot(page, "4_sau_khi_sua.png")
        b.close()


if __name__ == "__main__":
    main()
