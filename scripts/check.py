"""Exercise the public interface with a real cookie jar and HTML forms."""
import http.cookiejar
import re
import secrets
import sys
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor

base = sys.argv[1]
client = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))


def visit(path, data=None):
    payload = None
    if data is not None:
        page = visit('/' if path == '/logout' else path)
        token = re.search('name="csrf" value="([^"]+)"', page)[1]
        payload = urlencode(dict(data, csrf=token)).encode()
    with client.open(base + path, payload, timeout=90) as response:
        return response.read().decode()


home = visit('/')
assert home.count('<article>') == 20 and 'Next →' in home
assert 'Previous' in visit('/?page=2')
assert 'Log in' in home and 'New message' not in home
assert 'type="password"' in visit('/create_message')
visit('/search')
visit('/search?query=test')
visit('/search?query=hello%20world')
results = visit('/search?query=baseball')
assert results.count('<article>') == 20 and '<mark>' in results
assert 'Next →' in results and 'Previous' in visit('/search?query=baseball&page=2')
assert '>baseball</a>' in visit('/search?query=basebal')
print('PASS feed, pagination, search, highlighting and spelling')
name = 'check_' + secrets.token_hex(7)
pw = secrets.token_hex(20)
login = dict(username=name, password=pw)
signup = dict(login, confirm=pw)
assert 'do not match' in visit('/create_account', dict(login, confirm='different'))
assert 'Log in' in visit('/create_account', signup)
assert 'already taken' in visit('/create_account', signup)
assert 'Incorrect' in visit('/login', dict(login, password='wrong'))
page = visit('/login', login)
assert 'New message' in page and 'Create account' not in page
body = "Today's baseball update <practice> " + name
page = visit('/create_message', dict(text=body))
assert name in page and '&lt;practice&gt;' in page
assert name in visit('/search?query=' + name)
assert 'Log in' in visit('/logout', {})
assert 'New message' not in visit('/')
print('PASS registration, login, posting, escaping, logout. Test user:', name)
