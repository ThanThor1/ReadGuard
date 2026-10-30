# REST catalog fixture + driver JDBC Postgres (image goc chi co driver SQLite). Xem NOTES.md, L12.
FROM apache/iceberg-rest-fixture:1.10.1
ADD --chown=iceberg:iceberg \
    --checksum=sha256:188976721ead8e8627eb6d8389d500dccc0c9bebd885268a3047180274a6031e \
    https://repo1.maven.org/maven2/org/postgresql/postgresql/42.7.4/postgresql-42.7.4.jar \
    /usr/lib/iceberg-rest/postgresql.jar
# `java -jar` bo qua -cp, nen goi thang lop main voi classpath co ca hai jar.
CMD ["java", "-cp", "iceberg-rest-adapter.jar:postgresql.jar", "org.apache.iceberg.rest.RESTCatalogServer"]
