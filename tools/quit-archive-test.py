#!/usr/bin/python3
"""Tests that a session that the Claude app archives as it quits comes back, in one copy that answers, and that the
person's own archive always wins (effort-hook.py keep(), app_quits(), quit_at(), newest_archive(), quit_archive(),
put_back(), quit_back(), give_to_app(), from_app(), app_took(); wait.py redeliver()).
When the app quits, each copy it runs ends, and Claude Code archives the session when that copy has its link. Its events
then show worker_shutting_down right before the archive; a person's archive has no such mark.
On copies: a test Kit folder and log, a test ~/.claude and ~/.claude.json with made-up records, a test folder for the
app's log, and a stand-in `claude` built here, that writes a file when it gets a hang-up, SIGTERM or SIGINT, as Claude
Code archives its session then. The Kit starts it in real screens with test names. Stand-ins for the app's process, the
list of sessions, each session's status and events, the unarchive and this Mac's server. The Claude app is not touched,
no session of this Mac is read or changed, no model is called and nothing is sent.
Not tested here: that Claude Code connects to the link again, and what the real Claude app does.
Run: /usr/bin/python3 tools/quit-archive-test.py"""
import importlib.util, json, os, re, shutil, signal, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, 'Resources', 'hooks')
T = os.path.realpath(tempfile.mkdtemp(prefix='kit-quit-archive-'))
KIT, LOG, CLAUDE, FOLDER, LOGS = (os.path.join(T, x) for x in ('kit', 'log', 'claude', 'sample-orders', 'app-logs'))
CJ, MARKS = os.path.join(T, 'claude.json'), os.path.join(T, 'marks')
PROJ = os.path.join(CLAUDE, 'projects', '-sample-orders')
for d in (KIT, os.path.join(CLAUDE, 'sessions'), PROJ, FOLDER, MARKS, LOGS):
    os.makedirs(d)
with open(CJ, 'w') as f:
    json.dump({'oauthAccount': {'accountUuid': 'test-account', 'organizationUuid': 'test-org'}, 'projects': {}}, f)
with open(os.path.join(T, 'claude.c'), 'w') as f:
    f.write('#include <signal.h>\n#include <stdio.h>\n#include <unistd.h>\nstatic char m[999];\n'
            'static void bye(int s) { FILE *f = fopen(m, "w"); if (f) fclose(f); _exit(0); }\n'
            'int main(void) { snprintf(m, sizeof m, "%s/%%d", (int)getpid()); signal(SIGHUP, bye); signal(SIGTERM, bye);'
            ' signal(SIGINT, bye); for (;;) pause(); }\n' % MARKS)
FAKE = os.path.join(T, 'bin', 'claude')
APP = os.path.join(T, 'Application Support', 'Claude', 'claude')  # the app's own Claude Code: a path with a space
for d in (FAKE, APP):
    os.makedirs(os.path.dirname(d))
if subprocess.run(['/usr/bin/cc', '-o', FAKE, os.path.join(T, 'claude.c')], capture_output=True).returncode:
    print('skip  the stand-in claude could not be built (no C compiler)')
    sys.exit(0)
shutil.copy(FAKE, APP)
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_CLAUDE_DIR=CLAUDE, STTARK_CLAUDE_JSON=CJ, STTARK_APP_LOGS=LOGS,
                  STTARK_CHAT_CLAUDE=FAKE, STTARK_EFFORT_DRY='1', STTARK_NOTIFY_DRY='1', STTARK_WAIT_LEVEL='high')
for k in ('CLAUDE_CODE_BRIDGE_SESSION_ID', 'CLAUDE_PID', 'CLAUDE_EFFORT', 'STTARK_WAIT_DRY', 'EFFORT_JUDGE'):
    os.environ.pop(k, None)
failed, procs, names = [], [], []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {str(detail)[:900]}'))
    if not ok:
        failed.append(name)


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HOOKS, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


eh, wm = load('effort-hook'), load('wait')
real_load = wm.load
wm.load = lambda name: eh if name == 'effort-hook' else real_load(name)
wm.STARTING = 0
ENV, TITLE = 'env_01TESTserver', 'Labels quote'
chats, EVENTS, CONNECTED, UNARCHIVED, WAKES = {}, {}, {}, [], []
BROKEN = {'list': False, 'events': None, 'unarchive': 200}
APPNOW, STUCK = {'p': None}, []
get = lambda o, name, default: getattr(o, name, default)  # so that each case also runs, and fails, with older hooks


class SSE(object):
    @staticmethod
    def session(cse):
        c = chats[cse]
        return {'status': c['status'], 'worker_status': 'idle', 'status_bucket': 'idle',
                'connection_status': 'connected' if CONNECTED.get(cse) else 'disconnected'}

    @staticmethod
    def unarchive(cse):
        UNARCHIVED.append(cse)
        if BROKEN['unarchive'] == 200:
            chats[cse]['status'] = 'active'
        return BROKEN['unarchive'], {}


def the_list(pages=5):
    if BROKEN['list']:
        raise eh.ShortList('page 1 has no sessions')
    return [dict(c) for c in chats.values()], False


def api(method, url, body=None, beta=None):
    m = re.match(r'https://api\.anthropic\.com/v1/code/sessions/(cse_\w+)/events\?', url)
    assert method == 'GET' and m, 'the test called the Claude API: ' + url
    READS.append(m[1])
    if BROKEN['events']:
        raise BROKEN['events']
    return {'data': sorted(EVENTS.get(m[1], []), key=lambda e: -e['sequence_num'])}


READS = []
eh.sse = lambda: SSE
eh.all_chats = the_list
eh.chat_status = lambda sid: chats[sid]['status']
eh.chat_events = lambda sid, pages=5: []
eh.send = lambda sid, level: WAKES.append(sid) or (200, 'ok', 'rid')
eh.api = api
eh.archived = lambda *a, **k: None
eh.open_tasks = lambda: {}
eh.app_process = lambda: APPNOW['p']
eh.stood_down = lambda name: name in SEEN_DOWN
SEEN_DOWN = set()
tag = 'b%03d' % (os.getpid() % 1000)  # only this test's copies are in the process list that keep() reads
SERVER = []
eh.processes = lambda: '/sample/claude rc --permission-mode bypassPermissions\n' + ''.join(
    f'/sample/claude --print --sdk-url https://x/v1/code/sessions/{c}\n' for c in SERVER) + ''.join(
    l + '\n' for l in subprocess.run(['ps', '-axo', 'command'], capture_output=True, text=True).stdout.splitlines()
    if '--resume ' + tag in l)


def log_lines(*words):
    try:
        return [l[20:] for l in open(LOG).read().splitlines() if all(w in l for w in words)]
    except OSError:
        return []


def state(edit=None):
    with eh.state() as s:
        if edit:
            edit(s)
        return json.loads(json.dumps(s))


iso = lambda t: time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t)) + '.%03dZ' % int((t % 1) * 1000)


def event(cse, t, subtype, reason='', request=False):
    p = {'subtype': subtype, 'reason': reason}
    rows = EVENTS.setdefault(cse, [])
    rows.append({'sequence_num': len(rows) + 1, 'created_at': iso(t), 'source': 'client' if request else 'worker',
                 'payload': {'type': 'control_request', 'request': p} if request else json.dumps(dict(p, type='system'))})


def person_archives(cse, t=None):
    event(cse, t or time.time(), 'end_session', 'archived', True)
    chats[cse]['status'] = 'archived'


def copy_archives(cse, t=None):
    """A copy that has the link ends: Claude Code writes its mark, then archives the session."""
    t = t or time.time()
    event(cse, t - 0.1, 'worker_shutting_down', 'host_exit')
    person_archives(cse, t)


def record(pid, cid, cse='', status='idle', entry='cli', **more):
    with open(os.path.join(CLAUDE, 'sessions', f'{pid}.json'), 'w') as f:
        json.dump(dict({'pid': pid, 'sessionId': cid, 'entrypoint': entry, 'startedAt': int(time.time() * 1000), 'status': status,
                        'bridgeSessionId': 'session_' + cse.split('_', 1)[1] if cse else None}, **more), f)


def app_starts(at=None):
    APPNOW['p'] = (APPNOW.get('n', 4000) + 1, float(int(at or time.time())))
    APPNOW['n'] = APPNOW['p'][0]


def app_says_quit(at=None):
    with open(os.path.join(LOGS, 'main.log'), 'a') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at or time.time())) + ' [info] beforeQuit: handler fired, going down\n')


kit = lambda cid: [p for p, k in eh.copies('', cid).items() if k == 'kit']
up = lambda p: p.poll() is None


def kit_up(cid, n=1):
    for _ in range(150):
        if len(kit(cid)) == n:
            return kit(cid)
        time.sleep(0.1)
    return kit(cid)


class S(object):
    """A made-up session that the Kit runs on its own: a Kit copy in a real screen, started 15 minutes ago."""
    count = 0

    def __init__(s, linked=False, env='', copy=True, **more):
        S.count += 1
        s.cid = f'{tag}{S.count:04d}-0000-4000-8000-000000000000'
        s.cse, s.tp, s.name = f'cse_01TESTquit{S.count:02d}', os.path.join(PROJ, s.cid + '.jsonl'), 'kit-' + s.cid[:8]
        with open(s.tp, 'w') as f:
            f.write(json.dumps({'type': 'user', 'cwd': FOLDER, 'message': {'role': 'user', 'content': 'Quote 500 labels'}}) + '\n')
        names.append(s.name)
        chats[s.cse] = {'id': s.cse, 'title': TITLE, 'status': 'active', 'environment_id': env, 'environment_kind': 'bridge'}
        event(s.cse, time.time() - 60, 'init')
        s.old = None
        if copy:
            eh.start_screen(s.cid, FOLDER)
            s.old = (kit_up(s.cid) or [0])[0]
            record(s.old, s.cid, s.cse if linked else '')
        state(lambda x: x.setdefault('keep', {'envs': [ENV], 'woke': {}}).setdefault('alone', {}).__setitem__(
            s.cse, dict({'transcript': s.tp, 'title': TITLE, 'at': time.time() - 900}, **more)))

    def app(s, status='idle', linked=True):
        """A copy of it that the Claude app runs."""
        p = subprocess.Popen([APP, '--output-format', 'stream-json'], stdin=subprocess.DEVNULL)
        procs.append(p)
        time.sleep(0.2)
        record(p.pid, s.cid, s.cse if linked else '', status, 'claude-desktop')
        return p

    def older(s):
        """Its copy started 15 minutes ago, so keep() would stop it as archived."""
        state(lambda x: x['keep']['alone'].get(s.cse, {}).update(at=time.time() - 900))

    def new_copy(s):
        """One Kit copy runs it, and not the one from before."""
        return len(kit_up(s.cid)) == 1 and kit(s.cid) != [s.old] and len(eh.screen_ids(s.name)) == 1

    alone = property(lambda s: state()['keep']['alone'].get(s.cse))
    in_app = property(lambda s: (state()['keep'].get('in_app') or {}).get(s.cse))
    lines = lambda s, *w: log_lines(s.cse, *w)
    back = lambda s: s.lines('archived it as it quit', 'puts it back')
    quiet = lambda s: not os.path.exists(os.path.join(MARKS, str(s.old)))  # its old copy archived nothing as it ended
    status = property(lambda s: chats[s.cse]['status'])


def fresh():
    """The next case: no session, no quit remembered, the app runs, and keep() saw it."""
    for n in names:
        eh.quit_screen(n)
    for p in procs:
        if up(p):
            p.kill()
            p.wait()
    for d in (chats, EVENTS, CONNECTED, SEEN_DOWN, UNARCHIVED, WAKES, READS, SERVER):
        d.clear()
    BROKEN.update(list=False, events=None, unarchive=200)
    shutil.rmtree(os.path.join(CLAUDE, 'sessions'))
    os.makedirs(os.path.join(CLAUDE, 'sessions'))
    open(os.path.join(LOGS, 'main.log'), 'w').close()
    state(lambda s: (s.pop('keep', None), s.pop('typed', None), s.pop('stopped', None)))
    app_starts(time.time() - 5000)


def app_quits(*sessions, again=True, says=True, between=None):
    """The app quits between two checks, and each copy it ran archives its session; `again`: it is up again by then.
    `between`: what else occurs after the first of the two checks."""
    eh.keep()
    if between:
        between()
    if says:
        app_says_quit()
    for s in sessions:
        copy_archives(s.cse)
    app_starts(time.time() + 1) if again else APPNOW.update(p=None)


try:
    print('--- the quit archives a session whose Kit copy is up')
    for what, linked in (('its copy seems to have the link', True), ('its copy lost the link, and nothing on its screen shows it', False)):
        fresh()
        s = S(linked)
        app_quits(s)
        eh.keep()
        check(f'{what}: active again, and one new copy runs it', s.status == 'active' and s.new_copy(), (s.status, s.old, kit(s.cid), s.lines()))
        check('the old copy ended with SIGKILL, so it archived nothing', s.quiet())
        check('the new copy is pointed at its link', eh.bridge_lines(s.tp)[-1:] == [(s.cse, True)], eh.bridge_lines(s.tp))
        eh.keep(), eh.keep()
        check('logged once, unarchived once, started once', len(s.back()) == 1 and UNARCHIVED == [s.cse] and len(s.lines('start ')) == 1
              and not s.lines('stopped it'), s.lines())
        check('the Kit keeps it', bool(s.alone) and 'quit' not in s.alone, s.alone)

    fresh()
    s = S()
    app_quits(s, between=lambda: SEEN_DOWN.add(s.name))
    eh.keep()
    SEEN_DOWN.clear()
    check('the app took it and quit between two checks: its copy shows the stand-down, and it comes back too', s.status == 'active'
          and s.new_copy() and not s.lines('standdown'), s.lines())

    print('--- how the Kit knows the quit')
    fresh()
    s = S()
    app_quits(s, again=False)
    eh.keep()
    check('the app quit and did not start again', s.status == 'active' and s.new_copy(), s.lines())
    fresh()
    s = S()
    app_quits(s, says=False)
    eh.keep()
    check('no line in the app\'s log (a crash, other words): its new process is enough', s.status == 'active' and s.new_copy(), s.lines())
    fresh()
    s = S()
    eh.keep()
    app_says_quit()
    copy_archives(s.cse)
    eh.keep()
    check('the archive shows before the app\'s process is gone: the Kit does nothing yet', kit(s.cid) == [s.old] and s.status == 'archived'
          and bool(s.alone), s.lines())
    APPNOW['p'] = None
    eh.keep()
    check('and brings it back in the next check', s.status == 'active' and s.new_copy(), s.lines())
    fresh()
    s = S()
    eh.keep()
    BROKEN['list'] = True
    app_says_quit()
    copy_archives(s.cse)
    app_starts(time.time() + 1)
    eh.keep()
    BROKEN['list'] = False
    eh.keep()
    check('the list could not be read at the quit: it comes back with the next read', s.status == 'active' and s.new_copy(), s.lines())
    fresh()
    s = S()
    app_quits(s, between=lambda: (eh.end_copy([s.old]), state(lambda x: x['keep']['alone'][s.cse].update(halted=time.time()))))
    eh.keep()
    check('its copy was ended because the Mac shut down, and the app quit then', s.status == 'active' and s.new_copy(), s.lines())
    q = get(eh, 'quit_at', lambda t, quits: None)
    with open(os.path.join(LOGS, 'main.log'), 'w') as f:
        f.write('')
    app_says_quit(10000)
    Q = {'seen': 9990, 'gone': 10005}
    check('quit_at(): the seconds after the app\'s line are the quit\'s, the ones before it are not',
          [q(t, [Q]) for t in (9990, 9997, 9998, 10001, 10029, 10040)] == [False, False, True, True, True, False], [q(t, [Q]) for t in (9990, 9997, 9998, 10001, 10029, 10040)])
    check('quit_at(): not after the app started again', [q(t, [dict(Q, next=10003)]) for t in (10001, 10004, 10009)] == [True, True, False])
    check('quit_at(): no line, and no check of the app for an hour: it can\'t be told', q(21000, [{'seen': 20000, 'gone': 23600}]) is False)
    check('quit_at(): an hour with no check, with a line: that second', q(10001, [{'seen': 9000, 'gone': 12600}]) is True
          and q(11000, [{'seen': 9000, 'gone': 12600}]) is False)
    mem = get(eh, 'app_quits', lambda k, now: ({}, []))
    APPNOW['p'] = (7, 5000.0)
    a1, q1 = mem({}, 9000)
    a2, q2 = mem({'app': a1, 'quits': q1}, 9015)
    APPNOW['p'] = None
    a3, q3 = mem({'app': a2, 'quits': q2}, 9030)
    APPNOW['p'] = (7, 5000.0)
    a4, q4 = mem({'app': a3, 'quits': q3}, 9045)
    check('app_quits(): the same process is no quit, also after one failed read of it', q2 == [] and len(q3) == 1 and q4 == [], (q2, q3, q4))
    APPNOW['p'] = (7, 9050.0)
    check('app_quits(): the same id with a new start time is a quit', [x.get('next') for x in mem({'app': a4, 'quits': []}, 9060)[1]] == [9050.0])

    print('--- the person\'s archive wins')
    stopped = lambda s: s.status == 'archived' and not kit(s.cid) and not s.alone and not s.in_app and not s.back() and not UNARCHIVED
    for what, do in (
            ('no exit mark, with the app\'s quit near', lambda s: (person_archives(s.cse), app_says_quit(), app_starts(time.time() + 1))),
            ('an exit mark and no quit', lambda s: copy_archives(s.cse, time.time() - 40)),
            ('an exit mark 10 seconds before the app\'s quit', lambda s: (
                state(lambda x: (x['keep'].get('app') or {}).update(seen=time.time() - 50)), copy_archives(s.cse, time.time() - 45),
                app_says_quit(time.time() - 35), app_starts(time.time() - 33))),
            ('its archive a few seconds after the quit\'s', lambda s: (app_says_quit(time.time() - 4), copy_archives(s.cse, time.time() - 4),
                                                                   event(s.cse, time.time() - 2, 'init'), person_archives(s.cse), app_starts(time.time() - 3)))):
        fresh()
        s = S()
        eh.keep()
        do(s)
        eh.keep()
        check(f'{what}: stopped as before', stopped(s) and len(s.lines('archived in the Claude app; stopped it')) == 1, (s.status, kit(s.cid), s.lines()))
    for what, e in (('a failed read', OSError('timed out')), ('HTTP 404', OSError('HTTP Error 404: Not Found'))):
        fresh()
        s = S()
        app_quits(s)
        BROKEN['events'] = e
        eh.keep()
        check(f'{what} of its events: stopped as before', stopped(s) and bool(s.lines('stopped it')), s.lines())
    fresh()
    s = S()
    app_quits(s)
    EVENTS[s.cse] = 'none'
    eh.api = lambda *a, **k: {'error': 'x'}
    eh.keep()
    eh.api = api
    check('an answer with no events: stopped as before', stopped(s), s.lines())
    fresh()
    s = S()
    app_quits(s)
    eh.keep()
    s.older()
    person_archives(s.cse)
    eh.keep()
    check('the person archives it after it came back: it stays archived', s.status == 'archived' and not kit(s.cid) and not s.alone
          and len(s.back()) == 1, s.lines())

    print('--- each archive once, and no read without need')
    fresh()
    s = S()
    BROKEN['unarchive'] = 500
    app_quits(s)
    eh.keep()
    check('the unarchive fails: its new copy starts all the same', s.new_copy() and len(s.lines('could not be unarchived')) == 1, s.lines())
    eh.keep(), eh.keep()
    s.older()
    eh.keep(), eh.keep()
    check('it never connects: the same archive is not handled again, and the Kit stops it as before', len(s.back()) == 1
          and len(s.lines('start ')) == 1 and not s.alone and not kit(s.cid), s.lines())
    fresh()
    s = S()
    for _ in range(3):
        eh.keep()
    check('a session that is not archived: no events are read', READS == [], READS)
    app_quits(s)
    eh.keep()
    s.older()
    time.sleep(1.1)
    EVENTS[s.cse].append(dict(EVENTS[s.cse][0], sequence_num=50, created_at=iso(time.time())))
    s.old = (kit(s.cid) or [0])[0]
    app_quits(s)
    eh.keep()
    check('a second quit archives it again: it comes back again', s.status == 'active' and s.new_copy() and len(s.back()) == 2, s.lines())
    fresh()
    many = [S() for _ in range(4)]
    person = S()
    app_quits(*many)
    person_archives(person.cse)
    eh.keep()
    check('four sessions at one quit: each comes back in one copy', all(s.status == 'active' and s.new_copy() and len(s.back()) == 1 for s in many), [s.lines() for s in many])
    check('and the one that the person archived then stays archived', person.status == 'archived' and not kit(person.cid) and not person.alone, person.lines())

    print('--- work and prompts in the copy that lost the link')
    fresh()
    s = S()
    record(s.old, s.cid, '', 'busy')
    app_quits(s)
    eh.keep(), eh.keep()
    check('its turn runs: the session is in the list at once, and the Kit waits, said once', s.status == 'active' and kit(s.cid) == [s.old]
          and len(s.lines('still works (its turn runs)')) == 1, s.lines())
    record(s.old, s.cid)
    eh.keep()
    check('its turn ended: one new copy', s.new_copy() and s.quiet() and 'quit' not in (s.alone or {'quit': 1}), s.lines())
    fresh()
    s = S()
    record(s.old, s.cid, '', 'busy')
    app_quits(s)
    eh.keep()
    state(lambda x: x['keep']['alone'].get(s.cse, {}).get('quit', {}).update(since=time.time() - 601))
    eh.keep()
    check('its turn runs for 10 minutes more: the new copy starts all the same', s.new_copy(), s.lines())
    fresh()
    s = S()
    work, real = {'agents': [], 'monitors': [], 'commands': [{'id': 'b1', 'what': 'Watch the proofs folder', 'start': 1, 'by': ''}]}, eh.copy_work
    eh.copy_work = lambda tp, cse='', which=None, rows=None, tasks=None: (work, {}) if which == 'kit' and kit(s.cid) == [s.old] else ({}, {})
    app_quits(s)
    eh.keep()
    eh.copy_work = real
    check('a background command does not hold it, and the session is told that it stopped', s.new_copy()
          and bool(log_lines('work   kill', s.cse, 'Watch the proofs folder')) and 'the Claude app quit' in json.dumps(state()), s.lines())
    fresh()
    s = S()
    record(s.old, s.cid, '', 'busy')
    app_quits(s)
    eh.keep()
    record(s.old, s.cid, s.cse)
    CONNECTED[s.cse] = True
    state(lambda x: x['keep']['alone'].get(s.cse, {}).get('quit', {}).update(since=time.time() - 31))
    eh.keep()
    check('its copy has the link again for sure (its record, and the server): it stays', kit(s.cid) == [s.old] and bool(s.lines('connected to its link again'))
          and 'quit' not in (s.alone or {'quit': 1}), s.lines())

    PROMPT = 'The proof of the 500 labels is here. Check the size.'

    def typed(s, ago=60):
        with open(os.path.join(KIT, s.name + '.txt'), 'w') as f:
            f.write(PROMPT)
        state(lambda x: x.setdefault('typed', {}).__setitem__(s.cse, [{
            'id': 'p1', 'file': os.path.join(KIT, s.name + '.txt'), 'needle': eh.needle_of(PROMPT), 'at': time.time() - ago, 'first_at': time.time() - ago,
            'tries': 1, 'source': 'a wait', 'title': TITLE, 'transcript': s.tp, 'cwd': FOLDER}]))

    def writes(s, *rows):
        with open(s.tp, 'a') as f:
            for typ, text in rows:
                f.write(json.dumps({'type': typ, 'timestamp': iso(time.time()), 'cwd': FOLDER, 'entrypoint': 'cli', 'message': {
                    'role': typ, 'content': text, **({'stop_reason': 'end_turn'} if typ == 'assistant' else {})}}) + '\n')
    prompts = lambda s: [l for l in subprocess.run(['ps', '-axww', '-o', 'command='], capture_output=True, text=True).stdout.splitlines()
                         if l.startswith(FAKE) and s.cid in l and PROMPT in l]
    fresh()
    s = S()
    app_quits(s, between=lambda: typed(s, 400))
    eh.keep()
    check('a prompt with no answer is kept', [r.get('lost', {}).get('why') for r in eh.typed_list(s.cse)] == ['quit'] and not s.lines('tells you'), s.lines())
    wm.redeliver()
    kit_up(s.cid)
    check('it goes again, into one copy', len(prompts(s)) == 1 and len(kit(s.cid)) == 1, (prompts(s), kit(s.cid), log_lines('prompt')))
    writes(s, ('user', PROMPT), ('assistant', 'The size is right.'))
    eh.keep(), wm.redeliver(), eh.keep(), wm.redeliver()
    check('it is answered once, and does not go a third time', eh.typed_list(s.cse) == [] and len(s.lines('prompt again')) == 1
          and len(s.lines('prompt in')) == 1, log_lines('prompt'))
    fresh()
    s = S()
    typed(s)
    record(s.old, s.cid, '', 'busy')
    app_quits(s)
    eh.keep()
    writes(s, ('user', PROMPT), ('assistant', 'The size is right.'))
    record(s.old, s.cid)
    eh.keep(), wm.redeliver()
    check('its copy answers the prompt before it ends: it does not go again', s.new_copy() and prompts(s) == [] and eh.typed_list(s.cse) == []
          and not s.lines('prompt again'), log_lines('prompt'))

    print('--- a session that the Claude app took over from the Kit')
    def given(env='', down=True):
        fresh()
        s = S(env=env)
        p = s.app()
        if down:
            SEEN_DOWN.add(s.name)
        eh.keep()
        SEEN_DOWN.clear()
        return s, p
    s, p = given(ENV)
    check('a stand-down: the Kit\'s copy ends, the app\'s stays, and the Kit remembers it', up(p) and not kit(s.cid) and not s.alone
          and bool(s.in_app) and bool(s.lines('standdown', 'by the Claude app')), (s.in_app, s.lines()))
    for _ in range(3):
        eh.keep()
    check('while the app has it, the Kit starts nothing and wakes nothing', up(p) and not kit(s.cid) and WAKES == [] and bool(s.in_app), (WAKES, s.lines()))
    app_quits(s, again=False)
    p.kill(), p.wait()
    eh.keep()
    check('then the app quits and archives it: it comes back in one copy', s.status == 'active' and s.new_copy() and bool(s.alone)
          and not s.in_app and len(s.back()) == 1, (s.status, kit(s.cid), s.lines()))
    eh.keep(), eh.keep()
    check('once', len(s.back()) == 1 and len(s.lines('start ')) == 1 and len(kit(s.cid)) == 1, s.lines())

    s, p = given()
    person_archives(s.cse)
    eh.keep()
    check('the person archives it: the Kit forgets it, and it stays archived', stopped(s) and bool(s.lines('leaves it so')), s.lines())
    p.kill(), p.wait()
    app_quits(again=False)
    eh.keep(), eh.keep()
    check('also after the app quits later', stopped(s), s.lines())
    s, p = given()
    eh.keep()
    copy_archives(s.cse, time.time() - 40)
    p.kill(), p.wait()
    eh.keep()
    check('the app ends and archives only that one, with no quit: it stays archived', stopped(s), s.lines())

    s, p = given()
    app_quits(s)
    p.kill(), p.wait()
    n = s.app()
    chats[s.cse]['status'] = 'active'  # the app's new copy connects it
    eh.keep(), eh.keep(), eh.keep()
    check('the app quits, starts again and has it again: the app\'s copy only', up(n) and not kit(s.cid) and bool(s.in_app) and s.status == 'active'
          and not s.back(), (kit(s.cid), s.lines()))
    s, p = given()
    app_quits(s)
    p.kill(), p.wait()
    n = s.app()
    eh.keep()
    check('the same while it still shows as archived: the Kit starts nothing', up(n) and not kit(s.cid) and bool(s.in_app), s.lines())
    n.kill(), n.wait()
    eh.keep()
    check('and runs it when that copy is gone', s.status == 'active' and s.new_copy(), s.lines())
    fresh()
    s = S()
    app_quits(s)
    n = s.app()
    eh.keep(), eh.keep()
    check('the Kit\'s copy had it, and the app has it again after the quit: one copy, the app\'s', up(n) and not kit(s.cid) and bool(s.in_app)
          and not s.alone and s.status == 'active', (kit(s.cid), s.lines()))

    s, p = given()
    app_quits(again=False)
    p.kill(), p.wait()
    eh.keep()
    first = kit(s.cid)
    state(lambda x: (x['keep'].get('in_app') or {}).get(s.cse, {}).update(gone=time.time() - 15))
    eh.keep()
    check('the app quits and does not archive it: from the second check the Kit runs it again', first == [] and s.new_copy() and not s.in_app, s.lines())
    s, p = given(ENV)
    SERVER.append(s.cse)
    eh.keep()
    check('this Mac\'s server runs it: forgotten', not s.in_app and not s.alone and not kit(s.cid), state()['keep'])

    print('--- a stand-down that the copy\'s screen does not show')
    s, p = given(down=False)
    check('its record names no link, and the app\'s copy has it: the Kit sees it', not kit(s.cid) and up(p) and bool(s.in_app), s.lines())
    fresh()
    s = S(linked=True)
    p = s.app()
    eh.keep()
    check('its record names the link: its copy stays (the app\'s record keeps the name of a link it lost)', kit(s.cid) == [s.old] and bool(s.alone), s.lines())
    fresh()
    s = S(at=time.time() - 5)
    p = s.app()
    eh.keep()
    check('it started moments ago and did not connect yet: its copy stays', kit(s.cid) == [s.old] and bool(s.alone), s.lines())
    fresh()
    s = S()
    eh.keep()
    check('no copy in the app: its copy stays', kit(s.cid) == [s.old] and bool(s.alone), s.lines())
    check('no line of an error in the whole run', not log_lines(' error '), log_lines(' error '))
finally:
    for x in names:
        eh.quit_screen(x)
    for p in procs:
        if p.poll() is None:
            p.kill()
        p.wait()
    shutil.rmtree(T, ignore_errors=True)
print('\nall passed' if not failed else f'\n{len(failed)} failed')
sys.exit(1 if failed else 0)
