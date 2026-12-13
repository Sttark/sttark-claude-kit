#!/usr/bin/python3
"""claude-window on Linux: each Claude Code session, and each agent it starts, works in a Chrome window of its own,
in the Kit's own Chrome on the server's display, driven through the Chrome DevTools Protocol (CDP).

  claude-window go <url>      open a page in this session's window, wait for it to load, print its title and URL
  claude-window url           print the current title and URL
  claude-window text [chars]  print the page's visible text (first 20000 characters unless given)
  claude-window js '<code>'   run JavaScript in the page and print the result
  claude-window show [what]   put this session's window in front of the remote desktop and tell the person
  claude-window hide          put the person's window back in front; this session keeps its page
  claude-window done          close this session's page (when you're finished with the browser)

The same commands, arguments, outputs and owners as on the Mac (claude-window.sh, which runs this file on Linux;
show and hide are Linux only). Run by an agent, each command works in the agent's own window (the browser guard puts
CLAUDE_WINDOW_AGENT in front of each command an agent runs), and done gives back only that window. What nobody gave
back is taken back: an agent's window when the agent stops (claude-window agent-done, from the browser guard), and
any window once its session's process ends or it goes unused for 30 minutes (claude-window cleanup, which each
command also runs, at most every 30 seconds). A window that show put in front waits for the person while its
session runs.

The Kit's Chrome: its own profile in the Kit folder (claude-window-chrome) and --remote-debugging-port=0, so Chrome
picks a free port on 127.0.0.1 only and writes it to DevToolsActivePort in that profile. This file reads the port
from there and checks that the browser that answers is the one that wrote it, so it never drives another Chrome. The
browser guard stops every other way to reach that port or profile.

The display: with no setting, the Kit's Chrome starts on $DISPLAY when it is not running. On a server with a remote
desktop, Resources/linux/kit-chrome-display.sh writes claude-window-display.json in the Kit folder
({"display", "xauthority", "unit", "remote"}; STTARK_KIT_DISPLAY, STTARK_KIT_XAUTHORITY, STTARK_KIT_CHROME_UNIT and
STTARK_KIT_REMOTE win over it). Then every command works on that display, whatever the session's environment says,
and the unit (the remote desktop's app) runs `claude-window chrome`, which is the Kit's Chrome. So the person and
Claude use one Chrome with the same sign-ins, and claude-window starts that unit, never a second Chrome. The windows
Chrome opens with are the person's; only windows that a session or agent got are ever given back or closed.

The window manager: ratpoison shows one window at a time. claude-window keeps its rudeness at 13 (new windows show,
raise requests from windows are refused) and at 5 only while it makes a window, so a session's new window opens
behind the person's and a page never pulls its window forward. Only show puts a session's window in front: it finds
the X window by a title that nobody else has for a moment (xdotool search), selects it, and keeps
claude-window-shown/<key> ("<shown window> <window in front before>"). done, hide, and the cleanup of that window put
the window that was in front before back in front. With another window manager, xdotool windowactivate does it.
show tells the person through claude-notify (notify.py: email on Linux) and prints the line the session must give.

Records, one small file each, in the Kit folder:
  claude-window-tabs/<session>[.<agent>]  "<target id> <session process id>": the window (one CDP page target)
                                          a session or agent works in. The file's time is its last use.
  claude-window-spare/<target id>         a window that was given back, blank, for the next session or agent.
                                          At most 3; one that nobody takes for 30 minutes closes.
  claude-window-shown/<session>[.<agent>] the window that show put in front, and the one in front before.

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
SHOWN = os.path.join(KIT, 'claude-window-shown')   # <key>: "<X window shown> <X window that was in front before>"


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
    brings it back when the person closes it. When the Kit's Chrome runs already, it waits until that one ends, so the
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
            if CONF.get('unit'):
                return b   # the person's Chrome: the windows it opens with are theirs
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


# ---- the remote desktop's windows: ratpoison (one window at a time, full screen), else any EWMH window manager ----

RUDE = 13       # ratpoison rudeness: new windows show (the person's Ctrl+N, a sign-in popup); raise requests from
                # windows are refused, so a session's page (a new tab, window.focus) never pulls its window forward
RUDE_HOLD = 5   # only while claude-window makes a window: a new window stays behind the person's


def x_run(args, timeout=5):
    """A command for the display (ratpoison, xdotool): its output, or None when it is missing or fails."""
    if DRY or not os.environ.get('DISPLAY') or not shutil.which(args[0]):
        return None
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 and not r.stderr.strip() else None


def rp(cmd):
    return x_run(['ratpoison', '-c', cmd])


def wm_windows():
    """{X window id (decimal): (ratpoison number, status *+-, last access)} of the windows ratpoison manages, or
    None when ratpoison does not run on the display."""
    out = rp('windows %i %n %s %l')
    if out is None:
        return None
    wins = {}
    for line in out.splitlines():
        f = line.split()
        if len(f) == 4 and f[0].isdigit():
            wins[f[0]] = (f[1], f[2], int(f[3]) if f[3].isdigit() else 0)
    return wins


def front():
    """The X window in front of the display, or ''."""
    wins = wm_windows()
    if wins is not None:
        return next((x for x, w in wins.items() if w[1] == '*'), '')
    return (x_run(['xdotool', 'getactivewindow']) or '').strip()


def to_front(xid):
    """Brings that X window to the front of the display; False when it is not there."""
    wins = wm_windows()
    if wins is not None:
        rp(f'set rudeness {RUDE}')
        return xid in wins and rp(f'select {wins[xid][0]}') is not None
    return x_run(['xdotool', 'windowactivate', '--sync', xid]) is not None


class held_back:
    """While claude-window makes a window: ratpoison keeps new windows behind the one in front, until the new
    one is there (at most 3 seconds). Nothing when ratpoison does not run."""
    def __enter__(self):
        self.before = wm_windows()
        if self.before is not None:
            rp(f'set rudeness {RUDE_HOLD}')
        return self

    def __exit__(self, *a):
        if self.before is None:
            return
        try:
            if a[0] is None:
                for _ in range(30):
                    if set(wm_windows() or {}) - set(self.before):
                        break
                    time.sleep(0.1)
        finally:
            rp(f'set rudeness {RUDE}')


def x_window(b, tid):
    """The X window that shows this page target: its tab goes in front in its window, the page gets a title that
    nobody else has for a moment, and xdotool finds the window with that title."""
    if not shutil.which('xdotool'):
        raise Fail('claude-window show needs xdotool on the server: sudo apt install xdotool')
    in_page(b, tid, 'Page.bringToFront')   # the tab, in its own window; ratpoison refuses the window's raise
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
    raise Fail("the window of this page was not found on the display")


def restore(key):
    """The window that `show` put in front for this key went away or is done with: the window that was in front
    before goes back in front, when this one is still in front (or gone). Else the last one used that no other
    session showed."""
    rec = read(os.path.join(SHOWN, key))
    try:
        os.remove(os.path.join(SHOWN, key))
    except OSError:
        pass
    if not rec:
        return
    shown, prev = rec[0], (rec[1] if len(rec) > 1 else '')
    others = {}
    for f in glob.glob(os.path.join(SHOWN, '*')):
        r = read(f)
        if r:
            others[f] = r
            if len(r) > 1 and r[1] == shown:   # a window shown after this one goes back to this one's last front
                write(f, f'{r[0]} {prev}'.strip())
    wins = wm_windows()
    cur = front()
    if cur and cur != shown and (wins is None or shown in wins):
        return   # the person is in another window already
    shown_by_others = {r[0] for r in others.values()}
    if prev and prev != shown and (wins is None or prev in wins) and to_front(prev):
        return
    if wins:
        rest = sorted((w[2], x) for x, w in wins.items() if x != shown and x not in shown_by_others)
        if rest:
            to_front(rest[-1][1])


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
    restore(key)   # a window that `show` put in front: the person's window goes back in front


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
            with held_back():   # the new window opens behind the person's
                tid = b.call('Target.createTarget', {'url': 'about:blank', 'newWindow': True, 'background': True})['targetId']
            log(f'Claude window: opened for a{"n agent" if agent else " session"}')
        write(mine, f'{tid} {PID}'.strip())
    b.close()


def explain(e):
    m = str(e)
    if 'NO_CHROME' in m or 'NO_TAB' in m:
        return f"This {OWNER} has no Claude window in the Kit's Chrome and making one failed; the Sttark Claude Kit log says why."
    return m


def js(code, quiet_new=False, timeout=30):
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
    return show(out)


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
                elif not alive(rec[1] if len(rec) > 1 else '') or (
                        now - os.path.getmtime(f) > UNUSED and not os.path.exists(os.path.join(SHOWN, os.path.basename(f)))):
                    give_back(b, os.path.basename(f))   # a window shown to the person waits for them while its session runs
            for f in glob.glob(os.path.join(SHOWN, '*')):
                if not os.path.exists(os.path.join(TABS, os.path.basename(f))):
                    restore(os.path.basename(f))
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
    """`claude-window show [message]`: this session's (or agent's) window goes in front of the remote desktop, and
    the person hears which session needs them, on which page, and where to look."""
    mine = os.path.join(TABS, KEY)
    b = browser()
    rec = read(mine)
    if not b or not rec or rec[0] not in pages(b):
        if b:
            b.close()
        raise Fail(f"This {OWNER} has no page to show. Open it first: claude-window go <url>")
    tid = rec[0]
    with locked():
        xid = x_window(b, tid)
        before = front()
        old = read(os.path.join(SHOWN, KEY))
        if not to_front(xid):
            raise Fail('the window could not be brought to the front of the display')
        prev = old[1] if old and len(old) > 1 and before == xid else before   # shown twice: keep the first front
        write(os.path.join(SHOWN, KEY), f'{xid} {prev if prev != xid else ""}'.strip())
    page, _, url = show(evaluate(b, tid, 'document.title + "\\n" + location.href')).partition('\n')
    b.close()
    os.utime(mine)
    page = page or url or 'a page'
    where = CONF.get('remote') or socket.gethostname()
    what = message or 'Please look at this page.'
    body = (f"{what}\n\nPage: {page}\n{url}\n\nOpen RustDesk and connect to {where}: the page is in front there. "
            f"When you have finished, tell the session in its chat.")
    sent = ''
    try:
        n = kp.load('notify')
        out = n.send(f'A Claude session needs you in the remote desktop: {page}'[:120], body)
        sent = f'not sent, kept in the Kit ({out[0][1][1]})' if out and out[0][0] == n.IN_KIT else \
            ', '.join(n.NAMES.get(w, w) for w, (ok, _) in out if ok) or 'not sent'
    except Exception as e:   # the notice is a help; the window is in front whatever happens to it
        sent = f'not sent ({type(e).__name__})'
    log(f'Claude window: shown to the person for a{"n agent" if agent else " session"}; notice: {sent}')
    print(f"The page \"{page}\" is in front of the remote desktop. Notice: {sent}.\n"
          f"Tell the person in your reply: {what} Open RustDesk and connect to {where}; the page is in front there. "
          f"Run claude-window done (or hide) when they have finished.")
    return 0


def main(argv):
    cmd = argv[0] if argv else ''
    if not cmd:
        print(__doc__.split('\n\n')[1])
        return 2
    if cmd in ('go', 'url', 'text', 'js', 'done', 'show', 'hide'):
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
        elif cmd == 'show':
            return show_window(' '.join(argv[1:]).strip())
        elif cmd == 'hide':
            with locked():
                restore(KEY)
            print(f"This {OWNER}'s window is behind again; its page stays.")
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
            print(f'unknown command: {cmd} (use go, url, text, js, show or done)', file=sys.stderr)
            return 2
    except (Fail, OSError, socket.timeout) as e:
        print(explain(e), file=sys.stderr)
        log(f'Claude window: {cmd} failed for a{"n agent" if agent else " session"}: {e}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
