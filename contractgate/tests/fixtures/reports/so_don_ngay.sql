SELECT CAST(created_at AS DATE) AS ngay, COUNT(*) AS so_don FROM orders GROUP BY 1 ORDER BY 1
