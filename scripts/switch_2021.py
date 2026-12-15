"""Run with python3 on lambda. Import a real 2021 sample without touching the source."""
import datetime
import email.utils
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path.home() / 'bigdata-final-project'
SOURCE = 'twitter_postgres_indexes-pg_denormalized-1'
PSQL = ['docker', 'compose', '-f', 'docker-compose.prod.yml', 'exec', '-T',
        'db', 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'twitter']
N = 1_000_000


def query(sql):
    return subprocess.check_output(PSQL + ['-Atq', '-c', sql], text=True).strip()


def records():
    # These are the original course files used by twitter_postgres_indexes.
    files = sorted(Path('/data/tweets').glob('geoTwitter21-01-*.zip'))
    for path in files:
        print('Reading', path, flush=True)
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.endswith('/') or name.startswith('__MACOSX'):
                    continue
                with z.open(name) as stream:
                    for raw in stream:
                        try:
                            tweet = json.loads(raw)
                            if not isinstance(tweet, dict):
                                continue
                            u = tweet.get('user') or {}
                            yield (tweet.get('id_str') or tweet.get('id'),
                                   u.get('id_str') or u.get('id'), u.get('screen_name'),
                                   u.get('created_at'), tweet.get('created_at'),
                                   (tweet.get('extended_tweet') or {}).get('full_text')
                                   or tweet.get('full_text') or tweet.get('text'),
                                   u.get('protected'))
                        except (ValueError, AttributeError):
                            continue
    if files:
        return
    print('Reading the existing homework tweets_jsonb database, read only.', flush=True)
    sql = """SELECT json_build_array(data->>'id', data#>>'{user,id}',
             data#>>'{user,screen_name}', data#>>'{user,created_at}', data->>'created_at',
             coalesce(data#>>'{extended_tweet,full_text}',data->>'full_text',data->>'text'),
             data#>'{user,protected}') FROM tweets_jsonb;"""
    cmd = ['docker', 'exec', '-i', SOURCE, 'psql', '-XqAt', '-v', 'ON_ERROR_STOP=1',
           '-v', 'FETCH_COUNT=2000', '-U', 'postgres', '-d', 'postgres']
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(('BEGIN READ ONLY;\n' + sql + '\nCOMMIT;\n').encode())
            proc.stdin.close()
            for line in proc.stdout:
                yield json.loads(line)
            if proc.wait():
                raise RuntimeError('Could not read homework database.')
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.terminate()


def stamp(value):
    try:
        dt = email.utils.parsedate_to_datetime(value)
    except (ValueError, TypeError):
        dt = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('Missing timezone')
    return dt.astimezone(datetime.timezone.utc)


def escape(s):
    return str(s).replace('\\', '\\\\').replace('\t', '\\t').replace('\r', '\\r').replace('\n', '\\n')


def stream_data(out, source, n):
    authors = set()
    rows = 0
    for tid, uid, handle, joined, posted, body, protected in source:
        if (protected or not handle or not joined or not posted or not isinstance(body, str)
                or not body.strip() or not tid or not uid):
            continue
        try:
            tid, uid = int(tid), int(uid)
            if not (0 < tid < 2**63 and 0 < uid < 2**63):
                continue
            when = stamp(posted)
            if when.year != 2021:
                continue
            data = (-tid, -uid, str(handle), stamp(joined).isoformat(), when.isoformat(), body)
            line = ('\t'.join(map(escape, data)) + '\n').encode()
            if b'\0' in line:
                continue
        except (ValueError, TypeError, OverflowError, AttributeError):
            continue
        out.write(line)
        authors.add(uid)
        rows += 1
        if rows % 100000 == 0:
            print(f'{rows:,} tweets read, {len(authors):,} distinct authors', flush=True)
        if len(authors) >= n:
            print(f'Sample ready: {rows:,} records, {len(authors):,} authors.', flush=True)
            return
    raise RuntimeError(f'Only {len(authors):,} eligible authors. No switch made.')


def migrate(source, n):
    schema = (ROOT / 'services/postgres/schema.sql').read_text()
    if 'CREATE INDEX IF NOT EXISTS tweets_created_at_idx' not in schema:
        raise RuntimeError('Unexpected schema file. Check the project version.')
    tables, indexes = schema.split('CREATE INDEX IF NOT EXISTS tweets_created_at_idx', 1)
    # Create tables in an isolated schema. Build expensive indexes after loading.
    before = """
BEGIN;
SELECT pg_advisory_xact_lock(1134001);
CREATE SCHEMA incoming_2021;
SET LOCAL search_path = incoming_2021, public;
CREATE TEMP TABLE incoming(tid bigint, uid bigint, handle text, joined timestamptz,
                           posted timestamptz, body text) ON COMMIT DROP;
COPY incoming FROM STDIN;
"""
    after = r"""
\.
\echo Preparing the 2021 tables. Your old feed is still live.
""" + tables + r"""
INSERT INTO users(id_users, username, created_at)
WITH authors AS (
    SELECT DISTINCT ON(uid) uid, handle, joined FROM incoming ORDER BY uid, posted DESC, tid
)
SELECT uid, CASE WHEN count(*) OVER (PARTITION BY handle) > 1
                  OR EXISTS (SELECT FROM public.users u WHERE u.username=handle AND u.id_users>0)
                 THEN handle || '~' || (-uid)::text ELSE handle END, joined
FROM authors;
INSERT INTO tweets(id_tweets,id_users,created_at,text)
SELECT DISTINCT ON(tid) tid,uid,posted,body FROM incoming ORDER BY tid,posted DESC;
\echo Building RUM and B-tree indexes. This may take several minutes.
CREATE INDEX IF NOT EXISTS tweets_created_at_idx""" + indexes + r"""
\echo Building the spelling dictionary.
INSERT INTO words(word, ndoc)
SELECT word, ndoc FROM ts_stat($$SELECT to_tsvector('simple',text) FROM incoming_2021.tweets$$)
WHERE word ~ '^[[:alpha:]]{3,48}$' AND ndoc >= 2;
ANALYZE users;
ANALYZE tweets;
ANALYZE words;
SELECT count(*) AS real_users FROM users;
SELECT count(*) AS real_tweets,min(created_at),max(created_at) FROM tweets;
SELECT count(*) AS spelling_words FROM words;
DO $$
BEGIN
 IF (SELECT count(*) FROM users) < MINROWS OR (SELECT count(*) FROM tweets) < MINROWS
    OR EXISTS (SELECT FROM tweets WHERE created_at < '2021-01-01 00:00+00'
                                   OR created_at >= '2022-01-01 00:00+00')
    OR NOT EXISTS (SELECT FROM words) THEN
    RAISE EXCEPTION 'Import validation failed';
 END IF;
END $$;
SELECT count(*) AS baseball_hits FROM (
 SELECT id_tweets FROM tweets WHERE to_tsvector('english', text) @@ plainto_tsquery('english','baseball')
 ORDER BY to_tsvector('english', text) <=> plainto_tsquery('english','baseball') LIMIT 21
) hits;
SELECT word FROM words WHERE word % 'basebal' ORDER BY word <-> 'basebal' LIMIT 1;
\echo Copying local accounts and messages and switching tables.
CREATE SCHEMA before_2021;
REVOKE ALL ON SCHEMA before_2021 FROM PUBLIC;
SET LOCAL lock_timeout = '8s';
LOCK TABLE public.users, public.tweets, public.credentials, public.words IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
 IF EXISTS (SELECT FROM public.users WHERE id_users <= 0 AND username <> 'user_' || (-id_users)::text)
 OR EXISTS (SELECT FROM public.tweets WHERE id_tweets <= 0 AND id_users > 0) THEN
   RAISE EXCEPTION 'Unexpected non-seed IDs. No tables switched.';
 END IF;
END $$;
INSERT INTO users SELECT * FROM public.users WHERE id_users > 0;
INSERT INTO credentials SELECT * FROM public.credentials;
INSERT INTO tweets SELECT * FROM public.tweets WHERE id_tweets > 0;
INSERT INTO words SELECT word FROM ts_stat($$SELECT to_tsvector('simple',text)
 FROM public.tweets WHERE id_tweets > 0$$) WHERE word ~ '^[[:alpha:]]{3,48}$'
 ON CONFLICT DO NOTHING;
SELECT setval(pg_get_serial_sequence('incoming_2021.users','id_users'),
  coalesce((SELECT max(id_users) FROM users WHERE id_users>0),0)+1,false);
SELECT setval(pg_get_serial_sequence('incoming_2021.tweets','id_tweets'),
  coalesce((SELECT max(id_tweets) FROM tweets WHERE id_tweets>0),0)+1,false);
GRANT SELECT, INSERT ON users, credentials, tweets, words TO chatter_web;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA incoming_2021 TO chatter_web;
"""
    for tab in ['users', 'credentials', 'tweets', 'words']:
        after += f'ALTER TABLE public.{tab} SET SCHEMA before_2021;\n'
    for tab in ['users', 'credentials', 'tweets', 'words']:
        after += f'ALTER TABLE incoming_2021.{tab} SET SCHEMA public;\n'
    after += r"""
DROP SCHEMA incoming_2021;
SET LOCAL search_path = public;
SET LOCAL ROLE chatter_web;
SELECT count(*) FROM (SELECT username FROM users JOIN tweets USING(id_users)
 ORDER BY tweets.created_at DESC,id_tweets DESC LIMIT 20) page;
SELECT has_sequence_privilege(pg_get_serial_sequence('public.users','id_users'),'USAGE')
 AND has_sequence_privilege(pg_get_serial_sequence('public.tweets','id_tweets'),'USAGE') AS can_post
\gset
\if :can_post
COMMIT;
\else
ROLLBACK;
\quit
\endif
"""
    with subprocess.Popen(PSQL, stdin=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(before.encode())
            stream_data(proc.stdin, source, n)
            proc.stdin.write(after.lstrip().replace('MINROWS', str(n)).encode())
        finally:
            source.close()
            proc.stdin.close()
        if proc.wait():
            raise RuntimeError('Import stopped. Check the SQL output above.')


def update_project():
    # The existing setup still supports a synthetic fallback on empty CI machines.
    loader = ROOT / 'scripts/load_data.sql'
    marker = '-- Skip synthetic seeding after a successful real-data import.'
    old = loader.read_text()
    target = ROOT / 'scripts/switch_2021.py'
    readme = ROOT / 'README.md'
    title = '## Real 2021 course data'
    changes = {}
    if marker not in old:
        changes[loader] = marker + r"""
SELECT to_regnamespace('before_2021') IS NOT NULL AS real_data \gset
\if :real_data
\echo Keeping the imported 2021 dataset.
\else
""" + old + '\n\\endif\n'
    if title not in readme.read_text():
        changes[readme] = readme.read_text().replace(
            'The script seeds negative IDs only if counts are short.',
            'The synthetic fallback seeds negative IDs only if counts are short and no archive has been imported.'
        ) + '\n' + title + """

After the initial setup on lambda, run `python3 scripts/switch_2021.py` from the project root.
The importer reads the January 2021 geoTwitter course ZIP files, falling back to the
read-only tweets_jsonb homework database when no ZIP files exist. It stops at one
million distinct eligible authors, retaining their messages encountered up to that point.
This is a sample in input order. It is not a random sample or the complete archive.
The source data stays on lambda. Original tweet and author IDs are negated to keep
positive IDs available for local posts and logins. Repeated handles receive a suffix
when needed. Only manually registered accounts have passwords.
The old tables stay in the restricted before_2021 schema. Rerunning the migration
checks the result without switching twice. The development and production stacks
use the same data directory. CI uses synthetic data on its own machine.
"""
    if not target.exists() or target.read_bytes() != Path(__file__).read_bytes():
        changes[target] = Path(__file__).read_text()
    if changes:
        backup = Path(tempfile.mkdtemp(prefix='pre-import-files-', dir=Path.home()))
        print('Backup of modified repository files:', backup)
        for path, contents in changes.items():
            if path.exists():
                shutil.copy2(path, backup / path.name)
            path.write_text(contents)


def main():
    os.chdir(ROOT)
    lock = (Path.home() / '.chatter-install.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    sql = "SELECT to_regnamespace('before_2021') IS NOT NULL"
    if query(sql) != 't':
        print('Reading eligible tweets in source order. Keeping the website online.', flush=True)
        migrate(records(), N)
    if query(sql) != 't':
        raise RuntimeError('Switch did not commit. Original feed remains active.')
    update_project()
    counts = query("""SELECT (SELECT count(*) FROM users WHERE id_users<0),
           count(*) FILTER (WHERE id_tweets<0 AND created_at >= '2021-01-01 00:00+00'
                           AND created_at < '2022-01-01 00:00+00'),
           count(*) FILTER (WHERE id_tweets>0) FROM tweets""")
    print('Imported authors | 2021 tweets | local posts:', counts, flush=True)
    if min(map(int, counts.split('|')[:2])) < N:
        raise RuntimeError('Check counts above before demo.')
    print('Database switched. Checking HTTP on lambda port 1134.', flush=True)
    for route in ['/', '/?page=2', '/login', '/search?query=baseball', '/search?query=basebal']:
        with urllib.request.urlopen('http://127.0.0.1:1134' + route, timeout=90) as r:
            body = r.read().decode()
            print(route, r.status, body.count('<article>'), 'messages')
            if route in ('/', '/?page=2') and (body.count('<article>') != 20 or '2021' not in body):
                raise RuntimeError('Check feed manually. Database import has already committed.')
            if route.endswith('=baseball') and '<mark>' not in body:
                print('Check baseball results and highlights manually.')
            if route.endswith('=basebal') and 'Did you mean' not in body:
                print('Check spelling manually. A misspelling may itself occur in real tweets.')
    print('DONE: real 2021 sample on port 1134. Previous tables saved in before_2021.')


if __name__ == '__main__':
    main()
