# Bo nap CDC (pipeline co san): Debezium nhung can Java 17+ trong container.
FROM python:3.12.13-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pydbzengine==3.6.3.0 trino==0.340.0 "psycopg[binary]==3.3.6"
WORKDIR /app
# Chi chep khoi pipeline: no khong phu thuoc gi cua ContractGate.
COPY src/contractgate/__init__.py /app/contractgate/__init__.py
COPY src/contractgate/pipeline /app/contractgate/pipeline
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
CMD ["python", "-m", "contractgate.pipeline.cdc_ingest"]
