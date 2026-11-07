FROM apache/superset:6.0.0
USER root
# Image gốc không có driver Trino; gói `trino` có sẵn dialect SQLAlchemy `trino://`.
RUN uv pip install --python /app/.venv/bin/python --no-cache trino==0.340.0
COPY superset_config.py /app/pythonpath/superset_config.py
COPY bootstrap.sh /app/bootstrap.sh
RUN chmod +x /app/bootstrap.sh
USER superset
ENTRYPOINT ["/app/bootstrap.sh"]
