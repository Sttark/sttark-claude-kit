#!/usr/bin/python3
"""Tests that no step of claude-window changes which app, which window and which other windows are in front, with a real
Chrome on a real screen. It takes the screen, so it runs only on a GitHub runner; on a person's Mac it skips.

It starts its own Chrome (its own user data folder; STTARK_WINDOW_CHROME points claude-window at it) with two windows of
the person, P1 and P2, and opens TextEdit and a Finder window as the person's other apps. JOB is a maximized window that
another program made with no focus (Chrome's Target.createTarget with background, as an extension's focused: false).
Before and after each step it reads the windows on the screen, front to back, over all apps (CGWindowList), the app in
front, and the window that has the keyboard (Accessibility). While the step runs, a watcher reads the front window every
few milliseconds: only the window that was in front, or the new one, may be there.

The cases: a window is made with another app in front, with Chrome in front, with one Chrome window, with JOB as Chrome's
first window, with a Claude window in front and JOB behind it, with every Chrome window minimized, with Chrome hidden;
with lsappinfo as macOS 27 prints it, with an lsappinfo that gives nothing, with no way to read the app in front, and
with no way to read Chrome's front window;
a window is taken, used, given back, moved and closed; and a Claude window that is in front is not closed or given out.
The person goes to Chrome while claude-window still looks (they stay there), a window with no record has a page that the
person used (it stays), and Chrome does not run (it starts hidden, and its restored windows stay hidden).
Prints each case; exits 1 if any fails.
Run: python3 tools/test.py claude-window-front-test (on a runner)"""
import base64, json, os, pwd, shutil, socket, struct, subprocess, sys, tempfile, time

if not os.environ.get('GITHUB_ACTIONS'):
    print('skipped: it takes the screen, so it runs only on a GitHub runner')
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
T = tempfile.mkdtemp(prefix='cwf-', dir='/tmp')
HOOK, KIT, LOG, BIN = T + '/hooks', T + '/kit', T + '/log', T + '/bin'
SPARE = KIT + '/claude-window-spare'
for d in (HOOK, KIT, BIN, T + '/A folder', T + '/profile/Default'):
    os.makedirs(d)
for n in ('claude-window.sh', 'chrome-ae.js'):
    shutil.copy(os.path.join(HOOKS, n), HOOK)
with open(HOOK + '/chrome-ae.js') as f:
    AE = f.read()
failed, PID, seen = [], 0, None   # seen: the last still(), as long as nothing changed since


def sh(*a, **k):
    try:
        r = subprocess.run(a, capture_output=True, text=True, timeout=k.pop('timeout', 30), **k)
        return (r.stdout.strip() + ('\n' + r.stderr.strip() if r.returncode else '')).strip()
    except subprocess.TimeoutExpired:
        return 'TIMEOUT'


def check(name, ok, detail=''):
    print('ok    ' + name if ok else 'FAIL  %s  -- %s' % (name, detail), flush=True)
    if not ok:
        failed.append(name)


def until(what, secs=15):
    """Waits until what() is true; its last answer."""
    end = time.time() + secs
    while True:
        v = what()
        if v or time.time() > end:
            return v
        time.sleep(0.1)


# ---------- the test's Chrome ----------

def step(code, *a):
    """One step in the test's Chrome, with W(id) for a window."""
    global seen
    seen = None
    return read(code, *a)


def read(code, *a):
    """The same, for a step that changes nothing."""
    return sh('/usr/bin/osascript', '-l', 'JavaScript', '-', str(PID), *[str(x) for x in a], input=AE + '''
ObjC.import('AppKit')
function W(i) { return obj('cwin', null, 'ID  ', D.descriptorWithInt32(Number(i))) }
function run(a) { PID = Number(a[0]); %s }''' % code)


class CDP(object):
    """Chrome's DevTools connection: a websocket, with only what this test needs."""
    def __init__(self, port, path):
        self.s, self.n = socket.create_connection(('127.0.0.1', port), 20), 0
        self.s.sendall(('GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                        'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n'
                        % (path, port, base64.b64encode(os.urandom(16)).decode())).encode())
        head = b''
        while b'\r\n\r\n' not in head:
            head += self.read(1)

    def read(self, n):
        b = b''
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c:
                raise EOFError('Chrome closed the DevTools connection')
            b += c
        return b

    def call(self, method, **params):
        self.n += 1
        d = json.dumps({'id': self.n, 'method': method, 'params': params}).encode()
        size = bytes([0x80 | len(d)]) if len(d) < 126 else bytes([0x80 | 126]) + struct.pack('>H', len(d))
        self.s.sendall(b'\x81' + size + b'\0\0\0\0' + d)
        while True:
            n = self.read(2)[1] & 127
            if n > 125:
                n = struct.unpack('>H', self.read(2))[0] if n == 126 else struct.unpack('>Q', self.read(8))[0]
            m = json.loads(self.read(n))
            if m.get('id') == self.n:
                return m.get('result') or {}


# The windows on the screen, front to back, over all apps. Chrome's own list has the same order (checked by the
# number of windows), so each of its windows on the screen gets its name from there: P1, P2, JOB, or KIT:<id>.
SCREEN = '''ObjC.import('CoreGraphics')
function screen() { return ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (w) { return w.kCGWindowLayer === 0 }) }
'''


def look():
    """{'app': the app in front, 'windows': [name, ...] front to back, 'keyboard': the window with the keyboard, 'numbers'}"""
    out = sh('/usr/bin/osascript', '-l', 'JavaScript', '-', str(PID), input=AE + SCREEN + '''ObjC.import('AppKit')
function run(a) {
  PID = Number(a[0])
  var mine = (get(prop('ID  ', every('cwin'))) || []).map(function (i) {
    var w = obj('cwin', null, 'ID  ', D.descriptorWithInt32(Number(i)))
    return {id: String(i), name: get(prop('GNam', w)) ? 'KIT:' + i : get(prop('pnam', w)), shows: get(prop('pvis', w)) === true}
  }).filter(function (w) { return w.shows })
  var l = screen(), k = 0, n = l.filter(function (w) { return w.kCGWindowOwnerPID === PID }).length
  if (n !== mine.length) return JSON.stringify({wait: n + ' on the screen, ' + mine.length + ' in Chrome'})
  var names = l.map(function (w) { return w.kCGWindowOwnerPID === PID ? mine[k++].name : w.kCGWindowOwnerName })
  return JSON.stringify({app: ObjC.unwrap($.NSWorkspace.sharedWorkspace.frontmostApplication.localizedName), windows: names,
    numbers: l.map(function (w) { return w.kCGWindowNumber })})
}''')
    try:
        s = json.loads(out)
    except ValueError:
        return {'error': out}
    return s


def keyboard():
    return sh('/usr/bin/osascript', '-e', 'tell application "System Events" to get name of (value of attribute "AXFocusedWindow" of (first process whose frontmost is true))')


def still():
    """look(), when two looks one after the other are the same."""
    last = [None]

    def same():
        s = look()
        ok = 'app' in s and s == last[0]
        last[0] = s
        return ok
    until(same, 20)
    last[0]['keyboard'] = keyboard()
    return last[0]


WATCH = SCREEN + '''function run(a) {
  var fm = $.NSFileManager.defaultManager, last = 0, out = []
  fm.createFileAtPathContentsAttributes(a[0] + '.on', $(), $())
  while (!fm.fileExistsAtPath(a[0])) {
    var w = screen()[0], n = w ? w.kCGWindowNumber : 0
    if (n !== last) { out.push(Date.now() + ' ' + n); last = n }
    delay(0.005)
  }
  out.push(Date.now() + ' 0')
  return out.join('\\n')
}'''


class Watch(object):
    """The front window of the screen, all the time a step runs: .fronts is [(window number, seconds in front), ...]."""
    count = 0

    def __enter__(self):
        Watch.count += 1
        self.stop = '%s/watch%d' % (T, Watch.count)
        self.p = subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-e', WATCH, self.stop], stdout=subprocess.PIPE, text=True)
        until(lambda: os.path.exists(self.stop + '.on'))
        return self

    def __exit__(self, *a):
        open(self.stop, 'w').close()
        rows = [[int(x) for x in l.split()] for l in self.p.communicate(timeout=20)[0].split('\n') if l]
        self.fronts = [(r[1], (rows[i + 1][0] - r[0]) / 1000.0) for i, r in enumerate(rows[:-1])]


# ---------- the steps ----------

def cw(*a, **k):
    global seen
    seen = None
    env = {'PATH': (k.pop('path', '') + ':/usr/bin:/bin:/usr/sbin:/sbin').lstrip(':'), 'HOME': os.environ['HOME'],
           'CLAUDE_CODE_SESSION_ID': 'front-test', 'CLAUDE_PID': str(os.getpid()), 'CLAUDE_WINDOW_AGENT': k.pop('agent', ''),
           'STTARK_KIT_DIR': KIT, 'STTARK_KIT_LOG': LOG, 'STTARK_WINDOW_CHROME': str(PID)}
    if k.pop('own', False):   # the runner's own Chrome, which claude-window finds or starts
        del env['STTARK_WINDOW_CHROME']
    return sh('/bin/zsh', HOOK + '/claude-window.sh', *a, env=env, timeout=100)


def log():
    if not os.path.exists(LOG):
        return ''
    with open(LOG) as f:
        return f.read()


def chromes():
    """[[id, name], ...] of every Chrome window, front to back; a Claude window's name is Claude."""
    out = read("return JSON.stringify((get(prop('ID  ', every('cwin'))) || []).map(function (i) { return [String(i), get(prop('GNam', W(i))) || get(prop('pnam', W(i)))] }))")
    try:
        return json.loads(out)
    except ValueError:
        return []


def ids():
    return [i for i, name in chromes()]


def kits():
    return [i for i, name in chromes() if name == 'Claude']


def named(name):
    return next(i for i, n in chromes() if n == name)


def up(i):
    step("set(prop('pidx', W(a[1])), D.descriptorWithInt32(1))", i)


def close(i):
    step("send('core', 'clos', {'----': W(a[1])})", i)


def make(name, background, **k):
    CONN.call('Target.createTarget', url='data:text/html,<title>%s</title>%s' % (name, name), newWindow=True, background=background, **k)
    until(lambda: name in [n for i, n in chromes()])


def front(app):
    global seen
    seen = None
    sh('open', '-a', app)
    until(lambda: look().get('app') == app)


def chrome_front(i):
    step('''var e = D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(fc('misc'), fc('actv'), D.descriptorWithProcessIdentifier(PID), -1, 0)
      e.sendEventWithOptionsTimeoutError(3, 10, Ref())''')
    until(lambda: look().get('app') == 'Google Chrome')
    up(i)
    until(lambda: read("return get(prop('ID  ', nth('cwin', null, 1)))") == i)


# The person, or Chrome, does something while claude-window looks: as soon as a new window is on the screen and TextEdit
# is in front again, and 0.3 s later. click: a click on the window with this number; tab: Command-Tab; self: Chrome comes
# to the front by itself.
MEANWHILE = SCREEN + '''ObjC.import('AppKit')
function run(a) {
  var what = a[0], num = Number(a[1]), pid = Number(a[2]), old = screen().map(function (w) { return w.kCGWindowNumber }), t0 = Date.now()
  $.NSFileManager.defaultManager.createFileAtPathContentsAttributes(a[3], $(), $())
  while (Date.now() - t0 < 20000) {
    var l = screen()
    if (l.some(function (w) { return old.indexOf(w.kCGWindowNumber) < 0 }) && l[0].kCGWindowNumber === old[0]) break
    delay(0.01)
  }
  delay(0.3)
  function key(code, down, flags) { var e = $.CGEventCreateKeyboardEvent($(), code, down); $.CGEventSetFlags(e, flags); $.CGEventPost(0, e); delay(0.06) }
  if (what === 'tab') { key(55, true, 0x100000); key(48, true, 0x100000); key(48, false, 0x100000); key(55, false, 0); return 'tab' }
  if (what === 'self') {
    var e = $.NSAppleEventDescriptor.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(0x6d697363, 0x61637476,
      $.NSAppleEventDescriptor.descriptorWithProcessIdentifier(pid), -1, 0)
    e.sendEventWithOptionsTimeoutError(1, 2, Ref())
    return 'self'
  }
  l = screen()
  function top(x, y) { return (l.filter(function (w) { var b = w.kCGWindowBounds; return x >= b.X && x < b.X + b.Width && y >= b.Y && y < b.Y + b.Height })[0] || {}).kCGWindowNumber }
  var b = l.filter(function (w) { return w.kCGWindowNumber === num })[0].kCGWindowBounds
  for (var y = b.Y + b.Height - 20; y > b.Y + 150; y -= 10) for (var x = b.X + 20; x < b.X + b.Width - 20; x += 10) if (top(x, y) === num) {
    ;[1, 2].forEach(function (t) { $.CGEventPost(0, $.CGEventCreateMouseEvent($(), t, $.CGPointMake(x, y), 0)); delay(0.05) })
    return 'clicked ' + x + ' ' + y
  }
  return 'no free point'
}'''


def meanwhile(what, name, do):
    """do(), while somebody does `what`; the window with this name is clicked. (what it did, what do() printed)"""
    s, on = still(), '%s/meanwhile%d' % (T, time.time() * 1000)
    p = subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-e', MEANWHILE, what, str(s['numbers'][s['windows'].index(name)]), str(PID), on],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    until(lambda: os.path.exists(on))
    out = do()
    return p.communicate(timeout=30)[0].strip(), out


def between():
    """The person is in TextEdit, with the Finder's window behind it and Chrome's windows behind both."""
    front('Finder')
    front('TextEdit')


def same(name, do, also=None, moves=()):
    """Does a step: the app in front, the keyboard's window and the order of all the windows that were there before and
    are there after must be the same (but for those in `moves`). A new window may be in front for a moment; no other
    window may."""
    global seen
    before, n = seen or still(), len(log())
    with Watch() as w:
        t0 = time.time()
        out = do()
        secs = time.time() - t0
    said, a = log()[n:].strip(), before.get('windows') or []

    def kept(after):
        b = after.get('windows') or []
        return bool(a) and 'error' not in before['keyboard'] and before['app'] == after.get('app') and before['keyboard'] == after.get('keyboard') \
            and [x for x in b if x in a and x not in moves] == [x for x in a if x in b and x not in moves] and b[:1] == a[:1] \
            and all(x.startswith('KIT:') for x in b if x not in a)
    time.sleep(0.3)   # a window that closed can still change the order
    after = look()
    after['keyboard'] = keyboard()
    if not kept(after):
        after = still()
    b = after.get('windows') or []
    new = [x for x in b if x not in a]
    may = {before['numbers'][0]} if a else set()
    if a:
        may |= {x for x, nm in zip(after.get('numbers') or [], b) if nm in new or nm in moves}
        may |= {x for x in [f[0] for f in w.fronts] if x not in before['numbers'] and x not in (after.get('numbers') or [])}
    others = [f for f in w.fronts if f[0] not in may]
    short = {k: v for k, v in before.items() if k != 'numbers'}, {k: v for k, v in after.items() if k != 'numbers'}
    check(name, kept(after) and not others and (also is None or also(out, said)),
          'before %s, after %s, in front meanwhile %s, others %s, printed %r, log %r' % (short + (w.fronts, others, out, said)))
    seen = after
    took = sum(s for x, s in w.fronts if a and x != before['numbers'][0])
    if secs > 10:
        print('      slow: the step took %d s' % secs)
    if new or took:
        print('      in front of the person for %.2f s (watched)%s' % (took, '; ' + said if said else ''), flush=True)
    return out, said


def opened(*words):
    return lambda out, said: 'opened for' in said and all(x in said for x in words)


def stub(folder, name, body):
    os.makedirs(os.path.join(BIN, folder), exist_ok=True)
    p = os.path.join(BIN, folder, name)
    with open(p, 'w') as f:
        f.write('#!/bin/zsh\n' + body)
    os.chmod(p, 0o755)
    return os.path.join(BIN, folder)


# macOS 26 prints "pid"=478. macOS 27 prints it so, with other fields:
MACOS27 = stub('macos27', 'lsappinfo', r'''[[ $1 == info && $3 == pid ]] || exec /usr/bin/lsappinfo "$@"
v=$(/usr/bin/lsappinfo "$@" | grep -oE '[0-9]+' | tail -1)
print -r -- "[ NULL ]  [ NULL ]  "
print -r -- "    bundleID=[ NULL ] "
print -r -- "    pid = $v !cgsConnection !signalled type=[ NULL ]  flavor=[ NULL ]  Version=[ NULL ]  Arch=!!none "
''')
NOTHING = stub('nothing', 'lsappinfo', 'exit 0\n')
NO_WAY = stub('no-way', 'lsappinfo', 'exit 0\n')
stub('no-way', 'osascript', '[[ "$*" == *frontmostApplication* ]] && { print -u2 "no window server"; exit 1 }\nexec /usr/bin/osascript "$@"\n')
# Chrome gives an error to the first two reads after it made the window
SLOW = stub('slow', 'osascript', """sed "s/var w = make('cwin'),/var g0 = get, bad = 2; var w = make('cwin'); get = function (s) { if (bad-- > 0) throw new Error('slow'); return g0(s) }; var/" | /usr/bin/osascript "$@"\n""")
# Chrome never answers after it made the window
DEAF = stub('deaf', 'osascript', """sed "s/var w = make('cwin'),/var w = make('cwin'); get = function (s) { throw new Error('no answer') }; var/" | /usr/bin/osascript "$@"\n""")
# Chrome does not say if it is the app in front
BLIND = stub('blind', 'osascript', """sed "s/prop('pisf'/prop('zzzz'/" | /usr/bin/osascript "$@"\n""")
# Chrome does not say which windows show: the script asks for a property that no window has
UNREAD = stub('unread', 'osascript', """sed "s/prop('pvis'/prop('zzzz'/" | /usr/bin/osascript "$@"\n""")

try:
    # The runner lets osascript control the Finder and System Events, with no question on the screen. The same for
    # Chrome: this Mac is thrown away after the job.
    db = pwd.getpwuid(os.getuid()).pw_dir + '/Library/Application Support/com.apple.TCC/TCC.db'
    cols = 'service,client,client_type,auth_value,auth_reason,auth_version,csreq,policy_id,indirect_object_identifier_type,%s,%s,flags'
    sh('sudo', '-n', '/usr/bin/sqlite3', db, "insert or replace into access (%s) select %s from access where service = 'kTCCServiceAppleEvents' and "
       "indirect_object_identifier = 'com.apple.finder'" % (cols % ('indirect_object_identifier', 'indirect_object_code_identity'), cols % ("'com.google.Chrome'", 'NULL')))

    with open(T + '/profile/Default/Preferences', 'w') as f:
        json.dump({'browser': {'allow_javascript_apple_events': True}}, f)
    chrome = subprocess.Popen([CHROME, '--user-data-dir=' + T + '/profile', '--remote-debugging-port=0', '--no-first-run', '--no-default-browser-check',
                               '--use-mock-keychain', '--window-size=900,600', 'data:text/html,<title>P1</title>P1'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    PID = chrome.pid

    def devtools():
        try:
            with open(T + '/profile/DevToolsActivePort') as f:
                port, path = f.read().split('\n')[:2]
            return int(port), path
        except (OSError, ValueError):
            return None
    at = until(devtools, 60)
    if not at:
        sys.exit('FAIL  Chrome did not start')
    CONN = CDP(*at)
    if not until(lambda: 'P1' in (look().get('windows') or []), 60):
        sys.exit('FAIL  no answer from Chrome: %s' % look())
    with open(T + '/notes.txt', 'w') as f:
        f.write('The notes of a press job.\n')
    sh('open', T + '/A folder')
    sh('open', '-a', 'TextEdit', T + '/notes.txt')
    until(lambda: {'TextEdit', 'Finder', 'P1'} <= set(look().get('windows') or []), 60)
    cw('js', '1')   # the first window that a Chrome makes after its start takes a second or more
    cw('close-window')
    between()
    until(lambda: keyboard() == 'notes.txt')

    # --- a window is made: one Chrome window, then two and a job window ---
    # With one window, Chrome refuses the second place for the new one, so that window goes in front of the new one. This
    # also puts it in front of the apps that are not in front, here the Finder.
    same('made, with one Chrome window, another app in front', lambda: cw('js', '1'), opened('put com.apple.TextEdit back in front'), moves=['P1'])
    chrome_front(named('P1'))
    for i in kits():
        close(i)
    same('made, with one Chrome window, which is in front', lambda: cw('js', '1'), opened('the person was in Chrome'))
    for i in kits():
        close(i)
    make('P2', False)
    between()
    make('JOB', True, windowState='maximized')
    P1, P2, JOB = named('P1'), named('P2'), named('JOB')
    check('JOB is there, made with no focus', still().get('app') == 'TextEdit' and look()['windows'][0] == 'TextEdit', look())
    same('made, another app in front', lambda: cw('js', '1', agent='a1'), opened('put com.apple.TextEdit back in front'))

    # --- JOB is Chrome's first window, behind the person's apps: Chrome must not stay in front with it ---
    up(JOB)
    between()
    s = still()
    check('JOB is the first Chrome window, behind the two apps', s['windows'][:3] == ['TextEdit', 'Finder', 'JOB'], s)
    same('made, JOB first in Chrome', lambda: cw('js', '1', agent='a2'), opened('put com.apple.TextEdit back in front'))
    same('made, JOB first in Chrome, lsappinfo of macOS 27', lambda: cw('js', '1', agent='a3', path=MACOS27), opened('put com.apple.TextEdit back in front'))
    same('made, JOB first in Chrome, lsappinfo gives nothing: NSWorkspace says it', lambda: cw('js', '1', agent='a4', path=NOTHING),
         opened('put com.apple.TextEdit back in front'))
    n = len(log())
    cw('js', '1', agent='a5', path=NO_WAY)
    s, said = still(), log()[n:]
    check('no way to read the app in front: the log says the true reason', 'the app in front could not be read' in said and 'no window server' in said
          and 'no app was in front' not in said, said)
    check('and the Chrome windows keep their order, the new one behind the first', [w for w in s['windows'] if w in ('JOB', 'P1', 'P2')][0] == 'JOB'
          and [w for w in s['windows'] if w not in ('TextEdit', 'Finder')][0] == 'JOB', s)

    # --- Chrome does not say which window is in front: none is raised, and the new one still goes down ---
    between()
    same('made, the front Chrome window cannot be read', lambda: cw('js', '1', agent='a6', path=UNREAD), opened('could not be read, so none was raised'))
    same('made, Chrome gives errors just after it: it is asked again', lambda: cw('js', '1', agent='a7', path=SLOW), opened('put com.apple.TextEdit back in front'))
    n = len(ids())
    same('Chrome gives no answer after it made the window: the app is back, the window closes', lambda: cw('js', '1', agent='a8', path=DEAF),
         lambda out, said: "couldn't open" in said and len(ids()) == n)

    # --- the person goes to Chrome while claude-window still looks: they stay there. Chrome by itself does not ---
    for what, name in (('click', 'a click on a window of Chrome'), ('tab', 'Command-Tab')):
        chrome_front(P2)
        between()
        n = len(log())
        did = meanwhile(what, 'P2', lambda: cw('js', '1', agent='c-' + what))
        s = still()
        check('the person goes to Chrome with %s: it stays in front, with their window' % name, s.get('app') == 'Google Chrome' and s['windows'][0] == 'P2'
              and s['keyboard'].startswith('P2') and 'the person went to Chrome' in log()[n:], (did, s, log()[n:]))
    between()
    n = len(log())
    did = meanwhile('self', 'P2', lambda: cw('js', '1', agent='c-self'))
    s = still()
    check('Chrome comes in front by itself later: the app goes back in front', s.get('app') == 'TextEdit' and s['windows'][0] == 'TextEdit'
          and 'put com.apple.TextEdit back in front 1 time' not in log()[n:] and 'the person went' not in log()[n:], (did, s, log()[n:]))

    # --- Chrome is in front ---
    for i in kits():
        close(i)
    chrome_front(JOB)
    chrome_front(P2)
    same('made, the person in P2, JOB behind it: P2 has the keyboard', lambda: cw('js', '1', agent='b1'), opened('the person was in Chrome', 'behind the Chrome window'))
    kit = kits()[0]
    up(JOB)
    chrome_front(kit)
    same('made, a Claude window in front, JOB behind it', lambda: cw('js', '1', agent='b2'), opened('behind the Claude window that was in front'))

    # --- a Claude window that is in front is not closed and not given out ---
    up(JOB)
    chrome_front(kit)
    before = still()
    check('the Claude window is in front', before['windows'][:2] == ['KIT:' + kit, 'JOB'], before)
    same('its agent is done: it stays, as a spare one', lambda: cw('done', agent='b1'), lambda out, said: os.path.exists(SPARE + '/' + kit))
    same('another agent gets another window', lambda: cw('js', '1', agent='b3'), opened())
    os.utime(SPARE + '/' + kit, (946684800, 946684800))
    same('cleanup does not close it, 30 minutes later', lambda: cw('cleanup'), lambda out, said: kit in ids() and os.path.exists(SPARE + '/' + kit))
    os.remove(SPARE + '/' + kit)
    same('cleanup does not close it with no record', lambda: cw('cleanup'), lambda out, said: kit in ids())
    chrome_front(P2)
    check('Chrome does not say if it is in front: the window is not closed', cw('raw', 'close-win', kit, path=BLIND) == 'front' and kit in ids())
    same('cleanup closes it when it is not in front', lambda: cw('cleanup'), lambda out, said: kit not in ids())

    # --- a Claude window with no record and a page in it ---
    def unowned(agent, click):
        """A Claude window with no record, with a page, in which somebody really clicked, or nobody did."""
        between()
        cw('go', 'data:text/html,<title>order</title>order', agent=agent)
        with open('%s/claude-window-wins/front-test.%s' % (KIT, agent)) as f:
            wid = f.read().split()[0]
        if click:
            chrome_front(wid)
            s = still()
            sh('/usr/bin/osascript', '-l', 'JavaScript', '-e', MEANWHILE.replace("if (l.some", "if (true || l.some"), 'click', str(s['numbers'][s['windows'].index('KIT:' + wid)]), '0', T + '/x')
        for d in ('wins', 'tabs'):
            os.remove('%s/claude-window-%s/front-test.%s' % (KIT, d, agent))
        return wid
    wid = unowned('u1', False)
    same('a page of a session that left no record: cleanup closes the window', lambda: cw('cleanup'), lambda out, said: wid not in ids() and 'with no session' in said)
    wid = unowned('u2', True)
    between()
    n = len(log())
    cw('cleanup')
    check('the person clicked in the page: the window stays, without the name', wid in ids() and wid not in kits() and 'left 1 with no session to the person' in log()[n:], log()[n:])
    close(wid)
    wid = unowned('u3', False)
    chrome_front(wid)
    n = len(log())
    cw('cleanup')
    check('the person has the page in front: the window stays, without the name', wid in ids() and wid not in kits() and 'left 1 with no session to the person' in log()[n:], log()[n:])
    close(wid)

    # --- each other step, with Chrome in front and with another app in front ---
    cw('agent-done', 'b2')
    cw('agent-done', 'b3')
    for where in ('Chrome in front', 'another app in front'):
        if where == 'Chrome in front':
            chrome_front(P2)
        else:
            between()
        for g in ('g1', 'g2', 'g3', 'g4'):
            cw('js', '1', agent=g)
        same('%s: go, text and js' % where, lambda: cw('go', 'about:blank#a', agent='g1') + cw('text', agent='g1') + cw('js', 'document.title', agent='g1'))
        same('%s: done, the window becomes a spare one' % where, lambda: cw('done', agent='g1'), lambda out, said: 'given back; 1 spare' in said)
        same('%s: a spare window is taken' % where, lambda: cw('js', '1', agent='g5'), lambda out, said: 'taken by an agent' in said)
        same('%s: an agent stops' % where, lambda: cw('agent-done', 'g2'), lambda out, said: 'given back; 1 spare' in said)
        cw('done', agent='g3')
        cw('done', agent='g4')
        same('%s: the fourth spare window closes' % where, lambda: cw('done', agent='g5'), lambda out, said: 'closed when given back' in said)
        k = kits()
        rect = cw('raw', 'rect', k[0]).split()
        cw('raw', 'rect', k[1], *rect)
        same('%s: cleanup moves a window' % where, lambda: cw('cleanup'), lambda out, said: cw('raw', 'rect', k[1]).split() != rect)
        os.utime(os.path.join(SPARE, k[0]), (946684800, 946684800))
        if where != 'Chrome in front':
            up(k[0])   # the first of Chrome's windows, behind the person's apps
            between()
        same('%s: cleanup closes a spare window nobody took' % where, lambda: cw('cleanup'), lambda out, said: 'nobody took' in said and k[0] not in ids())
        os.remove(os.path.join(SPARE, k[1]))
        same('%s: cleanup closes a window with no record' % where, lambda: cw('cleanup'), lambda out, said: 'with no session' in said and kits() == k[2:])
    same('the switch goes off, every Claude window closes', lambda: cw('close-window'), lambda out, said: not kits())

    # --- PROBE: a dialog of a program that is not in front, on top of the app in front ---
    DIALOG = '''ObjC.import('AppKit')
function run() {
  var app = $.NSApplication.sharedApplication
  app.setActivationPolicy(1)
  var w = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer($.NSMakeRect(200, 300, 400, 150), 1, 2, false)
  w.title = 'Permission'
  w.orderFrontRegardless
  for (var i = 0; i < 600; i++) delay(0.1)
}'''
    between()
    dialog = subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-e', DIALOG])
    time.sleep(3)
    print('PROBE dialog before', still()); cw('js', '1', agent='d1'); print('PROBE dialog after', still())
    VARIANTS = {'event': "var e = D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(fc('misc'), fc('actv'), D.descriptorWithProcessIdentifier(Number(a[1])), -1, 0); e.sendEventWithOptionsTimeoutError(1, 2, Ref())",
                'running0': '$.NSRunningApplication.runningApplicationWithProcessIdentifier(Number(a[1])).activateWithOptions(0)',
                'running1': '$.NSRunningApplication.runningApplicationWithProcessIdentifier(Number(a[1])).activateWithOptions(1)',
                'hidechrome': '$.NSRunningApplication.runningApplicationWithProcessIdentifier(PID).hide'}
    te = sh('pgrep', '-x', 'TextEdit').split()[0]
    for name, code in VARIANTS.items():
        dialog.kill(); between()
        dialog = subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-e', DIALOG]); time.sleep(3)
        step("make('cwin')"); time.sleep(1); b = still(); r = step(code, te); time.sleep(1)
        print('PROBE', name, 'chrome in front:', b.get('app'), b.get('windows'), '->', r, still(), flush=True)
    step('$.NSRunningApplication.runningApplicationWithProcessIdentifier(PID).unhide')
    dialog.kill()
    time.sleep(1)

    # --- no Chrome window shows ---
    between()
    for i in ids():
        step("set(prop('pmnd', W(a[1])), D.descriptorWithBoolean(true))", i)
    until(lambda: look().get('windows') == ['TextEdit', 'Finder'])
    n = len(log())
    cw('js', '1', agent='m1')
    s = still()
    check('made, every Chrome window minimized: none comes back, the app stays in front', s.get('app') == 'TextEdit' and s['windows'][0] == 'TextEdit'
          and not {'P1', 'P2', 'JOB'} & set(s['windows']) and 'no Chrome window showed before' in log()[n:], (s, log()[n:]))
    for i in ids():
        step("set(prop('pmnd', W(a[1])), D.descriptorWithBoolean(false))", i)
    until(lambda: {'P1', 'P2', 'JOB'} <= set(look().get('windows') or []))
    between()
    step('$.NSRunningApplication.runningApplicationWithProcessIdentifier(PID).hide')
    until(lambda: look().get('windows') == ['TextEdit', 'Finder'])
    same('made, Chrome hidden: it is hidden again', lambda: cw('js', '1 + 1', agent='h1'), lambda out, said: 'hidden again' in said and '2' in out)
    same('Chrome hidden: a page of a Claude window still answers', lambda: cw('js', 'document.readyState', agent='h1'), lambda out, said: out == 'complete')

    # --- Chrome does not run: claude-window starts it hidden, and the windows that it restores stay hidden ---
    # It is the runner's own Chrome, as claude-window starts no other. It quits with one window, W1, and restores it.
    chrome.kill()
    chrome.wait()
    base = pwd.getpwuid(os.getuid()).pw_dir + '/Library/Application Support/Google/Chrome'
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base + '/Default')
    open(base + '/First Run', 'w').close()
    with open(base + '/Default/Preferences', 'w') as f:
        json.dump({'browser': {'allow_javascript_apple_events': True}, 'session': {'restore_on_startup': 1}}, f)
    with open(T + '/w1.html', 'w') as f:
        f.write('<title>W1</title>W1')

    def main_chrome():
        global PID
        rows = [l.split(None, 1) for l in sh('ps', '-axww', '-o', 'pid=,args=').splitlines()]
        PID = next((int(r[0]) for r in rows if len(r) > 1 and (r[1] + ' ').startswith(CHROME + ' ')), 0)
        return PID
    sh('open', '-b', 'com.google.Chrome', T + '/w1.html')
    until(main_chrome, 60)
    until(lambda: 'W1' in [name for i, name in chromes()], 60)
    time.sleep(3)   # Chrome writes its session a moment after a change
    step("send('aevt', 'quit', {})")
    until(lambda: not main_chrome(), 60)
    shutil.rmtree(KIT)
    os.makedirs(KIT)
    between()
    before, n = still(), len(log())
    with Watch() as w:
        out = cw('js', '1 + 1', own=True)
    main_chrome()
    s = still()
    check('Chrome did not run: it is started, the window is made, and nothing of Chrome shows', s.get('windows') == before['windows'] == ['TextEdit', 'Finder'] and s['app'] == 'TextEdit'
          and out.endswith('2') and 'started it hidden' in log()[n:] and 'hidden again' in log()[n:], (before, s, out, log()[n:], w.fronts))
    check('and it had restored its window', 'W1' in [name for i, name in chromes()], chromes())
finally:
    sh('killall', 'Google Chrome')
    sh('killall', 'TextEdit')
    shutil.rmtree(T, ignore_errors=True)

print('\n%d failed' % len(failed) if failed else '\nall passed')
sys.exit(1)
