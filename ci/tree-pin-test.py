#!/usr/bin/env python3
"""The macOS leg's oracle: tree 2.3.2 built from a source archive held to a sha256.

    ci/tree-pin-test.py [--offline]

The macOS leg used to `brew install tree` and assert the version, so the day
Homebrew moved the leg went red with no commit. It now builds tree from the
upstream release tarball named in aspen.pin ([tree]), accepted only on its
sha256 (tools/fetch-tree). Each row prints PASS or FAIL by name:

- tree-pin-section, tree-version-one-source, tree-legs-agree: the pin, the
  Linux image's package, the harness refusals and the macOS step name one version.
- macos-oracle-not-from-brew: the macOS job runs tools/fetch-tree into the
  job's scratch directory and puts that on PATH; no brew.
- fetch-tree-*: the tool, run on a fixture tarball (no network) or against a
  loopback server that answers by plan.
- tree-pin-real-archive: the only row that sees the real pin. It downloads the
  pinned url and the mirror and compares each with the pin's sha256. With no
  network it prints `SKIP tree-pin-real-archive reason=no-network`: not
  measured, never a pass. The summary says pin-measured=no and the exit is 3,
  unless --offline asked for the offline rows alone (exit 0, still pin-measured=no).

Ends with TREE-PIN-ROWS rows=N failed=M skipped=K pin-measured=yes|no.
Exit 0 all measured and green; 1 any FAIL; 3 a SKIP without --offline.
"""
import hashlib
import http.server
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'tools' / 'fetch-tree'
CI = (ROOT / '.github' / 'workflows' / 'ci.yml')


def pin():
    text = (ROOT / 'aspen.pin').read_text()
    m = re.search(r'^\[tree\]\n((?:[^\[\n].*\n?)*)', text, re.M)
    if not m:
        return None
    return dict(re.findall(r'^(\w+)\s*=\s*"([^"]*)"', m[1], re.M))


def macos_job():
    text = CI.read_text()
    m = re.search(r'^  macos:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)', text, re.M | re.S)
    return m[1] if m else ''


def fixture(version='2.3.2', extra=b'', says=None):
    """A tarball shaped like upstream's: tree-<v>/Makefile, whose `tree` target writes a script."""
    mk = ('tree:\n\tprintf \'#!/bin/sh\\necho "tree v%s (fixture)"\\n\' > tree && chmod +x tree\n' % (says or version)).encode() + extra
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        info = tarfile.TarInfo('tree-%s/Makefile' % version)
        info.size = len(mk)
        t.addfile(info, io.BytesIO(mk))
    return buf.getvalue()


def write_pin(path, version, body, url='', mirror=''):
    sha = hashlib.sha256(body).hexdigest()
    path.write_text('[tree]\nversion = "%s"\nurl = "%s"\nmirror = "%s"\nsha256 = "%s"\n' % (version, url, mirror, sha))


def run_tool(args, env_extra=None, path=None):
    if not TOOL.exists():
        return 127, '', 'tools/fetch-tree does not exist'
    env = {'PATH': path or os.environ['PATH'], 'HOME': os.environ.get('HOME', '/'), 'FETCH_RETRY_DELAY': '1'}
    env.update(env_extra or {})
    d = subprocess.run([str(TOOL)] + args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
    return d.returncode, d.stdout, d.stderr


class Plan:
    def __init__(self, statuses, body):
        self.statuses, self.body, self.requests = statuses, body, 0
        self.lock = threading.Lock()

    def next(self):
        with self.lock:
            i = self.requests
            self.requests += 1
        return self.statuses[min(i, len(self.statuses) - 1)]


def serve(plan):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            code = plan.next()
            if code == 200:
                self.send_response(200)
                self.send_header('Content-Length', str(len(plan.body)))
                self.end_headers()
                self.wfile.write(plan.body)
            else:
                self.send_response(code, 'Transient')
                self.send_header('Content-Length', '0')
                self.end_headers()

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def url_of(server):
    return 'http://127.0.0.1:%d/tree-2.3.2.tgz' % server.server_address[1]


# ---- rows over the repository's own files

def row_pin_section(work):
    p = pin()
    if p is None:
        return 'aspen.pin has no [tree] section'
    bad = []
    if p.get('version') != '2.3.2':
        bad.append('version')
    for k in ('url', 'mirror'):
        if not p.get(k, '').startswith('https://') or not p[k].endswith('/tree-%s.tgz' % p.get('version', '?')):
            bad.append(k)
    if not re.fullmatch(r'[0-9a-f]{64}', p.get('sha256', '')):
        bad.append('sha256')
    return ('bad keys: ' + ', '.join(bad)) if bad else ('', 'version=%s' % p['version'])


def row_not_brew(work):
    job = macos_job()
    if not job:
        return 'no macos job found'
    why = []
    if re.search(r'brew\s+(install|reinstall|upgrade)\s+tree', job):
        why.append('still runs brew install tree')
    if 'tools/fetch-tree' not in job:
        why.append('does not run tools/fetch-tree')
    if 'RUNNER_TEMP' not in job:
        why.append('builds outside the job scratch directory ($RUNNER_TEMP)')
    if 'GITHUB_PATH' not in job:
        why.append('does not put the built tree on PATH')
    return '; '.join(why)


def row_one_source(work):
    p = pin()
    if p is None:
        return 'no pin to read'
    v = p['version']
    cf = (ROOT / 'ci' / 'oracle.Containerfile').read_text()
    m = re.search(r'ARG TREE_PKG=tree-([0-9.]+)-\d+-', cf)
    seen = {'pin': v, 'Containerfile': m[1] if m else None}
    for name, rel in (('tools/oracle', 'tools/oracle'), ('tools/golden', 'tools/golden')):
        m = re.search(r'"tree v([0-9.]+) "\*', (ROOT / rel).read_text())
        seen[name] = m[1] if m else None
    m = re.search(r"grep -q '\^tree v([0-9\\.]+) '", macos_job())
    seen['macos step'] = m[1].replace('\\', '') if m else None
    if len(set(seen.values())) != 1:
        return 'versions disagree: ' + ', '.join('%s=%s' % kv for kv in seen.items())
    return ('', 'version=%s in %d places' % (v, len(seen)))


def row_legs_agree(work):
    """The Linux leg's oracle is the Arch binary package tree-V-N, the macOS leg's is the source tarball of V: both
    print `tree vV `. The Linux package's V and the pin's V are the same, and the harnesses accept only that prefix."""
    p = pin()
    if p is None:
        return 'no pin to read'
    cf = (ROOT / 'ci' / 'oracle.Containerfile').read_text()
    m = re.search(r'ARG TREE_PKG=tree-([0-9.]+)-\d+-x86_64', cf)
    if not m or m[1] != p['version']:
        return 'Linux package version %s, pin %s' % (m[1] if m else None, p['version'])
    want = 'tree v%s ' % p['version']
    for rel in ('tools/oracle', 'tools/golden'):
        if ('"%s"*' % want) not in (ROOT / rel).read_text():
            return rel + ' does not accept ' + want
    return ('', 'both legs print "%s"' % want)


# ---- rows over tools/fetch-tree

def row_accepts(work):
    w = Path(work)
    body = fixture()
    (w / 'tree-2.3.2.tgz').write_bytes(body)
    write_pin(w / 'pin', '2.3.2', body)
    code, out, err = run_tool(['--archive-dir', str(w), '--pin', str(w / 'pin'), str(w / 'dest')])
    if code != 0:
        return 'exit %d: %s' % (code, (err or out).strip())
    got = subprocess.run([str(w / 'dest' / 'bin' / 'tree'), '--version'], capture_output=True, text=True).stdout
    return '' if got.startswith('tree v2.3.2 ') else 'built tree prints %r' % got


def row_refuses_moved(work):
    w = Path(work)
    body = fixture()
    write_pin(w / 'pin', '2.3.2', body)
    (w / 'tree-2.3.2.tgz').write_bytes(fixture(extra=b'# moved\n'))
    code, out, err = run_tool(['--archive-dir', str(w), '--pin', str(w / 'pin'), str(w / 'dest')])
    if code != 1:
        return 'exit %d, wanted 1' % code
    want, have = hashlib.sha256(body).hexdigest(), hashlib.sha256((w / 'tree-2.3.2.tgz').read_bytes()).hexdigest()
    if 'REFUSED' not in err or want not in err or have not in err:
        return 'refusal does not name both digests: %r' % err.strip()
    return 'a tree was left behind' if (w / 'dest' / 'bin' / 'tree').exists() else ''


def row_wrong_version(work):
    w = Path(work)
    body = fixture(says='2.3.3')
    (w / 'tree-2.3.2.tgz').write_bytes(body)
    write_pin(w / 'pin', '2.3.2', body)
    code, out, err = run_tool(['--archive-dir', str(w), '--pin', str(w / 'pin'), str(w / 'dest')])
    if code != 1 or 'REFUSED' not in err or '2.3.3' not in err:
        return 'exit %d, stderr %r' % (code, err.strip())
    return ''


def row_system_dest(work):
    w = Path(work)
    body = fixture()
    (w / 'tree-2.3.2.tgz').write_bytes(body)
    write_pin(w / 'pin', '2.3.2', body)
    for dest in ('/usr/local/tree-x', '/opt/tree-x', '/Library/tree-x'):
        code, out, err = run_tool(['--archive-dir', str(w), '--pin', str(w / 'pin'), dest])
        if code == 0 or 'REFUSED' not in err or os.path.exists(dest):
            return 'dest %s: exit %d, %r' % (dest, code, err.strip())
    return ''


def row_no_homebrew(work):
    w = Path(work)
    body = fixture()
    (w / 'tree-2.3.2.tgz').write_bytes(body)
    write_pin(w / 'pin', '2.3.2', body)
    code, out, err = run_tool(['--archive-dir', str(w), '--pin', str(w / 'pin'), str(w / 'dest')], path='/usr/bin:/bin')
    return '' if code == 0 else 'with PATH=/usr/bin:/bin exit %d: %s' % (code, (err or out).strip())


def row_retry_618(work):
    w = Path(work)
    body = fixture()
    plan = Plan([618, 200], body)
    s = serve(plan)
    try:
        write_pin(w / 'pin', '2.3.2', body, url=url_of(s))
        code, out, err = run_tool(['--pin', str(w / 'pin'), str(w / 'dest')])
    finally:
        s.shutdown(); s.server_close()
    if code != 0:
        return 'exit %d after %d request(s): %s' % (code, plan.requests, err.strip())
    return '' if plan.requests == 2 else '%d requests, wanted 2' % plan.requests


def row_gives_up(work):
    w = Path(work)
    body = fixture()
    plan = Plan([618], body)
    s = serve(plan)
    try:
        write_pin(w / 'pin', '2.3.2', body, url=url_of(s))
        code, out, err = run_tool(['--pin', str(w / 'pin'), str(w / 'dest')])
    finally:
        s.shutdown(); s.server_close()
    if code != 2:
        return 'exit %d, wanted 2' % code
    if not re.search(r'^FETCH-FAILURE http://127\.0\.0\.1:\d+/tree-2\.3\.2\.tgz curl-exit=\d+', err, re.M):
        return 'no named FETCH-FAILURE line: %r' % err.strip()
    return '' if plan.requests <= 4 else '%d requests, past one and three retries' % plan.requests


def row_mirror(work):
    w = Path(work)
    body = fixture()
    bad, good = Plan([404], body), Plan([200], body)
    s1, s2 = serve(bad), serve(good)
    try:
        write_pin(w / 'pin', '2.3.2', body, url=url_of(s1), mirror=url_of(s2))
        code, out, err = run_tool(['--pin', str(w / 'pin'), str(w / 'dest')])
    finally:
        for s in (s1, s2):
            s.shutdown(); s.server_close()
    if code != 0 or good.requests != 1:
        return 'exit %d, mirror asked %d times: %s' % (code, good.requests, err.strip())
    return ''


def row_argv(work):
    if not TOOL.exists():
        return 'tools/fetch-tree does not exist'
    code, out, err = run_tool(['--print-curl-argv', 'URL', 'OUT'])
    words = out.split()
    if not any(w.startswith('-') and not w.startswith('--') and 'f' in w for w in words):
        return 'missing: -f'
    need = ['--retry', '3', '--retry-all-errors', '--retry-delay', '1', '--connect-timeout', '30', '--max-time', '600']
    missing = [n for n in need if n not in words]
    return ('missing: ' + ' '.join(missing)) if missing or code else ''


# ---- the one row that sees the real pin

class Skip(Exception):
    pass


def row_real(work):
    p = pin()
    if p is None:
        return 'no pin to read'
    for key in ('url', 'mirror'):
        out = Path(work) / key
        d = subprocess.run(['curl', '-fsSL', '--retry', '3', '--retry-all-errors', '--retry-delay', '5',
                            '--connect-timeout', '30', '--max-time', '600', '-o', str(out), p[key]],
                           capture_output=True, text=True)
        if d.returncode in (6, 7, 28, 35, 52, 56, 60):
            raise Skip('no-network')
        if d.returncode != 0:
            return 'FETCH-FAILURE %s curl-exit=%d' % (p[key], d.returncode)
        have = hashlib.sha256(out.read_bytes()).hexdigest()
        if have != p['sha256']:
            return 'REFUSED %s sha256 %s, pin wants %s' % (key, have, p['sha256'])
    return ('', 'url and mirror both %s' % p['sha256'][:12])


OFFLINE = [('tree-pin-section', row_pin_section), ('macos-oracle-not-from-brew', row_not_brew),
           ('tree-version-one-source', row_one_source), ('tree-legs-agree', row_legs_agree),
           ('fetch-tree-accepts-pinned', row_accepts), ('fetch-tree-refuses-moved', row_refuses_moved),
           ('fetch-tree-refuses-wrong-version', row_wrong_version), ('fetch-tree-refuses-system-dest', row_system_dest),
           ('fetch-tree-no-homebrew', row_no_homebrew), ('fetch-tree-retry-618', row_retry_618),
           ('fetch-tree-gives-up', row_gives_up), ('fetch-tree-mirror', row_mirror), ('fetch-tree-argv-flags', row_argv)]


def main():
    offline = '--offline' in sys.argv[1:]
    rows = OFFLINE + [('tree-pin-real-archive', row_real)]
    failed = skipped = 0
    measured = False
    for name, row in rows:
        if offline and name == 'tree-pin-real-archive':
            skipped += 1
            print('SKIP %s reason=offline-requested' % name, flush=True)
            continue
        with tempfile.TemporaryDirectory() as work:
            try:
                got = row(work)
            except Skip as e:
                skipped += 1
                print('SKIP %s reason=%s' % (name, e), flush=True)
                continue
            except Exception as e:
                got = '%s: %s' % (type(e).__name__, e)
        why, note = got if isinstance(got, tuple) else (got, '')
        if why:
            failed += 1
            print('FAIL %s %s' % (name, why), flush=True)
        else:
            if name == 'tree-pin-real-archive':
                measured = True
            print(('PASS %s %s' % (name, note)).rstrip(), flush=True)
    print('TREE-PIN-ROWS rows=%d failed=%d skipped=%d pin-measured=%s' % (len(rows), failed, skipped, 'yes' if measured else 'no'),
          flush=True)
    if failed:
        return 1
    return 0 if (measured or offline) else 3


if __name__ == '__main__':
    sys.exit(main())
