#!/usr/bin/python3
"""claude-window on Linux: each Claude Code session, and each agent it starts, works in a Chrome window of its own,
in the Kit's own Chrome on the server's display, driven through the Chrome DevTools Protocol (CDP).

  claude-window go <url>      open a page in this session's window, wait for it to load, print its title and URL
  claude-window url           print the current title and URL
  claude-window text [chars]  print the page's visible text (first 20000 characters unless given)
  claude-window js '<code>'   run JavaScript in the page and print the result
  claude-window click '<css>' a real (trusted) click on the first match, as a person's; or click <x> <y>
  claude-window show [what]   bring this session's window to the front of the remote desktop and tell the person
  claude-window done          close this session's page (when you're finished with the browser)

The same commands, arguments, outputs and owners as on the Mac (claude-window.sh, which runs this file on Linux;
show and click are Linux only). Run by an agent, each command works in the agent's own window (the browser guard puts
CLAUDE_WINDOW_AGENT in front of each command an agent runs), and done gives back only that window. What nobody gave
back is taken back: an agent's window when the agent stops (claude-window agent-done, from the browser guard), and
any window once its session's process ends or it goes unused for 30 minutes (claude-window cleanup, which each
command also runs, at most every 30 seconds).

The Kit's Chrome: its own profile in the Kit folder (claude-window-chrome) and --remote-debugging-port=0, so Chrome
picks a free port on 127.0.0.1 only and writes it to DevToolsActivePort in that profile. This file reads the port
from there and checks that the browser that answers is the one that wrote it, so it never drives another Chrome. The
browser guard stops every other way to reach that port or profile.

The display: with no setting, the Kit's Chrome starts on $DISPLAY when it is not running. On a server with a remote
desktop (Claude's screen, which the person opens only when a session asks them to), Resources/linux/
kit-chrome-display.sh writes claude-window-display.json in the Kit folder ({"display", "xauthority", "unit",
"remote"}; STTARK_KIT_DISPLAY, STTARK_KIT_XAUTHORITY, STTARK_KIT_CHROME_UNIT and STTARK_KIT_REMOTE win over it).
Then every command works on that display, though sessions have no DISPLAY, and the unit runs `claude-window chrome`,
which is the Kit's Chrome; claude-window starts that unit, never a second Chrome. So the sign-ins the person makes
there are the ones Claude uses.

click: a trusted click, which `js` cannot give (Runtime.evaluate is not a user gesture). Chrome's password manager
fills a saved password into a sign-in form but keeps it from the page until a real user gesture, so a `js` click
submits an empty password. click scrolls the first match of the selector into view and sends Input.dispatchMouseEvent
(moved, pressed, released, left button) at the centre of its box; then Chrome gives the page the filled value, and a
second click on the submit button signs in. With <x> <y>, it clicks at that point of the viewport (CSS pixels). It
prints what it clicked by its tag, type, name or a short part of its text, and never reads an input's value.

show: finds the page's X window by a title that nobody else has for a moment (xdotool search), brings it to the
front (ratpoison select when ratpoison runs there, else xdotool windowactivate), sends the person a notice through
notify.py (email on Linux) and prints the line for the session to give. Which window is in front at other times
does not matter.

Records, one small file each, in the Kit folder:
  claude-window-tabs/<session>[.<agent>]  "<target id> <session process id>": the window (one CDP page target)
                                          a session or agent works in. The file's time is its last use.
  claude-window-spare/<target id>         a window that was given back, blank, for the next session or agent.
                                          At most 3; one that nobody takes for 30 minutes closes.

For tests: STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and log; STTARK_CHROME names the Chrome
program, STTARK_CHROME_ARGS adds flags (such as --no-sandbox on a CI runner), and STTARK_WINDOW_DRY=1 keeps it
from starting Chrome, making a window or touching the display. Python standard library only.
"""
import base64, fcntl, glob, json, os, re, shlex, shutil, socket, struct, subprocess, sys, time
import urllib.request

import importlib.util as _ilu
_spec = _ilu.spec_from_file_location('kitplatform', os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                                                 'kitplatform.py'))
kp = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(kp)  # macOS or Linux: the Kit's folders
KIT = kp.kit_dir()
LOG = kp.kit_log()
TABS = os.path.join(KIT, 'claude-window-tabs')
SPARE = os.path.join(KIT, 'claude-window-spare')
PROFILE = os.path.join(KIT, 'claude-window-chrome')   # the Kit's Chrome profile: the browser guard knows this name
STAMP = os.path.join(TABS, '.cleanup')
UNUSED = 1800      # seconds: a page nobody used for this long closes, and its window is given back
SPARE_LIMIT = 1800 # seconds a spare window waits before it closes
SPARE_MAX = 3
CLEAN_EVERY = 30   # seconds between the cleanups the commands run
DRY = bool(os.environ.get('STTARK_WINDOW_DRY'))
AGENT_OK = re.compile(r'[A-Za-z0-9_-]{1,64}')
BLANK = ('about:blank', 'chrome://newtab/', 'chrome://new-tab-page/')

DISPLAY_FILE = os.path.join(KIT, 'claude-window-display.json')


def display_config():
    """The display the Kit's Chrome runs on, when the Kit has one: STTARK_KIT_DISPLAY (and STTARK_KIT_XAUTHORITY),
    else claude-window-display.json in the Kit folder ({"display", "xauthority", "unit", "remote"}; written by
    Resources/linux/kit-chrome-display.sh). {} when neither is set: then Chrome starts on $DISPLAY, as before."""
    if os.environ.get('STTARK_KIT_DISPLAY'):
        return {'display': os.environ['STTARK_KIT_DISPLAY'], 'xauthority': os.environ.get('STTARK_KIT_XAUTHORITY') or '',
                'unit': os.environ.get('STTARK_KIT_CHROME_UNIT') or '', 'remote': os.environ.get('STTARK_KIT_REMOTE') or ''}
    try:
        with open(DISPLAY_FILE) as f:
            c = json.load(f)
        return c if isinstance(c, dict) and c.get('display') else {}
    except (OSError, ValueError):
        return {}


CONF = display_config()
if CONF:   # Chrome, ratpoison and xdotool all run on that display, whatever the session's own environment says
    os.environ['DISPLAY'] = CONF['display']
    if CONF.get('xauthority'):
        os.environ['XAUTHORITY'] = os.path.expanduser(CONF['xauthority'])

session = os.environ.get('CLAUDE_CODE_SESSION_ID') or os.environ.get('CLAUDE_PID') or 'terminal'
agent = os.environ.get('CLAUDE_WINDOW_AGENT') or ''
if not AGENT_OK.fullmatch(agent):
    agent = ''
KEY = session + ('.' + agent if agent else '')
OWNER = 'agent' if agent else 'session'
PID = os.environ.get('CLAUDE_PID') or ''


class Fail(Exception):
    pass


def log(line):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'window ' + line + '\n')
    except OSError:
        pass


# ---- a minimal WebSocket client (RFC 6455), enough for CDP on 127.0.0.1 ----

class WS:
    def __init__(self, url, timeout=30):
        m = re.match(r'ws://([^/:]+):(\d+)(/.*)', url)
        if not m:
            raise Fail('bad DevTools address: ' + url)
        host, port, path = m.group(1), int(m.group(2)), m.group(3)
        if host not in ('127.0.0.1', 'localhost'):
            raise Fail('DevTools is not on 127.0.0.1: ' + url)
        self.s = socket.create_connection(('127.0.0.1', port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        # no Origin header: Chrome checks the origin only of clients that send one (pages), never of a local program
        self.s.sendall((f'GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                        f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        self.buf = b''
        while b'\r\n\r\n' not in self.buf:
            d = self.s.recv(4096)
            if not d:
                raise Fail('DevTools closed the connection')
            self.buf += d
        head, self.buf = self.buf.split(b'\r\n\r\n', 1)
        if b' 101 ' not in head.split(b'\r\n')[0]:
            raise Fail('DevTools refused: ' + head.split(b'\r\n')[0].decode(errors='replace'))
        self.n = 0

    def _read(self, n):
        while len(self.buf) < n:
            d = self.s.recv(65536)
            if not d:
                raise Fail('DevTools closed the connection')
            self.buf += d
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send(self, op, data):
        head = bytes([0x80 | op])
        n = len(data)
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack('>H', n)
        else:
            head += bytes([0x80 | 127]) + struct.pack('>Q', n)
        mask = os.urandom(4)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        parts = []
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack('>H', self._read(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 8:
                raise Fail('DevTools closed the connection')
            if op == 9:
                self._send(10, data)
                continue
            if op in (0, 1, 2):
                parts.append(data)
                if b0 & 0x80:
                    return b''.join(parts).decode('utf-8', 'replace')

    def call(self, method, params=None, session_id=None):
        self.n += 1
        msg = {'id': self.n, 'method': method, 'params': params or {}}
        if session_id:
            msg['sessionId'] = session_id
        self._send(1, json.dumps(msg).encode())
        while True:
            r = json.loads(self.recv())
            if r.get('id') == self.n:
                if 'error' in r:
                    raise Fail(r['error'].get('message') or str(r['error']))
                return r.get('result') or {}

    def close(self):
        try:
            self._send(8, b'')
            self.s.close()
        except OSError:
            pass


# ---- the Kit's Chrome ----

def endpoint(timeout=3):
    """The browser's DevTools address, when the Kit's Chrome runs: the port and path it wrote in its profile, and
    the browser on that port answers with the same path (a random id). Else None."""
    try:
        with open(os.path.join(PROFILE, 'DevToolsActivePort')) as f:
            port, path = f.read().split('\n')[:2]
        with urllib.request.urlopen(f'http://127.0.0.1:{int(port)}/json/version', timeout=timeout) as r:
            ws = json.load(r).get('webSocketDebuggerUrl') or ''
        return ws if path and ws.endswith(path) else None
    except (OSError, ValueError):
        return None


def chrome_program():
    p = os.environ.get('STTARK_CHROME')
    if p:
        return p
    for name in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome'):
        found = shutil.which(name)
        if found:
            return found
    raise Fail('no Chrome found: install google-chrome or chromium')


CHROME_FLAGS = ['--remote-debugging-port=0', '--no-first-run', '--no-default-browser-check', '--hide-crash-restore-bubble']


def run_chrome(argv):
    """`claude-window chrome [flags]`: the ExecStart of the unit that runs the Kit's Chrome on the remote desktop
    (Resources/linux/kit-chrome-display.sh). It becomes the Kit's Chrome, in the foreground, so the unit's restart
    brings it back when it quits. When the Kit's Chrome runs already, it waits until that one ends, so the
    unit never starts a second copy (which would only open one more window in the first)."""
    if chrome_alive():
        while chrome_alive():
            time.sleep(2)
        return 0
    os.makedirs(PROFILE, exist_ok=True)
    try:
        os.remove(os.path.join(PROFILE, 'DevToolsActivePort'))
    except OSError:
        pass
    prog = chrome_program()
    os.execv(prog, [prog, f'--user-data-dir={PROFILE}'] + CHROME_FLAGS
             + shlex.split(os.environ.get('STTARK_CHROME_ARGS') or '') + argv)


def start_chrome():
    """Start the Kit's Chrome on the display, with its own profile and DevTools on 127.0.0.1 at a free port. With a
    unit in the display setting, the unit starts it (run_chrome), so only one program ever starts that Chrome."""
    extra = shlex.split(os.environ.get('STTARK_CHROME_ARGS') or '')
    if CONF.get('unit'):
        env = dict(os.environ)
        env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
        subprocess.run(['systemctl', '--user', 'start', CONF['unit']], env=env, capture_output=True, timeout=30)
        for _ in range(60):
            ws = endpoint()
            if ws:
                log(f"Claude window: the Kit's Chrome wasn't running; started {CONF['unit']}")
                return ws
            time.sleep(0.5)
        raise Fail(f"the Kit's Chrome did not start: systemctl --user status {CONF['unit']} says why")
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')) and not any(a.startswith('--headless') for a in extra):
        raise Fail('no display: set DISPLAY to the server display that the person sees through the remote desktop')
    os.makedirs(PROFILE, exist_ok=True)
    try:
        os.remove(os.path.join(PROFILE, 'DevToolsActivePort'))
    except OSError:
        pass
    cmd = [chrome_program(), f'--user-data-dir={PROFILE}'] + CHROME_FLAGS + extra + ['about:blank']
    with open(os.path.join(KIT, 'claude-window-browser.log'), 'a') as out:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    for _ in range(60):
        ws = endpoint()
        if ws:
            log("Claude window: the Kit's Chrome wasn't running; started it")
            return ws
        time.sleep(0.5)
    raise Fail("the Kit's Chrome did not start; see claude-window-browser.log in the Kit folder")


def chrome_alive():
    """The Kit's Chrome process runs (its main process: its own profile, no --type=), whether DevTools answers or
    not. Only this says that Chrome is gone: a busy Chrome that does not answer for a moment still has every window."""
    want = f'--user-data-dir={PROFILE}'
    if os.path.isdir('/proc'):
        for c in glob.glob('/proc/[0-9]*/cmdline'):
            try:
                with open(c, 'rb') as f:
                    # Chrome may set its process title: then its arguments are one string, joined by spaces
                    args = f.read().decode(errors='replace').replace('\0', ' ').split(' ')
            except OSError:
                continue
            if want in args and not any(a.startswith('--type=') for a in args):
                return True
        return False
    out = subprocess.run(['ps', '-axww', '-o', 'args='], capture_output=True, text=True).stdout  # macOS: no /proc
    return any(want in line and '--type=' not in line for line in out.splitlines())


def answer(patience=8):
    """DevTools of the Kit's Chrome; when the process runs but does not answer, more tries for `patience` seconds,
    then a failure. None only when the Kit's Chrome is not running."""
    ws = endpoint()
    if ws or not chrome_alive():
        return ws
    end = time.time() + patience
    while time.time() < end:
        time.sleep(0.5)
        ws = endpoint(timeout=1)
        if ws:
            return ws
    raise Fail("The Kit's Chrome runs but does not answer on DevTools; its windows are kept. Run the command "
               "again in a minute; if it still fails, quit that Chrome on the server display.")


def browser(start=False, patience=8):
    ws = answer(patience)
    if ws:
        return WS(ws)
    if not start or DRY:
        return None
    with locked('.chrome', 60):
        ws = answer()
        if not ws:
            for d in (TABS, SPARE):   # Chrome quit, so every window is gone
                for f in glob.glob(os.path.join(d, '*')):
                    os.remove(f)
            ws = start_chrome()
            b = WS(ws)
            # the first window Chrome opens waits as a spare one, so the first owner makes no window
            for t in pages(b).values():
                if t['url'] in BLANK:
                    write(os.path.join(SPARE, t['targetId']), t['targetId'])
            return b
    return WS(ws)


def pages(b):
    return {t['targetId']: t for t in b.call('Target.getTargets').get('targetInfos', []) if t.get('type') == 'page'}


def show(v):
    """A page's answer as the Mac prints it: lists joined with ', ', nothing as 'missing value'."""
    if v is None:
        return 'missing value'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, list):
        return ', '.join(show(x) for x in v)
    if isinstance(v, dict):
        return ', '.join(f'{k}:{show(x)}' for k, x in v.items())
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def evaluate(b, tid, code, timeout=30, gesture=False):
    """Run JavaScript in one page target and return its value; raises Fail('NO_TAB') when the target is gone."""
    if tid not in pages(b):
        raise Fail('NO_TAB')
    sid = b.call('Target.attachToTarget', {'targetId': tid, 'flatten': True})['sessionId']
    try:
        b.s.settimeout(timeout)
        r = b.call('Runtime.evaluate', {'expression': code, 'returnByValue': True, 'awaitPromise': True,
                                        'userGesture': gesture}, sid)
    finally:
        try:
            b.s.settimeout(30)
            b.call('Target.detachFromTarget', {'sessionId': sid})
        except (Fail, OSError):
            pass
    if 'exceptionDetails' in r:
        e = r['exceptionDetails']
        raise Fail(((e.get('exception') or {}).get('description') or e.get('text') or 'JavaScript error').split('\n')[0])
    res = r.get('result') or {}
    return res.get('value') if 'value' in res else None


def in_page(b, tid, method, params=None):
    sid = b.call('Target.attachToTarget', {'targetId': tid, 'flatten': True})['sessionId']
    try:
        return b.call(method, params, sid)
    finally:
        try:
            b.call('Target.detachFromTarget', {'sessionId': sid})
        except (Fail, OSError):
            pass


# ---- the remote desktop: bring a page's window to the front ----

def x_run(args, timeout=5):
    """A command for the display (ratpoison, xdotool): its output, or None when it is missing or fails."""
    if DRY or not os.environ.get('DISPLAY') or not shutil.which(args[0]):
        return None
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def x_window(b, tid):
    """The X window that shows this page target: its tab goes in front in its window, the page gets a title that
    nobody else has for a moment, and xdotool finds the window with that title."""
    if not shutil.which('xdotool'):
        raise Fail('claude-window show needs xdotool on the server: sudo apt install xdotool')
    in_page(b, tid, 'Page.bringToFront')
    token = 'claude-window-' + os.urandom(6).hex()
    old = evaluate(b, tid, f'(function () {{ var t = document.title; document.title = {json.dumps(token)}; return t }})()')
    try:
        for _ in range(30):
            out = (x_run(['xdotool', 'search', '--name', token]) or '').split()
            if out:
                return out[0]
            time.sleep(0.1)
    finally:
        evaluate(b, tid, f'document.title = {json.dumps(old or "")}; 1')
        for _ in range(30):   # the window's own title again, before the person sees it
            if not x_run(['xdotool', 'search', '--name', token]):
                break
            time.sleep(0.1)
    raise Fail('the window of this page was not found on the display')


def to_front(xid):
    """Brings that X window to the front: ratpoison's select when ratpoison runs on the display, else xdotool."""
    wins = x_run(['ratpoison', '-c', 'windows %i %n'])
    if wins is not None:
        n = next((f[1] for f in (l.split() for l in wins.splitlines()) if len(f) == 2 and f[0] == xid), None)
        return n is not None and x_run(['ratpoison', '-c', f'select {n}']) is not None
    return (x_run(['xdotool', 'windowactivate', '--sync', xid]) is not None
            or x_run(['xdotool', 'windowraise', xid, 'windowfocus', '--sync', xid]) is not None)


# ---- records ----

class locked:
    """One at a time for each step that gives, takes back, makes or closes a window."""
    def __init__(self, name='.lock', wait=60):
        self.name, self.wait = name, wait

    def __enter__(self):
        os.makedirs(TABS, exist_ok=True)
        os.makedirs(SPARE, exist_ok=True)
        self.f = open(os.path.join(TABS, self.name), 'a')
        end = time.time() + self.wait
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() >= end:
                    self.f.close()
                    raise Fail('busy')
                time.sleep(0.05)

    def __exit__(self, *a):
        self.f.close()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text + '\n')


def read(path):
    try:
        with open(path) as f:
            return f.read().split()
    except OSError:
        return []


def alive(pid):
    if not pid:
        return True
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


QUIET = "try{document.open();document.close()}catch(e){}'quiet'"


def blank_out(b, tid):
    """A window that is given back: its page emptied first (no 'Leave site?' dialog), then a new blank tab in the
    same window and the old tab closed, so the next owner gets no page and no history of the last one (CDP can't
    put a tab in a given window, and Chrome keeps a tab's history through about:blank, so the page opens the tab).
    Pages it opened close. Returns the window's blank tab."""
    for t in pages(b).values():
        if t.get('openerId') == tid:
            try:
                b.call('Target.closeTarget', {'targetId': t['targetId']})
            except Fail:
                pass
    try:
        evaluate(b, tid, QUIET, timeout=5)
    except (Fail, OSError):
        pass
    before, new = set(pages(b)), None
    try:
        evaluate(b, tid, "window.open('about:blank', '_blank', 'noopener'); 'ok'", timeout=5, gesture=True)
        for _ in range(30):
            fresh = [i for i, t in pages(b).items() if i not in before and (t['url'] or 'about:blank') in BLANK]
            if fresh:
                new = fresh[0]
                break
            time.sleep(0.1)
    except (Fail, OSError):
        pass
    if new:
        b.call('Target.closeTarget', {'targetId': tid})
        return new
    in_page(b, tid, 'Page.navigate', {'url': 'about:blank'})   # the history stays then
    return tid


def give_window(b, tid):
    """Under the lock: the window goes to the spare ones, blank; with SPARE_MAX there already, it closes."""
    n = len(glob.glob(os.path.join(SPARE, '*')))
    if n >= SPARE_MAX:
        close(b, tid)
        log(f'Claude window: closed when given back; {SPARE_MAX} spare ones are there already')
        return
    try:
        tid = blank_out(b, tid)
    except Fail:
        return   # closed by hand
    write(os.path.join(SPARE, tid), tid)
    log(f'Claude window: given back; {n + 1} spare now')


def close(b, tid):
    try:
        evaluate(b, tid, QUIET, timeout=5)
    except (Fail, OSError):
        pass
    try:
        b.call('Target.closeTarget', {'targetId': tid})
    except Fail:
        pass


def give_back(b, key):
    rec = read(os.path.join(TABS, key))
    if rec and b and rec[0] in pages(b):
        give_window(b, rec[0])
    try:
        os.remove(os.path.join(TABS, key))
    except OSError:
        pass


def take_spare(b):
    """Under the lock: the spare window given back last, if one is there and still blank."""
    have = pages(b)
    for f in sorted(glob.glob(os.path.join(SPARE, '*')), key=os.path.getmtime, reverse=True):
        tid = os.path.basename(f)
        os.remove(f)
        t = have.get(tid)
        if not t:
            continue
        if t['url'] not in BLANK or any(x.get('openerId') == tid for x in have.values()):
            log("Claude window: left to the person, a spare one with a page in it")
            continue
        log(f'Claude window: taken by a{"n agent" if agent else " session"} from the spare ones; no new window')
        return tid
    return None


def get_tab(replaced=None):
    """This session or agent gets a window of its own; `replaced` is the closed one it replaces, if any."""
    mine = os.path.join(TABS, KEY)
    b = browser(start=True)
    if not b:
        raise Fail('NO_CHROME')
    with locked():
        rec = read(mine)
        if rec and rec[0] != replaced:
            return
        tid = take_spare(b)
        if not tid:
            if DRY:
                raise Fail('NO_CHROME')
            tid = b.call('Target.createTarget', {'url': 'about:blank', 'newWindow': True, 'background': True})['targetId']
            log(f'Claude window: opened for a{"n agent" if agent else " session"}')
        write(mine, f'{tid} {PID}'.strip())
    b.close()


def explain(e):
    m = str(e)
    if 'NO_CHROME' in m or 'NO_TAB' in m:
        return f"This {OWNER} has no Claude window in the Kit's Chrome and making one failed; the Sttark Claude Kit log says why."
    return m


def run(code, quiet_new=False, timeout=30):
    """Run JavaScript in this session's or agent's own tab (a new blank one when it has none) and return its value
    as it is, with the tab's target id."""
    mine = os.path.join(TABS, KEY)
    if not read(mine):
        get_tab()
        if not quiet_new:
            print(f'This {OWNER} had no tab, so it has a new, blank one. Open a page with: claude-window go <url>', file=sys.stderr)
    b = browser()
    if not b:
        raise Fail('NO_CHROME')
    tid = read(mine)[0]
    try:
        out = evaluate(b, tid, code, timeout)
    except Fail as e:
        if 'NO_TAB' not in str(e):
            raise
        b.close()
        print(f"This {OWNER}'s tab had been closed, so it has a new, blank one.", file=sys.stderr)
        get_tab(tid)
        b = browser()
        tid = read(mine)[0]
        out = evaluate(b, tid, code, timeout)
    b.close()
    os.utime(mine)
    return out, tid


def js(code, quiet_new=False, timeout=30):
    return show(run(code, quiet_new, timeout)[0])


# What a click names, in the page: tag, then type, then aria-label, name, id or placeholder for a form field, else a
# short part of the element's text. Never an input's value: a password field's value is the secret the click releases.
CLICK_NAME = """function cwName(e) {
  if (!e || !e.tagName) return 'nothing';
  var tag = e.tagName.toLowerCase(), out = tag, field = /^(input|textarea|select)$/.test(tag);
  if (tag === 'input') out += ' type=' + (e.getAttribute('type') || 'text');
  var name = e.getAttribute('aria-label') || e.getAttribute('name') || e.id || (field ? e.getAttribute('placeholder') : '');
  var text = field ? '' : (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim();
  var say = (text || name || '').slice(0, 60);
  return say ? out + ' "' + say + '"' : out;
}"""


def click_find(selector):
    """JavaScript that scrolls the first match into view (at once, not smoothly, so the box is where it stays) and
    returns the centre of its box and its name, or why there is nothing to click."""
    return (f"(function (sel) {{ {CLICK_NAME}\n"
            "var e = document.querySelector(sel); if (!e) return {miss: 'none'};"
            "e.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});"
            "var r = e.getBoundingClientRect(); if (!(r.width > 0 && r.height > 0)) return {miss: 'size', name: cwName(e)};"
            "var x = r.left + r.width / 2, y = r.top + r.height / 2, hit = document.elementFromPoint(x, y);"
            "return {x: x, y: y, name: cwName(e), over: hit && hit !== e && !e.contains(hit) ? cwName(hit) : ''}"
            f"}})({json.dumps(selector)})")


def mouse_click(b, tid, x, y):
    """A trusted left click at x, y (CSS pixels in the viewport) in one page target."""
    if tid not in pages(b):
        raise Fail('NO_TAB')
    sid = b.call('Target.attachToTarget', {'targetId': tid, 'flatten': True})['sessionId']
    try:
        for t in ('mouseMoved', 'mousePressed', 'mouseReleased'):
            b.call('Input.dispatchMouseEvent', {'type': t, 'x': x, 'y': y, 'button': 'left',
                                                'buttons': 1 if t == 'mousePressed' else 0, 'clickCount': 1}, sid)
    finally:
        try:
            b.call('Target.detachFromTarget', {'sessionId': sid})
        except (Fail, OSError):
            pass


def click(args):
    """`claude-window click '<css selector>'` or `claude-window click <x> <y>`."""
    if len(args) == 2:
        try:
            x, y = float(args[0]), float(args[1])
        except ValueError:
            x = y = -1.0
        if not (0 <= x < 1e6 and 0 <= y < 1e6):
            print("usage: claude-window click '<css selector>' or claude-window click <x> <y>", file=sys.stderr)
            return 2
        got, tid = run(f"(function (x, y) {{ {CLICK_NAME}\nreturn cwName(document.elementFromPoint(x, y)) }})({x}, {y})")
        what = show(got)
    elif len(args) == 1 and args[0].strip() and not re.fullmatch(r'\s*[-+.0-9]+\s*', args[0]):   # one number: x with no y
        got, tid = run(click_find(args[0]))
        got = got if isinstance(got, dict) else {}
        if got.get('miss') == 'none':
            raise Fail(f'Nothing on the page matches {args[0]}')
        if got.get('miss') == 'size' or 'x' not in got:
            raise Fail(f'{got.get("name") or args[0]} matches {args[0]} but has no size on the page (hidden), so it cannot be clicked')
        x, y, what = float(got['x']), float(got['y']), got.get('name') or args[0]
        if got.get('over'):
            what += f' (at its centre: {got["over"]})'
    else:
        print("usage: claude-window click '<css selector>' or claude-window click <x> <y>", file=sys.stderr)
        return 2
    b = browser()
    if not b:
        raise Fail('NO_CHROME')
    try:
        mouse_click(b, tid, x, y)
    finally:
        b.close()
    print(f'Clicked {what} at {x:.0f}, {y:.0f}')
    return 0


def cleanup(force=False):
    """Take back what a session or agent that ended, or did not use it for 30 minutes, still has; close spare
    windows nobody took; forget windows that were closed by hand."""
    if not os.path.isdir(TABS) and not os.path.isdir(SPARE):
        return
    now = time.time()
    if not force:
        try:
            if now - os.path.getmtime(STAMP) < CLEAN_EVERY:
                return
        except OSError:
            pass
    b = browser(patience=0)   # fails, and forgets nothing, when the Kit's Chrome runs but does not answer
    if not b:   # the Kit's Chrome quit: every window is gone
        for d in (TABS, SPARE):
            for f in glob.glob(os.path.join(d, '*')):
                os.remove(f)
        return
    try:
        with locked(wait=5):
            write(STAMP, str(int(now)))
            have = pages(b)
            for f in glob.glob(os.path.join(TABS, '*')):
                rec = read(f)
                if not rec or rec[0] not in have:
                    os.remove(f)
                elif not alive(rec[1] if len(rec) > 1 else '') or now - os.path.getmtime(f) > UNUSED:
                    give_back(b, os.path.basename(f))
            have = pages(b)
            for n, f in enumerate(sorted(glob.glob(os.path.join(SPARE, '*')), key=os.path.getmtime, reverse=True)):
                tid = os.path.basename(f)
                t = have.get(tid)
                if not t:
                    os.remove(f)
                elif n >= SPARE_MAX or now - os.path.getmtime(f) > SPARE_LIMIT:
                    os.remove(f)
                    if t['url'] in BLANK:
                        close(b, tid)
                        log(f'Claude window: closed, a spare one that nobody took for {SPARE_LIMIT // 60} minutes')
                    else:
                        log('Claude window: left to the person, a spare one with a page in it')
    except Fail:
        pass
    b.close()


def show_window(message):
    """`claude-window show [what]`: this session's (or agent's) window comes to the front of the remote desktop, and
    the person gets a notice: which session, the page, what to do, and where to connect."""
    mine = os.path.join(TABS, KEY)
    b = browser()
    rec = read(mine)
    if not b or not rec or rec[0] not in pages(b):
        if b:
            b.close()
        raise Fail(f"This {OWNER} has no page to show. Open it first: claude-window go <url>")
    tid = rec[0]
    if not to_front(x_window(b, tid)):
        b.close()
        raise Fail('the window could not be brought to the front of the display')
    page, _, url = show(evaluate(b, tid, 'document.title + "\\n" + location.href')).partition('\n')
    b.close()
    os.utime(mine)
    page = page or url or 'a page'
    where = CONF.get('remote') or socket.gethostname()
    what = message or 'Please look at this page.'
    who = f'Session {session}' + (f' (agent {agent})' if agent else '')
    body = f"{who} needs you.\n\n{what}\n\nPage: {page}\n{url}\n\nLook in the Xpra window of {where}: the page is on the screen there."
    try:
        n = kp.load('notify')
        out = n.send(f'Claude needs you in Xpra: {page}'[:120], body)
        sent = ', '.join(n.NAMES.get(w, w) for w, (ok, _) in out if ok and w != n.IN_KIT) or 'not sent'
    except Exception as e:   # the notice is a help; the window is in front whatever happens to it
        sent = f'not sent ({type(e).__name__})'
    log(f'Claude window: shown for a{"n agent" if agent else " session"}; notice: {sent}')
    print(f'The page "{page}" is on the remote desktop\'s screen. Notice to the person: {sent}.\n'
          f'Tell the person in your reply: {what} Look in the Xpra window of {where}; the page is on the screen there.')
    return 0


def main(argv):
    cmd = argv[0] if argv else ''
    if not cmd:
        print(__doc__.split('\n\n')[1])
        return 2
    if cmd in ('go', 'url', 'text', 'js', 'click', 'done', 'show'):
        try:
            cleanup()
        except (Fail, OSError):
            pass
    mine = os.path.join(TABS, KEY)
    try:
        if cmd == 'go':
            if len(argv) < 2 or not argv[1]:
                print('usage: claude-window go <url>', file=sys.stderr)
                return 2
            url = json.dumps(argv[1])
            old = js('location.href', quiet_new=True)
            js("(function (u) { try { var t = new URL(u, location.href); if (navigator.userActivation && "
               "navigator.userActivation.hasBeenActive && !(t.hash && t.href.split('#')[0] === "
               "location.href.split('#')[0])) { document.open(); document.close() } } catch (e) {} "
               f"location.href = u }})({url}); 'ok'")
            for _ in range(40):
                try:
                    if js('location.href', quiet_new=True, timeout=5) != old:
                        break
                except Fail:
                    pass
                time.sleep(0.25)
            for _ in range(60):
                try:
                    if js('document.readyState', quiet_new=True, timeout=5) == 'complete':
                        break
                except Fail:
                    pass
                time.sleep(0.5)
            print(js('document.title + "\\n" + location.href'))
        elif cmd == 'url':
            print(js('document.title + "\\n" + location.href'))
        elif cmd == 'text':
            n = argv[1] if len(argv) > 1 else '20000'
            if not n.isdigit():
                print('usage: claude-window text [chars]', file=sys.stderr)
                return 2
            print(js(f"document.body ? document.body.innerText.slice(0, {n}) : ''"))
        elif cmd == 'js':
            if len(argv) < 2 or not argv[1]:
                print("usage: claude-window js '<code>'", file=sys.stderr)
                return 2
            print(js(argv[1]))
        elif cmd == 'done':
            if os.path.exists(mine):
                b = browser()
                with locked():
                    give_back(b, KEY)
                if b:
                    b.close()
            print(f"Closed this {OWNER}'s tab.")
        elif cmd == 'click':
            return click(argv[1:])
        elif cmd == 'show':
            return show_window(' '.join(argv[1:]).strip())
        elif cmd == 'chrome':
            return run_chrome(argv[1:])
        elif cmd == 'cleanup':
            cleanup(force=True)
        elif cmd == 'agent-done':
            a = argv[1] if len(argv) > 1 else ''
            if not AGENT_OK.fullmatch(a):
                print('usage: claude-window agent-done <agent id>', file=sys.stderr)
                return 2
            b = browser()
            with locked():
                for f in glob.glob(os.path.join(TABS, '*.' + a)):
                    give_back(b, os.path.basename(f))
            if b:
                b.close()
        elif cmd == 'open':
            pass
        elif cmd == 'exists':
            b = browser()
            n = 0
            if b:
                have = pages(b)
                n = sum(1 for f in glob.glob(os.path.join(TABS, '*')) + glob.glob(os.path.join(SPARE, '*'))
                        if read(f) and read(f)[0] in have)
                b.close()
            print('true' if n else 'false')
        elif cmd == 'close-window':
            b = browser()
            with locked():
                for f in glob.glob(os.path.join(TABS, '*')) + glob.glob(os.path.join(SPARE, '*')):
                    rec = read(f)
                    if b and rec:
                        close(b, rec[0])
                    os.remove(f)
            if b:
                b.close()
        elif cmd in ('ids', 'wins'):   # for tests: the target ids of the Kit's windows that are open
            b = browser()
            if b:
                have = pages(b)
                print(' '.join(read(f)[0] for f in sorted(glob.glob(os.path.join(TABS, '*')))
                               if read(f) and read(f)[0] in have))
                b.close()
        else:
            print(f'unknown command: {cmd} (use go, url, text, js, click, show or done)', file=sys.stderr)
            return 2
    except (Fail, OSError, socket.timeout) as e:
        print(explain(e), file=sys.stderr)
        log(f'Claude window: {cmd} failed for a{"n agent" if agent else " session"}: {e}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
