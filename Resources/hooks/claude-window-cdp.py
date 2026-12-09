#!/usr/bin/python3
"""claude-window on Linux: each Claude Code session, and each agent it starts, works in a Chrome window of its own,
in the Kit's own Chrome on the server's display, driven through the Chrome DevTools Protocol (CDP).

  claude-window go <url>      open a page in this session's window, wait for it to load, print its title and URL
  claude-window url           print the current title and URL
  claude-window text [chars]  print the page's visible text (first 20000 characters unless given)
  claude-window js '<code>'   run JavaScript in the page and print the result
  claude-window done          close this session's page (when you're finished with the browser)

The same commands, arguments, outputs and owners as on the Mac (claude-window.sh, which runs this file on Linux).
Run by an agent, each command works in the agent's own window (the browser guard puts CLAUDE_WINDOW_AGENT in front
of each command an agent runs), and done gives back only that window. What nobody gave back is taken back: an
agent's window when the agent stops (claude-window agent-done, from the browser guard), and any window once its
session's process ends or it goes unused for 30 minutes (claude-window cleanup, which each command also runs, at
most every 30 seconds).

The Kit's Chrome: started when it is not running, on $DISPLAY, with its own profile in the Kit folder
(claude-window-chrome; the person signs in to sites there once, through the remote desktop, and stays signed in)
and --remote-debugging-port=0, so Chrome picks a free port on 127.0.0.1 only and writes it to DevToolsActivePort in
that profile. This file reads the port from there and checks that the browser that answers is the one that wrote
it, so it never drives another Chrome. The browser guard stops every other way to reach that port or profile.

Records, one small file each, in the Kit folder:
  claude-window-tabs/<session>[.<agent>]  "<target id> <session process id>": the window (one CDP page target)
                                          a session or agent works in. The file's time is its last use.
  claude-window-spare/<target id>         a window that was given back, blank, for the next session or agent.
                                          At most 3; one that nobody takes for 30 minutes closes.

For tests: STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and log; STTARK_CHROME names the Chrome
program, STTARK_CHROME_ARGS adds flags (such as --no-sandbox on a CI runner), and STTARK_WINDOW_DRY=1 keeps it
from starting Chrome or making a window. Python standard library only.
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


def start_chrome():
    """Start the Kit's Chrome on the display, with its own profile and DevTools on 127.0.0.1 at a free port."""
    extra = shlex.split(os.environ.get('STTARK_CHROME_ARGS') or '')
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')) and not any(a.startswith('--headless') for a in extra):
        raise Fail('no display: set DISPLAY to the server display that the person sees through the remote desktop')
    os.makedirs(PROFILE, exist_ok=True)
    try:
        os.remove(os.path.join(PROFILE, 'DevToolsActivePort'))
    except OSError:
        pass
    cmd = [chrome_program(), f'--user-data-dir={PROFILE}', '--remote-debugging-port=0', '--no-first-run',
           '--no-default-browser-check', '--hide-crash-restore-bubble'] + extra + ['about:blank']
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
                    args = f.read().decode(errors='replace').split('\0')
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


def main(argv):
    cmd = argv[0] if argv else ''
    if not cmd:
        print(__doc__.split('\n\n')[1])
        return 2
    if cmd in ('go', 'url', 'text', 'js', 'done'):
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
            print(f'unknown command: {cmd} (use go, url, text, js or done)', file=sys.stderr)
            return 2
    except (Fail, OSError, socket.timeout) as e:
        print(explain(e), file=sys.stderr)
        log(f'Claude window: {cmd} failed for a{"n agent" if agent else " session"}: {e}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
