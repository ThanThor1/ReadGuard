# ContractGate

Dự đoán báo cáo SQL nào bị sai khi dữ liệu nguồn drift ngữ nghĩa, bằng luật theo phép toán trên lineage cấp cột.
Đặc tả: `SPEC.md`. Cú pháp đã xác minh và quyết định kỹ thuật: `NOTES.md`.

## Cài đặt nhanh

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev,cdc]"
docker compose up -d
```
