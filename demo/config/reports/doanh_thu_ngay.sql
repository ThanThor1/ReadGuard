SELECT CAST(created_at AS DATE) AS ngay, SUM(price) AS doanh_thu FROM orders GROUP BY 1 ORDER BY 1
