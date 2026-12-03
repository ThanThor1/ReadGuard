"""Thao tác hạ tầng của demo đủ đường ống (M18) khi trang điều khiển chạy TRONG compose (container `app`).

Đặt lại phải dừng `cdc` (Debezium giữ slot, đang dùng thì không xóa được) và `readguard`, xóa trạng thái của chúng,
xóa Postgres nguồn và namespace Iceberg, rồi bật lại. Trên máy, `demo/deploy/duong_ong.sh reset` làm việc này bằng
`docker compose`; trong container `app`, cùng các bước đi qua Docker Engine API (socket `/var/run/docker.sock` gắn vào
container) và hai volume trạng thái gắn sẵn (`CDC_STATE_MOUNT`, `RG_STATE_MOUNT`). Chỉ dùng thư viện chuẩn.
"""

from __future__ import annotations

import http.client
import os
import shutil
import socket
import urllib.request
from pathlib import Path

SOCK = "/var/run/docker.sock"
PROJECT = os.environ.get("COMPOSE_PROJECT", "cg-m7")
SUPERSET_URL = os.environ.get("SUPERSET_URL", "http://localhost:18088")
SLUG = "readguard-duong-ong"
TITLE = "ReadGuard: Postgres → Debezium → Iceberg → ReadGuard"


def in_compose() -> bool:
    return bool(os.environ.get("CG_IN_COMPOSE"))


class _UnixConn(http.client.HTTPConnection):
    def __init__(self, path: str) -> None:
        super().__init__("localhost", timeout=120)
        self.path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(120)
        self.sock.connect(self.path)


def docker(method: str, path: str) -> int:
    """Một lời gọi Docker Engine API qua socket; trả mã HTTP (204, 304 đều là thành công)."""
    c = _UnixConn(SOCK)
    try:
        c.request(method, path)
        r = c.getresponse()
        body = r.read().decode(errors="replace")
        if r.status >= 400:
            raise RuntimeError(f"Docker {method} {path}: {r.status} {body[:300]}")
        return r.status
    finally:
        c.close()


def container(service: str) -> str:
    return f"{PROJECT}-{service}-1"


def _clear(path: Path, names: list[str] | None = None) -> None:
    if not path.exists():
        return
    for p in path.iterdir() if names is None else [path / n for n in names]:
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)


def reset(cfg, seed: int, log=print) -> None:
    """Đặt lại toàn bộ đường ống từ trong container `app` (cùng các bước với `duong_ong.sh reset`)."""
    from demo.pipeline import app as A

    for s in ("cdc", "readguard"):
        log(f"Dừng {s}...")
        docker("POST", f"/containers/{container(s)}/stop?t=20")
    A.reset(cfg, seed, log)
    _clear(Path(os.environ.get("CDC_STATE_MOUNT", "/cdcstate")))
    _clear(
        Path(os.environ.get("RG_STATE_MOUNT", "/cgstate")),
        ["serve_state.duckdb", "serve_state.duckdb.wal"],
    )
    (A.DATA_DIR / ".dashboard").unlink(missing_ok=True)
    log("Đã xóa trạng thái của cdc và readguard")
    for s in ("cdc", "readguard"):
        docker("POST", f"/containers/{container(s)}/start")
        log(f"Đã bật lại {s}")


def superset_up() -> bool:
    try:
        with urllib.request.urlopen(SUPERSET_URL + "/health", timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def dashboard(log=print) -> None:
    """Dựng (lại) dashboard kinh doanh trên Superset (`dashboard.py`)."""
    from demo.pipeline import app as A
    from demo.pipeline.dashboard import build

    build(
        SUPERSET_URL,
        os.environ.get("SUPERSET_ADMIN_PASSWORD", "admin"),
        os.environ.get("CG_NAMESPACE", "cg_svc"),
        log,
    )
    A.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (A.DATA_DIR / ".dashboard").touch()


def ensure_dashboard(log=print) -> None:
    """Sau lô đầu tiên: dựng dashboard nếu chưa dựng và Superset đang chạy (không chạy thì bỏ qua, không lỗi)."""
    from demo.pipeline import app as A

    if (A.DATA_DIR / ".dashboard").exists():
        return
    if not superset_up():
        log("Superset chưa chạy: bỏ qua dựng dashboard (bấm nút khi Superset sẵn sàng)")
        return
    try:
        dashboard(log)
    except Exception as e:  # noqa: BLE001 - dashboard là phần phụ, không làm hỏng việc ghi lô
        log(f"Chưa dựng được dashboard: {e}")
