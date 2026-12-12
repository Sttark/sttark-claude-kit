#!/usr/bin/python3
"""kitd: the Kit's background work on Linux, where there is no menu bar app. One long-running service (the systemd
user unit sttark-kitd.service) that runs on Linux what the Swift app's timers run on a Mac, with the same intervals,
the same hooks and the same arguments. Each loop runs in a thread of its own: a loop that fails writes one log line
and runs again at its next time.

    kitd.py                    run every loop until SIGTERM
    kitd.py --once <loop>      run one loop once, then exit (for tests and by hand)
    kitd.py --list             the loops and their times
    kitd.py --server-run       the start command of sttark-claude-rc.service: claude rc in screen
    kitd.py --server-unit [<folder>]  print the server's unit file for <folder> (else the unit's own, else ~/src)
    kitd.py --units <folder>   write the four unit files, from Resources/linux, into <folder>
    kitd.py --off <switch>     turn a switch off and record it, so the Kit never turns it on again; --on clears it.
                               Switches: names, bypass, server, sameWork, checkins, checkinsChat,
                               crossSession

The loops (seconds: first run after the start, then the interval), and the Swift code each one follows:

  keep      15, 15      effort-hook.py --keep, with --server-down while the Kit's server is not connected
                        (Server.keepChats)
  track      0, 60      effort-hook.py --track, then a reminder for each session that needs you for 10 minutes
                        (Waiting.refresh, Waiting.notifyDue)
  migrate    0, 60      migrate.py --scan (LocalSessions.scan): Claude Code's own records in ~/.claude, so it has a
                        meaning on Linux too (terminal sessions to move, moves that wait for a reply to end)
  waits     60, 60      wait.py --check (Waits.check)
  archived  60, 600     effort-hook.py --archived when archived.json is older than 540 s (Archived.refresh)
  models     0, 86400   effort-hook.py --models (State.refreshModels)
  usage    120, 3600    usage-scan.py --if-older 3600 (SessionUsage.refresh)
  health    10, 30      the server check: reads the claude rc screen, answers its questions, starts it again
                        (ServerHealth); also 4, 8, 15 and 30 s after each start the Kit makes (Server.start)
  login     30, 3600    the Claude Code login: signed out, or ends within a day, starts the sign-in (Login.check)
  logs      60, 21600   trims the Kit's logs to 30 days and 10 MB (KitLogs)
  notices    2, 2       drains notify-queue/ (Reach.poll); each Mac notice or text goes out as an email
  hooks      0, -       once at the start: the switches the hooks read in state.json (tellHooks)
  defaults   0, -       once at the start: what the Kit turns on (KitDefaults.apply): Claude Code's phone notice
                        settings, Name sessions automatically and Bypass permissions, unless turned off by hand
  bypass   600, 600     Claude Code's bypass keys, when missing (KitDefaults.applyBypassSettings)
  halt       -, -       effort-hook.py --halt-copies (Server.haltChatsAtPowerOff), on SIGTERM while the machine
                        shuts down. A SIGTERM for a restart (an update) halts nothing.

On Linux a notice that a Mac shows (a Mac notice, a text from Messages, the Kit's own notices) goes by email to the
person's address under Reach me by (else the Claude Code login's address), through notify.py's email way. mail.py
only reads mailboxes. With no @sttark.com address, or when the mail does not go, the notice is only logged.

The settings the app keeps in macOS's UserDefaults are in kitd-settings.json in the Kit folder: turnedOff (the switches
turned off by hand: "server", "checkins", "checkinsChat", "sameWork"), claudeWindow, waitingTold, loginWarned-<end>,
serverSignInAt, serverToldFolder.

Test variables: STTARK_KIT_DIR, STTARK_KIT_LOG, STTARK_KIT_LOGS_DIR, STTARK_CLAUDE_KIT_TEST (as the app reads them),
STTARK_SERVER_LABEL, STTARK_SERVER_SCREEN, STTARK_SERVER_CLAUDE and STTARK_SERVER_LOG (a test copy of the server, as
Server.swift reads them), STTARK_SERVER_UNIT (the server's unit name), STTARK_UNIT_DIR (the folder of the user units).
screen and systemctl come from PATH, so a test puts stand-ins first.
"""
import json, os, re, shutil, signal, socket, subprocess, sys, threading, time, traceback

import importlib.util as _ilu
_spec = _ilu.spec_from_file_location('kitplatform', os.path.join(os.path.dirname(os.path.realpath(__file__)),
                                                                 'kitplatform.py'))
kp = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(kp)  # macOS or Linux: the Kit's folders and programs

HERE = os.path.dirname(os.path.realpath(__file__))
KIT = kp.kit_dir()
HOOKS = os.path.join(KIT, 'hooks')   # the hooks kitd runs: the Kit's copy, as the app runs them (hooksDir)
LOG = kp.kit_log()
STATE = os.path.join(KIT, 'state.json')
SETTINGS = os.path.join(KIT, 'kitd-settings.json')
QUEUE = os.path.join(KIT, 'notify-queue')
TEMPLATES = os.path.join(os.path.dirname(HERE), 'linux')  # Resources/linux in a checkout, linux/ in the Kit folder
PY = sys.executable or 'python3'
HOME = os.path.expanduser('~')
ENV = os.environ
TEST = bool(ENV.get('STTARK_CLAUDE_KIT_TEST'))

# the server (Server.swift): the same label, screen name and marker as on a Mac, so the hooks find it the same way
DEFAULT_LABEL = 'com.sttark.claude-rc'
LABEL = ENV.get('STTARK_SERVER_LABEL') or DEFAULT_LABEL
SERVER_TEST = LABEL != DEFAULT_LABEL
SCREEN = ENV.get('STTARK_SERVER_SCREEN') or 'claude-rc'
SERVER_LOG = ENV.get('STTARK_SERVER_LOG') or os.path.join(kp.log_dir(), 'claude-rc.log')
UNIT = ENV.get('STTARK_SERVER_UNIT') or 'sttark-claude-rc.service'
MARKER = 'STTARK_KIT_SERVER'
UNITS = ('sttark-kitd.service', 'sttark-claude-rc.service', 'sttark-kit-update.service', 'sttark-kit-update.timer')


def unit_dir():
    return ENV.get('STTARK_UNIT_DIR') or os.path.join(ENV.get('XDG_CONFIG_HOME') or os.path.join(HOME, '.config'),
                                                      'systemd', 'user')


def server_claude():
    """The Claude Code the server runs: ~/.local/bin/claude (the fixed copy of a Mac is Mac only)."""
    return ENV.get('STTARK_SERVER_CLAUDE') or os.path.join(HOME, '.local', 'bin', 'claude')


def screen_bin():
    return shutil.which('screen') or '/usr/bin/screen'


# --- the log, the state and the settings ----------------------------------------------------------------------

def log_line(tag, s):
    """A line in the Kit's log, its tag padded as the app pads it ("app   ", "server")."""
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + tag.ljust(6) + ' ' + s + '\n')
    except OSError:
        pass


def note(s):
    log_line('app', s)


def _read(path):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _change(path, edit):
    """Read, edit and write a JSON file under <file>.lock, with a new file and a rename (as State.change)."""
    import fcntl
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = _read(path)
        edit(d)
        tmp = '%s.%d.tmp' % (path, os.getpid())
        with open(tmp, 'w') as f:
            json.dump(d, f, indent=2)
        os.replace(tmp, path)


def state():
    return _read(STATE)


def change_state(edit):
    _change(STATE, edit)


def settings():
    return _read(SETTINGS)


def change_settings(edit):
    _change(SETTINGS, edit)


def turned_off(sid):
    """KitDefaults.turnedOff: a switch the person turned off by hand. The Kit never turns it on again."""
    return sid in (settings().get('turnedOff') or [])


def num(v):
    try:
        return float(v) if v is not None and not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def run(cmd, timeout=3600, **kw):
    """(exit code, output with errors) of a command; (-1, why) when it can't start."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
        return r.returncode, (r.stdout or '') + (r.stderr or '')
    except subprocess.TimeoutExpired:
        return -1, 'timed out after %d s' % timeout
    except OSError as e:
        return -1, str(e)


def hook(name, *args, timeout=3600):
    """Runs a hook from the Kit's copy, as the app runs them (Updater.run with python3)."""
    path = os.path.join(HOOKS, name)
    if not os.path.exists(path):
        log_line('kitd', '%s %s skipped: no %s' % (name, ' '.join(args), path))
        return -1, ''
    return run([PY, path] + list(args), timeout=timeout)


def systemctl(*args, timeout=60):
    return run(['systemctl', '--user'] + list(args), timeout=timeout)


# --- notices: by email on Linux ------------------------------------------------------------------------------

def _notify():
    return kp.load('notify')


def alerts_on(st=None):
    """Reach me by's Alerts switch, as notify.py alerts_on() reads it."""
    r = (st if st is not None else state()).get('reach') or {}
    return r.get('alerts') is not False


def mail(subject, body, title='', url='', cse='', link=''):
    """Sends one notice by email to the person's address under Reach me by (else the Claude Code login's address),
    through notify.py's email way (the notify workflow, from alerts@sttark.com). Logs it the way notify.py logs.
    Returns (ok, words); with no @sttark.com address the notice is only logged."""
    nt = _notify()
    r = nt.settings()
    to = (r.get('email') or '').strip()
    if not to.lower().endswith('@sttark.com'):
        words = 'not mailed: no @sttark.com address under Reach me by or in the Claude Code login'
        log_line('notify', '%s email failed: %s | %s' % ((title or '-')[:40], words, subject[:80]))
        return False, words
    m = {'subject': subject.strip(), 'body': body.strip(), 'link': link, 'title': title or '',
         'url': nt.open_link(cse, url), 'web': url or '', 'cse': cse or ''}
    try:
        ok, words = nt.email(m, r)
    except Exception as e:
        ok, words = False, '%s: %s' % (type(e).__name__, str(e)[:160])
    log_line('notify', '%s email %s: %s | %s' % ((title or '-')[:40], 'ok' if ok else 'failed', words[:120], subject[:80]))
    return ok, words


def post(nid, title, body):
    """Updater.post: the Kit's own notice. Alerts off: only a log line."""
    if not alerts_on():
        note('notice not shown, alerts are off: %s | %s' % (title, body))
        return
    mail(title, body)


def drain():
    """notices: Reach.poll. Each message claude-notify left for the app (the ways text and mac) goes out as one email.
    When Email is checked too, notify.py sent that email already, so none goes twice. The answer for each way goes
    back in <id>.done, in the shape notify.py reads; answers nobody read go after 60 s."""
    try:
        files = os.listdir(QUEUE)
    except OSError:
        return
    jobs = sorted(f for f in files if f.endswith('.json'))
    if jobs:
        st = state()
        alerts = alerts_on(st)
        mailed_already = 'email' in (_notify().settings(st).get('ways') or [])
        for name in jobs:
            path = os.path.join(QUEUE, name)
            try:
                with open(path) as f:
                    job = json.load(f)
                if not isinstance(job, dict):
                    raise ValueError('not an object')
            except (OSError, ValueError):
                try:
                    os.remove(path)
                except OSError:
                    pass
                continue
            try:
                os.remove(path)
            except OSError:
                continue  # another kitd took it
            answer, sent = {}, None
            for way in job.get('ways') or []:
                if not alerts:
                    ok, words = False, 'not shown: alerts are off'
                elif way in ('mac', 'text'):
                    if mailed_already:
                        ok, words = True, 'sent by email (Email is checked too; Linux has no Mac notice or Messages)'
                    else:
                        if sent is None:
                            sent = mail(job.get('subject') or '', job.get('body') or '', title=job.get('title') or '',
                                        url=job.get('web') or '', cse=job.get('cse') or '', link=job.get('link') or '')
                        ok, words = sent[0], 'by email on Linux: ' + sent[1]
                else:
                    ok, words = False, "not the app's"
                answer[way] = {'ok': ok, 'words': words}
            tmp = os.path.join(QUEUE, name[:-5] + '.done.tmp')
            with open(tmp, 'w') as f:
                json.dump(answer, f)
            os.replace(tmp, os.path.join(QUEUE, name[:-5] + '.done'))
    now = time.time()
    for f in os.listdir(QUEUE):
        if f.endswith('.done'):
            p = os.path.join(QUEUE, f)
            try:
                if now - os.path.getmtime(p) > 60:
                    os.remove(p)
            except OSError:
                pass


# --- Waiting on you (Waiting.swift, State.sessions) ----------------------------------------------------------

WAIT_AFTER = 10 * 60
REACH_QUIET = 30 * 60


def iso_time(s):
    """An ISO 8601 time ("2026-11-20T10:00:00.123Z") as Unix time, or None."""
    from datetime import datetime
    if not isinstance(s, str) or not s:
        return None
    t = s.strip().replace('Z', '+00:00')
    m = re.match(r'^(.*T\d\d:\d\d:\d\d)(\.\d+)?(.*)$', t)
    if m and m.group(2):  # Python before 3.11 takes 3 or 6 digits only
        t = m.group(1) + (m.group(2) + '000000')[:7] + m.group(3)
    try:
        return datetime.fromisoformat(t).timestamp()
    except ValueError:
        return None


def app_list(st):
    """State.appList: the Claude app's list when it is less than 15 minutes old (the Mac app writes it)."""
    lst = st.get('app_list') if isinstance(st.get('app_list'), dict) else {}
    at = num(lst.get('at'))
    if at is None or time.time() - at >= 15 * 60:
        return None
    return at, {x['id']: x for x in lst.get('sessions') or [] if isinstance(x, dict) and x.get('id')}


def sessions(st, hours=12):
    """State.sessions: sessions seen in the last `hours`, not archived, with their wait. Dicts: id, title, url,
    needs, since (when it began to wait on you, or None), at."""
    out = []
    lst = app_list(st)
    cutoff = time.time() - hours * 3600
    for sid, x in (st.get('sessions') or {}).items():
        if not isinstance(x, dict):
            continue
        at = num(x.get('at')) or 0
        a = x.get('app') if isinstance(x.get('app'), dict) else None
        if at <= cutoff or (a or {}).get('archived'):
            continue
        t = (x.get('title') or '').strip()
        s = {'id': sid, 'title': t or 'Session ' + sid[-6:], 'url': '', 'needs': False, 'since': None, 'at': at,
             'why': ''}
        if a:
            s['url'] = a.get('url') or ''
            s['why'] = a.get('why') or ''
            s['needs'] = bool(a.get('needs'))
            if (s['needs'] or a.get('unseen')) and not a.get('working', True):
                s['since'] = iso_time(a.get('last_event_at'))
        if lst and sid in lst[1]:
            item = lst[1][sid]
            t2 = (item.get('title') or '').strip()
            if t2:
                s['title'] = t2
            if lst[0] > (num((a or {}).get('checked')) or 0):
                if item.get('bucket') == 'working':
                    s['needs'], s['since'], s['why'] = False, None, ''
                elif item.get('bucket') == 'blocked' and item.get('unread'):
                    s['needs'] = True
                    s['why'] = s['why'] or 'waiting on your answer or permission'
                    s['since'] = s['since'] or iso_time(item.get('last'))
        out.append(s)
    out.sort(key=lambda s: (-s['at'], s['title'], s['id']))
    return out


def cse_of(sid):
    return 'cse_' + sid[8:] if sid.startswith('session_') else sid


def session_alerts_on(sid, st):
    """Alerts.on: only a session the person turned on; a row with no Remote Control id has no switch (on)."""
    c = cse_of(sid)
    if not c.startswith('cse_'):
        return True
    v = (st.get('alerts') or {}).get(c)
    return isinstance(v, dict) and v.get('on') is True


def ago(t):
    m = int((time.time() - t) / 60)
    if m < 1:
        return 'just now'
    if m < 60:
        return '%d min' % m
    if m < 1440:
        return '%d hr' % (m // 60)
    return '%d d' % (m // 1440)


def notify_due():
    """Waiting.notifyDue: each session that has needed you for 10 minutes since its last reply gets one reminder.
    A Reach me by message in the last 30 minutes, the Alerts switch off, or the session's own alerts off: none.
    On Linux the reminder is an email (no Mac notice, and the phone link is in the Mac app)."""
    st = state()
    told = dict(settings().get('waitingTold') or {})
    now = time.time()
    every = [s for s in sessions(st, hours=24) if s['since'] is not None]
    every.sort(key=lambda s: (0 if s['needs'] else 1, s['since'], s['title'], s['id']))
    due = [s for s in every if s['needs'] and WAIT_AFTER <= now - s['since'] < 86400 and told.get(s['id']) != s['since']]
    if not due:
        return
    for s in due:
        told[s['id']] = s['since']
    for k in [k for k, v in told.items() if (num(v) or 0) < now - 7 * 86400]:  # older than any reminder can be
        told.pop(k)
    change_settings(lambda d: d.__setitem__('waitingTold', told))
    names = lambda xs: ', '.join(s['title'] for s in xs)
    if not alerts_on(st):
        note('waiting notice skipped: %s: alerts are off' % names(due))
        return
    sent = {k: num(v) for k, v in (st.get('reach_sent') or {}).items() if num(v) is not None}
    quiet = [s for s in due if s['id'] in sent and now - sent[s['id']] < REACH_QUIET]
    if quiet:
        note('waiting notice skipped: %s: it sent a Reach me by message in the last 30 min' % names(quiet))
    off = {s['id'] for s in every if not session_alerts_on(s['id'], st)}
    quiet_ids = {s['id'] for s in quiet}
    muted = [s for s in due if s['id'] in off and s['id'] not in quiet_ids]
    if muted:
        note('waiting notice skipped: %s: its alerts are off' % names(muted))
    remind = [s for s in due if s['id'] not in quiet_ids and s['id'] not in off]
    if not remind:
        return
    shown = [s for s in every if s['id'] not in off]
    first = remind[0]
    subject = 'Claude needs you: %s' % first['title'] if len(remind) == 1 else '%d sessions need you' % len(remind)
    body = '\n'.join('%s, %s' % (s['title'], ago(s['since'])) for s in [x for x in shown if x['needs']][:4])
    mail(subject, body + '\n\nOpen %s with the link below.' % first['title'], title=first['title'], url=first['url'],
         cse=first['id'])
    note('waiting notice: %s' % names(remind))


# --- the Claude Code login (Login.swift) -------------------------------------------------------------------

LOGIN_WARN_DAY = 86400


def login_read():
    """(ends, signed in) from Claude Code's login, or None when there is none to read. Only the end date and whether
    the tokens are there; the tokens are never kept or logged."""
    try:
        o = kp.credentials(timeout=10).get('claudeAiOauth')
    except Exception:
        return None
    if not isinstance(o, dict):
        return None
    ms = num(o.get('refreshTokenExpiresAt')) or 0
    ends = ms / 1000 if ms > 0 else None
    signed = bool(o.get('accessToken')) and bool(o.get('refreshToken')) and (ends is None or ends > time.time())
    return ends, signed


def relative(t):
    s = t - time.time()
    if s < 3600:
        return 'in %d min' % max(1, int(s / 60))
    if s < 86400:
        return 'in %d hr' % int(s / 3600)
    return time.strftime('%a %-I:%M %p', time.localtime(t))


def login_check():
    """Login.check, hourly: signed out, or the login ends within a day: the Kit starts the sign-in."""
    i = login_read()
    if i is None:
        return
    ends, signed = i
    key = 'loginWarned-%d' % int(ends or 0)
    done = set(settings().get(key) or [])

    def mark(what):
        done.add(what)
        change_settings(lambda d: d.__setitem__(key, sorted(done)))

    if not signed:
        if 'out' not in done:
            mark('out')
            note('login: signed out, sign-in started')
        sign_in()
        return
    if ends is not None and ends - time.time() < LOGIN_WARN_DAY:
        if 'renew' not in done:
            mark('renew')
            note('login: ends %s, sign-in started' % relative(ends))
        sign_in(ends_soon=True)


def claude_found():
    return os.access(os.path.join(HOME, '.local', 'bin', 'claude'), os.X_OK)


def sign_in(ends_soon=False):
    """Server.Fix.signIn: starts Claude Code's own sign-in in a screen (kit-sign-in), at most once every 6 hours, and
    tells the person where to finish it. On Linux there may be no browser on this computer, so the notice says how to
    open that screen. When the login appears within 15 minutes, the server starts again."""
    if TEST or SERVER_TEST:
        return
    last = num(settings().get('serverSignInAt')) or 0
    if time.time() - last <= 6 * 3600 or not claude_found():
        return
    change_settings(lambda d: d.__setitem__('serverSignInAt', time.time()))
    run([screen_bin(), '-dmS', 'kit-sign-in', os.path.join(HOME, '.local', 'bin', 'claude'), 'auth', 'login'], timeout=30)
    log_line('server', 'sign-in started: screen kit-sign-in runs claude auth login')
    host = socket.gethostname()
    post('server-signin', 'Sign in to Claude Code on %s' % host,
         ('The Claude Code login ends soon. ' if ends_soon else
          'Claude Code is signed out, so sessions from the Claude app cannot run. ')
         + 'The Kit started the sign-in on %s. Open a terminal there, run "screen -r kit-sign-in", and finish the '
           'sign-in with the link it shows. The server starts when you are signed in.' % host)

    def wait():
        for _ in range(180):  # 15 minutes
            time.sleep(5)
            i = login_read()
            if i and i[1]:
                log_line('server', 'signed in: starting the server')
                f = server_folder()
                if server_installed() and f:
                    server_start(f, quiet=True)
                return
    threading.Thread(target=wait, daemon=True).start()


# --- the server (Server.swift) -------------------------------------------------------------------------------

def server_installed():
    """Server.installed: the Kit's server unit is there and enabled. A unit the person disabled is the switch off."""
    if not os.path.exists(os.path.join(unit_dir(), UNIT)):
        return False
    code, out = systemctl('is-enabled', UNIT, timeout=20)
    return out.strip().split('\n')[0] in ('enabled', 'enabled-runtime', 'linked', 'linked-runtime', 'alias')


def server_folder(text=None):
    """Server.folder: the folder in the unit's start command (cd '<folder>')."""
    if text is None:
        try:
            with open(os.path.join(unit_dir(), UNIT)) as f:
                text = f.read()
        except OSError:
            return None
    found = re.findall(r"cd '([^']*)'", text)
    return found[-1] if found else None


def src_folder():
    """Server.srcFolder: ~/src, made when it is missing."""
    src = os.path.join(HOME, 'src')
    os.makedirs(src, exist_ok=True)
    return src


def server_command(folder, claude, screenrc, screen, shell, screen_path):
    """Server.command: `claude rc` in a screen of its own, in the folder, always in bypass, with --spawn same-dir
    when this Claude Code's help names it (checked at each start, with the copy that runs). The inner shell unsets
    ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN right before claude (Server.unsetKeys): a key exported in the shell's
    own files would bill the API in place of the Claude Code sign-in."""
    spawn = "\\$('%s' remote-control --help 2>/dev/null | grep -q -- --spawn && echo --spawn same-dir)" % claude
    return ("exec %s -c '%s' -DmS %s %s -c \"cd '%s' && unset %s && exec '%s' rc --permission-mode bypassPermissions %s\""
            % (screen_path, screenrc, screen, shell, folder, ' '.join(NO_KEYS), claude, spawn))


NO_KEYS = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')  # kit_env.NO_KEYS, Server.noKeys


def write_screenrc():
    """Server.writeScreenrc: screen saves what the server shows to its log, so a reason it stops can be read."""
    rc = os.path.join(KIT, 'server.screenrc')
    os.makedirs(KIT, exist_ok=True)
    with open(rc, 'w') as f:
        f.write('logfile %s\nlogfile flush 5\ndeflog on\n' % SERVER_LOG)
    return rc


def unit_quote(s):
    """A string as one double-quoted word of a systemd Exec line: \\ and " escaped, $ and % doubled."""
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('$', '$$').replace('%', '%%') + '"'


def fill(template, values):
    with open(os.path.join(TEMPLATES, template)) as f:
        text = f.read()
    for k, v in values.items():
        text = text.replace('@%s@' % k, v)
    left = re.findall(r'@[A-Z_]+@', text)
    if left:
        raise ValueError('%s: no value for %s' % (template, ', '.join(sorted(set(left)))))
    return text


def kit_environment():
    """Environment= lines for the Kit's own test variables when they are set, so the units use the same Kit folder."""
    lines = []
    for k in ('STTARK_KIT_DIR', 'STTARK_KIT_LOG', 'XDG_DATA_HOME', 'XDG_STATE_HOME', 'XDG_CONFIG_HOME'):
        if ENV.get(k):
            lines.append('Environment=%s' % unit_quote('%s=%s' % (k, ENV[k])))
    return '\n'.join(lines)


def server_unit(folder):
    """Server.definition: the unit the Kit writes for a server in `folder`. Its environment has the marker, so the
    Kit knows its own copies of claude rc from a person's own."""
    shell = kp.shell()
    cmd = server_command(folder, server_claude(), write_screenrc(), SCREEN, shell, screen_bin())
    return fill('sttark-claude-rc.service', {
        'EXEC': '%s -lc %s' % (shell, unit_quote(cmd)),
        'PATH': unit_quote('PATH=' + kp.path_env()),
        'MARKER': unit_quote('%s=%s' % (MARKER, LABEL)),
        'LOG': SERVER_LOG,
        'ENVIRONMENT': kit_environment(),
    })


def write_unit(name, text):
    """Writes a unit file when it changed. True when it did."""
    path = os.path.join(unit_dir(), name)
    try:
        with open(path) as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(unit_dir(), exist_ok=True)
    with open(path + '.tmp', 'w') as f:
        f.write(text)
    os.replace(path + '.tmp', path)
    return True


def write_units(folder_out):
    """The four unit files, for install.sh. The server's folder stays as the unit has it, else ~/src."""
    global unit_dir
    checkout = _read(os.path.join(KIT, 'kit-linux.json')).get('checkout') or os.path.dirname(os.path.dirname(HERE))
    env, path = kit_environment(), unit_quote('PATH=' + kp.path_env())
    texts = {
        'sttark-kitd.service': fill('sttark-kitd.service', {
            'PYTHON': PY, 'KITD': unit_quote(os.path.join(HOOKS, 'kitd.py')), 'PATH': path,
            'ENVIRONMENT': env}),
        'sttark-kit-update.service': fill('sttark-kit-update.service', {
            'INSTALL': unit_quote(os.path.join(checkout, 'install.sh')), 'PATH': path, 'ENVIRONMENT': env}),
        'sttark-kit-update.timer': fill('sttark-kit-update.timer', {}),
    }
    old = unit_dir
    unit_dir = lambda: folder_out  # noqa: E731 (the server's unit is read from and written to this folder)
    try:
        texts['sttark-claude-rc.service'] = server_unit(server_folder() or src_folder())
        changed = [n for n in UNITS if write_unit(n, texts[n])]
    finally:
        unit_dir = old
    return changed


def server_refresh():
    """Server.refresh: the unit is not what this Kit writes (an older Kit wrote it): write it again for the same
    folder. systemd keeps the server that runs; the new unit counts from its next start."""
    f = server_folder()
    if not f:
        return False
    if write_unit(UNIT, server_unit(f)):
        systemctl('daemon-reload')
        return True
    return False


class Job(object):
    def __init__(self, loaded=False, pid=None, runs=None):
        self.loaded, self.pid, self.runs = loaded, pid, runs


def job():
    """Server.job, from systemd: whether the unit is loaded and running or about to start again (launchd's loaded),
    its main process (the screen), and how many times systemd started it again (launchd's runs)."""
    code, out = systemctl('show', UNIT, '-p', 'ActiveState', '-p', 'SubState', '-p', 'MainPID', '-p', 'NRestarts',
                          timeout=20)
    if code != 0:
        return Job()
    p = dict(l.split('=', 1) for l in out.splitlines() if '=' in l)
    loaded = p.get('ActiveState') in ('active', 'activating', 'reloading', 'deactivating')
    pid = int(p['MainPID']) if p.get('MainPID', '0').isdigit() and int(p['MainPID']) > 0 else None
    runs = int(p['NRestarts']) if loaded and p.get('NRestarts', '').isdigit() else None
    return Job(loaded, pid, runs)


def is_server(line):
    """Server.isServer: a process that runs a Remote Control server (claude rc, claude remote-control, the same
    through node or bun, or a screen that runs one). Not its help."""
    t = line.strip().split()
    if not t:
        return False
    base = os.path.basename(t[0])

    def rc(i):
        return i < len(t) and t[i] in ('rc', 'remote-control') and not any(x in ('--help', '-h') for x in t[i + 1:])
    if base == 'claude':
        return rc(1)
    if base in ('node', 'bun') and len(t) > 2 and (os.path.basename(t[1]) == 'claude' or t[1].endswith('/cli.js')):
        return rc(2)
    if base == 'screen':
        return re.search(r'''claude['"]? (rc|remote-control)( |'|"|$)''', line) is not None
    return False


def seconds(etime):
    """ps's elapsed time, [[dd-]hh:]mm:ss, in seconds."""
    days, rest = 0, etime
    if '-' in rest:
        d, rest = rest.split('-', 1)
        days = int(d) if d.isdigit() else 0
    total = 0
    for part in rest.split(':'):
        total = total * 60 + (int(part) if part.isdigit() else 0)
    return days * 86400 + total


def processes():
    """Server.processes: every process with its parent, owner, age in seconds and command line."""
    code, out = run(kp.ps_all('pid=,ppid=,uid=,etime=,command='), timeout=30)
    procs = []
    for line in out.splitlines():
        f = line.split(None, 4)
        if len(f) == 5 and f[0].isdigit() and f[1].isdigit() and f[2].isdigit():
            procs.append({'pid': int(f[0]), 'ppid': int(f[1]), 'uid': int(f[2]), 'age': seconds(f[3]),
                          'command': f[4]})
    return procs


def tree(pid, procs):
    out, i = [pid], 0
    while i < len(out):
        p = out[i]
        out += [x['pid'] for x in procs if x['ppid'] == p and x['pid'] not in out]
        i += 1
    return out


def is_copy(env):
    """Server.isCopy: a process environment with the Kit's marker, or the STY of the server's screen."""
    if env.get(MARKER) == LABEL:
        return True
    return re.fullmatch(r'[0-9]+\.' + re.escape(SCREEN), env.get('STY', '')) is not None


def copies(procs):
    """Server.copies: the Kit's own copies of the server (claude rc with the Kit's mark), never a screen."""
    me = os.getuid()
    return [p for p in procs if p['uid'] == me and is_server(p['command'])
            and os.path.basename(p['command'].split()[0]).lower() != 'screen' and is_copy(kp.environ(p['pid']))]


def screens():
    """Server.screens: the screens named for the server ("12345.claude-rc") with their process."""
    code, out = run([screen_bin(), '-ls'], timeout=20)
    found = []
    for line in out.splitlines():
        parts = line.split()
        if not parts or '.' not in parts[0]:
            continue
        pid, name = parts[0].split('.', 1)
        if name == SCREEN and pid.isdigit():
            found.append((parts[0], int(pid)))
    return found


def living(pids):
    """Those of `pids` that still run, not a zombie."""
    if not pids:
        return set()
    code, out = run(['ps', '-o', 'pid=,stat=', '-p', ','.join(str(p) for p in pids)], timeout=20)
    alive = set()
    for line in out.splitlines():
        f = line.split()
        if len(f) == 2 and f[0].isdigit() and not f[1].startswith('Z'):
            alive.add(int(f[0]))
    return alive


END_WAIT = 5


def end_copies(keeping=None, older=0, procs=None):
    """Server.endCopies: ends the Kit's own copies of the server and the screens named for it, except `keeping` and
    everything under it, and only ones at least `older` seconds old. SIGTERM, then SIGKILL after END_WAIT s.
    Returns how many copies it ended."""
    procs = procs if procs is not None else processes()
    keep = set(tree(keeping, procs)) if keeping else set()
    age = {p['pid']: p['age'] for p in procs}
    for sid, pid in screens():
        if pid not in keep and age.get(pid, 0) >= older:
            run([screen_bin(), '-S', sid, '-X', 'quit'], timeout=20)
    stale = [p for p in copies(procs) if p['pid'] not in keep and p['age'] >= older]
    if not stale:
        return 0
    me = os.getuid()
    uid = {p['pid']: p['uid'] for p in procs}
    every = {x for p in stale for x in tree(p['pid'], procs) if uid.get(x) == me}
    for pid in every:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    end = time.time() + END_WAIT
    while time.time() < end and living(every):
        time.sleep(0.25)
    for pid in living(every):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return len(stale)


def server_start(folder, quiet=False):
    """Server.start: writes the unit for `folder`, ends the copies earlier starts left, and starts the server again.
    Then the health check looks at its screen 4, 8, 15 and 30 s later. Returns an error, or None."""
    try:
        if write_unit(UNIT, server_unit(folder)):
            systemctl('daemon-reload')
    except (OSError, ValueError) as e:
        return "Couldn't save %s: %s" % (os.path.join(unit_dir(), UNIT), e)
    left = end_copies(keeping=job().pid)
    if left:
        log_line('server', 'ended %d old %s of the server that earlier starts left running'
                 % (left, 'copy' if left == 1 else 'copies'))
    systemctl('stop', UNIT)
    end_copies()
    systemctl('reset-failed', UNIT)
    code, out = systemctl('start', UNIT)
    if code != 0:
        return "systemd didn't start it: " + out.strip()
    if not quiet:
        note('server sessions on: claude rc in %s' % folder)
    for t in (4, 8, 15, 30):
        SCHED.poke('health', t)
    return None


def server_unload():
    """Server.unload: stops the unit (systemd starts nothing until the Kit starts it) and ends the server."""
    systemctl('stop', UNIT)
    end_copies()


def server_run():
    """--server-run: what sttark-claude-rc.service could also run in place of its start line. Kept for a person
    who starts the server by hand: the same command, through a login shell."""
    folder = server_folder() or src_folder()
    shell = kp.shell()
    cmd = server_command(folder, server_claude(), write_screenrc(), SCREEN, shell, screen_bin())
    os.environ[MARKER] = LABEL
    os.execv(shell, [shell, '-lc', cmd])


# --- ServerHealth.swift --------------------------------------------------------------------------------------

def screen_read(text):
    """ServerHealth.read: what the server's screen says: ('connected', name), ('trust',), ('enable',), ('spawn',),
    ('question', line), ('failed', why) or ('starting',)."""
    lines = [l.strip(' \t') for l in text.replace('\r', '').split('\n')]
    lines = [l for l in lines if l]
    every = '\n'.join(lines)
    if 'Capacity:' in every or 'environment=' in every or 'space to show QR code' in every:
        name = ''
        for l in reversed(lines):
            if 'Connected' in l:
                name = l.split('Connected')[-1].strip(' \u00b7\ufffd')
                break
        return ('connected', name)
    last = lines[-1] if lines else ''
    if last.startswith('Enable Remote Control?') or (last.endswith('(y/n)') and 'Enable Remote Control?' in every):
        return ('enable',)
    if last.endswith('[y/N]') and 'Trust ' in every:
        return ('trust',)
    if last.startswith('Choose [1/2]') and 'spawn mode' in every.lower():
        return ('spawn',)
    r = refusal(every)
    if r:
        return ('failed', r)
    if is_question(last):
        return ('question', last[:100])
    return ('starting',)


def is_question(line):
    return re.search(r'\?\s*$|\[[A-Za-z0-9]{1,3}(/[A-Za-z0-9]{1,3})+\]|\([A-Za-z0-9]{1,3}(/[A-Za-z0-9]{1,3})+\)',
                     line) is not None


def refusal(text):
    """ServerHealth.refusal: known reasons claude rc gives for not starting, in words for the person."""
    t = text.lower()
    if ('disabled by your organization' in t or 'turned off for your organization' in t
            or 'remote control is turned off by the' in t):
        return 'Remote Control is turned off for your organization. An admin of your Claude organization must turn it on.'
    if 'not available for your account' in t or 'not enabled for your account' in t:
        return 'Remote Control is not available for this Claude account.'
    if 'requires a full-scope login token' in t or 'long-lived tokens' in t:
        return 'Claude Code uses a long-lived token. Remote Control needs the normal sign-in.'
    if ('requires a claude.ai subscription' in t or 'only available with claude.ai subscriptions' in t
            or 'requires claude.ai subscription auth' in t):
        return 'Claude Code uses an API key. Remote Control needs the sign-in with your Claude account.'
    if 'requires feature-flag evaluation' in t:
        return ('A setting in the environment stops Remote Control from starting '
                '(for example CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC).')
    if 'not logged in' in t or 'please run /login' in t or 'run claude auth login' in t:
        return 'Claude Code is signed out.'
    if 'already served by another claude code' in t:
        return ('Another Claude Code on this computer serves this folder. The Kit ends its own old copies; stop a '
                'server you started there yourself.')
    i = t.find('unknown argument:')
    if i >= 0:
        return "This Claude Code doesn't know an option the Kit gives it (" + text[i:].split('\n')[0] + ').'
    i = text.find('Remote Control cannot start (')
    if i >= 0:
        return text[i:].split('\n')[0]
    return None


def plain(s):
    """ServerHealth.plain: text without the terminal's escape codes."""
    s = re.sub(r'\x1b\][^\x07\x1b]*(\x07|\x1b\\)', '', s)
    s = re.sub(r'\x1b\[[0-9;?]*[ -/]*[@-~]', '', s)
    s = re.sub(r'\x1b[()][0-9A-B]', '', s)
    return s.replace('\r', '\n')


def last_line(s):
    for l in reversed(plain(s).split('\n')):
        if l.strip(' \t'):
            return l.strip(' \t')[:100]
    return None


def tail(path, size=8000):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(0, end - size))
            return f.read().decode('utf-8', 'replace')
    except OSError:
        return ''


def screen_text(sid):
    """ServerHealth.screenText: the text of the screen with this id, or None when it doesn't run."""
    f = os.path.join(KIT, '.server-screen.txt')
    try:
        os.remove(f)
    except OSError:
        pass
    code, out = run([screen_bin(), '-S', sid, '-p', '0', '-X', 'hardcopy', f], timeout=20)
    if code != 0:
        return None
    for _ in range(15):
        try:
            with open(f, 'rb') as h:
                d = h.read()
            if d:
                os.remove(f)
                return d.decode('utf-8', 'replace')
        except OSError:
            pass
        time.sleep(0.2)
    return None


class Health(object):
    """ServerHealth's memory between checks. In memory, as in the app: a restart of kitd starts it fresh."""
    stuck_after = 180
    backoff_base = 60
    backoff_max = 3600
    stale_age = 30
    loop_runs = 3
    loop_window = 180

    def __init__(self):
        self.state = ('unknown',)
        self.last_logged = ''
        self.not_connected_since = None
        self.dead_checks = 0
        self.restarts = 0
        self.backoff_until = 0.0
        self.runs_seen = []
        self.stopped_again = False
        self.refreshed = False
        self.lock = threading.Lock()

    @property
    def down(self):
        return self.state[0] not in ('unknown', 'connected')

    def set(self, s):
        if self.state != s:
            self.state = s
            write_health()

    def log(self, s):
        if s != self.last_logged:
            self.last_logged = s
            log_line('server', s)

    def delay(self):
        return min(self.backoff_max, self.backoff_base * (2 ** self.restarts))


HEALTH = Health()


def settings_text():
    s = HEALTH.state
    if s[0] == 'unknown':
        return None
    if s[0] == 'connected':
        f = (server_folder() or '').replace(HOME, '~', 1)
        return 'Connected: Remote Control > %s. New sessions in the Claude app start here, in %s.' % (s[1], f)
    if s[0] == 'connecting':
        return 'Connecting. The Kit answers the server\'s questions and starts it again if needed.'
    return 'Not connected: ' + s[1]


def write_health():
    """health.json: the server's state in one line (ServerHealth.writeHealth), and `state` for kitd --once keep."""
    info = _read(os.path.join(KIT, 'kit-linux.json'))
    j = {'version': info.get('commit', '')[:12], 'server': settings_text() or '', 'state': HEALTH.state[0],
         'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    try:
        tmp = os.path.join(KIT, 'health.json.tmp')
        with open(tmp, 'w') as f:
            json.dump(j, f, sort_keys=True)
        os.replace(tmp, os.path.join(KIT, 'health.json'))
    except OSError:
        pass


def _wait_words(until):
    s = int(round(until - time.time()))
    return '%d hr' % (s // 3600) if s >= 3600 else '%d min' % (s // 60) if s >= 60 else '%d s' % max(s, 0)


def health_fail(why):
    HEALTH.set(('failing', why))
    HEALTH.log('not connected: ' + why)
    if why.startswith('Claude Code is signed out'):
        sign_in()


def health_answer(sid, key, what):
    HEALTH.set(('connecting',))
    run([screen_bin(), '-S', sid, '-p', '0', '-X', 'stuff', key + '\r'], timeout=20)
    HEALTH.log(what)
    HEALTH.not_connected_since = time.time()


def health_restart(why):
    H = HEALTH
    H.backoff_until = time.time() + H.delay()
    H.restarts += 1
    H.not_connected_since, H.stopped_again, H.runs_seen = None, False, []
    H.log('started again: ' + why)
    f = server_folder()
    if f:
        server_start(f, quiet=True)


def health_not_yet(text, why):
    H = HEALTH
    since = H.not_connected_since or time.time()
    H.not_connected_since = since
    if why:
        health_fail(why)
    else:
        H.set(('connecting',))
    if not (time.time() - since > H.stuck_after and time.time() > H.backoff_until):
        return
    last = ''
    for l in reversed(text.split('\n')):
        if l.strip(' \t'):
            last = l.strip(' \t')
            break
    after = '%d minutes' % (H.stuck_after // 60) if H.stuck_after >= 120 else '%d seconds' % H.stuck_after
    health_restart('not connected after ' + after + ('; it showed: ' + last[:80] if last else ''))


def tell_once(folder, name, shown):
    """The first time the server connects in a folder: one notice that says where to find it."""
    if settings().get('serverToldFolder') == folder or SERVER_TEST:
        return
    change_settings(lambda d: d.__setitem__('serverToldFolder', folder))
    post('server-on', 'Sessions from the Claude app now run on %s' % socket.gethostname(),
         'New Code sessions in the Claude app start on Remote Control > %s, in %s. They show in the Claude app on '
         'your phone and your computer.' % (name, shown))


def health():
    """ServerHealth.run: one check of the Kit's server. Linux has no move to ~/src: install.sh sets the folder."""
    with HEALTH.lock:
        _health()


def _health():
    H = HEALTH
    if TEST or not server_installed():
        H.set(('unknown',))
        H.not_connected_since, H.dead_checks, H.runs_seen = None, 0, []
        return
    folder = server_folder() or ''
    shown = folder.replace(HOME, '~', 1)
    if not H.refreshed:
        H.refreshed = True
        if server_refresh():
            H.log('start command updated: it gives --spawn same-dir when Claude Code has it, from the next start')
    procs = processes()
    j = job()
    left = end_copies(keeping=j.pid, older=H.stale_age, procs=procs)
    if left:
        log_line('server', 'ended %d old %s of the server that earlier starts left running'
                 % (left, 'copy' if left == 1 else 'copies'))
    mine = set(tree(j.pid, procs)) if j.pid else set()
    sid = None
    if mine:
        found = [s for s, pid in screens() if pid in mine]
        sid = found[0] if found else '%d.%s' % (j.pid, SCREEN)
    text = screen_text(sid) if sid else None
    connected = text is not None and screen_read(text)[0] == 'connected'
    now = time.time()
    if j.runs is not None:
        if H.runs_seen and j.runs < H.runs_seen[0][1]:
            H.runs_seen = []  # started again by hand since
        before = H.runs_seen[-1][1] if H.runs_seen else None
        H.runs_seen.append((now, j.runs))
        H.runs_seen = [x for x in H.runs_seen if now - x[0] <= H.loop_window]
        first = H.runs_seen[0]
        if j.runs - first[1] >= H.loop_runs and not connected:
            t = tail(SERVER_LOG)
            why = refusal(plain(t)) or ('it showed: ' + last_line(t) if last_line(t) else '')
            n = j.runs - first[1]
            H.runs_seen = []
            server_unload()
            H.backoff_until = time.time() + H.delay()
            H.stopped_again = True
            health_fail('it stopped %d times soon after it started' % n + ('; ' + why if why else '')
                        + '. The Kit starts it again in %s.' % _wait_words(H.backoff_until))
            return
        if before is not None and j.runs > before and not connected:
            H.log('stopped, and systemd started it again')
    else:
        H.runs_seen = []
    if text is None:
        H.dead_checks += 1
        why = refusal(plain(tail(SERVER_LOG))) or 'it stops soon after it starts'
        if H.dead_checks >= 3:
            if not H.stopped_again:
                health_fail(why)
        elif not H.stopped_again:
            H.set(('connecting',))
        if (H.dead_checks >= 3 or H.stopped_again) and time.time() > H.backoff_until and not j.loaded:
            health_restart('it had stopped again and again soon after it started' if H.stopped_again
                           else 'it was not running')
        return
    H.dead_checks = 0
    H.stopped_again = False
    r = screen_read(text)
    if r[0] == 'connected':
        name = r[1] or os.path.basename(folder)
        H.not_connected_since, H.restarts, H.backoff_until = None, 0, 0.0
        if H.state != ('connected', name):
            H.log('connected: in the Claude app, Remote Control > %s, sessions start in %s' % (name, shown))
            tell_once(folder, name, shown)
        H.set(('connected', name))
    elif r[0] == 'trust':
        health_answer(sid, 'y', 'answered yes: trust %s for sessions from the Claude app' % shown)
    elif r[0] == 'enable':
        health_answer(sid, 'y', 'answered yes: enable Remote Control')
    elif r[0] == 'spawn':
        health_answer(sid, '1', 'answered same-dir: the spawn mode, so every session starts in %s' % shown)
    elif r[0] == 'question':
        health_not_yet(text, "it waits on a question the Kit can't answer: " + r[1])
    elif r[0] == 'failed':
        health_not_yet(text, r[1])
    else:
        health_not_yet(text, None)


# --- the logs (Logs.swift) -----------------------------------------------------------------------------------

KEEP_DAYS = 30
KEEP_BYTES = 10000000


def all_logs():
    d = ENV.get('STTARK_KIT_LOGS_DIR') or kp.log_dir()
    return [LOG] + [os.path.join(d, n) for n in ('claude-bypass-hook.log', 'claude-chrome-approver.log',
                                                 'claude-profile-sync.log', 'claude-rc.log')]


def _day(line):
    return line[:10] if re.match(rb'^\d{4}-\d\d-\d\d', line) else None


def trim(path, days=KEEP_DAYS, size=KEEP_BYTES, now=None):
    """KitLogs.trim: keeps the lines of the last `days` days, and at most `size` bytes of them (the newest). A line
    with no date goes with the dated line before it. Rewritten in place, so a writer that holds the file open in
    append mode goes on at its new end; lines added while it reads are kept. Returns (before, after) or None."""
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError:
        return None
    if not data:
        return None
    start = 0
    if len(data) > size:
        start = len(data) - size
        i = data.find(b'\n', start)
        start = i + 1 if i >= 0 else len(data)
    cutoff = time.strftime('%Y-%m-%d', time.localtime((now or time.time()) - days * 86400)).encode()
    i = start
    while i < len(data):
        end = data.find(b'\n', i)
        end = len(data) if end < 0 else end
        day = _day(data[i:end])
        if day is not None:
            if day >= cutoff:
                break
            start = end + 1
        i = end + 1
    start = min(start, len(data))
    if start <= 0:
        return None
    try:
        with open(path, 'r+b') as h:
            h.seek(0, 2)
            total = h.tell()
            keep = data[start:]
            if total > len(data):
                h.seek(len(data))
                keep += h.read()
            h.seek(0)
            h.truncate(0)
            h.write(keep)
    except OSError:
        return None
    return total, len(keep)


def trim_all():
    for p in all_logs():
        r = trim(p)
        if r:
            note('log    trimmed %s: %d KB to %d KB (keeps %d days, at most %d MB)'
                 % (os.path.basename(p), r[0] // 1000, r[1] // 1000, KEEP_DAYS, KEEP_BYTES // 1000000))


# --- the switches the hooks read (tellHooks) ---------------------------------------------------------------

def tell_hooks():
    """At the start, as the app does at launch: the switches the hooks read from state.json, from the settings."""
    s = settings()
    off = set(s.get('turnedOff') or [])
    want = {'checkins': 'checkins' not in off, 'checkins_chat': 'checkinsChat' not in off,
            'same_work': 'sameWork' not in off, 'claude_window': s.get('claudeWindow', True) is not False}
    st = state()
    if any(st.get(k) != v for k, v in want.items()):
        change_state(lambda d: d.update(want))


# --- the loops ------------------------------------------------------------------------------------------------

def loop_keep():
    if not HEALTH.lock.locked() and HEALTH.state == ('unknown',) and ONCE:  # one run: the last state the daemon saw
        HEALTH.state = (_read(os.path.join(KIT, 'health.json')).get('state') or 'unknown',)
    down = HEALTH.down and server_installed()
    hook('effort-hook.py', '--keep', *(['--server-down'] if down else []))


def loop_track():
    hook('effort-hook.py', '--track')
    notify_due()


def loop_migrate():
    hook('migrate.py', '--scan')


def loop_waits():
    hook('wait.py', '--check')


def loop_archived():
    at = num(_read(os.path.join(KIT, 'archived.json')).get('at'))
    if at is not None and time.time() - at < 540:
        return
    hook('effort-hook.py', '--archived')


def loop_models():
    hook('effort-hook.py', '--models')


def loop_usage():
    code, out = hook('usage-scan.py', '--if-older', '3600')
    if code not in (0, -1):
        log_line('usage', 'scan failed: ' + ' '.join(out.strip().split('\n')[-2:])[:300])


def loop_halt():
    hook('effort-hook.py', '--halt-copies', timeout=600)


# --- what the Kit turns on (Defaults.swift) ------------------------------------------------------------------

# The switches kitd.py --on and --off set: the record of a choice by hand (turnedOff), and what each one changes.
SWITCHES = {'names': 'Name sessions automatically', 'bypass': 'Bypass permissions', 'server': 'The claude rc server',
            'sameWork': 'One session for the same work', 'checkins': 'Progress check-ins',
            'checkinsChat': 'Check-ins in the session', 'crossSession': 'Messages from other sessions'}


def hook_status():
    code, out = hook('install-hooks.py', '--status', timeout=60)
    try:
        return json.loads(out)
    except ValueError:
        return {}


def apply_bypass():
    """KitDefaults.applyBypassSettings, at the start and every 10 minutes: Claude Code's bypass keys, each only when
    missing, unless the person turned Bypass off. (The Claude desktop app's settings are Mac only.)"""
    if turned_off('bypass'):
        return []
    code, out = hook('install-hooks.py', '--bypass-defaults', 'on', timeout=60)
    r = out.strip()
    if r.startswith('set'):
        note('defaults: ' + r)
        return [r]
    return []


def kit_defaults():
    """KitDefaults.apply, at the start: Claude Code's phone notice settings, and each switch the Kit turns on that is
    off and was never turned off by hand (on Linux: Name sessions automatically and Bypass permissions). One notice
    says what came on."""
    came = []
    code, out = hook('install-hooks.py', '--defaults', timeout=60)
    push = out.strip()
    if code == 0 and push and push != 'unchanged':
        note('defaults: ' + push)
        came.append('Phone notices from Claude Code')
    st = hook_status()
    due = [i for i in ('names', 'bypass') if st.get(i) is False and not turned_off(i)]
    if apply_bypass() and 'bypass' not in due:
        came.append('Bypass permissions for every session')
    if not turned_off('crossSession') and not TEST:  # crossSessionInbound: accept, once, when missing (claude-send)
        code, out = hook('install-hooks.py', '--cross-session', 'on', timeout=60)
        if out.strip().startswith('set'):
            note('defaults: ' + out.strip())
            came.append(SWITCHES['crossSession'])
    for i in due:
        if TEST:
            note('defaults: would turn on %s (test)' % i)
            continue
        code, out = hook('install-hooks.py', '--' + i, 'on', timeout=60)
        note('%s hook: %s' % ('bypass' if i == 'bypass' else 'names', out.strip()))
        came.append('Bypass permissions for every session' if i == 'bypass' else SWITCHES[i])
    if came:
        note('defaults: turned on ' + ', '.join(came))
        if not TEST:
            post('defaults', 'Sttark Claude Kit set up how Sttark works with Claude',
                 'On now: %s. To turn one off, run: %s --off <%s>' % (
                     '; '.join(came), os.path.join(HOOKS, 'kitd.py'), '|'.join(sorted(SWITCHES))))


def switch(sid, on):
    """kitd.py --on/--off <switch>: what a switch in the Mac app's Settings does. Off is recorded, so the Kit never
    turns it on again; on clears the record (KitDefaults.chose)."""
    def edit(d):
        ids = [x for x in d.get('turnedOff') or [] if x != sid]
        if not on:
            ids.append(sid)
        d['turnedOff'] = ids
    change_settings(edit)
    note('%s %s by you%s' % (sid, 'on' if on else 'off', '' if on else ': the Kit leaves it off'))
    if sid in ('names', 'bypass'):
        code, out = hook('install-hooks.py', '--' + sid, 'on' if on else 'off', timeout=60)
        if sid == 'bypass':
            out += ' ' + hook('install-hooks.py', '--bypass-defaults', 'on' if on else 'off', timeout=60)[1]
        return out.strip()
    if sid == 'crossSession':
        code, out = hook('install-hooks.py', '--cross-session', 'on' if on else 'off', timeout=60)
        return out.strip()
    if sid == 'server':
        code, out = systemctl('enable' if on else 'disable', '--now', UNIT)
        return 'claude rc server %s' % ('on' if on else 'off')
    tell_hooks()
    return '%s %s' % (SWITCHES[sid], 'on' if on else 'off')


LOOPS = [  # name, first run (s after the start), interval (s; 0: once), function
    ('hooks', 0, 0, tell_hooks),
    ('defaults', 0, 0, kit_defaults),
    ('bypass', 600, 600, apply_bypass),
    ('keep', 15, 15, loop_keep),
    ('track', 0, 60, loop_track),
    ('migrate', 0, 60, loop_migrate),
    ('waits', 60, 60, loop_waits),
    ('archived', 60, 600, loop_archived),
    ('models', 0, 86400, loop_models),
    ('usage', 120, 3600, loop_usage),
    ('health', 10, 30, health),
    ('login', 30, 3600, login_check),
    ('logs', 60, 6 * 3600, trim_all),
    ('notices', 2, 2, drain),
    ('halt', None, None, loop_halt),
]
BY_NAME = {l[0]: l for l in LOOPS}
ONCE = False


def run_loop(name):
    """One run of a loop. A failure is one log line; the loop runs again at its next time."""
    try:
        BY_NAME[name][3]()
        return True
    except Exception as e:
        tb = traceback.extract_tb(e.__traceback__)
        where = ('%s:%d' % (os.path.basename(tb[-1].filename), tb[-1].lineno)) if tb else ''
        log_line('kitd', '%s failed: %s: %s (%s)' % (name, type(e).__name__, str(e)[:200], where))
        return False


class Scheduler(object):
    def __init__(self):
        self.stop = threading.Event()
        self.extra = {}
        self.wake = {}
        self.lock = threading.Lock()

    def poke(self, name, after):
        """One more run of a loop `after` seconds from now (the checks after a server start)."""
        with self.lock:
            self.extra.setdefault(name, []).append(time.time() + after)
            ev = self.wake.get(name)
        if ev:
            ev.set()

    def thread(self, name, first, every):
        ev = threading.Event()
        with self.lock:
            self.wake[name] = ev
        next_at = time.time() + first
        while not self.stop.is_set():
            with self.lock:
                extra = sorted(self.extra.get(name, []))
            due = min([next_at] + extra[:1])
            wait = due - time.time()
            if wait > 0:
                ev.wait(min(wait, 60))
                ev.clear()
                if self.stop.is_set():
                    return
                continue
            with self.lock:
                self.extra[name] = [t for t in self.extra.get(name, []) if t > time.time()]
            run_loop(name)
            if not every:
                return
            if time.time() >= next_at:
                next_at += every
                if next_at < time.time():  # a run that took longer than the interval: no runs to catch up
                    next_at = time.time() + every

    def start(self):
        for name, first, every, fn in LOOPS:
            if first is None:
                continue
            t = threading.Thread(target=self.thread, args=(name, first, every), name='kitd-' + name, daemon=True)
            t.start()

    def end(self):
        self.stop.set()
        with self.lock:
            for ev in self.wake.values():
                ev.set()


SCHED = Scheduler()


def shutting_down():
    """True while the computer shuts down or restarts, or the person's own systemd stops (they log out, with no
    linger): the system's or the user manager's state is "stopping". The Mac's power-off notice covers the same
    cases. A restart of kitd alone (an update, systemctl --user restart) is neither."""
    for cmd in (['systemctl', 'is-system-running'], ['systemctl', '--user', 'is-system-running']):
        code, out = run(cmd, timeout=10)
        if out.strip() == 'stopping':
            return True
    return False


def serve():
    got = threading.Event()

    def on_term(signum, frame):
        got.set()
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    info = _read(os.path.join(KIT, 'kit-linux.json'))
    log_line('kitd', 'started (pid %d, %s %s)' % (os.getpid(), info.get('branch') or 'no branch recorded',
                                                   (info.get('commit') or '')[:12]))
    SCHED.start()
    while not got.wait(1):
        pass
    SCHED.end()
    if shutting_down():
        log_line('kitd', 'the computer shuts down: halting the Kit\'s copies of chats')
        run_loop('halt')
    log_line('kitd', 'stopped')
    os._exit(0)


def main():
    global ONCE
    args = sys.argv[1:]
    if kp.MAC:
        print('kitd runs on Linux only. On a Mac the Sttark Claude Kit app does this work.')
        return 0
    if args[:1] in (['-h'], ['--help']):
        print(__doc__.strip())
        return 0
    if args[:1] == ['--list']:
        for name, first, every, fn in LOOPS:
            print('%-9s %s' % (name, 'on SIGTERM while the computer shuts down' if first is None else
                               'once at the start' if not every else 'after %d s, then every %d s' % (first, every)))
        return 0
    if args[:1] == ['--once']:
        if len(args) < 2 or args[1] not in BY_NAME:
            print('kitd.py --once <loop>: one of %s' % ', '.join(BY_NAME), file=sys.stderr)
            return 2
        ONCE = True
        return 0 if run_loop(args[1]) else 1
    if args[:1] in (['--on'], ['--off']):
        if len(args) < 2 or args[1] not in SWITCHES:
            print('kitd.py %s <switch>: one of %s' % (args[0], ', '.join(sorted(SWITCHES))), file=sys.stderr)
            return 2
        print(switch(args[1], args[0] == '--on'))
        return 0
    if args[:1] == ['--server-run']:
        server_run()
        return 1
    if args[:1] == ['--server-unit']:
        sys.stdout.write(server_unit(args[1] if len(args) > 1 else server_folder() or src_folder()))
        return 0
    if args[:1] == ['--units']:
        if len(args) < 2:
            print('kitd.py --units <folder>', file=sys.stderr)
            return 2
        changed = write_units(args[1])
        print('changed: ' + ' '.join(changed) if changed else 'unchanged')
        return 0
    if args:
        print('kitd.py: unknown option %s (see --help)' % args[0], file=sys.stderr)
        return 2
    serve()
    return 0


if __name__ == '__main__':
    sys.exit(main())
