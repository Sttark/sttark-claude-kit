#!/usr/bin/python3
"""Tests how keep() in Resources/hooks/effort-hook.py archives the empty session that the Kit's server makes for itself
as it starts (archive_empty()), on copies: a temp state folder and log, and stand-ins for the process list, the list of
sessions, each session's events and the archive. No model is called and no session is changed. The mark of the Kit's
own server (kit_server()) is read from a real process: a small program named claude, built here.
Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/empty-session-test.py"""
import importlib.util, json, os, shutil, subprocess, tempfile, time, types

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.normpath(os.path.join(HERE, '../Resources/hooks/effort-hook.py'))
T = tempfile.mkdtemp(prefix='empty-session-test-')
KIT, LOG = os.path.join(T, 'kit'), os.path.join(T, 'log')
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG)
os.makedirs(KIT)
spec = importlib.util.spec_from_file_location('eh', HOOK)
eh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eh)

failed = []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


ENV, SID, SERVER = 'env_01TESTserver', 'cse_01TESTempty', 700
CLAUDE = '/Users/x/.local/share/claude/stable/claude'
iso = lambda t: time.strftime('%Y-%m-%dT%H:%M:%S.123456Z', time.gmtime(t))


def session(sid=SID, age=60, **more):
    """A session as the list gives it: the one that `claude rc` makes as it starts, `age` seconds old."""
    at = iso(time.time() - age)
    return dict({'id': sid, 'title': 'press-mac-local-quiet-river', 'status': 'active', 'environment_id': ENV,
                 'environment_kind': 'bridge', 'created_at': at, 'last_event_at': at,
                 'config': {'origin': 'claude_code_cli'}, 'external_metadata': {'context_usage': {'used_tokens': 0}}}, **more)


def event(kind, **payload):
    return {'event_type': kind, 'source': 'client', 'payload': json.dumps(payload)}


# what a session that nobody wrote in has: the server sets its mode, and the Claude app looks at it
QUIET = [event('control_request', request={'subtype': 'set_permission_mode'}), event('env_manager_log'), event('system', subtype='init'),
         event('control_request', request={'subtype': 'initialize'}), event('control_response')]
IDLE = {'status': 'active', 'worker_status': 'idle', 'client_presence': [], 'foreground_active': False}
chats, events, read, asked, gone, answer = [], [], {}, [], [], [(200, {})]


def archive(sid):
    gone.append(sid)
    if isinstance(answer[0], Exception):
        raise answer[0]
    return answer[0]


def page(method, url, body=None, beta=None):
    asked.append(url)
    n = int(url.split('cursor=')[1]) if 'cursor=' in url else 0
    return {'data': events[n], 'next_cursor': str(n + 1) if n + 1 < len(events) else None}


eh.all_chats = lambda pages=5: (chats, False)
eh.ps_rows = lambda: [(SERVER, 1, CLAUDE + ' rc --permission-mode bypassPermissions --spawn same-dir')] + [
    (800 + i, SERVER, f'{CLAUDE} --print --sdk-url https://api.example.com/v1/code/sessions/{c["id"]} --session-id {c["id"]}')
    for i, c in enumerate(chats) if c['id'] not in stopped]
eh.processes = lambda: '\n'.join(r[2] for r in eh.ps_rows()) + '\n'
eh.live = lambda sid: read
eh.api = page
eh.sse = lambda: types.SimpleNamespace(archive=archive)
eh.send = lambda sid, level: (200, 'ok', 'rid')
eh.archived = lambda *a, **k: None
eh.app_process = lambda: None
real_mark, eh.kit_server = eh.kit_server, lambda pid: pid == SERVER and ours[0]
stopped, ours = set(), [True]


def run(c=None, envs=(ENV,), evs=None, live=None, keep=None, down=False, dry=False):
    """One check of keep(): the sessions it archived."""
    chats[:] = [c or session()]
    events[:] = evs if evs is not None else [QUIET]
    read.clear()
    read.update(IDLE, **(live or {}))
    asked.clear(), gone.clear()
    with open(eh.STATE, 'w') as f:
        json.dump({'sessions': {}, 'keep': dict({'envs': list(envs)}, **(keep or {}))}, f)
    eh.keep(dry=dry, server_down=down)
    return list(gone)


def saved():
    return eh.peek().get('keep') or {}


def log_lines():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


check('the empty session that the server made is archived', run() == [SID], (gone, log_lines()))
check('the log says so, once', len([l for l in log_lines() if 'the server made it as it started, and it is empty, so the Kit archived it' in l]) == 1, log_lines())
check('the environment of this Mac stays known with no session on the server', saved().get('envs') == [ENV], saved())

# a new Mac: the Kit learns the server's environment from this session, so it stays until that is saved
check('a new Mac: the first check learns the environment and leaves the session', run(envs=()) == [] and saved().get('envs') == [ENV], (gone, saved()))
eh.keep()
check('a new Mac: the next check archives it, and the environment stays known', gone == [SID] and saved().get('envs') == [ENV], (gone, saved()))
chats[0]['status'] = 'archived'
stopped.add(SID)
eh.keep()
check('a new Mac with no session open: the environment is still known', saved().get('envs') == [ENV] and gone == [SID], saved())
stopped.clear()

# anything in it, or anyone at it: it stays
prompt = event('user', message={'role': 'user', 'content': 'Which press runs the matte film?'})
check('a prompt from a person: it stays', run(evs=[QUIET + [prompt]]) == [])
check('a prompt on an older page of its events: it stays', run(evs=[QUIET, [prompt]]) == [] and len(asked) == 2, asked)
check('more events than the Kit reads: it stays', run(evs=[QUIET] * 6) == [] and len(asked) == 5, asked)
check('an answer in it: it stays', run(evs=[QUIET + [event('assistant')]]) == [])
check('a person has it open: it stays', run(live={'client_presence': [{'platform': 'ios'}]}) == [])
read.update(client_presence=[])
eh.keep()
check('the person left it, 1 check later: not read again so soon', gone == [] and asked == [], (gone, asked))
with eh.state() as s:
    s['keep']['empty'][SID] -= eh.KEEP_RETRY
eh.keep()
check('some minutes later: read again, and archived', gone == [SID], (gone, saved()))
check('its turn runs: it stays', run(live={'worker_status': 'running'}) == [])
check('its own read says that it is archived, or gives nothing: it stays', run(live={'status': 'archived'}) == [] and run(live={'status': None}) == [])
check('a page with no list of events: it stays', run(evs=[None]) == [])
check('the person archived it and put it back: it stays', run(evs=[QUIET + [event('control_request', request={'subtype': 'end_session', 'reason': 'archived'})]]) == [])

# the list alone rules these out, with no request for each check
for name, c in (('tokens used', session(external_metadata={'context_usage': {'used_tokens': 5200}})),
                ('a message after it was made', session(age=900, last_event_at=iso(time.time() - 60))),
                ('a session from the Claude app', session(config={'origin': 'desktop_app'})),
                ('a builder, made through the API', session(config={})),
                ('made a moment ago', session(age=5)),
                ('no time in the list', session(created_at=None))):
    check(f'{name}: it stays, and nothing is read', run(c) == [] and asked == [], (gone, asked))

ours[0] = False
check('the server of a person, not the Kit\'s: its session stays', run() == [] and asked == [], (gone, asked))
ours[0] = True
stopped.add(SID)
check('a session that no server on this Mac runs: it stays', run() == [], gone)
stopped.clear()
check('the server is not connected: it waits', run(down=True) == [], gone)
check('a dry run archives nothing', run(dry=True) == [], gone)

n = len(log_lines())
answer[0] = (500, {'error': 'overloaded'})
check('the archive fails: tried, and logged', run() == [SID] and any('could not archive it: HTTP 500' in l for l in log_lines()[n:]), log_lines()[n:])
eh.keep()
check('not tried again at the next check', gone == [SID], gone)
answer[0] = OSError('no network')
check('no answer: keep() goes on and saves its state', run() == [SID] and SID in saved().get('empty', {}), saved())
answer[0] = (409, {})
check('archived already: fine', run() == [SID] and 'so the Kit archived it' in log_lines()[-1], log_lines()[-1])
answer[0] = (200, {})
check('what it looked at is forgotten after a day', run(session(config={}), keep={'empty': {SID: time.time() - eh.KEEP_FORGET - 1}}) == []
      and 'empty' not in saved(), saved())

# kit_server(): the mark in the environment of a real process
src, fake = os.path.join(T, 'claude.c'), os.path.join(T, 'claude')
with open(src, 'w') as f:
    f.write('#include <unistd.h>\nint main(void) { sleep(60); return 0; }\n')
if subprocess.run(['/usr/bin/cc', '-o', fake, src], capture_output=True).returncode:
    print('skip  the stand-in claude could not be built (no C compiler)')
else:
    for name, env, want in (('the mark of the Kit\'s LaunchAgent', {'STTARK_KIT_SERVER': 'com.sttark.claude-rc'}, True),
                            ('the screen of an older Kit\'s server', {'STY': '612.claude-rc'}, True),
                            ('a test copy of the server', {'STTARK_KIT_SERVER': 'com.sttark.claude-rc-test', 'STY': '612.claude-rc-test'}, False),
                            ('a server that a person started', {'TERM': 'xterm'}, False)):
        p = subprocess.Popen([fake, 'rc'], env=dict({'PATH': '/usr/bin:/bin'}, **env))
        time.sleep(0.3)
        got = real_mark(p.pid)
        p.kill()
        p.wait()
        check(f'{name}: {"the Kit" + chr(39) + "s" if want else "not the Kit" + chr(39) + "s"}', got is want, got)
    check('a process that is gone: not the Kit\'s', real_mark(p.pid) is False)

shutil.rmtree(T, ignore_errors=True)
print(f'\n{len(failed)} failed' if failed else '\nall passed')
raise SystemExit(1 if failed else 0)
