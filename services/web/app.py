import os
import re
import secrets
from urllib.parse import urlencode

import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, g, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config.update(SECRET_KEY=os.environ['SECRET_KEY'], SESSION_COOKIE_SAMESITE='Lax',
                  MAX_CONTENT_LENGTH=1024 * 1024)


def db():
    if 'conn' not in g:
        g.conn = psycopg2.connect('', cursor_factory=RealDictCursor, connect_timeout=5)
    return g.conn


@app.teardown_appcontext
def close_db(error):
    if 'conn' in g:
        g.conn.close()


@app.before_request
def protect_forms():
    if request.method == 'POST' and (
        not session.get('csrf') or request.form.get('csrf') != session['csrf']
    ):
        return 'Please refresh the page and submit again.', 400
    if 'csrf' not in session:
        session['csrf'] = secrets.token_hex(24)


@app.route('/create_account', methods=['GET', 'POST'])
@app.route('/login', methods=['GET', 'POST'])
def account():
    signup = request.path == '/create_account'
    error = ''
    if request.method == 'POST':
        name = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not name or len(name) > 80 or not password or '\x00' in name:
            error = 'Enter a username of 1–80 characters and a password.'
        elif signup and password != request.form.get('confirm'):
            error = 'Passwords do not match.'
        elif signup:
            hashed = generate_password_hash(password)
            with db() as conn, conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO users(username) VALUES (%s)
                    ON CONFLICT (username) DO NOTHING RETURNING id_users
                """, (name,))
                user = cur.fetchone()
                if user:
                    cur.execute("INSERT INTO credentials VALUES (%s, %s)",
                                (user['id_users'], hashed))
                    return redirect('/login')
                error = 'Username already taken.'
        else:
            with db() as conn, conn.cursor() as cur:
                cur.execute("""
                    SELECT id_users, password_hash FROM users
                    JOIN credentials USING (id_users) WHERE username = %s
                """, (name,))
                user = cur.fetchone()
            if user and check_password_hash(user['password_hash'], password):
                session.clear()
                session.update(uid=user['id_users'], name=name)
                return redirect('/')
            error = 'Incorrect username or password.'
    return render_template('form.html', signup=signup, error=error)


@app.post('/logout')
def logout():
    session.clear()
    return redirect('/')


@app.route('/create_message', methods=['GET', 'POST'])
def compose():
    if 'uid' not in session:
        return redirect('/login')
    error = ''
    if request.method == 'POST':
        body = request.form.get('text', '')
        if body.strip() and '\x00' not in body:
            with db() as conn, conn.cursor() as cur:
                cur.execute("INSERT INTO tweets(id_users, text) VALUES (%s, %s)",
                            (session['uid'], body))
                cur.execute("""
                    INSERT INTO words(word)
                    SELECT DISTINCT w FROM unnest(tsvector_to_array(
                        to_tsvector('simple', %s))) AS terms(w)
                    WHERE w ~ '^[[:alpha:]]{3,48}$'
                    ORDER BY w ON CONFLICT DO NOTHING
                """, (body,))
            return redirect('/')
        error = 'Write a message first.'
    return render_template('form.html', compose=True, error=error)


HOME = """
    SELECT username, recent.created_at, text FROM (
        SELECT id_users, created_at, text, id_tweets FROM tweets
        ORDER BY created_at DESC, id_tweets DESC LIMIT 21 OFFSET %(skip)s
    ) recent JOIN users USING (id_users)
    ORDER BY recent.created_at DESC, id_tweets DESC
"""

SEARCH = """
    WITH hits AS MATERIALIZED (
        SELECT id_users, id_tweets, created_at, text,
               to_tsvector('english', text) <=> plainto_tsquery('english', %(q)s) AS distance
        FROM tweets
        WHERE to_tsvector('english', text) @@ plainto_tsquery('english', %(q)s)
        ORDER BY distance, id_tweets DESC LIMIT 21 OFFSET %(skip)s
    )
    SELECT username, hits.created_at,
           ts_headline('english', text, plainto_tsquery('english', %(q)s),
                       'StartSel=__B__, StopSel=__E__, HighlightAll=true') AS text
    FROM hits JOIN users USING (id_users)
    ORDER BY distance, id_tweets DESC
"""


def suggest(cur, q):
    # Compare close spellings, even if the query itself occurs in tweets.
    for match in re.finditer(r"[^\W\d_]{3,48}", q):
        term = match.group().lower()
        cur.execute("""
            WITH candidates AS MATERIALIZED (
                SELECT word, ndoc, similarity(word, %(term)s) AS score
                FROM words
                WHERE word %% %(term)s AND word <> %(term)s
                  AND abs(length(word) - length(%(term)s)) <= 2
                ORDER BY word <-> %(term)s LIMIT 40
            )
            SELECT word FROM candidates
            WHERE score >= 0.35
              AND ndoc >= 2
              AND ndoc >= 10 * COALESCE(
                  (SELECT ndoc FROM words WHERE word = %(term)s), 0)
            ORDER BY score * ln(1 + ndoc) DESC, word LIMIT 1
        """, {'term': term})
        row = cur.fetchone()
        if row:
            return q[:match.start()] + row['word'] + q[match.end():]


@app.get('/')
@app.get('/search')
def feed():
    search = request.path == '/search'
    q = request.args.get('query', '').replace('\x00', '').strip()[:200] if search else ''
    page = max(1, min(request.args.get('page', 1, type=int), 100000000))
    rows, hint = [], None
    if q or not search:
        with db() as conn, conn.cursor() as cur:
            cur.execute(SEARCH if search else HOME, {'q': q, 'skip': (page - 1) * 20})
            rows = cur.fetchall()
            if search:
                hint = suggest(cur, q)

    def link(number):
        return (
            '/search?' + urlencode({'query': q, 'page': number}) if search
            else '/?page=' + str(number))

    return render_template('feed.html', search=search, q=q, rows=rows[:20], hint=hint,
                           prev=link(page - 1) if page > 1 else None,
                           more=link(page + 1) if len(rows) > 20 else None)
