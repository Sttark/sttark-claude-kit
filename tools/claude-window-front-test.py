#!/usr/bin/python3
"""Tests that no step of claude-window changes which app, which window and which other windows are in front, with a real
Chrome on a real screen. It takes the screen, so it runs only on a GitHub runner; on a person's Mac it skips.

It starts its own Chrome (its own user data folder; STTARK_WINDOW_CHROME points claude-window at it) with two windows of
the person, P1 and P2, and opens TextEdit and a Finder window as the person's other apps. JOB is a maximized window that
another program made with no focus (Chrome's Target.createTarget with background, as an extension's focused: false).
SMALL is a window of the person beside P1, which it does not overlap.
Before and after each step it reads the windows on the screen, front to back, over all apps (CGWindowList), the app in
front, and the window that has the keyboard (Accessibility). While the step runs, a watcher reads the front window every
few milliseconds: only the window that was in front, or the new one, may be there. After each step no Claude window may be
over a window of the person, but for one that was so before.

The cases: a window is made with another app in front, with Chrome in front, with one Chrome window, with SMALL in front
of P1, with JOB as Chrome's first window, with a Claude window in front and JOB behind it, with a question of Chrome on the
screen, with every Chrome window minimized, with Chrome hidden (and then shown again), with no Chrome window;
with no way to read the app in front, and with no way to read Chrome's front window;
a window is taken (also one that is over a window of the person), used, given back, moved and closed; a page that got a
key gets an address, opens a tab or closes, which makes Chrome bring its window in front (also a key that the person typed
while the window was made); and a Claude window that is in front is not closed or given out.
The second half runs as claude-window-person-test.py, on a runner of its own: the person goes to Chrome while
claude-window still looks (they stay there) or to another app (that one goes back in front), or Chrome comes in front by
itself (it does not stay); a window has no record (a blank one closes, one with a page is left to the person); and Chrome
does not run (it starts hidden, and its restored windows stay hidden, but not when the person goes to it, also before
its first window; when they show, no Claude window is over the person's); and they click a Claude window just after its page
brought it in front (it stays).
Prints each case; exits 1 if any fails.
Run: python3 tools/test.py claude-window-front-test (on a runner)"""
import base64, functools, glob, http.server, json, os, pwd, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time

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
HOME = pwd.getpwuid(os.getuid()).pw_dir   # the runner's own; HOME in the environment is the test's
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


PERSON = globals().get('PERSON', False)   # claude-window-person-test.py sets it: the other half of the checks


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


class Pages(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


with open(T + '/order.html', 'w') as f:
    f.write('<title>order</title>A press order')
SITE = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Pages, directory=T))
threading.Thread(target=SITE.serve_forever, daemon=True).start()
PAGE = 'http://127.0.0.1:%d/order.html' % SITE.server_port


class CDP(object):
    """Chrome's DevTools connection: a websocket, with only what this test needs."""
    def __init__(self, port, path):
        self.s, self.n, self.port = socket.create_connection(('127.0.0.1', port), 20), 0, port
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
  var mine = (PID && get(prop('ID  ', every('cwin'))) || []).map(function (i) {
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


def screen_names():
    """The app of each window on the screen, front to back, also of those that Chrome does not list."""
    return sh('/usr/bin/osascript', '-l', 'JavaScript', '-e', SCREEN + "function run() { return screen().map(function (w) { return w.kCGWindowOwnerName }).join('\\n') }").split('\n')


def keyboard():
    return sh('/usr/bin/osascript', '-e', 'tell application "System Events" to get name of (value of attribute "AXFocusedWindow" of (first process whose frontmost is true))')


def still():
    """look(), when two looks one after the other are the same, and the window with the keyboard. For a moment after a
    window comes in front, no window has the keyboard: that is not still yet."""
    last = [None]

    def same():
        s = look()
        ok = 'app' in s and s == last[0]
        last[0] = s
        return ok

    def typed():
        last[0]['keyboard'] = keyboard()
        return 'error' not in last[0]['keyboard']
    until(same, 20)
    until(typed, 5)
    return last[0]


# A GitHub runner can stand still for up to a second, for this watcher and for the hide that macOS has to do. That time says
# nothing about claude-window, so the clock here counts at most 50 ms from one look to the next.
WATCH = SCREEN + '''function run(a) {
  var fm = $.NSFileManager.defaultManager, last = 0, out = [], clock = 0, seen = Date.now()
  function tick() { var now = Date.now(); clock += Math.min(50, now - seen); seen = now }
  fm.createFileAtPathContentsAttributes(a[0] + '.on', $(), $())
  while (!fm.fileExistsAtPath(a[0])) {
    var w = screen()[0], n = w ? w.kCGWindowNumber : 0
    tick()
    if (n !== last) { out.push(clock + ' ' + n); last = n }
    delay(0.005)
  }
  tick()
  out.push(clock + ' 0')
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
        env['HOME'] = HOME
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


def url(i):
    return read("return get(prop('URL ', prop('acTa', W(a[1]))))", i)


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
# is in front again, and 0.3 s later. click: a click on the window with this number; at: a click at this point; tab:
# Command-Tab; tab held: the same, while Chrome stands still and gives claude-window no answer; self: Chrome comes to the
# front by itself, also some time after a click ("click self 0.2"); click undone: a click on that window, and then the app
# that was in front comes back by itself, as macOS can do when claude-window hides Chrome at that moment.
# start 200: a click at this point 200 ms after the process of a Chrome that did not run is there; it says if Chrome had a
# window by then.
MEANWHILE = SCREEN + '''ObjC.import('AppKit')
function run(a) {
  var what = a[0].split(' '), num = Number(a[1]), pid = Number(a[2]), old = screen().map(function (w) { return w.kCGWindowNumber }), t0 = Date.now()
  $.NSFileManager.defaultManager.createFileAtPathContentsAttributes(a[3], $(), $())
  while (Date.now() - t0 < 20000) {
    var l = screen()
    if (what[0] === 'start') { if (Number($.NSRunningApplication.runningApplicationsWithBundleIdentifier('com.google.Chrome').count)) break }
    else if (l.some(function (w) { return old.indexOf(w.kCGWindowNumber) < 0 }) && l[0].kCGWindowNumber === old[0]) break
    delay(0.01)
  }
  delay(what[0] === 'start' ? what[1] / 1000 : what[0] !== 'self' && (what.indexOf('self') > 0 || what[1] === 'held' || what[1] === 'undone') ? 0.1 : 0.3)   // two steps must fit in the time that claude-window looks
  function key(code, down, flags) { var e = $.CGEventCreateKeyboardEvent($(), code, down); $.CGEventSetFlags(e, flags); $.CGEventPost(0, e); delay(0.06) }
  function press(x, y) { [5, 1, 2].forEach(function (t) { $.CGEventPost(0, $.CGEventCreateMouseEvent($(), t, $.CGPointMake(x, y), 0)); delay(0.05) }); return 'clicked ' + x + ' ' + y }
  function click() {
    l = screen()
    function top(x, y) { return (l.filter(function (w) { var b = w.kCGWindowBounds; return x >= b.X && x < b.X + b.Width && y >= b.Y && y < b.Y + b.Height })[0] || {}).kCGWindowNumber }
    var b = l.filter(function (w) { return w.kCGWindowNumber === num })[0].kCGWindowBounds
    for (var y = b.Y + b.Height - 20; y > b.Y + 150; y -= 10) for (var x = b.X + 20; x < b.X + b.Width - 20; x += 10) if (top(x, y) === num) return press(x, y)
    return 'no free point'
  }
  var did = []
  ObjC.bindFunction('kill', ['int', ['int', 'int']])
  if (what[1] === 'held') { $.kill(pid, 17); delay(0.1) }   // SIGSTOP; by then claude-window asked Chrome something, and waits
  if (what[0] === 'tab') { key(55, true, 0x100000); key(48, true, 0x100000); key(48, false, 0x100000); key(55, false, 0); did.push('tab') }
  if (what[1] === 'held') { delay(0.05); $.kill(pid, 19); did.push('held') }   // SIGCONT
  if (what[0] === 'click') { for (var c = click(), i = 0; c === 'no free point' && i < 40; i++) { delay(0.05); c = click() } did.push(c) }   // another window can cover it for a moment
  if (what[1] === 'undone') {
    var left = $.NSRunningApplication.runningApplicationsWithBundleIdentifier('com.apple.TextEdit').objectAtIndex(0).processIdentifier
    $.NSAppleEventDescriptor.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(0x6d697363, 0x61637476,
      $.NSAppleEventDescriptor.descriptorWithProcessIdentifier(left), -1, 0).sendEventWithOptionsTimeoutError(1, 2, Ref())
    did.push('undone')
  }
  if (what[0] === 'start') did.push(screen().some(function (w) { return w.kCGWindowOwnerName === 'Google Chrome' }) ? 'Chrome had a window' : 'Chrome had no window yet')
  if (what[0] === 'at' || what[0] === 'start') did.push(press(Number(a[4]), Number(a[5])))
  if (what.indexOf('self') >= 0) {
    for (var k = 0; k < 100 && num && screen()[0].kCGWindowNumber !== num; k++) delay(0.01)   // the app that was clicked is in front
    delay(Number(what[what.length - 1]) || 0)
    var e = $.NSAppleEventDescriptor.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(0x6d697363, 0x61637476,
      $.NSAppleEventDescriptor.descriptorWithProcessIdentifier(pid), -1, 0)
    e.sendEventWithOptionsTimeoutError(1, 2, Ref())
    did.push('self')
  }
  return did.join(', ')
}'''


def meanwhile(what, name, do, at=()):
    """do(), while somebody does `what`; the window with this name is clicked. (what it did, what do() printed)"""
    s, on = still(), '%s/meanwhile%d' % (T, time.time() * 1000)
    p = subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-e', MEANWHILE, what, str(s['numbers'][s['windows'].index(name)]), str(PID), on] + [str(x) for x in at],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    until(lambda: os.path.exists(on))
    out = do()
    return p.communicate(timeout=30)[0].strip(), out


def keys(code, secs):
    """The person presses this key again and again. (the process)"""
    return subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-e', '''ObjC.import('CoreGraphics')
function run(a) { for (var t0 = Date.now(); Date.now() - t0 < a[1] * 1000;) [true, false].forEach(function (d) { $.CGEventPost(0, $.CGEventCreateKeyboardEvent($(), Number(a[0]), d)); delay(0.01) }) }''', str(code), str(secs)])


def key_in(url):
    """Each page whose address starts with this gets a key, as from a person; its window stays where it is."""
    for t in CONN.call('Target.getTargets')['targetInfos']:
        if t['type'] == 'page' and t['url'].startswith(url):
            c = CDP(CONN.port, '/devtools/page/' + t['targetId'])
            c.call('Input.dispatchKeyEvent', type='keyDown', text='a', key='a', code='KeyA')
            c.call('Input.dispatchKeyEvent', type='keyUp', key='a', code='KeyA')
            c.s.close()


def click(what, num, *at):
    """The same click, at once."""
    return sh('/usr/bin/osascript', '-l', 'JavaScript', '-e', MEANWHILE.replace('if (l.some', 'if (true || l.some').replace(': 0.3)', ': 0)'), what, str(num), '0', T + '/x', *[str(x) for x in at])


# A panel above all windows for 30 s, with its middle at this point, as an app's palette or a notice. A click on it
# changes no app in front.
PANEL = '''import AppKit
let a = CommandLine.arguments.dropFirst().map { Double($0)! }, app = NSApplication.shared
app.setActivationPolicy(.accessory)
let w = NSPanel(contentRect: NSRect(x: a[0] - 60, y: NSScreen.screens[0].frame.height - a[1] - 30, width: 120, height: 60), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
w.level = .statusBar
w.hidesOnDeactivate = false
w.backgroundColor = .systemYellow
w.orderFrontRegardless()
DispatchQueue.main.asyncAfter(deadline: .now() + 30) { exit(0) }
app.run()
'''


def panel_at(x, y):
    with open(T + '/panel.swift', 'w') as f:
        f.write(PANEL)
    said = sh('/usr/bin/swiftc', '-o', T + '/panel', T + '/panel.swift', timeout=120)
    p = subprocess.Popen([T + '/panel', str(x), str(y)])
    check('a panel is above a window of Chrome', until(lambda: under(x, y)[:2] == ['panel 25', 'Google Chrome 0']), (said, under(x, y), p.poll()))
    return p


def under(x, y):
    """What is at a point, front to back, without the Dock: ['<app> <layer>', ...]."""
    out = sh('/usr/bin/osascript', '-l', 'JavaScript', '-e', '''ObjC.import('CoreGraphics')
function run(a) {
  var x = Number(a[0]), y = Number(a[1])
  return JSON.stringify(ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (w) { var b = w.kCGWindowBounds
    return w.kCGWindowOwnerName !== 'Dock' && x >= b.X && x < b.X + b.Width && y >= b.Y && y < b.Y + b.Height }).map(function (w) { return w.kCGWindowOwnerName + ' ' + w.kCGWindowLayer }))
}''', str(x), str(y))
    try:
        return json.loads(out)
    except ValueError:
        return [out]


def dock_icon(name='Google Chrome'):
    """The middle of an app's icon in the Dock, or nothing."""
    out = sh('/usr/bin/osascript', '-e', 'tell application "System Events" to get {position, size} of UI element "%s" of list 1 of process "Dock"' % name)
    try:
        x, y, w, h = [int(v) for v in out.split(',')]
        return x + w // 2, y + h // 2
    except ValueError:
        return ()


def covers(windows):
    """The Claude windows that are over a window of the person: [name, ...] front to back is what look() gives."""
    last = max([k for k, x in enumerate(windows) if x in THEIRS] or [-1])
    return {x for x in windows[:last + 1] if x.startswith('KIT:')}


THEIRS = ('P1', 'P2', 'JOB', 'SMALL', 'ASKS', 'order')


def hide(v):
    step('$.NSRunningApplication.runningApplicationWithProcessIdentifier(PID).%s' % ('hide' if v else 'unhide'))
    until(lambda: bool([x for x in look().get('windows') or [] if x not in ('TextEdit', 'Finder')]) != v)


def between():
    """The person is in TextEdit, with the Finder's window behind it and Chrome's windows behind both."""
    front('Finder')
    front('TextEdit')


def same(name, do, also=None, moves=(), low=True):
    """Does a step: the app in front, the keyboard's window and the order of all the windows that were there before and
    are there after must be the same (but for those in `moves`). A new window may be in front for a moment; no other
    window may. low: no Claude window that is new or in `moves` is over a window of the person after it."""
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
            and all(x.startswith('KIT:') for x in b if x not in a) and not (low and covers(b) - {x for x in covers(a) if x not in moves})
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


# The app in front cannot be read
NO_WAY = stub('no-way', 'osascript', """sed 's/^function start(on) {.*/function start(on) { return 0/' | /usr/bin/osascript "$@"\n""")
# Chrome gives an error to the first two reads after it made the window
SLOW = stub('slow', 'osascript', """sed "s/var w = make('cwin'),/var g0 = get, bad = 2; var w = make('cwin'); get = function (s) { if (bad-- > 0) throw new Error('slow'); return g0(s) }; var/" | /usr/bin/osascript "$@"\n""")
# A slow Mac: the new window goes down 2 seconds late
LATE = stub('late', 'osascript', """sed 's/^    down()$/    delay(2); down()/' | /usr/bin/osascript "$@"\n""")
# claude-window looks for 4 s after a page brought its window in front
LONG = stub('long', 'osascript', """sed 's/Date.now() + 500$/Date.now() + 4000/; s/Date.now() + 500,/Date.now() + 4000,/' | /usr/bin/osascript "$@"\n""")
# The person goes to the Finder after claude-window read the app in front, and before the script that makes the window
GAP = stub('gap', 'osascript', '''s=$(cat)
[[ $s == *"var w = make('cwin')"* ]] && { /usr/bin/open -a Finder; sleep 0.7 }
print -r -- "$s" | /usr/bin/osascript "$@"
''')
# Chrome never answers after it made the window
DEAF = stub('deaf', 'osascript', """sed "s/var w = make('cwin'),/var w = make('cwin'); get = function (s) { throw new Error('no answer') }; var/" | /usr/bin/osascript "$@"\n""")
# Chrome does not say if it is the app in front
BLIND = stub('blind', 'osascript', """sed "s/prop('pisf'/prop('zzzz'/" | /usr/bin/osascript "$@"\n""")
# Chrome does not say which windows show: the script asks for a property that no window has
UNREAD = stub('unread', 'osascript', """sed "s/prop('pALL'/prop('zzzz'/" | /usr/bin/osascript "$@"\n""")

try:
    # The runner lets osascript control the Finder and System Events, with no question on the screen. The same for
    # Chrome: this Mac is thrown away after the job.
    db = HOME + '/Library/Application Support/com.apple.TCC/TCC.db'
    cols = 'service,client,client_type,auth_value,auth_reason,auth_version,csreq,policy_id,indirect_object_identifier_type,%s,%s,flags'
    sh('sudo', '-n', '/usr/bin/sqlite3', db, "insert or replace into access (%s) select %s from access where service = 'kTCCServiceAppleEvents' and "
       "indirect_object_identifier = 'com.apple.finder'" % (cols % ('indirect_object_identifier', 'indirect_object_code_identity'), cols % ("'com.google.Chrome'", 'NULL')))

    # Chrome's icon stays in the Dock, so it is there before Chrome runs, and no recent apps, which move the icons as apps
    # start and quit. This comes first, as the Dock needs a moment to come up.
    sh('defaults', 'write', 'com.apple.dock', 'persistent-apps', '-array-add', '<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key>'
       '<string>/Applications/Google Chrome.app</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>', env=dict(os.environ, HOME=HOME))
    sh('defaults', 'write', 'com.apple.dock', 'show-recents', '-bool', 'false', env=dict(os.environ, HOME=HOME))
    sh('killall', 'Dock')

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

    if not PERSON:
        # --- a window is made: one Chrome window, then two and a job window ---
        same('made, with one Chrome window, another app in front', lambda: cw('js', '1'), opened('put com.apple.TextEdit back in front'))
        cw('done')
        kit = 'KIT:' + kits()[0]
        for v in ('false', 'true'):   # off the screen and back: over the Finder, but not over the app in front
            step("set(prop('pvis', W(a[1])), D.descriptorWithBoolean(%s))" % v, kit[4:])
        s = still()
        check('a spare window is over the one Chrome window, with the Finder between them', s['windows'] == ['TextEdit', kit, 'Finder', 'P1'], s)
        same('it is taken: it goes behind that window, which stays behind the Finder', lambda: cw('js', '1'), lambda out, said: 'taken by a session' in said, moves=[kit])
        chrome_front(named('P1'))
        for i in kits():
            close(i)
        same('made, with one Chrome window, which is in front', lambda: cw('js', '1'), opened('the person was in Chrome'))
        # --- the person's front window is a small one beside their other window: the new window may not be over that one ---
        for i in kits():
            close(i)
        make('SMALL', False, left=905, top=40, width=300, height=500)
        between()
        same('made, a small window in front beside P1, another app in front', lambda: cw('js', '1', agent='s1'), opened('behind all Chrome windows'))
        for i in kits():
            close(i)
        chrome_front(named('SMALL'))
        same('made, the person in a small window beside P1', lambda: cw('js', '1', agent='s2'), opened('the person was in Chrome', 'behind all Chrome windows'))
        same('and one more', lambda: cw('js', '1', agent='s3'), opened('behind all Chrome windows'))
        for i in kits() + [named('SMALL')]:
            close(i)

        # --- a question of Chrome on the screen has a place too: the new window goes as low as Chrome lets it, and none is raised ---
        with open(T + '/asks.html', 'w') as f:
            f.write("<title>ASKS</title><script>navigator.geolocation.getCurrentPosition(function () {})</script>")
        CONN.call('Target.createTarget', url=PAGE.replace('order.html', 'asks.html'), newWindow=True, background=False)
        until(lambda: 'ASKS' in [n for i, n in chromes()] and int(read("return get(prop('pidx', W(a[1])))", named('ASKS')) or 0) > 1)
        between()
        n = len(log())
        cw('js', '1', agent='q1')
        s = screen_names()
        check('made, Chrome asks a question: the new window is behind its window, and the log says what it is still over', s[:3] == ['TextEdit', 'Finder', 'Google Chrome']
              and [c[1] for c in chromes()] == ['ASKS', 'Claude', 'P1'] and "still over 1 of the person's windows" in log()[n:], (s, chromes(), log()[n:]))
        for i in kits() + [named('ASKS')]:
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
        n = len(log())
        cw('js', '1', agent='a5', path=NO_WAY)
        s, said = still(), log()[n:]
        check('no way to read the app in front: the log says it', 'the app in front could not be read' in said, said)
        check('and the Chrome windows keep their order, the new one behind them', [w for w in s['windows'] if w in ('JOB', 'P1', 'P2')][0] == 'JOB'
              and not covers(s['windows']), s)

        # --- Chrome does not say which window is in front: none is raised, and the new one still goes down ---
        between()
        same('made, the front Chrome window cannot be read', lambda: cw('js', '1', agent='a6', path=UNREAD), opened('could not be read, so none was raised'), low=False)
        cw('done', agent='a6')
        for i in kits():
            close(i)
        same('made, Chrome gives errors just after it: it is asked again', lambda: cw('js', '1', agent='a7', path=SLOW), opened('put com.apple.TextEdit back in front'))
        n = len(ids())
        same('Chrome gives no answer after it made the window: the app is back, the window closes', lambda: cw('js', '1', agent='a8', path=DEAF),
             lambda out, said: "couldn't open" in said and len(ids()) == n)

        # --- Chrome is in front ---
        for i in kits():
            close(i)
        chrome_front(JOB)
        chrome_front(P2)
        same('made, the person in P2, JOB behind it: P2 has the keyboard', lambda: cw('js', '1', agent='b1'), opened('the person was in Chrome', 'behind all Chrome windows'))
        kit = kits()[0]
        up(JOB)
        chrome_front(kit)
        same('made, a Claude window in front, JOB behind it', lambda: cw('js', '1', agent='b2'), opened('behind all Chrome windows', 'a Claude window was in front'))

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
            same('%s: go, text and js' % where, lambda: cw('go', PAGE, agent='g1') + cw('text', agent='g1') + cw('js', 'document.title', agent='g1'),
                 lambda out, said: out == 'order\n' + PAGE + 'A press orderorder')
            same('%s: done, the window becomes a spare one' % where, lambda: cw('done', agent='g1'), lambda out, said: 'given back; 1 spare' in said)
            same('%s: a spare window is taken' % where, lambda: cw('js', '1', agent='g5'), lambda out, said: 'taken by an agent' in said)
            cw('done', agent='g5')
            it = os.listdir(SPARE)[0]
            up(it)
            if where == 'Chrome in front':
                chrome_front(P2)
            else:
                between()
            check('%s: a spare window is over a window of the person' % where, 'KIT:' + it in covers(still()['windows']), look())
            same('%s: it is taken, and goes behind them' % where, lambda: cw('js', '1', agent='g5'), lambda out, said: 'taken by an agent' in said, moves=['KIT:' + it])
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

        # --- a page that got a key: Chrome brings its window in front when it gets its address or opens a tab ---
        def typed(*a, **k):   # Tab goes from the address bar of the new window, which has the keyboard for a moment, into its page
            p = keys(48, 3)
            time.sleep(0.3)
            out = cw(*a, **k)
            p.wait()
            return out
        chrome_front(P2)
        same('the person types in P2 while a window is made: its page load leaves it behind', lambda: typed('go', PAGE, agent='k0', path=LATE),
             lambda out, said: PAGE in out and 'so it got a new blank tab' in said)
        cw('close-window')
        for where in ('Chrome in front', 'another app in front'):
            if where == 'Chrome in front':
                chrome_front(P2)
            else:
                between()
            cw('js', '1', agent='k1')
            kit = 'KIT:' + kits()[0]
            back = lambda out, said: 'put it behind again 1 time' in said and ('put com.apple.TextEdit back' in said) == (where != 'Chrome in front')
            same('%s: go, the blank page got a key' % where, lambda: (key_in('chrome://'), cw('go', PAGE, agent='k1'))[1], lambda out, said: PAGE in out and back(out, said), moves=[kit])
            same('%s: js opens a tab, the page got a key' % where, lambda: (key_in(PAGE), cw('js', "window.open('%s?2'); 7" % PAGE, agent='k1'))[1],
                 lambda out, said: out == '7' and back(out, said), moves=[kit])
            same('%s: js opens no tab, the page got a key' % where, lambda: (key_in(PAGE), cw('js', '7', agent='k1'))[1], lambda out, said: out == '7' and not said)
            same('%s: done, the page got a key' % where, lambda: (key_in(PAGE), cw('done', agent='k1'))[1], lambda out, said: 'given back; 1 spare' in said)
            cw('close-window')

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
        order = [x for x in still()['windows'] if x in THEIRS]
        hide(True)
        same('made, Chrome hidden: it is hidden again', lambda: cw('js', '1 + 1', agent='h1'), lambda out, said: 'hidden again' in said and '2' in out)
        # the new tab still loads for a moment, on a slow runner also after the window is made
        same('Chrome hidden: a page of a Claude window answers, and loads to its end', lambda: until(lambda: cw('js', 'document.readyState', agent='h1') == 'complete'), lambda out, said: out)
        hide(False)
        s = still()
        check('Chrome shows again: its windows have the order they had, the new one behind them', [x for x in s['windows'] if x in THEIRS] == order and not covers(s['windows'])
              and ''.join(s['windows']).count('KIT:') == 2, (order, s))
        for i in ids():
            close(i)
        until(lambda: not ids())
        same('made, Chrome has no window', lambda: cw('js', '1', agent='n1'), opened('no Chrome window showed before'))
    else:
        make('P2', False)
        # --- a page that got a key brings its window in front, it goes back, and then the person clicks it: it stays ---
        chrome_front(named('P2'))
        cw('js', '1', agent='k1')
        kit, r = kits()[0], [int(x) for x in cw('raw', 'rect', kits()[0]).split()]
        cw('raw', 'rect', kit, r[0] + 60, r[1] + 60, r[2] + 60, r[3] + 60)   # a part of it shows beside P2
        s, n, did = still(), len(log()), []
        num = s['numbers'][s['windows'].index('KIT:' + kit)]
        key_in('chrome://')
        t = threading.Thread(target=lambda: (until(lambda: glob.glob('/tmp/claude-window-keep.*/state')), time.sleep(1.5), did.append(click('click', num))))
        t.start()
        out = cw('go', PAGE, agent='k1', path=LONG)
        t.join()
        s = still()
        check('a page load brings its window in front, it goes back, and the person clicks it: it stays', s.get('app') == 'Google Chrome' and s['windows'][0] == 'KIT:' + kit and PAGE in out
              and 'put it behind again 1 time' in log()[n:] and 'then the person went to it' in log()[n:], (did, s, out, log()[n:]))
        cw('close-window')
        between()
        make('JOB', True, windowState='maximized')
        P1, P2, JOB = named('P1'), named('P2'), named('JOB')
        check('JOB is there, made with no focus', still().get('app') == 'TextEdit' and look()['windows'][0] == 'TextEdit', look())

        # --- the person goes to Chrome while claude-window still looks: they stay there. Chrome by itself does not ---
        for what, name in (('click', 'a click on a window of Chrome'), ('tab', 'Command-Tab'), ('tab held', 'Command-Tab while Chrome gives no answer'), ('at', 'a click on its icon in the Dock')):
            chrome_front(P2)
            between()
            n, icon = len(log()), dock_icon()
            did = meanwhile(what, 'P2', lambda: cw('js', '1', agent='c-' + what.replace(' ', '-')), icon)
            s = still()
            check('the person goes to Chrome with %s: it stays in front, with their window' % name, s.get('app') == 'Google Chrome' and s['windows'][0] == 'P2'
                  and s['keyboard'].startswith('P2') and 'the person went to Chrome' in log()[n:], (icon, did, s, log()[n:]))
        for what, name, at in (('self', 'by itself later', ()), ('click self 0.2', 'by itself just after a click in the person\'s own window', ()),
                               ('at self 0.2', 'by itself just after a click on the menu bar', (600, 12)),
                               ('at self 0.1', 'by itself just after a click on a panel above a window of Chrome', (850, 640))):
            between()
            n = len(log())
            panel = panel_at(*at) if 'panel' in name else None
            did = meanwhile(what, 'TextEdit', lambda: cw('js', '1', agent='c-self'), at)
            s = still()
            check('Chrome comes in front %s: the app goes back in front' % name, s.get('app') == 'TextEdit' and s['windows'][0] == 'TextEdit'
                  and 'opened for' in log()[n:] and ('click' not in what and 'at' not in what or 'clicked' in did[0])
                  and 'put com.apple.TextEdit back in front 1 time' not in log()[n:] and 'the person went' not in log()[n:], (did, s, log()[n:]))
            if panel:
                panel.kill()
            cw('done', agent='c-self')
            for i in kits():
                close(i)
        between()
        n = len(log())
        did = meanwhile('click self 0.1', 'Finder', lambda: cw('js', '1', agent='c-other'))
        s = still()
        check('the person goes to another app, then Chrome comes in front by itself: that app goes back in front', s.get('app') == 'Finder' and s['windows'][0] == 'Finder'
              and 'the person went to another app' in log()[n:], (did, s, log()[n:]))

        between()
        n = len(log())
        did = meanwhile('click undone', 'Finder', lambda: cw('js', '1', agent='c-undone'))
        s = still()
        check('the person goes to another app, and the app that they left comes back by itself: they stay in the other one', s.get('app') == 'Finder' and s['windows'][0] == 'Finder'
              and 'undone' in did[0] and 'the person went to another app' in log()[n:], (did, s, log()[n:]))

        between()
        n = len(log())
        cw('js', '1', agent='c-gap', path=GAP)
        s = still()
        check('the person goes to another app just before the window is made: they stay there', s.get('app') == 'Finder' and s['windows'][0] == 'Finder'
              and 'the person went to another app' in log()[n:], (s, log()[n:]))

        # --- a Claude window with no record and a page in it ---
        def unowned(agent, *step):
            """A Claude window with no record."""
            between()
            cw(*step, agent=agent)
            with open('%s/claude-window-wins/front-test.%s' % (KIT, agent)) as f:
                wid = f.read().split()[0]
            for d in ('wins', 'tabs'):
                os.remove('%s/claude-window-%s/front-test.%s' % (KIT, d, agent))
            return wid
        wid = unowned('u1', 'js', '1')
        chrome_front(wid)
        same('a blank window with no record, in front of the person: cleanup leaves it', lambda: cw('cleanup'), lambda out, said: wid in kits())
        between()
        same('a blank window with no record: cleanup closes it', lambda: cw('cleanup'), lambda out, said: wid not in ids() and 'closed 1 with no session' in said)
        wid = unowned('u2', 'go', PAGE)
        before, n = still(), len(log())
        cw('cleanup')
        s = still()
        check('a window with a page and no record: cleanup leaves it and its page, and takes the name off', wid in ids() and wid not in kits() and s['numbers'] == before['numbers']
              and s['app'] == 'TextEdit' and 'left 1 with no session to the person' in log()[n:] and url(wid) == PAGE, (before, s, chromes(), url(wid), log()[n:]))
        close(wid)

        # --- Chrome does not run: claude-window starts it hidden, and the windows that it restores stay hidden ---
        # It is the runner's own Chrome, as claude-window starts no other. It quits with one window and restores it. macOS asks
        # on the screen before it opens an app with a quarantine mark, so the mark is taken off.
        sh('sudo', '-n', 'xattr', '-dr', 'com.apple.quarantine', '/Applications/Google Chrome.app', timeout=60)
        chrome.kill()
        chrome.wait()
        base = HOME + '/Library/Application Support/Google/Chrome'
        shutil.rmtree(base, ignore_errors=True)
        os.makedirs(base)
        # Chrome takes these settings from this file at its first run. It drops "continue where you left off" when that is
        # written in a profile by hand, and then opens a New Tab window and restores nothing.
        with open(base + '/Google Chrome Initial Preferences', 'w') as f:
            json.dump({'distribution': {'skip_first_run_ui': True, 'suppress_first_run_default_browser_prompt': True, 'make_chrome_default': False, 'import_bookmarks': False},
                       'browser': {'allow_javascript_apple_events': True, 'show_home_button': False}, 'session': {'restore_on_startup': 1}, 'sync_promo': {'show_on_first_run_allowed': False}}, f)
        # Chrome opens its What's New tab once for each version, at the second start, and that tab can come in front of the
        # test's page. Chrome keeps the last version that it showed it for here, so a high one keeps the tab away.
        with open(base + '/Local State', 'w') as f:
            json.dump({'browser': {'last_whats_new_version': 9999}}, f)

        def main_chrome():
            global PID
            rows = [l.split(None, 1) for l in sh('ps', '-axww', '-o', 'pid=,args=').splitlines()]
            PID = next((int(r[0]) for r in rows if len(r) > 1 and (r[1] + ' ').startswith(CHROME + ' ')), 0)
            return PID
        def quits():
            time.sleep(3)   # Chrome writes its session a moment after a change
            step("send('aevt', 'quit', {})")
            until(lambda: not main_chrome(), 60)

        def starts(do=None, path=''):
            """claude-window starts Chrome, and somebody does something as soon as Chrome runs."""
            between()
            before, n = still(), len(log())
            t = threading.Thread(target=lambda: (until(main_chrome, 30), do(before))) if do else None
            with Watch() as w:
                if t:
                    t.start()
                out = cw('js', '1 + 1', own=True, path=path)
                if t:
                    t.join()
            main_chrome()
            until(chromes)
            return before, still(), out, log()[n:], w.fronts
        for page in ('about:blank', PAGE):   # the first time, Chrome opens pages of its own, so the test's page comes at the next start
            sh('open', '-b', 'com.google.Chrome', page, env={'PATH': '/usr/bin:/bin', 'HOME': HOME})
            until(main_chrome, 60)
            until(chromes, 60)
            if page != PAGE:
                quits()
        check('the runner has its own Chrome with a window', until(lambda: [c for c in chromes() if c[1] == 'order'], 60), (look(), chromes()))
        tabs = read("return JSON.stringify(get(prop('ID  ', every('cwin'))).map(function (i) { return get(prop('URL ', every('CrTb', W(i)))) }))")
        check("and Chrome opened no What's New tab", PAGE in tabs and 'whats-new' not in tabs, tabs)
        quits()
        shutil.rmtree(KIT)
        os.makedirs(KIT)
        before, s, out, said, fronts = starts(path=LATE)
        check('Chrome did not run: it is started, the window is made, and nothing of Chrome shows', s.get('windows') == before.get('windows') == ['TextEdit', 'Finder'] and s.get('app') == 'TextEdit'
              and out.endswith('2') and re.search('hid it again [1-9]', said) and 'so it was hidden again' in said, (before, s, out, said, fronts))
        short = sum(x for num, x in fronts if num not in before['numbers'])
        check('and a window of Chrome was in front of the person for less than 1 s in all (%.2f s)' % short, short < 1, (fronts, said))
        check('and it had restored its window', 'order' in [c[1] for c in chromes()] and len(kits()) == 1, chromes())
        hide(False)
        s = still()
        check('and when the person shows Chrome, the new window is behind theirs', 'order' in s['windows'] and len(covers(s['windows'] + ['order'])) == 1 and not covers(s['windows']), (s, said))
        up(kits()[0])   # Chrome restores this Claude window in front of the person's

        cw('go', PAGE, own=True)
        quits()
        did = []
        before, s, out, said, fronts = starts(lambda b: did.append(click('click', b['numbers'][b['windows'].index('Finder')])))
        check('the person goes to another app while Chrome starts: they stay there', s.get('app') == 'Finder' and s.get('windows') == ['Finder', 'TextEdit'] and out.endswith('2'), (did, s, out, said, fronts))
        hide(False)
        s = still()
        check('and no Claude window is over theirs when Chrome shows, also not one that Chrome restored', 'order' in s['windows'] and len(covers(s['windows'] + ['order'])) == 2
              and not covers(s['windows']), s)
        n, k = len(log()), kits()
        cw('cleanup', own=True)
        check('Chrome restored a Claude window with a page: cleanup leaves it to the person', len(k) == 2 and len(kits()) == 1 and [c[1] for c in chromes()].count('order') == 2 and 'left 1 with no session' in log()[n:], (k, chromes(), log()[n:]))

        # Clicks on the Dock at a set time: before Chrome's first window, when Chrome also makes itself active, and after that,
        # when claude-window hides Chrome.
        quits()
        for ms, name, when in ((200, 'Google Chrome', 'before its first window'), (1500, 'Google Chrome', 'while it starts'), (1500, 'Finder', 'while Chrome starts')):
            between()
            n, icon = len(log()), dock_icon(name)
            did, out = meanwhile('start %d' % ms, 'TextEdit', lambda: cw('js', '1 + 1', own=True), icon)
            main_chrome()
            s, said = still(), log()[n:]
            if name == 'Finder':
                ok = s.get('windows') == ['Finder', 'TextEdit'] and 'went to it' not in said
            else:
                ok = re.search('the person went to (it|Chrome), so it s', said)
            check('the person clicks %s in the Dock %s: it shows, and stays in front' % (name, when), s.get('app') == name and ok and out.endswith('2'), (icon, did, s, out, said))
            for i in kits():
                close(i)
            quits()
finally:
    sh('killall', 'Google Chrome')
    sh('killall', 'TextEdit')
    shutil.rmtree(T, ignore_errors=True)

print('\n%d failed' % len(failed) if failed else '\nall passed')
sys.exit(1 if failed else 0)
