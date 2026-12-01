"""M18 trên hạ tầng thật: ứng dụng → Postgres → Debezium → Iceberg → dịch vụ ReadGuard, SF 0,01, tới lô 12.

Cần `demo/deploy/` đang chạy (source-db, cdc, readguard). Test ĐẶT LẠI namespace của dịch vụ (`CG_SVC_NS`) bằng
`duong_ong.sh reset`, ghi tới lô 12 (qua sự cố của `base_new_value` từ lô 10) và kiểm tra cầu nối: 0 khác biệt.
"""

import json
import subprocess
import urllib.request

import pytest

from demo import DEMO_DIR

pytestmark = pytest.mark.integration
SCRIPT = DEMO_DIR / "deploy" / "duong_ong.sh"
SF = ["--sf", "0.01"]


def _up() -> bool:
    try:
        with urllib.request.urlopen("http://localhost:18080/v1/info", timeout=5) as r:
            return json.loads(r.read()).get("starting") is False
    except OSError:
        return False


def test_duong_ong_trung_bo_mo_phong():
    if not _up():
        pytest.skip("demo/deploy chưa chạy")
    subprocess.run([str(SCRIPT), "reset", *SF], check=True, timeout=600)
    subprocess.run([str(SCRIPT), "lo", "--until", "12", *SF], check=True, timeout=1800)
    r = subprocess.run([str(SCRIPT), "kiem-tra", *SF], capture_output=True, text=True, timeout=1800)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
