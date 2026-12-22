#!/usr/bin/python3
"""PROBE (temporary): what a real Chrome does with its windows on a GitHub macOS runner."""
import base64, json, os, pwd, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
if not os.environ.get('GITHUB_ACTIONS'):
    print('skipped: only on a GitHub runner'); sys.exit(0)
T = tempfile.mkdtemp(prefix='cwf-', dir='/tmp')
KIT, LOG = T + '/kit', T + '/log'
os.makedirs(KIT)
AE = open(HOOKS + '/chrome-ae.js').read()

def sh(*a, **k):
    try:
        r = subprocess.run(a, capture_output=True, text=True, timeout=k.pop('timeout', 12), **k)
        return (r.stdout + (' ERR ' + r.stderr if r.stderr.strip() else '')).strip()
    except subprocess.TimeoutExpired:
        return 'TIMEOUT'

def jxa(code, *args, **k):
    return sh('/usr/bin/osascript', '-l', 'JavaScript', '-', *[str(a) for a in args], input=code, **k)

STATE = AE + r"""
ObjC.import('CoreGraphics'); ObjC.import('AppKit')
function run(a) {
  PID = Number(a[0])
  function screen() { return ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (w) { return w.kCGWindowLayer === 0 }) }
  var ch = (get(prop('ID  ', every('cwin'))) || []).map(function (i) { var w = obj('cwin', null, 'ID  ', D.descriptorWithInt32(Number(i))); return {t: get(prop('GNam', w)) ? 'KIT' + String(i).slice(-3) : get(prop('pnam', w)), v: get(prop('pvis', w))} })
  var vis = ch.filter(function (c) { return c.v }), l = screen(), k = 0, n = l.filter(function (w) { return w.kCGWindowOwnerPID === PID }).length
  return ObjC.unwrap($.NSWorkspace.sharedWorkspace.frontmostApplication.localizedName) + ' || ' + l.map(function (w) { return w.kCGWindowOwnerPID === PID ? (n === vis.length ? vis[k++].t : 'chrome?') : '<' + w.kCGWindowOwnerName + '>' }).join(' ') + (n === vis.length ? '' : ' (chrome says ' + vis.map(function (c) { return c.t }).join(' ') + ')')
}"""
def focus():
    return sh('/usr/bin/osascript', '-e', 'tell application "System Events" to tell (first process whose unix id is %d) to get {frontmost, name of (value of attribute "AXFocusedWindow")}' % PID)
def state(label):
    print('--', label, '\n     ', jxa(STATE, PID), '| focus', focus()); sys.stdout.flush()

def step(code, *a):
    """one step with W(id) in scope"""
    return jxa(AE + "\nObjC.import('AppKit');function W(i) { return obj('cwin', null, 'ID  ', D.descriptorWithInt32(Number(i))) }\nfunction run(a) { PID = Number(a[0]); " + code + ' }', PID, *a)

class CDP(object):
    def __init__(self, port, path):
        self.s = socket.create_connection(('127.0.0.1', port), 20)
        self.s.sendall(('GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (path, port, base64.b64encode(os.urandom(16)).decode())).encode())
        b = b''
        while b'\r\n\r\n' not in b: b += self.s.recv(1)
        self.n = 0
    def read(self, n):
        b = b''
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c: raise EOFError
            b += c
        return b
    def call(self, method, **params):
        self.n += 1
        d = json.dumps({'id': self.n, 'method': method, 'params': params}).encode()
        h = bytes([0x81]) + (bytes([0x80 | len(d)]) if len(d) < 126 else bytes([0x80 | 126]) + struct.pack('>H', len(d)))
        self.s.sendall(h + b'\0\0\0\0' + d)
        while True:
            x = self.read(2); n = x[1] & 127
            if n == 126: n = struct.unpack('>H', self.read(2))[0]
            elif n == 127: n = struct.unpack('>Q', self.read(8))[0]
            m = json.loads(self.read(n))
            if m.get('id') == self.n: return m.get('result', m.get('error'))

def cw(*a, agent='', dry=False, **env):
    e = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'HOME': os.environ['HOME'], 'CLAUDE_CODE_SESSION_ID': 's1', 'CLAUDE_PID': str(os.getpid()),
         'CLAUDE_WINDOW_AGENT': agent, 'STTARK_KIT_DIR': KIT, 'STTARK_KIT_LOG': LOG, 'STTARK_WINDOW_CHROME': str(PID)}
    e.update(env)
    n = len(open(LOG).read()) if os.path.exists(LOG) else 0
    t0 = time.time()
    r = sh('/bin/zsh', HOOKS + '/claude-window.sh', *a, env=e, timeout=100)
    print('$ claude-window', *a, agent, '->', r[:300].replace('\n', ' | '), '(%.1f s)' % (time.time() - t0))
    if os.path.exists(LOG): print('  LOG', open(LOG).read()[n:].strip())
    sys.stdout.flush()
    return r

print('PROBE START', sh('sw_vers', '-productVersion'))
DB = pwd.getpwuid(os.getuid()).pw_dir + '/Library/Application Support/com.apple.TCC/TCC.db'
cols = 'service,client,client_type,auth_value,auth_reason,auth_version,csreq,policy_id,indirect_object_identifier_type,indirect_object_identifier,indirect_object_code_identity,flags'
print('grant', sh('sudo', '-n', '/usr/bin/sqlite3', DB, "insert or replace into access (%s) select %s from access where service='kTCCServiceAppleEvents' and indirect_object_identifier='com.apple.finder'; select client, auth_value from access where indirect_object_identifier='com.google.Chrome'" % (cols, cols.replace('indirect_object_identifier,', "'com.google.Chrome',").replace('indirect_object_code_identity', 'NULL'))))
f = sh('lsappinfo', 'front'); print('lsappinfo', f, repr(sh('lsappinfo', 'info', '-only', 'pid', f)), repr(sh('lsappinfo', 'info', '-only', 'bundleid', f)))

prof = T + '/profile'
os.makedirs(prof + '/Default')
json.dump({'browser': {'allow_javascript_apple_events': True}, 'account_values': {}}, open(prof + '/Default/Preferences', 'w'))
p = subprocess.Popen(['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '--user-data-dir=' + prof, '--remote-debugging-port=0', '--no-first-run', '--no-default-browser-check',
                      '--window-size=900,600', '--use-mock-keychain', 'data:text/html,<title>P1</title>P1'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
PID = p.pid
for i in range(100):
    try: port, path = open(prof + '/DevToolsActivePort').read().split('\n')[:2]; break
    except (OSError, ValueError): time.sleep(0.3)
cdp = CDP(int(port), path)
time.sleep(3)
state('chrome started')
if '||' not in jxa(STATE, PID): print('no Apple events'); p.kill(); sys.exit(1)
subprocess.Popen(['open', '-a', 'TextEdit', os.path.join(HOOKS, 'chrome-ae.js')]); time.sleep(4)
state('TextEdit opened')
def newwin(name, bg, **k):
    r = cdp.call('Target.createTarget', url='data:text/html,<title>%s</title>%s' % (name, name), newWindow=True, background=bg, **k)
    time.sleep(1.5); print('made', name, 'background' if bg else 'front', r); return r
newwin('P2', False, width=1000, height=650)
def activate(): return step("var e = D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(fc('misc'), fc('actv'), D.descriptorWithProcessIdentifier(PID), -1, 0); e.sendEventWithOptionsTimeoutError(3, 10, Ref())")
def ids(): return [x for x in step("return (get(prop('ID  ', every('cwin')))||[]).join(' ')").split() if x.isdigit()]
def title(i): return step("return get(prop('pnam', W(a[1])))", i)
def raise_(i): r = step("set(prop('pidx', W(a[1])), D.descriptorWithInt32(1))", i); time.sleep(0.7); return r
def kits(): return [i for i in ids() if step("return get(prop('GNam', W(a[1])))", i) == 'Claude']
def close(i): step("send('core', 'clos', {'----': W(a[1])})", i); time.sleep(0.7)
def front(app): sh('open', '-a', app); time.sleep(1.5)
newwin('JOB', True, windowState='maximized')
names = {title(i): i for i in ids()}; print(names)
P1, P2, JOB = names['P1'], names['P2'], names['JOB']
os.makedirs(T + '/folder'); sh('open', T + '/folder'); time.sleep(3)
front('TextEdit'); state('1: order between apps')
for wait in (0, 0.05, 0.3, 1):
    print('make, wait %s, index 2:' % wait, step("var w = make('cwin'); var i = get(prop('ID  ', w)); delay(%s); try { set(prop('pidx', W(i)), D.descriptorWithInt32(2)) } catch (e) { return i + ' ' + e.message } return i" % wait)); time.sleep(1); state('2: after')
    n = [i for i in ids() if title(i) == 'New Tab'][0]
    if wait == 1:
        for k in (3, 4, 2):
            print('index', k, step("set(prop('pidx', W(a[1])), D.descriptorWithInt32(%d))" % k, n)); time.sleep(0.7); state('2: index %d' % k)
    close(n); state('2: closed'); front('Finder'); front('TextEdit')
state('3: before open, other apps between'); cw('js', 'location.href'); state('3: after open')
k = kits()[0]; raise_(k); front('Finder'); front('TextEdit'); state('4: Kit window first in Chrome, other apps in front'); cw('raw', 'close-win', k); time.sleep(1); state('4: closed')
raise_(JOB); front('Finder'); front('TextEdit')
# macOS 27's lsappinfo
os.makedirs(T + '/bin')
open(T + '/bin/lsappinfo', 'w').write("""#!/bin/zsh
[[ $1 == front ]] && exec /usr/bin/lsappinfo front
v=$(/usr/bin/lsappinfo "$@" | sed -n 's/^"pid"=//p')
if [[ $3 == pid ]]; then print -r -- "    pid = $v !cgsConnection !signalled type=[ NULL ]"; else /usr/bin/lsappinfo "$@"; fi
""")
os.chmod(T + '/bin/lsappinfo', 0o755)
P27 = T + '/bin:/usr/bin:/bin:/usr/sbin:/sbin'
state('5: JOB first in Chrome; before open on macOS 27')
cw('js', 'location.href', agent='E1', PATH=P27); state('5: after open')
raise_(P2); activate(); time.sleep(1); state('6: Chrome in front, P2 first')
k = kits()[0]; raise_(JOB); raise_(k); state('6: Kit first, JOB second'); cw('js', 'location.href', agent='E2'); state('6: after open')
k = kits()[0]; raise_(k); state('7: Kit first'); cw('raw', 'close-win', k); time.sleep(1); state('7: key Kit window closed')
p.terminate()
shutil.rmtree(T, ignore_errors=True)
sys.exit(1)
