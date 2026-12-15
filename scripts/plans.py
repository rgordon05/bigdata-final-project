"""Run inside the web container using the same SQL as the routes."""
import psycopg2
from app import HOME, SEARCH

with psycopg2.connect('') as conn, conn.cursor() as cur:
    for page, sql in [('Home', HOME), ('Search', SEARCH)]:
        print(page)
        cur.execute('EXPLAIN (ANALYZE, BUFFERS) ' + sql, dict(skip=0, q='baseball'))
        for line in cur:
            print(line[0])
