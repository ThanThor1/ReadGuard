"""Dữ liệu của nghiên cứu trường hợp NYC TLC (M15, SPEC §22): tải, lấy mẫu, chia lô.

Nguồn: hồ sơ chuyến đi Yellow Taxi do NYC Taxi & Limousine Commission công bố, mỗi tháng một file Parquet
(`URL`). Dùng 9 tháng 07/2024–03/2025. Dữ liệu là dữ liệu thật; không chèn lỗi nào.

Lấy mẫu hệ thống: giữ dòng thứ 0, k, 2k, … của mỗi file (`file_row_number % k = 0`), nên tỉ lệ giữa các nhóm giữ
nguyên và kết quả lặp lại được. Chỉ giữ chuyến có giờ đón nằm trong đúng tháng của file (mỗi file có vài chục dòng
ghi sai ngày). Dữ liệu gốc không có khóa, nên `trip_id` = năm-tháng × 10^7 + số thứ tự dòng trong file.

Chia lô: lô 0 là cả tháng 07/2024 (mốc "bình thường"); từ 01/08/2024 mỗi 7 ngày một lô (lô 35 chỉ có 5 ngày cuối
tháng 03/2025). Mỗi chuyến là một sự kiện chèn, không có cập nhật.
"""

from __future__ import annotations

import time
import urllib.request
from pathlib import Path

import duckdb
import pyarrow as pa

TLC_DIR = Path(__file__).resolve().parent
URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_{}.parquet"
MONTHS = [
    "2024-07",
    "2024-08",
    "2024-09",
    "2024-10",
    "2024-11",
    "2024-12",
    "2025-01",
    "2025-02",
    "2025-03",
]
FIRST_WEEK = "2024-08-01"  # ngày đầu của lô 1
LAST_BATCH = 35
STUDY_EVERY = 20  # mẫu của nghiên cứu: 1/20 (khoảng 1,5 triệu chuyến)
SMALL_EVERY = 400  # mẫu nhỏ đi kèm repo cho test: 1/400
CACHE = TLC_DIR / "cache"  # không vào git (.gitignore: cache/)
STUDY_SAMPLE = CACHE / f"yellow_1_{STUDY_EVERY}.parquet"
SMALL_SAMPLE = TLC_DIR / "mau" / f"yellow_1_{SMALL_EVERY}.parquet"
# Cột giữ lại, đúng tên và kiểu của nguồn (cột có mặt ở cả 9 tháng).
COLUMNS = [
    ("VendorID", "BIGINT"),
    ("tpep_pickup_datetime", "TIMESTAMP"),
    ("passenger_count", "BIGINT"),
    ("trip_distance", "DOUBLE"),
    ("RatecodeID", "BIGINT"),
    ("PULocationID", "BIGINT"),
    ("payment_type", "BIGINT"),
    ("fare_amount", "DOUBLE"),
    ("tip_amount", "DOUBLE"),
    ("total_amount", "DOUBLE"),
]


def fetch(raw_dir: Path, log=print) -> None:
    """Tải các file tháng còn thiếu vào `raw_dir` (khoảng 520 MB), lần lượt từng file, nghỉ giữa hai file."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    for mo in MONTHS:
        dst = raw_dir / f"yellow_tripdata_{mo}.parquet"
        if dst.exists() and dst.stat().st_size > 0:
            continue
        log(f"Tải {URL.format(mo)}")
        tmp = dst.with_suffix(".part")
        req = urllib.request.Request(URL.format(mo), headers={"User-Agent": "contractgate-tlc"})
        with urllib.request.urlopen(req, timeout=600) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.rename(dst)
        time.sleep(5)


def build_sample(raw_dir: Path, out: Path, every: int) -> int:
    """Lấy mẫu hệ thống 1/`every` từ các file tháng trong `raw_dir`, ghi một file Parquet; trả số dòng."""
    con = duckdb.connect()
    cols = ", ".join(f"CAST({c} AS {t}) AS {c}" for c, t in COLUMNS)
    parts = []
    for mo in MONTHS:
        f = raw_dir / f"yellow_tripdata_{mo}.parquet"
        ym = int(mo.replace("-", ""))
        parts.append(
            f"SELECT CAST({ym} AS BIGINT) * 10000000 + file_row_number AS trip_id, {cols} "
            f"FROM read_parquet('{f}', file_row_number = true) "
            f"WHERE file_row_number % {every} = 0 "
            f"AND strftime(tpep_pickup_datetime, '%Y-%m') = '{mo}'"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    con.execute(
        f"COPY ({' UNION ALL '.join(parts)} ORDER BY trip_id) TO '{out}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    n = con.execute(f"SELECT COUNT(*) FROM '{out}'").fetchall()[0][0]
    con.close()
    return int(n)


def batch_expr(col: str = "tpep_pickup_datetime") -> str:
    """Biểu thức SQL: số lô của một chuyến theo giờ đón (lô 0 = trước `FIRST_WEEK`, rồi mỗi 7 ngày một lô)."""
    return (
        f"CASE WHEN {col} < DATE '{FIRST_WEEK}' THEN 0 "
        f"ELSE 1 + CAST(floor(date_diff('day', DATE '{FIRST_WEEK}', CAST({col} AS DATE)) / 7) AS INTEGER) END"
    )


def batch_start(B: int) -> str:
    """Ngày đầu của lô B (lô 0: 2024-07-01), dạng YYYY-MM-DD."""
    if B == 0:
        return "2024-07-01"
    con = duckdb.connect()
    d = con.execute(f"SELECT DATE '{FIRST_WEEK}' + INTERVAL ({7 * (B - 1)}) DAY").fetchall()[0][0]
    con.close()
    return str(d)[:10]


def load_events(con, sample: Path, log_table: str, columns: list[str]) -> dict[int, pa.Table]:
    """Nạp mẫu vào bảng nhật ký `log_table` (mỗi chuyến một sự kiện chèn, `_lsn` theo giờ đón) và trả sự kiện
    từng lô. `columns`: cột của bảng nguồn theo cấu hình, đúng thứ tự."""
    cols = ", ".join(columns)
    con.execute(
        f"INSERT INTO {log_table} SELECT {cols}, {batch_expr()} AS _batch_id, "
        "row_number() OVER (ORDER BY tpep_pickup_datetime, trip_id) AS _lsn, 'c' AS _op "
        f"FROM read_parquet('{sample}')"
    )
    last = con.execute(f"SELECT max(_batch_id) FROM {log_table}").fetchall()[0][0]
    return {
        b: con.sql(
            f"SELECT * FROM {log_table} WHERE _batch_id = {b} ORDER BY _lsn"
        ).to_arrow_table()
        for b in range(1, int(last) + 1)
    }


COUNTS_CSV = TLC_DIR / "mau" / "dem_theo_thang.csv"


def monthly_counts(raw_dir: Path, out: Path = COUNTS_CSV) -> None:
    """Bảng đếm theo tháng trên **toàn bộ** dữ liệu gốc (không lấy mẫu), ghi CSV đi kèm repo: bằng chứng rằng các
    thay đổi trong nghiên cứu có thật trong dữ liệu (SPEC §22.1). Cột: tháng, số chuyến, số chuyến theo mã hãng
    1, 2, 6, 7, số chuyến RatecodeID trống, số chuyến payment_type = 0, ngày đầu có mã hãng 6 và 7 trong tháng."""
    con = duckdb.connect()
    rows = []
    for mo in MONTHS:
        f = raw_dir / f"yellow_tripdata_{mo}.parquet"
        rows.append(
            con.execute(
                f"SELECT '{mo}', COUNT(*), "
                + ", ".join(f"COUNT(*) FILTER (WHERE VendorID = {v})" for v in (1, 2, 6, 7))
                + ", COUNT(*) FILTER (WHERE RatecodeID IS NULL), "
                "COUNT(*) FILTER (WHERE payment_type = 0), "
                "CAST(MIN(tpep_pickup_datetime) FILTER (WHERE VendorID = 6) AS DATE), "
                "CAST(MIN(tpep_pickup_datetime) FILTER (WHERE VendorID = 7) AS DATE) "
                f"FROM read_parquet('{f}') WHERE strftime(tpep_pickup_datetime, '%Y-%m') = '{mo}'"
            ).fetchall()[0]
        )
    con.close()
    head = "thang,so_chuyen,hang_1,hang_2,hang_6,hang_7,ratecode_trong,payment_0,ngay_dau_hang_6,ngay_dau_hang_7"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(head + "\n")
        for r in rows:
            f.write(",".join("" if x is None else str(x) for x in r) + "\n")
