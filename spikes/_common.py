"""Ham dung chung cho cac spike giai doan 0."""

import trino


def trino_cur(catalog: str = "iceberg"):
    conn = trino.dbapi.connect(host="localhost", port=8080, user="spike", catalog=catalog)
    return conn.cursor()


def q(cur, sql: str):
    print(">>", " ".join(sql.split())[:160])
    cur.execute(sql)
    try:
        rows = cur.fetchall()
    except trino.exceptions.TrinoQueryError:  # cau lenh khong tra dong
        rows = []
    return rows
