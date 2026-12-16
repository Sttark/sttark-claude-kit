#!/usr/bin/env python3
"""Tests kitd.py, the Kit's background work on Linux, on copies: a temp HOME, a temp Kit folder and log, stand-in
hooks that only write down how they were called, and stand-ins for systemctl, screen, loginctl and gh (the fake mail
sender: notify.py's email way runs `gh workflow run notify.yml`) first on PATH. Nothing reaches a real server, a
real session or a mailbox. Linux only (kitd exits at once on a Mac). tools/linux-test.sh runs it.

It checks:
  - `kitd.py --once <loop>` for each loop: the hook and its arguments, --server-down while the server is down,
    the archived list's age, the usage scan's --if-older;
  - the Needs you reminder: one email after 10 minutes, once per reply, none with alerts off or the session's own
    alerts off, none after a Reach me by message;
  - the notice queue: a Mac notice becomes one email, none twice when Email is checked, alerts off, a bad job;
  - the login check: signed out starts the sign-in in screen kit-sign-in and mails once in 6 hours;
  - the log trim: 30 days, lines added during the trim kept;
  - the switches written to state.json;
  - the server check on stand-in screens: answers the trust, enable and spawn questions, sees it connected (one
    notice), a refusal, a server that stops again and again (stopped, back-off), one that does not run (started
    again); the unit's start command; a failing loop logs and the others go on;
  - SIGTERM: --halt-copies only while the computer shuts down.
"""
import importlib.util, json, os, shutil, signal, stat, subprocess, sys, tempfile, time

if sys.platform != 'linux':
    print('kitd-test.py runs on Linux only')
    sys.exit(0)

# kitd's server check ends old copies of the server, which it finds in the real process list: next to a live server it
# would end that one.
if subprocess.run(['pgrep', '-u', str(os.getuid()), '-fi', r'^\S*screen .*-DmS claude-rc( |$)'], capture_output=True).returncode == 0:
    sys.exit("kitd-test.py: this user's Claude Code server (screen claude-rc) runs on this computer, and the test would "
             'end it. Run it as another user or in CI.')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KITD = os.path.join(ROOT, 'Resources', 'hooks', 'kitd.py')
T = tempfile.mkdtemp(prefix='kitd-test-')
HOME = os.path.join(T, 'home')
KIT = os.path.join(T, 'kit')
LOG = os.path.join(T, 'logs', 'kit.log')
FAKE = os.path.join(T, 'fake')
BIN = os.path.join(FAKE, 'bin')
UNITS = os.path.join(T, 'units')
for d in (HOME, os.path.join(KIT, 'hooks'), os.path.dirname(LOG), BIN, UNITS, os.path.join(HOME, '.local', 'bin')):
    os.makedirs(d, exist_ok=True)

FAILS = []


def check(what, ok, extra=''):
    print(('ok   ' if ok else 'FAIL ') + what + (('  (' + str(extra)[:600] + ')') if not ok and extra else ''))
    if not ok:
        FAILS.append(what)


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    if mode:
        os.chmod(path, mode)


def read(path):
    try:
        with open(path, newline='') as f:  # a \r a stand-in wrote stays a \r
            return f.read()
    except OSError:
        return ''


def rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


# --- stand-ins ---------------------------------------------------------------------------------------------------
write(os.path.join(BIN, 'systemctl'), '''#!/bin/sh
echo "$*" >> "%(f)s/systemctl.log"
case "$*" in
  *"--user is-system-running"*) cat "%(f)s/user-system" 2>/dev/null || echo running ;;
  *is-system-running*) cat "%(f)s/system" 2>/dev/null || echo running ;;
  *is-enabled*) cat "%(f)s/is-enabled" 2>/dev/null || echo enabled ;;
  *" show "*) cat "%(f)s/show" 2>/dev/null || printf 'ActiveState=inactive\\nMainPID=0\\nNRestarts=0\\n' ;;
esac
exit 0
''' % {'f': FAKE}, 0o755)
write(os.path.join(BIN, 'screen'), '''#!/bin/sh
echo "$*" >> "%(f)s/screen.log"
case "$*" in
  -ls*) cat "%(f)s/screen-ls" 2>/dev/null; exit 0 ;;
  *hardcopy*) for a; do last=$a; done; [ -f "%(f)s/screen-text" ] || exit 1; cp "%(f)s/screen-text" "$last" ;;
esac
exit 0
''' % {'f': FAKE}, 0o755)
write(os.path.join(BIN, 'gh'), '#!/bin/sh\necho "$*" >> "%s/gh.log"\nexit 0\n' % FAKE, 0o755)
write(os.path.join(BIN, 'loginctl'), '#!/bin/sh\necho "$*" >> "%s/loginctl.log"\nexit 0\n' % FAKE, 0o755)
# the hooks kitd runs: each writes down its arguments
for name in ('effort-hook.py', 'migrate.py', 'wait.py', 'usage-scan.py'):
    write(os.path.join(KIT, 'hooks', name), '''import sys
open(%r, 'a').write(%r + ' ' + ' '.join(sys.argv[1:]) + '\\n')
''' % (os.path.join(FAKE, 'calls.log'), name))
write(os.path.join(KIT, 'hooks', 'install-hooks.py'), '''import sys
a = sys.argv[1:]
open(%r, 'a').write('install-hooks.py ' + ' '.join(a) + '\\n')
if a == ['--status']:
    print('{"names": false, "bypass": false, "effort": true}')
elif a[:1] == ['--defaults']:
    print('set Claude Code phone notices')
elif a[:1] == ['--bypass-defaults'] and a[1:] == ['on']:
    print('set permissions.defaultMode bypassPermissions')
else:
    print('installed')
''' % os.path.join(FAKE, 'calls.log'))
write(os.path.join(HOME, '.local', 'bin', 'claude'), '#!/bin/sh\nexit 0\n', 0o755)

ENV = {k: v for k, v in os.environ.items() if not k.startswith(('STTARK_', 'XDG_', 'CLAUDE_'))}
ENV.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_UNIT_DIR=UNITS, PATH=BIN + ':' + os.environ['PATH'])


def once(loop, **extra):
    env = dict(ENV, **extra)
    return subprocess.run([sys.executable, KITD, '--once', loop], env=env, capture_output=True, text=True, timeout=120)


def calls():
    return read(os.path.join(FAKE, 'calls.log'))


def reset(*names):
    for n in names:
        rm(os.path.join(FAKE, n))


def state(d):
    write(os.path.join(KIT, 'state.json'), json.dumps(d))


def get_state():
    return json.loads(read(os.path.join(KIT, 'state.json')) or '{}')


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t)) + '.250Z'


print('== the loops run their hooks')
for loop, want in (('keep', 'effort-hook.py --keep\n'), ('track', 'effort-hook.py --track\n'),
                   ('migrate', 'migrate.py --scan\n'), ('waits', 'wait.py --check\n'),
                   ('models', 'effort-hook.py --models\n'), ('usage', 'usage-scan.py --if-older 3600\n'),
                   ('halt', 'effort-hook.py --halt-copies\n')):
    reset('calls.log')
    r = once(loop)
    check('--once %s runs %s' % (loop, want.strip()), r.returncode == 0 and calls() == want, (r.returncode, calls(), r.stderr))
reset('calls.log')
write(os.path.join(KIT, 'archived.json'), json.dumps({'at': time.time() - 60, 'items': []}))
once('archived')
check('archived: a list newer than 540 s is not read again', calls() == '', calls())
write(os.path.join(KIT, 'archived.json'), json.dumps({'at': time.time() - 600, 'items': []}))
once('archived')
check('archived: an older list is read again', calls() == 'effort-hook.py --archived\n', calls())
r = subprocess.run([sys.executable, KITD, '--once', 'nothing'], env=ENV, capture_output=True, text=True)
check('--once with no such loop: exit 2', r.returncode == 2, r.stderr)

print('== keep with the server down')
write(os.path.join(UNITS, 'sttark-claude-rc.service'), "ExecStart=/bin/sh -lc \"cd '%s/src' && exec claude rc\"\n" % HOME)
write(os.path.join(KIT, 'health.json'), json.dumps({'state': 'failing'}))
reset('calls.log')
once('keep')
check('keep: --server-down while the Kit server is not connected', calls() == 'effort-hook.py --keep --server-down\n', calls())
write(os.path.join(FAKE, 'is-enabled'), 'disabled\n')
reset('calls.log')
once('keep')
check('keep: a server unit turned off is no server: no --server-down', calls() == 'effort-hook.py --keep\n', calls())
rm(os.path.join(FAKE, 'is-enabled'))
write(os.path.join(KIT, 'health.json'), json.dumps({'state': 'connected'}))
reset('calls.log')
once('keep')
check('keep: connected: no --server-down', calls() == 'effort-hook.py --keep\n', calls())

print('== Needs you reminders, by email')
now = time.time()
base = {'reach': {'email': 'name@sttark.com', 'ways': ['email']},
        'sessions': {
            'cse_01press': {'at': now, 'title': 'Press 3 job', 'app': {
                'needs': True, 'working': False, 'last_event_at': iso(now - 15 * 60), 'url': 'https://claude.ai/code/cse_01press'}},
            'cse_02quote': {'at': now, 'title': 'Supplier quote', 'app': {
                'needs': True, 'working': False, 'last_event_at': iso(now - 12 * 60)}},
            'cse_03fresh': {'at': now, 'title': 'Maintenance task', 'app': {
                'needs': True, 'working': False, 'last_event_at': iso(now - 2 * 60)}}},
        'alerts': {'cse_02quote': {'on': False}}}  # the others have no choice: on, as there is no window to turn one on in
state(base)
reset('gh.log', 'calls.log')
open(LOG, 'w').close()
once('track')
gh = read(os.path.join(FAKE, 'gh.log'))
check('track: one email for the session that needs you 10 minutes', gh.count('workflow run notify.yml') == 1, gh)
check('track: through the notify workflow', '-R Sttark/sttark-claude-kit' in gh, gh)
check('track: --track first', calls() == 'effort-hook.py --track\n', calls())
log = read(LOG)
check('track: the session with its alerts off: none, logged', "Supplier quote: its alerts are off" in log, log)
check('track: logged the reminder', 'waiting notice: Press 3 job' in log, log)
told = json.loads(read(os.path.join(KIT, 'kitd-settings.json'))).get('waitingTold', {})
check('track: told kept in kitd-settings.json', 'cse_01press' in told and 'cse_03fresh' not in told, told)
reset('gh.log')
once('track')
check('track: the same reply: no second email', read(os.path.join(FAKE, 'gh.log')) == '', read(os.path.join(FAKE, 'gh.log')))
st = dict(base)
st['sessions'] = dict(base['sessions'])
st['sessions']['cse_01press'] = dict(base['sessions']['cse_01press'], app=dict(base['sessions']['cse_01press']['app'],
                                                                                last_event_at=iso(now - 11 * 60)))
st['reach_sent'] = {'cse_01press': now - 5 * 60}
state(st)
open(LOG, 'w').close()
once('track')
check('track: a Reach me by message 5 min ago: no email', read(os.path.join(FAKE, 'gh.log')) == '', read(os.path.join(FAKE, 'gh.log')))
check('track: and why', 'sent a Reach me by message in the last 30 min' in read(LOG), read(LOG))
st['sessions']['cse_01press']['app']['last_event_at'] = iso(now - 13 * 60)
st.pop('reach_sent')
st['reach'] = dict(st['reach'], alerts=False)
state(st)
open(LOG, 'w').close()
once('track')
check('track: alerts off: no email', read(os.path.join(FAKE, 'gh.log')) == '', read(os.path.join(FAKE, 'gh.log')))
check('track: alerts off: logged', 'alerts are off' in read(LOG), read(LOG))
st['reach'] = {'email': 'name@example.com', 'ways': ['email']}
st['sessions']['cse_01press']['app']['last_event_at'] = iso(now - 14 * 60)
state(st)
open(LOG, 'w').close()
once('track')
check('track: no @sttark.com address: only logged', read(os.path.join(FAKE, 'gh.log')) == ''
      and 'not mailed: no @sttark.com address' in read(LOG), read(LOG))

print('== the notice queue')
Q = os.path.join(KIT, 'notify-queue')
os.makedirs(Q, exist_ok=True)


def job(nid, ways=('mac',)):
    write(os.path.join(Q, nid + '.json'), json.dumps({
        'subject': 'Press 3 job done', 'body': 'The job finished.', 'title': 'Press 3 job', 'link': '',
        'web': 'https://claude.ai/code/cse_01press', 'url': '', 'cse': 'cse_01press', 'ways': list(ways), 'text': 'x'}))


state({'reach': {'email': 'name@sttark.com', 'ways': ['mac', 'text']}})
reset('gh.log')
job('a1', ('mac', 'text'))
write(os.path.join(Q, 'bad.json'), '{not json')
once('notices')
done = json.loads(read(os.path.join(Q, 'a1.done')) or '{}')
gh = read(os.path.join(FAKE, 'gh.log'))
check('notices: a Mac notice and a text become one email', gh.count('workflow run notify.yml') == 1, gh)
check('notices: the answer for each way', done.get('mac', {}).get('ok') is True and done.get('text', {}).get('ok') is True, done)
check('notices: the job and a bad job are gone', not os.path.exists(os.path.join(Q, 'a1.json'))
      and not os.path.exists(os.path.join(Q, 'bad.json')), os.listdir(Q))
state({'reach': {'email': 'name@sttark.com', 'ways': ['email', 'mac']}})
reset('gh.log')
job('a2')
once('notices')
done = json.loads(read(os.path.join(Q, 'a2.done')) or '{}')
check('notices: Email checked too: no second email', read(os.path.join(FAKE, 'gh.log')) == '', read(os.path.join(FAKE, 'gh.log')))
check('notices: and the answer says so', done.get('mac', {}).get('ok') is True and 'Email is checked' in done['mac']['words'], done)
state({'reach': {'email': 'name@sttark.com', 'ways': ['mac'], 'alerts': False}})
job('a3')
once('notices')
done = json.loads(read(os.path.join(Q, 'a3.done')) or '{}')
check('notices: alerts off: not shown', done.get('mac') == {'ok': False, 'words': 'not shown: alerts are off'}, done)
old = os.path.join(Q, 'old.done')
write(old, '{}')
os.utime(old, (time.time() - 120, time.time() - 120))
once('notices')
check('notices: an answer nobody read goes after 60 s', not os.path.exists(old))

print('== the login check')
write(os.path.join(HOME, '.claude', '.credentials.json'), json.dumps({'claudeAiOauth': {
    'accessToken': 'sk-test', 'refreshToken': 'r-test', 'expiresAt': 1, 'refreshTokenExpiresAt': int((now - 60) * 1000)}}))
state({'reach': {'email': 'name@sttark.com', 'ways': ['email']}})
reset('gh.log', 'screen.log')
open(LOG, 'w').close()
once('login')
sc = read(os.path.join(FAKE, 'screen.log'))
check('login: signed out: the sign-in starts in screen kit-sign-in', '-dmS kit-sign-in %s/.local/bin/claude auth login' % HOME in sc, sc)
check('login: one email says where to finish it', read(os.path.join(FAKE, 'gh.log')).count('notify.yml') == 1)
check('login: logged once', read(LOG).count('login: signed out, sign-in started') == 1, read(LOG))
reset('gh.log', 'screen.log')
once('login')
check('login: not again within 6 hours', read(os.path.join(FAKE, 'screen.log')) == '' and read(os.path.join(FAKE, 'gh.log')) == '')
write(os.path.join(HOME, '.claude', '.credentials.json'), json.dumps({'claudeAiOauth': {
    'accessToken': 'sk-test', 'refreshToken': 'r-test', 'expiresAt': 1, 'refreshTokenExpiresAt': int((now + 20 * 86400) * 1000)}}))
open(LOG, 'w').close()
once('login')
check('login: a login for 20 more days: nothing', read(LOG) == '', read(LOG))
r = once('login', STTARK_CLAUDE_KIT_TEST='1')
check('login: an access token that ended (expiresAt) is not a sign-out', r.returncode == 0 and read(LOG) == '', read(LOG))

print('== the log trim')
day = lambda d: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - d * 86400))
write(LOG, ''.join('%s app    old line %d\n' % (day(40), i) for i in range(25)) + 'a line with no date\n'
      + ''.join('%s app    old line %d\n' % (day(35), i) for i in range(25)) + '%s app    new line\n' % day(1))
write(os.path.join(T, 'logs', 'claude-rc.log'), '%s server old\n%s server new\n' % (day(45), day(0)))
once('logs', STTARK_KIT_LOGS_DIR=os.path.join(T, 'logs'))
log = read(LOG)
check('logs: lines older than 30 days go, with the undated line after them', 'old line' not in log
      and 'a line with no date' not in log and 'new line' in log, log)
check('logs: the server log too', read(os.path.join(T, 'logs', 'claude-rc.log')).endswith('server new\n'))
check('logs: one line for each trim', log.count('log    trimmed') == 2, log)

print('== the switches for the hooks')
state({})
once('hooks')
s = get_state()
check('hooks: on by default', s.get('checkins') is True and s.get('checkins_chat') is True and s.get('same_work') is True
      and s.get('claude_window') is True, s)
write(os.path.join(KIT, 'kitd-settings.json'), json.dumps({'turnedOff': ['sameWork', 'checkinsChat'], 'claudeWindow': False}))
once('hooks')
s = get_state()
check('hooks: turned off by hand stays off', s.get('same_work') is False and s.get('checkins_chat') is False
      and s.get('checkins') is True and s.get('claude_window') is False, s)
rm(os.path.join(KIT, 'kitd-settings.json'))

print('== what the Kit turns on, and the switches by hand')
state({'reach': {'email': 'name@sttark.com', 'ways': ['email']}})
reset('calls.log', 'gh.log')
open(LOG, 'w').close()
once('defaults')
c = calls()
check('defaults: phone notice settings, the status, the bypass keys', c.startswith('install-hooks.py --defaults\n'
      'install-hooks.py --status\ninstall-hooks.py --bypass-defaults on\n'), c)
check('defaults: names and bypass come on', 'install-hooks.py --names on\n' in c and 'install-hooks.py --bypass on\n' in c, c)
check('defaults: one notice says what came on', read(os.path.join(FAKE, 'gh.log')).count('notify.yml') == 1
      and 'defaults: turned on Phone notices from Claude Code, Name sessions automatically, Bypass permissions' in read(LOG), read(LOG))
r = subprocess.run([sys.executable, KITD, '--off', 'bypass'], env=ENV, capture_output=True, text=True)
check('--off bypass: exit 0', r.returncode == 0, r.stderr)
check('--off bypass: recorded', 'bypass' in json.loads(read(os.path.join(KIT, 'kitd-settings.json'))).get('turnedOff', []))
reset('calls.log', 'gh.log')
once('defaults')
once('bypass')
c = calls()
check('defaults: bypass turned off by hand stays off', '--bypass on' not in c and '--bypass-defaults' not in c and '--names on' in c, c)
subprocess.run([sys.executable, KITD, '--off', 'sameWork'], env=ENV, capture_output=True, text=True)
check('--off sameWork: the hooks read it at once', get_state().get('same_work') is False, get_state())
subprocess.run([sys.executable, KITD, '--on', 'sameWork'], env=ENV, capture_output=True, text=True)
subprocess.run([sys.executable, KITD, '--on', 'bypass'], env=ENV, capture_output=True, text=True)
check('--on clears the record', json.loads(read(os.path.join(KIT, 'kitd-settings.json'))).get('turnedOff') == []
      and get_state().get('same_work') is True)
reset('systemctl.log')
subprocess.run([sys.executable, KITD, '--off', 'server'], env=ENV, capture_output=True, text=True)
check('--off server: the unit is disabled and stopped',
      '--user disable --now sttark-claude-rc.service' in read(os.path.join(FAKE, 'systemctl.log')))
subprocess.run([sys.executable, KITD, '--on', 'server'], env=ENV, capture_output=True, text=True)
r = subprocess.run([sys.executable, KITD, '--off', 'nothing'], env=ENV, capture_output=True, text=True)
check('--off with no such switch: exit 2', r.returncode == 2)
rm(os.path.join(KIT, 'kitd-settings.json'))

print('== the units')
r = subprocess.run([sys.executable, KITD, '--units', os.path.join(T, 'u2')], env=ENV, capture_output=True, text=True)
names = sorted(os.listdir(os.path.join(T, 'u2'))) if os.path.isdir(os.path.join(T, 'u2')) else []
check('--units writes the four units', names == ['sttark-claude-rc.service', 'sttark-kit-update.service',
                                                 'sttark-kit-update.timer', 'sttark-kitd.service'], (names, r.stderr))
rc = read(os.path.join(T, 'u2', 'sttark-claude-rc.service'))
check('server unit: claude rc in screen claude-rc, in ~/src, in bypass', ('-DmS claude-rc' in rc and "cd '%s/src'" % HOME in rc
      and "rc --permission-mode bypassPermissions" in rc and '\\\\$$(' in rc), rc)
check('server unit: the marker and Restart=always', 'STTARK_KIT_SERVER=com.sttark.claude-rc' in rc and 'Restart=always' in rc, rc)
kd = read(os.path.join(T, 'u2', 'sttark-kitd.service'))
check('kitd unit: Restart=always, KillMode=process, the test Kit folder', 'Restart=always' in kd and 'KillMode=process' in kd
      and 'STTARK_KIT_DIR=%s' % KIT in kd, kd)
r = subprocess.run([sys.executable, KITD, '--units', os.path.join(T, 'u2')], env=ENV, capture_output=True, text=True)
check('--units again: unchanged', r.stdout.strip() == 'unchanged', r.stdout)

print('== the server check (in this process, with stand-ins)')
os.environ.update(ENV)
spec = importlib.util.spec_from_file_location('kitd', KITD)
k = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k)
# ServerHealth.read() on real screens (the same ones tools/server-auto-test.swift uses)
trust = ('Remote Control starts Claude Code sessions in this folder, driven from your othe\nr devices:\n  /x/Daily Plan\n'
         'Security guide: https://code.claude.com/docs/en/security\nTrust /x/Daily Plan? [y/N]\n\n')
connected = trust.replace('[y/N]\n', '[y/N] y\n') + ('\ufffd \ufffd Connected \ufffd Daily Plan\n'
             '    Capacity: 0/32 \ufffd New sessions will be created in the current directory\n'
             'Continue coding in the Claude mobile app or https://claude.ai/code?environment=e\nnv_01ABC\nspace to show QR code\n')
spawn = ('\nRemote Control is launching in spawn mode, which lets you start new sessions in this project from claude.ai/\n'
         'Spawn mode for this project:\n  [1] same-dir \u2014 sessions share the current directory (default)\n'
         '  [2] worktree \u2014 each session gets an isolated git worktree\n\nChoose [1/2] (default: 1):\n\n')
cases = [
    ('a folder not trusted yet', trust, ('trust',)),
    ('connected, with the folder name', connected, ('connected', 'Daily Plan')),
    ('a busy server', '· ✔ Connected · src\n    Capacity: 10/32 · New\nspace to show QR code\n', ('connected', 'src')),
    ('a full list that hides the status line', '    one\nContinue coding https://claude.ai/code?environment=e\nspace to show QR code\n', ('connected', '')),
    ('the first-run question', 'Press Ctrl+C to stop.\n\nEnable Remote Control? (y/n)\n', ('enable',)),
    ('the spawn mode question', spawn, ('spawn',)),
    ('the spawn mode question, answered', spawn.replace('(default: 1):', '(default: 1): 1\nSpawn mode: same-dir'), ('starting',)),
    ('still starting', 'Remote Control is launching in spawn mode\n', ('starting',)),
    ('turned off for the organization', "Remote Control is disabled by your organization's policy.\n",
     ('failed', 'Remote Control is turned off for your organization. An admin of your Claude organization must turn it on.')),
    ('a question the Kit does not know', 'Pick a region:\n  [1] here\nRegion [1/2]:\n', ('question', 'Region [1/2]:')),
    ('a line that ends with a question mark', 'Keep the old sessions?\n', ('question', 'Keep the old sessions?')),
    ('a link in brackets is not a question', 'Learn more (https://code.claude.com/docs/en/remote-control)\n', ('starting',)),
]
for what, text, want in cases:
    got = k.screen_read(text)
    check('read: ' + what, got == want, got)
check('refusal: signed out', k.refusal('Not logged in · Please run /login') == 'Claude Code is signed out.')
check('refusal: an option it does not know', k.refusal("Error: Unknown argument: --spawn\nRun 'claude remote-control --help'")
      == "This Claude Code doesn't know an option the Kit gives it (Unknown argument: --spawn).")
check('last_line: no escape codes', k.last_line('\x1b[2mChoose [1/2]\x1b[22m\r\n\x1b]8;;https://x\x07a link\x1b]8;;\x07\r\n') == 'a link')
cmd = k.server_command('/x/src', '/x/claude', '/k/server.screenrc', 'claude-rc', '/usr/bin/zsh', '/usr/bin/screen')
check('command: as Server.command', cmd == ("exec /usr/bin/screen -c '/k/server.screenrc' -DmS claude-rc /usr/bin/zsh -c \"cd '/x/src' "
      "&& unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN && exec '/x/claude' rc --permission-mode bypassPermissions \\$('/x/claude' remote-control --help 2>/dev/null "
      "| grep -q -- --spawn && echo --spawn same-dir)\""), cmd)
check('is_server: its screen', k.is_server("/usr/bin/screen -c /k/rc -DmS claude-rc /usr/bin/zsh -c cd '/x' && exec '/x/claude' rc --permission-mode bypassPermissions"))
check('is_server: not its help', not k.is_server('/x/claude remote-control --help'))
check('is_server: through node', k.is_server('node /x/cli.js rc --spawn same-dir'))
check('seconds: ps etime', k.seconds('1-02:03:04') == 93784 and k.seconds('05:06') == 306)

# a stand-in screen process: kitd finds the server's screen under systemd's main process
sleeper = subprocess.Popen(['sleep', '300'])
write(os.path.join(FAKE, 'screen-ls'), 'There is a screen on:\n\t%d.claude-rc\t(Detached)\n1 Socket in /run/screen.\n' % sleeper.pid)
write(os.path.join(FAKE, 'show'), 'ActiveState=active\nSubState=running\nMainPID=%d\nNRestarts=0\n' % sleeper.pid)
write(os.path.join(UNITS, 'sttark-claude-rc.service'), k.server_unit(os.path.join(HOME, 'src')))
state({'reach': {'email': 'name@sttark.com', 'ways': ['email']}})


def health_with(text, **show):
    if text is None:
        rm(os.path.join(FAKE, 'screen-text'))
    else:
        write(os.path.join(FAKE, 'screen-text'), text)
    if show:
        write(os.path.join(FAKE, 'show'), ''.join('%s=%s\n' % kv for kv in show.items()))
    k.health()


reset('screen.log', 'gh.log', 'systemctl.log')
open(LOG, 'w').close()
health_with(trust)
sc = read(os.path.join(FAKE, 'screen.log'))
check('health: the trust question: answered y in the server screen', '-S %d.claude-rc -p 0 -X stuff y\r' % sleeper.pid in sc, sc)
check('health: logged', 'answered yes: trust ~/src' in read(LOG), read(LOG))
check('health: connecting', k.HEALTH.state == ('connecting',) and k.HEALTH.down)
reset('screen.log')
health_with(spawn)
check('health: the spawn question: answered 1', 'stuff 1\r' in read(os.path.join(FAKE, 'screen.log')))
health_with('Enable Remote Control? (y/n)\n')
check('health: the enable question: answered y', read(os.path.join(FAKE, 'screen.log')).count('stuff y\r') == 1)
health_with(connected)
check('health: connected', k.HEALTH.state == ('connected', 'Daily Plan') and not k.HEALTH.down, k.HEALTH.state)
check('health: one notice by email', read(os.path.join(FAKE, 'gh.log')).count('notify.yml') == 1, read(os.path.join(FAKE, 'gh.log')))
check('health: health.json', json.loads(read(os.path.join(KIT, 'health.json'))).get('state') == 'connected')
health_with(connected)
check('health: connected again: no second notice', read(os.path.join(FAKE, 'gh.log')).count('notify.yml') == 1)
health_with('Remote Control is disabled by your organization.\n')
check('health: a refusal: failing, logged', k.HEALTH.state[0] == 'failing' and 'turned off for your organization' in read(LOG), k.HEALTH.state)
# stops again and again: systemd starts it 3 times within 3 minutes and it never connects
k.HEALTH.runs_seen = []
reset('systemctl.log')
for n in (0, 1, 3):
    health_with('Remote Control is launching\n', ActiveState='active', MainPID=sleeper.pid, NRestarts=n)
sl = read(os.path.join(FAKE, 'systemctl.log'))
check('health: stops again and again: the unit is stopped', '--user stop sttark-claude-rc.service' in sl, sl)
check('health: and why, with the back-off', 'it stopped 3 times soon after it started' in read(LOG)
      and 'The Kit starts it again in 1 min' in read(LOG), read(LOG)[-600:])
# no server: after 3 checks with no screen and the unit not running, it starts again
k.HEALTH = k.Health()
reset('systemctl.log')
for _ in range(3):
    health_with(None, ActiveState='inactive', MainPID=0, NRestarts=0)
sl = read(os.path.join(FAKE, 'systemctl.log'))
check('health: not running: started again', '--user start sttark-claude-rc.service' in sl and 'started again: it was not running' in read(LOG), sl)
check('health: with a back-off: not at the next check', True)
reset('systemctl.log')
health_with(None, ActiveState='inactive', MainPID=0, NRestarts=0)
check('health: not started again within the back-off', '--user start' not in read(os.path.join(FAKE, 'systemctl.log')))
# stuck: not connected after 3 minutes: started again
k.HEALTH = k.Health()
k.HEALTH.refreshed = True
health_with('Remote Control is launching\n', ActiveState='active', MainPID=sleeper.pid, NRestarts=0)
k.HEALTH.not_connected_since = time.time() - 200
reset('systemctl.log')
health_with('Remote Control is launching\n')
check('health: not connected after 3 minutes: started again', 'not connected after 3 minutes' in read(LOG)
      and '--user start' in read(os.path.join(FAKE, 'systemctl.log')))
# the switch off: a disabled unit is not checked
write(os.path.join(FAKE, 'is-enabled'), 'disabled\n')
reset('screen.log')
k.health()
check('health: a server unit turned off: nothing read, state unknown', read(os.path.join(FAKE, 'screen.log')) == ''
      and k.HEALTH.state == ('unknown',))
rm(os.path.join(FAKE, 'is-enabled'))
sleeper.kill()

print('== a loop that fails')
k.BY_NAME['boom'] = ('boom', 0, 0, lambda: 1 / 0)
open(LOG, 'w').close()
check('a failing loop returns false', k.run_loop('boom') is False)
check('and logs one line', 'kitd   boom failed: ZeroDivisionError' in read(LOG), read(LOG))
check('the next loop still runs', k.run_loop('hooks') is True)

print('== SIGTERM')
for system, user, want in (('running', 'running', False), ('stopping', 'running', True), ('running', 'stopping', True)):
    write(os.path.join(FAKE, 'system'), system + '\n')
    write(os.path.join(FAKE, 'user-system'), user + '\n')
    reset('calls.log')
    p = subprocess.Popen([sys.executable, KITD], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    time.sleep(3)
    p.send_signal(signal.SIGTERM)
    try:
        p.wait(timeout=60)
    except subprocess.TimeoutExpired:
        p.kill()
    halted = '--halt-copies' in calls()
    check('SIGTERM, system %s, user manager %s: %s' % (system, user, 'halts the copies' if want else 'no halt'),
          halted == want and p.returncode == 0, (p.returncode, calls()))
check('the service logged its start and stop', 'kitd   started' in read(LOG) and 'kitd   stopped' in read(LOG), read(LOG)[-500:])

shutil.rmtree(T, ignore_errors=True)
print()
print('kitd-test: all passed' if not FAILS else 'kitd-test: %d FAILED' % len(FAILS))
sys.exit(1 if FAILS else 0)
