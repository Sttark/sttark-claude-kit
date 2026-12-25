#!/usr/bin/python3
"""Tests that a session runs in one copy when the Kit starts its own (wait.py bring_back(); effort-hook.py keep(),
app_copies(), app_turn(), app_lets_go()): the copy that the Claude app runs ends first, with SIGKILL, so Claude Code
archives nothing, and never while its turn, agents, background commands or Monitors run.
On copies: a test Kit folder and log, a test ~/.claude and ~/.claude.json with made-up records, and a stand-in `claude`
built here. It writes a file when it gets a hang-up, SIGTERM or SIGINT, as Claude Code archives its session then, so a
file means "archived". The Kit starts it in real screens with test names. Stand-ins for the list of sessions, the
session's status and this Mac's server. The Claude app is not touched, no session of this Mac is read or changed, no
model is called and nothing is sent.
Not tested here: what the real Claude app does when its copy ends.
Run: /usr/bin/python3 tools/one-copy-test.py"""
import importlib.util, json, os, shutil, signal, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, 'Resources', 'hooks')
T = os.path.realpath(tempfile.mkdtemp(prefix='kit-one-copy-'))
KIT, LOG, CLAUDE, FOLDER = (os.path.join(T, x) for x in ('kit', 'log', 'claude', 'sample-orders'))
CJ, MARKS = os.path.join(T, 'claude.json'), os.path.join(T, 'marks')
PROJ = os.path.join(CLAUDE, 'projects', '-sample-orders')
for d in (KIT, os.path.join(CLAUDE, 'sessions'), PROJ, FOLDER, MARKS):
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
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_CLAUDE_DIR=CLAUDE, STTARK_CLAUDE_JSON=CJ,
                  STTARK_CHAT_CLAUDE=FAKE, STTARK_EFFORT_DRY='1', STTARK_NOTIFY_DRY='1', STTARK_WAIT_LEVEL='high')
for k in ('CLAUDE_CODE_BRIDGE_SESSION_ID', 'CLAUDE_PID', 'CLAUDE_EFFORT', 'STTARK_WAIT_DRY', 'EFFORT_JUDGE'):
    os.environ.pop(k, None)
failed, procs, names = [], [], []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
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
STATUS, chats, ENV = {'status': 'active', 'worker_status': 'idle', 'status_bucket': 'idle'}, [], 'env_01TESTserver'


class SSE(object):
    @staticmethod
    def session(cse):
        return dict(STATUS)


eh.sse = lambda: SSE
eh.all_chats = lambda pages=5: (chats, False)
eh.chat_status = lambda sid: next((c['status'] for c in chats if c['id'] == sid), '')
eh.chat_events = lambda sid, pages=5: []
eh.send = lambda *a: (_ for _ in ()).throw(AssertionError('a wake was sent'))
eh.api = lambda *a, **k: (_ for _ in ()).throw(AssertionError('the test called the Claude API'))
eh.archived = lambda *a, **k: None
eh.app_process = lambda: None  # no Claude app runs: keep() reads what archived a session only when one does (quit-archive-test.py)
eh.open_tasks = lambda: {}
tag = 'f%03d' % (os.getpid() % 1000)  # only this test's copies are in the process list that keep() reads
eh.processes = lambda: '/sample/claude rc --permission-mode bypassPermissions\n' + ''.join(
    l + '\n' for l in subprocess.run(['ps', '-axo', 'command'], capture_output=True, text=True).stdout.splitlines()
    if '--resume ' + tag in l)
NONE = {'agents': [], 'commands': [], 'monitors': []}


def log_lines():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


def state(edit=None):
    with eh.state() as s:
        if edit:
            edit(s)
        return json.loads(json.dumps(s))


def session(n):
    """A made-up session started in the app: (its id, its conversation, its record file)."""
    cid = f'{tag}{n:04d}-0000-4000-8000-000000000000'
    cse, tp = f'cse_01TESToneCopy{n:02d}', os.path.join(PROJ, cid + '.jsonl')
    with open(tp, 'w') as f:
        f.write(json.dumps({'type': 'user', 'cwd': FOLDER, 'message': {'role': 'user', 'content': 'Quote 500 labels'}}) + '\n')
    names.append('kit-' + cid[:8])
    chats[:] = [{'id': cse, 'title': 'Labels quote', 'status': 'active', 'environment_id': '', 'environment_kind': 'bridge'}]
    STATUS['status'] = 'active'
    return cse, cid, tp


def record(pid, cid, status='idle', entry='claude-desktop', **more):
    with open(os.path.join(CLAUDE, 'sessions', f'{pid}.json'), 'w') as f:
        json.dump(dict({'pid': pid, 'sessionId': cid, 'entrypoint': entry, 'startedAt': int(time.time() * 1000)},
                       **({'status': status} if status else {}), **more), f)


def other(cid, status='idle', entry='claude-desktop', program=APP):
    """A copy of the session that the Claude app (or a terminal) runs."""
    p = subprocess.Popen([program, '--output-format', 'stream-json'], stdin=subprocess.DEVNULL)
    procs.append(p)
    time.sleep(0.2)
    record(p.pid, cid, status, entry)
    return p


up = lambda p: p.poll() is None
archived = lambda p: os.path.exists(os.path.join(MARKS, str(p.pid)))
kit = lambda cid: [p for p, k in eh.copies('', cid).items() if k == 'kit']


def kit_up(cid):
    for _ in range(300):
        if kit(cid):
            return True
        time.sleep(0.1)
    return False


def back(cse, tp, prompt='The proof is here.'):
    state(lambda s: s.setdefault('keep', {}).setdefault('alone', {}).pop(cse, None))
    try:
        return wm.bring_back({'id': 'w1', 'cse': cse, 'transcript': tp, 'cwd': FOLDER, 'title': 'Labels quote'}, prompt)
    except RuntimeError as x:
        return 'busy-work' if getattr(x, 'work', False) else str(x)


def stopped(cse, tp, **more):  # the Kit ran it on its own, and its copy stopped a while ago
    state(lambda s: s.update(keep={'envs': [ENV], 'woke': {}, 'alone': {cse: dict(
        {'transcript': tp, 'title': 'Labels quote', 'at': time.time() - 900}, **more)}}))


try:
    # --- bring_back() ---
    cse, cid, tp = session(1)
    p = other(cid)
    r = back(cse, tp)
    check('bring_back(): an idle copy in the app ends, and the Kit starts its own', r is True and not up(p) and kit_up(cid), (r, up(p)))
    check('it ends with SIGKILL, so nothing is archived', not archived(p) and p.poll() == -signal.SIGKILL, p.poll())
    check('one session, one copy', sorted(eh.copies(cse, cid).values()) == ['kit'], eh.copies(cse, cid))
    check('the log says it, once', len([l for l in log_lines() if 'ended its copy in the Claude app' in l and cse in l]) == 1, log_lines())
    check('the prompt is kept until it is answered', len(eh.typed_list(cse)) == 1)

    for status, what in (('busy', 'a turn runs'), (None, 'its record has no status')):
        cse, cid, tp = session(2 if status else 3)
        p = other(cid, status)
        r = back(cse, tp)
        check(f'bring_back(): {what} in the app: it waits, ends nothing and starts nothing', r == 'busy' and up(p) and not kit(cid), (r, up(p)))
        record(p.pid, cid)
        r = back(cse, tp)
        check('when it is idle: one copy, nothing archived', r is True and not up(p) and not archived(p) and kit_up(cid), (r, up(p)))

    cse, cid, tp = session(4)
    p = other(cid)
    record(p.pid, cid, 'idle', waitingFor='a permission')
    check('bring_back(): the copy in the app waits on the person: it waits too', back(cse, tp) == 'busy' and up(p) and not kit(cid))
    record(p.pid, cid)
    real, eh.copy_work = eh.copy_work, lambda *a, **k: (dict(NONE, agents=[{'id': 'a1', 'what': 'Check the dies'}]), {})
    check('bring_back(): its agents run: it waits', back(cse, tp) == 'busy-work' and up(p) and not kit(cid))
    eh.copy_work = real

    cse, cid, tp = session(5)
    p = other(cid, entry='cli', program=FAKE)
    r = back(cse, tp)
    check('bring_back(): a copy in a terminal is not the app\'s: it stays', r is True and up(p), (r, up(p)))

    cse, cid, tp = session(6)
    p = subprocess.Popen(['/bin/sleep', '300'])  # the app's copy is gone, and another program has its process id now
    q = other('0' * 8, program=FAKE)             # the same, with a newer Claude Code of another session
    procs.append(p)
    record(p.pid, cid)
    record(q.pid, cid, startedAt=1)
    with open(os.path.join(CLAUDE, 'sessions', f'{q.pid}.json')) as f:
        d = json.load(f)
    r = back(cse, tp)
    check('bring_back(): an old record whose process id is another program now: that program stays', r is True and up(p) and up(q), (r, up(p), up(q), d))

    cse, cid, tp = session(7)
    n = len(log_lines())
    r = back(cse, tp)
    check('bring_back(): no copy in the app: as before, with no line about it', r is True and kit_up(cid)
          and not any('in the Claude app' in l for l in log_lines()[n:]), log_lines()[n:])

    cse, cid, tp = session(8)
    STATUS['status'] = 'archived'
    p = other(cid)
    r = back(cse, tp, None)
    check('bring_back() of an archived session: the idle copy in the app ends too', r is True and not up(p) and not archived(p) and kit_up(cid), (r, up(p)))

    # --- keep(): a session the Kit ran on its own, whose copy stopped ---
    cse, cid, tp = session(9)
    p = other(cid, 'busy')
    stopped(cse, tp)
    n = len(log_lines())
    eh.keep(), eh.keep()
    said = [l for l in log_lines()[n:] if 'its copy there works (its turn runs)' in l]
    check('keep(): a turn runs in the app: it starts nothing and ends nothing', up(p) and not kit(cid))
    check('and says so once in two checks', len(said) == 1, log_lines()[n:])
    record(p.pid, cid)
    eh.keep()
    check('keep(): idle: it ends the app\'s copy and starts its own', not up(p) and not archived(p) and kit_up(cid), up(p))
    check('the wait is over', 'app_waits' not in state()['keep']['alone'][cse], state()['keep'])

    # the person opens it in the app after that: the app's copy takes the link, and the Kit's copy stands down
    p = other(cid, 'busy')
    real, eh.stood_down = eh.stood_down, lambda name: True
    eh.keep()
    eh.stood_down = real
    eh.keep()
    check('keep(): the app took it over after that: the Kit ends its own copy and leaves the app\'s', up(p) and not kit(cid)
          and cse not in state()['keep']['alone'], state()['keep'])

    cse, cid, tp = session(10)
    stopped(cse, tp)
    eh.keep()
    check('keep(): no copy in the app: it starts its own, as before', kit_up(cid))

    # a session of this Mac's server that the server does not start (move())
    cse, cid, tp = session(11)
    chats[0]['environment_id'] = ENV
    p, MOVED = other(cid, 'busy'), []
    real, eh.move = eh.move, lambda c, seq, why='': MOVED.append(up(p)) or {'id': cse, 'transcript': tp, 'title': 'Labels quote'}
    state(lambda s: s.update(sessions={cse: {'transcript': tp}}, keep={'envs': [ENV], 'alone': {}, 'woke': {cse: {'at': 1, 'tries': 2}}}))
    eh.keep()
    check('keep(), before move(): a turn in the app makes it wait, and the count of wakes stays', up(p) and not MOVED
          and state()['keep']['woke'][cse].get('tries') == 2, (MOVED, state()['keep']))
    record(p.pid, cid)
    eh.keep()
    check('keep(), before move(): the idle copy in the app ends first', MOVED == [False] and not archived(p), MOVED)
    eh.move = real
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
