#!/usr/bin/python3
"""Tests `claude-window go` on a blank tab, on copies, with no Chrome: a temp folder holds a copy of
Resources/hooks/claude-window.sh and chrome-ae.js, its own records folder and log (STTARK_KIT_DIR, STTARK_KIT_LOG), a
tab record so that the copy has a tab, and stand-ins on PATH for `ps` (a Chrome process to find), `osascript` (a
made-up tab: its address, and what each sent address does) and `sleep` (short). No app comes to the front and no real
Chrome gets a command.

The case: a new tab goes from about:blank to Chrome's new-tab page by itself, and that load can drop the address sent
to it. `go` sends the address again (3 tries), counts a move only to a page that is not blank, and fails with "the
tab did not open <url>" when the tab stays blank. A normal move sends the address once.
Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/claude-window-go-test.py"""
import os, shutil, stat, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
T = tempfile.mkdtemp(prefix='claude-window-go-test-')
BIN, KIT, HOOK, TAB = (os.path.join(T, n) for n in ('bin', 'kit', 'hooks', 'tab'))
for d in (BIN, HOOK, TAB, os.path.join(KIT, 'claude-window-tabs')):
    os.makedirs(d)
for n in ('claude-window.sh', 'chrome-ae.js'):
    shutil.copy(os.path.join(HOOKS, n), HOOK)
SID = 'cw-go-test'
with open(os.path.join(KIT, 'claude-window-tabs', SID), 'w') as f:
    f.write('101 %d 201\n' % os.getpid())

STUBS = {
    # one Chrome, the person's own (no test tool's flag)
    'ps': 'print -r -- "4242 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome"\n',
    # the tab. argv after the script: pid, name, op, window, tab, code. $TAB/href is its address, $TAB/drop how many
    # sent addresses the tab drops (each dropped one leaves it on the new-tab page), $TAB/sends how many were sent.
    'osascript': r'''cat >/dev/null
op=$6 code=${9:-}
[[ $op == js ]] || { print -r -- "stub: no $op" >&2; exit 1 }
case $code in
  *'location.href = u'*)
    print x >> "$TAB/sends"
    drop=$(<"$TAB/drop")
    if (( drop > 0 )); then
      print -r -- $((drop - 1)) > "$TAB/drop"
      print -r -- "chrome://new-tab-page/" > "$TAB/href"
    else
      a='})("' b='"); '
      u=${code##*$a}; print -r -- ${u%%$b*} > "$TAB/href"
    fi
    print ok ;;
  'location.href') print -r -- "$(<"$TAB/href")" ;;
  'document.readyState') print complete ;;
  'document.title + "\n" + location.href') print -r -- "Sample page"; print -r -- "$(<"$TAB/href")" ;;
  *) print -r -- "stub: no such code: $code" >&2; exit 1 ;;
esac
''',
    'sleep': 'exec /bin/sleep 0.01\n',
}
for name, body in STUBS.items():
    p = os.path.join(BIN, name)
    with open(p, 'w') as f:
        f.write('#!/bin/zsh\n' + body)
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)

failed = []


def check(name, ok, detail=''):
    print(('ok    %s' if ok else 'FAIL  %s  -- %s') % ((name,) if ok else (name, detail)))
    if not ok:
        failed.append(name)


def go(start, drop, url):
    """Runs `claude-window go <url>` on a tab at `start` that drops the first `drop` addresses sent to it.
    Returns (exit code, output, error, how many addresses were sent)."""
    for n, v in (('href', start), ('drop', str(drop))):
        with open(os.path.join(TAB, n), 'w') as f:
            f.write(v + '\n')
    sends = os.path.join(TAB, 'sends')
    if os.path.exists(sends):
        os.remove(sends)
    env = {'PATH': BIN + ':/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': T, 'TAB': TAB, 'CLAUDE_CODE_SESSION_ID': SID,
           'CLAUDE_PID': str(os.getpid()), 'STTARK_KIT_DIR': KIT, 'STTARK_KIT_LOG': os.path.join(T, 'log'),
           'STTARK_WINDOW_NAME': 'Claude test', 'STTARK_WINDOW_DRY': '1'}
    r = subprocess.run(['/bin/zsh', os.path.join(HOOK, 'claude-window.sh'), 'go', url], env=env,
                       capture_output=True, text=True, timeout=120)
    n = 0
    if os.path.exists(sends):
        with open(sends) as f:
            n = len(f.read().split())
    return r.returncode, r.stdout, r.stderr, n


try:
    url = 'https://example.com/press-job'
    rc, out, err, n = go('about:blank', 1, url)
    check('a blank tab that drops the first address opens the page on the second send',
          rc == 0 and out.splitlines() == ['Sample page', url] and n == 2, (rc, out, err, n))

    rc, out, err, n = go('about:blank', 99, url)
    check('a tab that stays blank fails after 3 sends, with "the tab did not open"',
          rc == 1 and 'the tab did not open %s' % url in err and n == 3 and 'Sample page' not in out,
          (rc, out, err, n))

    rc, out, err, n = go('https://example.com/start', 0, url)
    check('a move from a normal page sends the address once',
          rc == 0 and out.splitlines() == ['Sample page', url] and n == 1, (rc, out, err, n))
finally:
    shutil.rmtree(T, ignore_errors=True)

print('%d failed' % len(failed) if failed else 'all passed')
sys.exit(1 if failed else 0)
