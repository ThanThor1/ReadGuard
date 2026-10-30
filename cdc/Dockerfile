# Bo nap CDC (thanh phan rieng, SPEC 3.3): Debezium nhung can Java 17+ trong container.
FROM python:3.12.13-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pydbzengine==3.6.3.0 trino==0.340.0 "psycopg[binary]==3.3.6"
WORKDIR /build
COPY pyproject.toml /build/pyproject.toml
COPY src /build/src
RUN pip install --no-cache-dir --no-deps . && rm -rf /build
WORKDIR /app
ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "cdc_ingest"]
