"""Lần dựng demo đầu tiên (service `demo-seed`, chạy một lần; SPEC 3.3 mục 14.1).

Postgres nguồn còn rỗng thì gửi 5 lô bình thường và chờ CDC tạo đủ 5 snapshot; ContractGate chỉ khởi
động sau bước này nên tự học profile từ đúng 5 lô đó. Nguồn đã có đơn thì không gửi thêm: `docker
compose up` lần sau không làm đổi dữ liệu.
"""

from __future__ import annotations

import logging

from cgdemo import dieu_khien, nguon

log = logging.getLogger("cgdemo.seed")


def main(timeout: float = 600) -> None:
    dieu_khien.wait_cdc_ready(timeout)
    n = nguon.source_count()
    if n:
        log.info("Postgres nguồn đã có %d đơn: không gửi thêm", n)
        dieu_khien.wait_cdc_idle(timeout)
        return
    for i in range(dieu_khien.INIT_BATCHES):
        info = dieu_khien.gui_lo("normal", wait=True)
        log.info("Seed: lô %d/%d, %d đơn", i + 1, dieu_khien.INIT_BATCHES, info["n_orders"])
