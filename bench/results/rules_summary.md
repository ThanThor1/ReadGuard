# Kết quả benchmark

Seed [42, 43, 44], 6138 ca (kịch bản × báo cáo), τ = 0,1%, mọi báo cáo. Nhãn 'phát hiện' = từ bộ phát hiện drift (đo cả hệ thống); nhãn 'chuẩn' = nhãn tiêm đúng (đo riêng bộ luật).

| Nhãn | Phương pháp | Tỉ lệ lọt | Tỉ lệ chặn oan | Chặn oan (cấu trúc) | Vi phạm an toàn | Độ phủ | ms/báo cáo |
|---|---|---|---|---|---|---|---|
| phát hiện | B0 Không có cổng | 100.0% | 0.0% | 0.0% | 1962 |  |  |
| phát hiện | B1 Giữ cả lô (WAP) | 59.1% | 50.7% | 62.2% | 1164 |  |  |
| phát hiện | B2 Loại bản ghi vi phạm | 100.0% | 0.0% | 0.0% | 1962 |  |  |
| phát hiện | B3 Bỏ qua theo DAG | 59.1% | 30.4% | 33.6% | 1164 |  |  |
| phát hiện | B4 Lineage cột | 59.1% | 10.1% | 2.8% | 1164 |  |  |
| phát hiện | B5 Chạy lại, so snapshot trước | 55.0% | 2.1% | 2.8% | 1335 |  |  |
| phát hiện | ContractGate | 59.1% | 8.0% | 0.6% | 1164 | 87.1% | 0.606 |
| chuẩn | B0 Không có cổng | 100.0% | 0.0% | 0.0% | 1962 |  |  |
| chuẩn | B1 Giữ cả lô (WAP) | 0.0% | 88.2% | 100.0% | 0 |  |  |
| chuẩn | B2 Loại bản ghi vi phạm | 100.0% | 0.0% | 0.0% | 1962 |  |  |
| chuẩn | B3 Bỏ qua theo DAG | 0.0% | 57.0% | 56.4% | 0 |  |  |
| chuẩn | B4 Lineage cột | 0.0% | 23.2% | 7.4% | 0 |  |  |
| chuẩn | B5 Chạy lại, so snapshot trước | 55.0% | 2.1% | 2.8% | 1335 |  |  |
| chuẩn | ContractGate | 0.0% | 19.1% | 1.9% | 0 | 87.4% | 0.606 |
