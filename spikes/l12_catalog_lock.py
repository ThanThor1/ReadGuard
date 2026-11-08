"""L12: tái hiện lỗi khóa catalog REST (SQLITE_BUSY) bằng ghi catalog đồng thời.

Mô phỏng tải thật của hệ thống trên một schema riêng `iceberg.l12_thu` (không dùng raw.*, bao_cao.*):
- CDC: Trino INSERT liên tục (mỗi lệnh = một commit catalog);
- B9: Trino CREATE OR REPLACE TABLE (bao_cao.*);
- tag bảo vệ: PyIceberg create_tag / remove_tag.
Mỗi luồng ghi vào bảng của riêng nó, nên lỗi chỉ có thể đến từ kho lưu catalog chứ không phải xung đột
Iceberg trên cùng một bảng.

Chạy: cd spikes && ../.venv/bin/python l12_catalog_lock.py [so_giay] [so_luong_insert]
Kết quả: số lệnh thành công / thất bại theo loại lỗi. Mã thoát 1 nếu có lỗi.
"""

from __future__ import annotations

import collections
import sys
import threading
import time

import trino
from pyiceberg.catalog import load_catalog

SCHEMA = "l12_thu"
DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
N_INSERT = int(sys.argv[2]) if len(sys.argv) > 2 else 4

ok = collections.Counter()
fail = collections.Counter()
samples: dict[str, str] = {}
lock = threading.Lock()


def cur():
    return trino.dbapi.connect(host="localhost", port=8080, user="l12", catalog="iceberg").cursor()


def run(c, sql):
    c.execute(sql)
    try:
        c.fetchall()
    except trino.exceptions.TrinoQueryError:
        pass


def classify(e: Exception) -> str:
    s = str(e)
    for key in ("SQLITE_BUSY", "ICEBERG_COMMIT_ERROR", "500", "CommitFailed", "timeout"):
        if key.lower() in s.lower():
            return key
    return type(e).__name__


def record(kind: str, e: Exception | None):
    with lock:
        if e is None:
            ok[kind] += 1
        else:
            k = f"{kind}:{classify(e)}"
            fail[k] += 1
            samples.setdefault(k, " ".join(str(e).split())[:300])


def worker_insert(i: int, stop: float):
    c = cur()
    n = 0
    while time.time() < stop:
        n += 1
        try:
            run(c, f"INSERT INTO {SCHEMA}.t_insert_{i} VALUES ({n}, 'lo {n}')")
            record("insert", None)
        except Exception as e:  # noqa: BLE001 - đếm mọi loại lỗi
            record("insert", e)


def worker_replace(stop: float):
    c = cur()
    n = 0
    while time.time() < stop:
        n += 1
        try:
            run(c, f"CREATE OR REPLACE TABLE {SCHEMA}.t_replace AS SELECT {n} AS n, 'x' AS s")
            record("replace", None)
        except Exception as e:  # noqa: BLE001
            record("replace", e)


def worker_tag(stop: float):
    cat = load_catalog(
        "rest",
        type="rest",
        uri="http://localhost:8181",
        **{
            "s3.endpoint": "http://localhost:9000",
            "s3.access-key-id": "minioadmin",
            "s3.secret-access-key": "minioadmin",
            "s3.region": "us-east-1",
            "s3.path-style-access": "true",
        },
    )
    while time.time() < stop:
        try:
            tbl = cat.load_table(f"{SCHEMA}.t_tag")
            snap = tbl.metadata.current_snapshot_id
            name = "cg_pin_l12"
            if name in tbl.metadata.refs:
                tbl.manage_snapshots().remove_tag(name).commit()
            else:
                tbl.manage_snapshots().create_tag(snapshot_id=snap, tag_name=name).commit()
            record("tag", None)
        except Exception as e:  # noqa: BLE001
            record("tag", e)


def main() -> int:
    c = cur()
    run(c, f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    for i in range(N_INSERT):
        run(c, f"CREATE TABLE IF NOT EXISTS {SCHEMA}.t_insert_{i} (n BIGINT, s VARCHAR)")
    run(c, f"CREATE TABLE IF NOT EXISTS {SCHEMA}.t_tag (n BIGINT)")
    run(c, f"INSERT INTO {SCHEMA}.t_tag VALUES (1)")

    stop = time.time() + DURATION
    threads = [threading.Thread(target=worker_insert, args=(i, stop)) for i in range(N_INSERT)]
    threads += [threading.Thread(target=worker_replace, args=(stop,))]
    threads += [threading.Thread(target=worker_tag, args=(stop,))]
    t0 = time.time()
    for t in threads:
        t.daemon = True
        t.start()
    # Lần khóa kẹt hẳn trước đây làm lệnh commit chờ mãi: luồng quá hạn 120 giây tính là treo.
    for t in threads:
        t.join(timeout=max(1.0, stop + 120 - time.time()))
    hung = sum(t.is_alive() for t in threads)

    print(f"{DURATION:.0f} giây, {N_INSERT} luồng INSERT + 1 CREATE OR REPLACE + 1 tag, {time.time() - t0:.0f} giây thực")
    print("Thành công:", dict(ok))
    print("Thất bại:", dict(fail) or "không có")
    print(f"Luồng treo (quá 120 giây sau hạn): {hung}")
    for k, v in samples.items():
        print(f"  ví dụ {k}: {v}")

    # Kiểm catalog còn ghi được sau tải (lần khóa kẹt hẳn trước đây làm mọi commit sau đó trả 500).
    try:
        c = cur()
        run(c, f"INSERT INTO {SCHEMA}.t_tag VALUES (2)")
        print("Sau tải: catalog vẫn ghi được")
        after_ok = True
    except Exception as e:  # noqa: BLE001
        print("Sau tải: catalog KHÔNG ghi được:", " ".join(str(e).split())[:200])
        after_ok = False

    for t in [*(f"t_insert_{i}" for i in range(N_INSERT)), "t_replace", "t_tag"]:
        try:
            run(c, f"DROP TABLE IF EXISTS {SCHEMA}.{t}")
        except Exception:  # noqa: BLE001
            pass
    return 1 if (fail or hung or not after_ok) else 0


if __name__ == "__main__":
    sys.exit(main())
