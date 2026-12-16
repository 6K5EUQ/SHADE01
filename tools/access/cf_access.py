"""Cloudflare Access service token for requests to the public web host.

The token is read from ~/.config/shade01/access-token (mode 0600) or from the
environment variables CF_ACCESS_CLIENT_ID / CF_ACCESS_CLIENT_SECRET (they win
over the file, key by key). File format, either of:

    <client id>                       CF_ACCESS_CLIENT_ID=<client id>
    <client secret>                   CF_ACCESS_CLIENT_SECRET=<client secret>

The two headers go only to https://shade01.shade-signals.com (more hosts:
CF_ACCESS_HOSTS=a.example,b.example in the file or the environment) and never
over plain http. No token configured: nothing is added.

    import cf_access
    req = cf_access.apply(urllib.request.Request(url))      # urllib
    headers.update(cf_access.headers(url))                  # http.client, requests

The same rules are implemented in cf_access.js (Node/Electron) and
cf-access.sh (bash/curl) in this directory. Keep the three in step.
"""
import os
import re
import sys
import time
import urllib.parse

ID_HEADER = 'CF-Access-Client-Id'
SECRET_HEADER = 'CF-Access-Client-Secret'
DEFAULT_HOSTS = ('shade01.shade-signals.com',)
KEYS = ('CF_ACCESS_CLIENT_ID', 'CF_ACCESS_CLIENT_SECRET', 'CF_ACCESS_HOSTS')
RECHECK_S = 5.0                              # how often the file is looked at again (a new token needs no restart)
_VALUE = re.compile(r'^[A-Za-z0-9._-]+$')    # what a token looks like; also keeps CR/LF out of the headers
_cache = {'at': None, 'key': None, 'val': (None, None, DEFAULT_HOSTS)}
_warned = set()


def token_path():
    return os.environ.get('CF_ACCESS_TOKEN_FILE') or os.path.join(
        os.path.expanduser('~'), '.config', 'shade01', 'access-token')


def _warn(msg):
    if msg not in _warned:
        _warned.add(msg)
        print('cf_access: ' + msg, file=sys.stderr, flush=True)


def parse(text):
    """Token file text -> {KEY: value}. Bare lines are the id, then the secret."""
    out, bare = {}, []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:].lstrip()
        if '=' in line:
            k, _, v = line.partition('=')
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
                v = v[1:-1]
            if k.strip() in KEYS:
                out[k.strip()] = v
        else:
            bare.append(line)
    for k, v in zip(KEYS[:2], bare):
        out.setdefault(k, v)
    return out


def _read_file(path):
    try:
        st = os.stat(path)
        if st.st_mode & 0o077:
            _warn('%s is readable by others - chmod 600 it' % path)
        with open(path, encoding='utf-8') as fh:
            return parse(fh.read())
    except (OSError, ValueError):
        return {}


def load():
    """(client id, client secret, hosts). id and secret are None when no token is configured."""
    now = time.monotonic()
    path = token_path()
    key = (path,) + tuple(os.environ.get(k) for k in KEYS)
    if _cache['at'] is not None and _cache['key'] == key and now - _cache['at'] < RECHECK_S:
        return _cache['val']
    conf = _read_file(path)
    for k in KEYS:
        if os.environ.get(k):
            conf[k] = os.environ[k]
    cid, secret = conf.get('CF_ACCESS_CLIENT_ID'), conf.get('CF_ACCESS_CLIENT_SECRET')
    if (cid or secret) and not (cid and secret and _VALUE.match(cid) and _VALUE.match(secret)):
        _warn('token is incomplete or has unexpected characters - not used')
        cid = secret = None
    if not (cid and secret):
        cid = secret = None
    hosts = tuple(h.strip().lower() for h in (conf.get('CF_ACCESS_HOSTS') or '').split(',') if h.strip()) or DEFAULT_HOSTS
    _cache.update(at=now, key=key, val=(cid, secret, hosts))
    return _cache['val']


def wanted(url):
    """True if url is https on a host behind Access."""
    try:
        u = urllib.parse.urlsplit(url)
        return u.scheme == 'https' and (u.hostname or '').lower() in load()[2]
    except ValueError:
        return False


def headers(url):
    """The two headers for url, or {} (no token, another host, not https)."""
    cid, secret, _ = load()
    if not cid or not wanted(url):
        return {}
    return {ID_HEADER: cid, SECRET_HEADER: secret}


def apply(req):
    """Add the headers to a urllib.request.Request for the web host. Returns req.
    They are added as unredirected headers: a redirect to another host does not carry them."""
    for k, v in headers(req.full_url).items():
        req.add_unredirected_header(k, v)
    return req
