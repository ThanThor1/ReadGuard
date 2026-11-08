"""Spike 7: Superset kết nối Trino và đọc được bảng Iceberg (qua REST API SQL Lab)."""

import httpx

S = httpx.Client(base_url="http://localhost:8088", timeout=60)
tok = S.post(
    "/api/v1/security/login",
    json={"username": "admin", "password": "admin", "provider": "db", "refresh": True},
).json()["access_token"]
S.headers["Authorization"] = f"Bearer {tok}"
dbs = S.get("/api/v1/database/").json()["result"]
print([(d["id"], d["database_name"], d["backend"]) for d in dbs])
db_id = next(d["id"] for d in dbs if d["database_name"] == "trino_iceberg")
r = S.post(
    "/api/v1/sqllab/execute/",
    json={
        "database_id": db_id,
        "sql": "SELECT order_id, price FROM raw.spike_orders ORDER BY 1",
        "runAsync": False,
        "schema": "raw",
    },
)
print(r.status_code)
data = r.json()["data"]
print(data)
assert len(data) > 0
print("OK: Superset doc duoc bang Iceberg qua Trino")
