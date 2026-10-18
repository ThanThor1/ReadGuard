# Dich vu ContractGate (SPEC 3.1 muc 14.1): api.py + vong kiem nen, chay trong cung mang Docker voi ha tang.
FROM python:3.12.13-slim-bookworm
WORKDIR /app
# Cai phu thuoc truoc (lop cache rieng), roi moi chep ma nguon.
COPY pyproject.toml /app/pyproject.toml
RUN mkdir -p src/contractgate && touch src/contractgate/__init__.py \
 && pip install --no-cache-dir -e . \
 && rm -rf src
COPY src /app/src
COPY config /app/config
COPY reports /app/reports
COPY web /app/web
# Cai editable: duong dan config/, reports/, web/ tinh tu vi tri ma nguon (/app), khong tu site-packages.
RUN pip install --no-cache-dir --no-deps -e .
ENV PYTHONUNBUFFERED=1 CG_HOST=0.0.0.0 CG_PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=5s --start-period=600s --retries=12 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/state', timeout=4)"
CMD ["python", "-m", "contractgate.run"]
