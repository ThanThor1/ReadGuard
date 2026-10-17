"""Ghi vao Postgres NGUON - chi dung cho dung hai thao tac Sua va Bo cua nguoi duyet (muc 11)."""

from __future__ import annotations

import psycopg

from contractgate.pipeline.generator import PgConfig


class SourcePostgres:
    def __init__(self, cfg: PgConfig | None = None) -> None:
        self.cfg = cfg or PgConfig()

    def execute(self, sql: str, params: tuple | list = ()) -> int:
        """Chay MOT cau lenh trong MOT giao dich, tra so dong bi anh huong."""
        with psycopg.connect(self.cfg.dsn(self.cfg.source_db)) as c:
            cur = c.execute(sql, params)
            n = cur.rowcount
            c.commit()
            return n

    # ---- ba thao tac cua nguoi duyet (tra ve cau lenh hien thi + so dong) -------------------
    _COLS = frozenset({"price", "discount", "status", "customer_email"})

    def _check(self, *cols: str) -> None:
        for c in cols:
            if c not in self._COLS:
                raise ValueError(f"Cột không hợp lệ: {c}")

    def scale_down(self, ids: list[int], columns: list[str], k: float) -> tuple[str, int]:
        self._check(*columns)
        sets = ", ".join(f"{c} = {c} / %s" for c in columns)
        n = self.execute(
            f"UPDATE orders SET {sets} WHERE order_id = ANY(%s)", (*([k] * len(columns)), ids)
        )
        shown = ", ".join(f"{c} = {c} / {k:g}" for c in columns)
        return f"UPDATE orders SET {shown} WHERE order_id IN ({_ids(ids)})", n

    def map_value(self, ids: list[int], column: str, old: list[str], new: str) -> tuple[str, int]:
        self._check(column)
        n = self.execute(
            f"UPDATE orders SET {column} = %s WHERE order_id = ANY(%s) AND {column} = ANY(%s)",
            (new, ids, old),
        )
        olds = ", ".join(f"'{o}'" for o in old)
        return (
            f"UPDATE orders SET {column} = '{new}' WHERE order_id IN ({_ids(ids)}) AND {column} IN ({olds})",
            n,
        )

    def delete(self, ids: list[int]) -> tuple[str, int]:
        n = self.execute("DELETE FROM orders WHERE order_id = ANY(%s)", (ids,))
        return f"DELETE FROM orders WHERE order_id IN ({_ids(ids)})", n


def _ids(ids: list[int]) -> str:
    if len(ids) <= 6:
        return ", ".join(map(str, ids))
    return f"{ids[0]}, {ids[1]}, …, {ids[-1]} — {len(ids)} đơn"
