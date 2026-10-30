"""Lan dung demo dau tien (service `demo-seed`, chay mot lan; SPEC 3.3 muc 14.1).

Postgres nguon con rong thi gui 5 lo binh thuong va cho CDC tao du 5 snapshot; ContractGate chi khoi
dong sau buoc nay nen tu hoc profile tu dung 5 lo do. Nguon da co don thi khong gui them: `docker
compose up` lan sau khong lam doi du lieu.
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
