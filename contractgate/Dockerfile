# Dich vu ContractGate (SPEC 3.3): api.py + vong kiem nen. Image khong chua cau hinh nao: gan contract,
# reports.yaml va SQL tu ngoai (volume) va tro toi bang CG_CONTRACT, CG_REPORTS (xem README.md).
FROM python:3.12.13-slim-bookworm
WORKDIR /build
# Cai phu thuoc truoc (lop cache rieng), roi moi chep ma nguon.
COPY pyproject.toml /build/pyproject.toml
RUN mkdir -p src/contractgate && touch src/contractgate/__init__.py \
 && pip install --no-cache-dir . \
 && pip uninstall -y contractgate \
 && rm -rf src build
COPY src /build/src
# Cai khong editable: web/ dong goi trong package nen khong phu thuoc thu muc ma nguon.
RUN pip install --no-cache-dir --no-deps . && rm -rf /build
WORKDIR /app
ENV PYTHONUNBUFFERED=1 CG_HOST=0.0.0.0 CG_PORT=8000 \
    CG_CONTRACT=/config/contract.yaml CG_REPORTS=/config/reports.yaml CG_STATE=/app/data/cg_state.sqlite
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=5s --start-period=60s --retries=12 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/state', timeout=4)"
CMD ["python", "-m", "contractgate.run"]
