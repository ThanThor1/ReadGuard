# Trang Dieu khien demo va service demo-seed (SPEC 3.3 muc 14.1, 14.2). Context la goc repo: can ca
# contractgate/ (dung nhu thu vien chi doc) va demo/.
FROM python:3.12.13-slim-bookworm
WORKDIR /build
# Cai phu thuoc truoc (lop cache rieng), roi moi chep ma nguon.
COPY contractgate/pyproject.toml contractgate/pyproject.toml
COPY demo/pyproject.toml demo/pyproject.toml
RUN mkdir -p contractgate/src/contractgate demo/src/cgdemo \
 && touch contractgate/src/contractgate/__init__.py demo/src/cgdemo/__init__.py \
 && pip install --no-cache-dir ./contractgate ./demo \
 && pip uninstall -y contractgate contractgate-demo \
 && rm -rf contractgate/src demo/src
COPY contractgate/src contractgate/src
COPY demo/src demo/src
RUN pip install --no-cache-dir --no-deps ./contractgate ./demo && rm -rf /build
WORKDIR /app
ENV PYTHONUNBUFFERED=1 CGDEMO_HOST=0.0.0.0 CGDEMO_PORT=8010
EXPOSE 8010
HEALTHCHECK --interval=5s --timeout=5s --start-period=30s --retries=12 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8010/', timeout=4)"
CMD ["python", "-m", "cgdemo", "app"]
