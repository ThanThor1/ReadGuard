"""SPEC 3.1 muc 14.1: trien khai mot lenh tren "may sach".

Clone repo (HEAD) vao thu muc tam, chay DUNG ba lenh cua README (git clone, cp .env.example .env,
docker compose up -d), doi moi container healthy, roi kiem khu xem, khu duyet, xac nhan cua API Sua, va
dashboard Superset co du lieu seed. Khong sua file nao trong ban clone.

Ban clone chay voi COMPOSE_PROJECT_NAME rieng (bien moi truong, khong sua file) de co container va
volume rieng: tuong duong may sach ve du lieu. Image da build tren may nay duoc dung lai (cung Dockerfile,
cung tag); may that su sach se tai/build them.

Chay rieng, vi can dung stack dang chay de nhuong cong va RAM:
    docker compose down && CG_TEST_MAY_SACH=1 pytest -m may_sach && docker compose up -d
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import httpx
import pytest

pytestmark = [pytest.mark.integration, pytest.mark.may_sach]
ROOT = Path(__file__).resolve().parents[2]
PROJECT = "cgmaysach"
PORTS = (8000, 8080, 8088, 8181, 9000, 9001, 55432)


def _busy(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def _sh(cmd: str, cwd: Path, env: dict, timeout: float = 1800) -> str:
    r = subprocess.run(
        cmd, shell=True, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout
    )
    assert r.returncode == 0, f"{cmd}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}"
    return r.stdout


def _wait_healthy(cwd: Path, env: dict, timeout: float = 1800) -> dict:
    """Doi moi service co healthcheck thanh healthy, service con lai dang chay."""
    end = time.time() + timeout
    last = {}
    expected = set(_sh("docker compose config --services", cwd, env, 60).split())
    while time.time() < end:
        out = _sh("docker compose ps --all --format json", cwd, env, 60)
        rows = [json.loads(x) for x in out.splitlines() if x.strip()]
        last = {r["Service"]: (r["State"], r.get("Health", "")) for r in rows}
        if set(last) == expected and all(
            st == "running" and h in ("", "healthy") for st, h in last.values()
        ):
            return last
        time.sleep(5)
    raise TimeoutError(f"Container chưa healthy sau {timeout:.0f} giây: {last}")


@pytest.fixture(scope="module")
def clean_stack(tmp_path_factory):
    if os.environ.get("CG_TEST_MAY_SACH") != "1":
        pytest.skip("Chạy riêng: docker compose down && CG_TEST_MAY_SACH=1 pytest -m may_sach")
    busy = [p for p in PORTS if _busy(p)]
    if busy:
        pytest.skip(f"Cổng đang bận {busy}: dừng stack đang chạy trước (docker compose down)")
    base = tmp_path_factory.mktemp("may_sach")
    env = {**os.environ, "COMPOSE_PROJECT_NAME": PROJECT}
    for k in [k for k in env if k.startswith(("CG_", "ENABLE_", "FLUSH_"))]:
        env.pop(k)  # khong de cau hinh cua may phat trien lot vao
    # Ba lenh cua README.
    _sh(f"git clone {ROOT} contractgate", base, env, 300)
    repo = base / "contractgate"
    _sh("cp .env.example .env", repo, env)
    t0 = time.time()
    try:
        _sh("docker compose up -d", repo, env)
        services = _wait_healthy(repo, env)
        yield repo, services, time.time() - t0
    finally:
        subprocess.run("docker compose down -v", shell=True, cwd=repo, env=env, capture_output=True)
        # data/cdc do container tao (chu root): xoa bang mot container roi moi xoa thu muc tam.
        subprocess.run(
            f"docker run --rm -v {repo}:/x python:3.12.13-slim-bookworm rm -rf /x/data",
            shell=True,
            capture_output=True,
        )
        shutil.rmtree(base, ignore_errors=True)


def test_three_commands_give_working_system(clean_stack):
    _repo, services, elapsed = clean_stack
    print(f"\nHealthy sau {elapsed:.0f} giây: {services}")
    assert services["contractgate"] == ("running", "healthy")
    c = httpx.Client(base_url="http://localhost:8000", timeout=60)
    assert c.get("/").status_code == 200
    assert c.get("/duyet").status_code == 200
    # SPEC 3.2: khong con Sua/Bo; Tha thieu xac nhan bi tu choi truoc khi cham so sach.
    r = c.post("/api/incidents/1/release", json={})
    assert r.status_code == 400 and "xac_nhan" in r.json()["detail"]
    st = c.get("/api/state").json()
    assert len(st["reports"]) == 5 and all(x["status"] == "ok" for x in st["reports"])
    assert st["khu_duyet"] is True


def test_superset_dashboard_has_seed_data(clean_stack):
    s = httpx.Client(base_url="http://localhost:8088", timeout=60)
    tok = s.post(
        "/api/v1/security/login",
        json={"username": "admin", "password": "admin", "provider": "db"},
    ).json()["access_token"]
    s.headers["Authorization"] = f"Bearer {tok}"
    dashes = s.get("/api/v1/dashboard/").json()["result"]
    assert any(d["dashboard_title"] == "Báo cáo bán hàng" for d in dashes)
    ds = {d["table_name"]: d["id"] for d in s.get("/api/v1/dataset/").json()["result"]}
    body = {
        "datasource": {"id": ds["doanh_thu_ngay"], "type": "table"},
        "queries": [{"columns": ["ngay", "doanh_thu", "_trang_thai"], "row_limit": 100}],
        "result_format": "json",
        "result_type": "full",
    }
    data = s.post("/api/v1/chart/data", json=body).json()["result"][0]["data"]
    assert len(data) == 5 and {r["_trang_thai"] for r in data} == {"Bình thường"}
