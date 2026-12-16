"""cf_access — the token file, the host limit, and that Python, bash and Node agree."""
import os
import shutil
import stat
import subprocess
import sys
import urllib.request

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cf_access as A  # noqa: E402

WEB = 'https://shade01.shade-signals.com'
NODE = shutil.which('node') or shutil.which('node20')
ENV_KEYS = ('CF_ACCESS_CLIENT_ID', 'CF_ACCESS_CLIENT_SECRET', 'CF_ACCESS_HOSTS', 'CF_ACCESS_TOKEN_FILE')


@pytest.fixture
def tok(tmp_path, monkeypatch):
    """Writes a token file and points every implementation at it."""
    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    f = tmp_path / 'access-token'
    monkeypatch.setenv('CF_ACCESS_TOKEN_FILE', str(f))
    monkeypatch.setitem(A._cache, 'at', None)

    def put(text, mode=0o600):
        f.write_text(text)
        f.chmod(mode)
        A._cache['at'] = None
        return f
    return put


def test_no_token_changes_nothing(tok):
    assert A.headers(WEB + '/api/logs') == {}
    req = A.apply(urllib.request.Request(WEB + '/api/logs', headers={'User-Agent': 'x'}))
    assert req.header_items() == [('User-agent', 'x')]


@pytest.mark.parametrize('text', [
    'abc123.access\ndeadbeef\n',
    '# comment\n\n  abc123.access  \r\n deadbeef',
    'CF_ACCESS_CLIENT_ID=abc123.access\nCF_ACCESS_CLIENT_SECRET=deadbeef\n',
    'export CF_ACCESS_CLIENT_SECRET="deadbeef"\nexport CF_ACCESS_CLIENT_ID=\'abc123.access\'\n',
    'CF_ACCESS_CLIENT_SECRET = deadbeef\nabc123.access\n',
])
def test_file_formats(tok, text):
    tok(text)
    assert A.headers(WEB + '/api/logs?all=1') == {'CF-Access-Client-Id': 'abc123.access', 'CF-Access-Client-Secret': 'deadbeef'}


@pytest.mark.parametrize('url', [
    'http://127.0.0.1:4400/api/state',            # local tracker
    'http://100.113.82.108:4500/api/lte',         # Pi5 backend
    'https://api.vworld.kr/x',                    # map tiles
    'http://shade01.shade-signals.com/api/logs',  # never over plain http
    'https://shade01.shade-signals.com.evil.example/api/logs',
    'https://evil.example/?u=https://shade01.shade-signals.com/',
    'https://shade01.shade-signals.com@evil.example/',
    'https://drone01.shade-signals.com/',
])
def test_other_hosts_get_nothing(tok, url):
    tok('abc123.access\ndeadbeef\n')
    assert A.headers(url) == {}
    assert A.apply(urllib.request.Request(url)).header_items() == []


def test_web_host_variants(tok):
    tok('abc123.access\ndeadbeef\n')
    for url in (WEB, WEB + ':443/api/health', 'https://SHADE01.shade-signals.com/api/health'):
        assert len(A.headers(url)) == 2


def test_headers_are_not_carried_over_a_redirect(tok):
    tok('abc123.access\ndeadbeef\n')
    req = A.apply(urllib.request.Request(WEB + '/api/logs', headers={'User-Agent': 'x'}))
    assert req.get_header('Cf-access-client-secret') == 'deadbeef'
    assert 'Cf-access-client-secret' not in req.headers          # urllib copies only req.headers to the next hop
    assert 'Cf-access-client-secret' in req.unredirected_hdrs


def test_env_wins_and_extra_hosts(tok, monkeypatch):
    tok('abc123.access\ndeadbeef\n')
    monkeypatch.setenv('CF_ACCESS_CLIENT_SECRET', 'fromenv')
    monkeypatch.setenv('CF_ACCESS_HOSTS', 'a.example, B.example')
    assert A.headers('https://b.example/x')['CF-Access-Client-Secret'] == 'fromenv'
    assert A.headers(WEB + '/') == {}


@pytest.mark.parametrize('text', ['abc123.access\n', 'abc 123\ndead beef\n', 'CF_ACCESS_CLIENT_ID=a\n', 'OTHER=1\n'])
def test_incomplete_or_odd_token_is_not_used(tok, text):
    tok(text)
    assert A.headers(WEB + '/') == {}


def test_new_token_is_picked_up_without_restart(tok, monkeypatch):
    assert A.headers(WEB + '/') == {}
    monkeypatch.setattr(A, 'RECHECK_S', 0.0)
    f = tok('abc123.access\ndeadbeef\n')
    assert len(A.headers(WEB + '/')) == 2
    f.unlink()
    assert A.headers(WEB + '/') == {}


def test_loose_mode_warns_once(tok, capsys):
    f = tok('abc123.access\ndeadbeef\n', 0o644)
    A._warned.clear()
    assert len(A.headers(WEB + '/')) == 2
    A._cache['at'] = None
    A.headers(WEB + '/')
    assert capsys.readouterr().err.count(str(f)) == 1
    assert stat.S_IMODE(f.stat().st_mode) == 0o644      # reported, not changed


# ---------- bash (cf-access.sh) — a fake curl prints what it was given ----------

FAKE_CURL = """#!/usr/bin/env bash
while [ $# -gt 0 ]; do
  case "$1" in
    -K) echo "CONFIG:"; cat "$2"; shift 2 ;;
    *) echo "ARG:$1"; shift ;;
  esac
done
"""


def run_sh(tmp_path, *args, flags='-euo pipefail'):
    bindir = tmp_path / 'bin'
    bindir.mkdir(exist_ok=True)
    (bindir / 'curl').write_text(FAKE_CURL)
    (bindir / 'curl').chmod(0o755)
    env = dict(os.environ, PATH='%s:%s' % (bindir, os.environ['PATH']))
    script = 'set %s; . "$0/cf-access.sh"; cf_access_curl "$@"' % flags
    p = subprocess.run(['bash', '-c', script, HERE] + list(args), capture_output=True, text=True, env=env, timeout=20)
    assert p.returncode == 0, p.stderr
    return p.stdout


@pytest.mark.parametrize('text', [
    'abc123.access\ndeadbeef\n',
    '# comment\n\n  abc123.access  \r\n deadbeef',
    'CF_ACCESS_CLIENT_ID=abc123.access\nCF_ACCESS_CLIENT_SECRET=deadbeef\n',
    'export CF_ACCESS_CLIENT_SECRET="deadbeef"\nexport CF_ACCESS_CLIENT_ID=\'abc123.access\'\n',
    'CF_ACCESS_CLIENT_SECRET = deadbeef\nabc123.access\n',
])
def test_sh_adds_headers_for_the_web_host(tok, tmp_path, text):
    tok(text)
    out = run_sh(tmp_path, '-s', '--max-time', '20', WEB + '/api/health')
    assert 'header = "CF-Access-Client-Id: abc123.access"' in out
    assert 'header = "CF-Access-Client-Secret: deadbeef"' in out
    assert out.count('ARG:') == 4 and 'ARG:%s/api/health' % WEB in out
    assert 'ARG:deadbeef' not in out and 'ARG:CF-' not in out        # not on the command line


@pytest.mark.parametrize('urls', [
    ['http://127.0.0.1:4400/api/state?track=0'],
    ['http://shade01.shade-signals.com/api/health'],
    ['https://shade01.shade-signals.com.evil.example/'],
    ['https://shade01.shade-signals.com@evil.example/'],
    [WEB + '/api/health', 'https://evil.example/'],               # one curl call, two hosts: no headers at all
    [],
])
def test_sh_other_hosts_get_plain_curl(tok, tmp_path, urls):
    tok('abc123.access\ndeadbeef\n')
    out = run_sh(tmp_path, '-s', *urls)
    assert 'CONFIG' not in out and 'deadbeef' not in out
    assert out.count('ARG:') == 1 + len(urls)


def test_sh_no_token_is_plain_curl(tok, tmp_path):
    out = run_sh(tmp_path, '-s', WEB + '/api/health')
    assert out == 'ARG:-s\nARG:%s/api/health\n' % WEB


def test_sh_env_token_and_hosts(tok, tmp_path, monkeypatch):
    monkeypatch.setenv('CF_ACCESS_CLIENT_ID', 'envid.access')
    monkeypatch.setenv('CF_ACCESS_CLIENT_SECRET', 'envsecret')
    assert 'CF-Access-Client-Secret: envsecret' in run_sh(tmp_path, WEB + '/api/health', flags='-uo pipefail')
    monkeypatch.setenv('CF_ACCESS_HOSTS', 'a.example')
    assert 'CONFIG' not in run_sh(tmp_path, WEB + '/api/health')
    assert 'CONFIG' in run_sh(tmp_path, 'https://A.example:8443/x?y=1')


def test_cfcurl_wrapper(tok, tmp_path):
    tok('abc123.access\ndeadbeef\n')
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    (bindir / 'curl').write_text(FAKE_CURL)
    (bindir / 'curl').chmod(0o755)
    env = dict(os.environ, PATH='%s:%s' % (bindir, os.environ['PATH']))
    p = subprocess.run([os.path.join(HERE, 'cfcurl'), '-s', WEB + '/api/logs?all=1'], capture_output=True, text=True, env=env, timeout=20)
    assert p.returncode == 0 and 'CF-Access-Client-Id: abc123.access' in p.stdout


# ---------- Node (cf_access.js) ----------

NODE_SCRIPT = """
const a = require(process.argv[1]);
const urls = JSON.parse(process.argv[2]);
const got = {};
const ses = { webRequest: { onBeforeSendHeaders: (f, cb) => { got.filter = f; got.cb = cb; } } };
a.installOnSession(ses);
let hooked = null;
got.cb({ url: urls[0], requestHeaders: { 'User-Agent': 'x' } }, (r) => { hooked = r.requestHeaders; });
console.log(JSON.stringify({ headers: urls.map((u) => a.headers(u)), filter: got.filter, hooked }));
"""


def run_node(urls):
    import json
    p = subprocess.run([NODE, '-e', NODE_SCRIPT, os.path.join(HERE, 'cf_access.js'), json.dumps(urls)],
                       capture_output=True, text=True, timeout=20)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@pytest.mark.skipif(not NODE, reason='node not installed')
def test_node_matches_python(tok):
    urls = [WEB + '/api/logs', 'http://127.0.0.1:4500/api/role', 'http://shade01.shade-signals.com/',
            'https://shade01.shade-signals.com.evil.example/', 'https://shade01.shade-signals.com@evil.example/',
            'https://SHADE01.shade-signals.com:443/x']
    r = run_node(urls)
    assert r['headers'] == [{}] * len(urls)                          # no token
    assert r['hooked'] == {'User-Agent': 'x'}
    for text in ('abc123.access\ndeadbeef\n', 'export CF_ACCESS_CLIENT_SECRET="deadbeef"\nCF_ACCESS_CLIENT_ID = abc123.access\n',
                 'abc123.access\n', 'abc 123\ndead beef\n'):
        tok(text)
        r = run_node(urls)
        assert r['headers'] == [A.headers(u) for u in urls]
        assert r['filter'] == {'urls': ['https://shade01.shade-signals.com/*']}
        assert r['hooked'] == {'User-Agent': 'x', **A.headers(urls[0])}
