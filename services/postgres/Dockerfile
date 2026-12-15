FROM postgres:18-trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-18-rum \
    && rm -rf /var/lib/apt/lists/*

COPY schema.sql /docker-entrypoint-initdb.d/01-schema.sql
