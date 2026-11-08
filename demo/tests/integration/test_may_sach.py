"""SPEC 3.3 mục 14.1: triển khai một lệnh trên "máy sạch".

Clone repo (HEAD) vào thư mục tạm, chạy ĐÚNG các lệnh của README (git clone, cd demo, cp .env.example .env,
docker compose up -d), đợi mọi container healthy (demo-seed chạy xong với mã 0), rồi kiểm khu xem, khu
duyệt, trang Điều khiển demo, và dashboard Superset có dữ liệu seed. Không sửa file nào trong bản clone.

Bản clone chạy với COMPOSE_PROJECT_NAME riêng (biến môi trường, không sửa file) để có container và
volume riêng: tương đương máy sạch về dữ liệu. Image đã build trên máy này được dùng lại (cùng Dockerfile,
cùng tag); máy thật sự sạch sẽ tải/build thêm.

Chạy riêng, vì cần dừng stack đang chạy để nhường cổng và RAM:
    cd demo && docker compose down && CG_TEST_MAY_SACH=1 pytest -m may_sach && docker compose up -d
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
REPO = Path(__file__).resolve().parents[3]  # gốc repo (chứa demo/, contractgate/, cdc/)
PROJECT = "cgmaysach"
PORTS = (8000, 8010, 8080, 8088, 8181, 9000, 9001, 55432)
ONE_SHOT = {"demo-seed"}  # chạy một lần rồi kết thúc với mã 0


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
    """Đợi mọi service có healthcheck thành healthy, service còn lại đang chạy (trừ service chạy một lần)."""
    end = time.time() + timeout
    last = {}
    expected = set(_sh("docker compose config --services", cwd, env, 60).split())
    while time.time() < end:
        out = _sh("docker compose ps --all --format json", cwd, env, 60)
        rows = [json.loads(x) for x in out.splitlines() if x.strip()]
        last = {r["Service"]: (r["State"], r.get("Health", "")) for r in rows}
        codes = {r["Service"]: r.get("ExitCode") for r in rows}
        if set(last) == expected and all(
            (st == "exited" and codes[s] == 0)
            if s in ONE_SHOT
            else (st == "running" and h in ("", "healthy"))
            for s, (st, h) in last.items()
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
        env.pop(k)  # không để cấu hình của máy phát triển lọt vào
    # Các lệnh của README.
    _sh(f"git clone {REPO} contractgate", base, env, 300)
    repo = base / "contractgate" / "demo"
    _sh("cp .env.example .env", repo, env)
    t0 = time.time()
    try:
        _sh("docker compose up -d", repo, env)
        services = _wait_healthy(repo, env)
        yield repo, services, time.time() - t0
    finally:
        subprocess.run("docker compose down -v", shell=True, cwd=repo, env=env, capture_output=True)
        # data/cdc do container tạo (chủ root): xóa bằng một container rồi mới xóa thư mục tạm.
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
    # SPEC 3.2: không còn Sửa/Bỏ; Thả thiếu xác nhận bị từ chối trước khi chạm sổ sách.
    r = c.post("/api/incidents/1/release", json={})
    assert r.status_code == 400 and "xac_nhan" in r.json()["detail"]
    st = c.get("/api/state").json()
    assert len(st["reports"]) == 5 and all(x["status"] == "ok" for x in st["reports"])
    assert st["khu_duyet"] is True and st["initialized"] is True
    # Trang Điều khiển demo (SPEC 3.3 mục 14.2) gọi được ContractGate qua mạng nội bộ.
    d = httpx.Client(base_url="http://localhost:8010", timeout=120)
    assert d.get("/").status_code == 200
    demo = d.get("/api/demo").json()
    assert demo["contractgate"]["ok"] is True and len(demo["reports"]) == 5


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
