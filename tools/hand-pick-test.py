#!/usr/bin/python3
"""Tests when Resources/hooks/effort-hook.py sets a session to Manual by itself (by_hand(), not_its_level(),
level_at_start(), typed_effort()): only with proof that the person picked the level, a change on the server that the
Kit did not send or the person's own /effort. On copies: a test Kit folder and log, made-up session records, a stand-in
for Claude's server on this Mac that keeps a session's level and change id as the real one does, and processes that
only sleep, with the command lines of the copies of a session. The model check is a stand-in. Each step goes through
the hook itself, as Claude Code runs it. Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/hand-pick-test.py"""
import http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.environ.get('HAND_PICK_HOOK') or os.path.normpath(os.path.join(HERE, '../Resources/hooks/effort-hook.py'))
T = tempfile.mkdtemp(prefix='hand-pick-test-')
HOME, KIT, LOG = (os.path.join(T, x) for x in ('home', 'kit', 'log'))
os.makedirs(KIT)
os.makedirs(os.path.join(HOME, '.claude'))
SID = 'cse_01TESTpress'
TP = os.path.join(T, 'press.jsonl')
KIT_ID = '11111111-aaaa-4bbb-8ccc-000000000001'  # the Kit's own last change
SERVER = {'up': True, 'level': 'medium', 'id': KIT_ID, 'sent': []}


class Api(http.server.BaseHTTPRequestHandler):
    def answer(self, code, d):
        raw = json.dumps(d).encode()
        self.send_response(code)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not SERVER['up']:
            return self.answer(503, {})
        meta = {k: v for k, v in (('effort_level', SERVER['level']), ('effort_request_id', SERVER['id'])) if v}
        self.answer(200, {'title': 'Press job', 'status': 'active', 'external_metadata': meta})

    def do_POST(self):
        p = json.loads(self.rfile.read(int(self.headers['Content-Length'])))['events'][0]['payload']
        SERVER.update(level=p['request']['settings']['effortLevel'], id=p['request_id'])
        SERVER['sent'].append(SERVER['level'])
        self.answer(200, {})

    def log_message(self, *a):
        pass


api = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Api)
threading.Thread(target=api.serve_forever, daemon=True).start()
for k in [k for k in os.environ if k.startswith(('CLAUDE', 'STTARK_', 'EFFORT_JUDGE'))]:
    del os.environ[k]
os.environ.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, CLAUDE_CODE_BRIDGE_SESSION_ID=SID,
                  STTARK_SESSIONS_API='http://127.0.0.1:%d' % api.server_address[1])
spec = importlib.util.spec_from_file_location('eh', HOOK)
eh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eh)
PICK, JUDGED = ['medium'], []
eh.judge = lambda ask, system=None: (JUDGED.append(ask) or (PICK[0], PICK[0] + ' - a test answer'))
eh.title_later = lambda sid, x: None
nap = time.sleep
eh.time.sleep = lambda s: None  # the wait after a send
failed, procs = [], []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else '  -- %s' % (detail,)))
    if not ok:
        failed.append(name)


def rec():
    return eh.peek()['sessions'][SID]


def edit(**kv):
    with eh.state() as s:
        s['sessions'].setdefault(SID, {}).update(kv)


def log_lines():
    try:
        with open(LOG) as f:
            return [l[20:].rstrip('\n') for l in f]
    except OSError:
        return []


def copy(*args):
    """A process with the command line of a copy of the session; the hook runs in it from here on."""
    for p in procs:
        p.kill()
        p.wait()
    procs[:] = [subprocess.Popen(['claude', '-c', 'import time; time.sleep(300)'] + list(args), executable=sys.executable)]
    for _ in range(100):  # until ps shows its own command line, not the one of this test from before its exec
        os.environ['CLAUDE_PID'] = str(procs[0].pid)
        if args[0] in subprocess.run(['ps', '-ww', '-o', 'args=', '-p', str(procs[0].pid)], capture_output=True, text=True).stdout:
            break
        nap(0.05)


def server_copy(level='medium'):
    copy('--sdk-url', 'https://api.anthropic.com/v1/code/sessions/' + SID, '--effort', level)


def terminal(level='medium'):
    copy('--remote-control', '--effort', level)


def line(d):
    with open(TP, 'a') as f:
        f.write(json.dumps(d) + '\n')


def says(text, at=None, system=False):
    """Claude Code's answer to a command that the person typed, as it writes it in the session's record."""
    d = {'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(at or time.time() + 1))}
    text = '<local-command-stdout>%s</local-command-stdout>' % text
    line(dict(d, type='system', subtype='local_command', content=text) if system
         else dict(d, type='user', message={'role': 'user', 'content': text}))


def step(level):
    """One finished step of the session at `level`, through the hook as Claude Code runs it."""
    subprocess.run([sys.executable, HOOK], input=json.dumps({
        'hook_event_name': 'PostToolUse', 'tool_name': 'Bash', 'session_id': 'press', 'transcript_path': TP,
        'effort': {'level': level}}), text=True, check=True, timeout=60)


def prompt(text='Check the plate count'):
    eh.on_prompt({'prompt': text, 'transcript_path': TP}, SID)


def fresh(level='medium', sent=True, server=True):
    """The session on Auto at `level`, which the Kit sent long ago, in the process that copy() started last."""
    SERVER.update(up=True, level=level if server else '', id=KIT_ID if server else '', sent=[])
    JUDGED.clear()
    open(TP, 'w').close()
    open(LOG, 'w').close()
    proc = eh.session_process()[0]
    with open(eh.STATE, 'w') as f:
        json.dump({'sessions': {SID: dict({'level': level, 'proc': proc, 'transcript': TP, 'title_at': time.time() + 9999,
                                           'sent_at': 0}, **(dict(sent=level) if sent else {}),
                                          **(dict(ids=[KIT_ID], sent_id=KIT_ID, seen_id=KIT_ID) if server else {}))}}, f)


def auto():
    return not rec().get('manual') and not any(l.startswith('manual') for l in log_lines())


try:
    # --- the order that set a session to Manual with no pick ------------------------------------------------------
    def to_the_server_copy():
        server_copy()
        fresh('medium')
        terminal('high')  # the Kit's own copy, at the level the Kit selected for the prompt it types in
        with eh.state() as s:
            s['keep'] = {'alone': {SID: {'transcript': TP}}}
            s['typed'] = {SID: [{'id': 'a1', 'needle': 'New messages came in', 'at': time.time(), 'level': 'high', 'reason': 'r'}]}
        prompt('New messages came in')
        SERVER['level'] = 'high'  # this copy writes its level in the session's record there, with no change id
        with eh.state() as s:
            s['keep'], s['typed'] = {}, {}  # it answered, and the server runs the session again
        server_copy('medium')

    to_the_server_copy()
    check("the Kit's own copy opens at high: no model call and no change",
          not JUDGED and not SERVER['sent'] and rec()['level'] == 'high' and auto(), log_lines())
    prompt()
    check("the server's copy, started with --effort medium, runs at the level in the server's record: it starts from "
          'there, and the level picked for the prompt goes out', 'reopen %s at high; starting from there' % SID in log_lines()
          and SERVER['sent'] == ['medium'] and rec()['sent'] == 'medium', log_lines())
    step('high')
    check('a step still at high just after that: nothing', auto() and SERVER['sent'] == ['medium'], log_lines())
    edit(sent_at=0)
    step('medium')
    check('... then at medium: on Auto, one change in all', auto() and SERVER['sent'] == ['medium'], log_lines())

    to_the_server_copy()
    SERVER['up'] = False
    prompt()
    check('the server can not be read at the prompt: the level is the one of --effort', rec()['level'] == 'medium'
          and rec()['sent'] == 'medium', log_lines())
    step('high')
    check('a step at high while the server can not be read: nothing is decided', auto() and not SERVER['sent'], log_lines())
    SERVER['up'] = True
    step('high')
    want = 'change %s high->medium - nobody set high by hand, so it is back at the level the Kit selected' % SID
    check('... and once it can: still on Auto, the level the Kit selected goes out, and the log says so',
          auto() and SERVER['sent'] == ['medium'] and log_lines()[-1:] == [want] and rec()['level'] == 'medium', log_lines())
    edit(sent_at=0)
    step('high')
    step('high')
    check('a level that stays: no second change', auto() and SERVER['sent'] == ['medium'], (SERVER['sent'], log_lines()))
    step('medium')
    step('high')
    check('it was right in between: a new difference is put right again', auto() and SERVER['sent'] == ['medium'] * 2,
          (SERVER['sent'], log_lines()))

    # --- a pick in the Claude app ---------------------------------------------------------------------------------
    server_copy()
    for name, look in (('a step', lambda: step('xhigh')), ('a prompt', prompt),
                       ('the minute check', lambda: eh.by_hand(SID, 'seen on the server', eh.live(SID)))):
        fresh()
        SERVER.update(level='xhigh', id='apply-flag-settings-1-abc')
        look()
        check('a pick in the Claude app, seen at %s: Manual at that level, no change sent' % name,
              rec().get('manual') is True and rec()['level'] == 'xhigh' and not SERVER['sent'] and not JUDGED
              and log_lines()[-1].startswith('manual %s set to xhigh by hand, in the Claude app; leaving' % SID), log_lines())
    fresh()
    SERVER.update(level='xhigh', id='apply-flag-settings-1-abc')
    server_copy()  # picked while the session was stopped
    prompt()
    check('a pick in the Claude app before the session reopens: Manual', rec().get('manual') is True
          and rec()['level'] == 'xhigh' and not SERVER['sent'], log_lines())
    fresh()
    SERVER.update(level='xhigh', id='apply-flag-settings-1-abc', up=False)
    step('xhigh')
    SERVER['up'] = True
    step('xhigh')
    check('a pick while the server can not be read: Manual once it can, and nothing sent in between',
          rec().get('manual') is True and not SERVER['sent'], log_lines())

    # --- the person's own /effort ---------------------------------------------------------------------------------
    HIGH = 'Set effort level to high (saved as your default for new sessions): Comprehensive implementation'
    terminal()
    for name, text, system in (('/effort', HIGH, False), ("/effort in the server's copy", HIGH, True),
                               ('the picker of /model', 'Set model to `Opus` and saved as your default for new sessions with `high` effort', False)):
        for where, look in (('a step', lambda: step('high')), ('a prompt', prompt)):
            fresh(server=False)
            says(text, system=system)
            look()
            check('%s in a session with no record on the server, seen at %s: Manual' % (name, where),
                  rec().get('manual') is True and rec()['level'] == 'high' and not SERVER['sent'] and not JUDGED
                  and 'by hand, with /effort;' in log_lines()[-1], log_lines())
    fresh()
    says(HIGH)
    step('high')
    check('/effort in a session with a record on the server: Manual', rec().get('manual') is True and not SERVER['sent'], log_lines())
    edit(manual=False, level='medium', sent='medium')
    step('high')
    check('Auto again after that: the same /effort does not count a second time', not rec().get('manual')
          and SERVER['sent'] == ['medium'], log_lines())

    fresh()
    line({'type': 'user', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() + 1)), 'message': {
        'role': 'user', 'content': [{'type': 'tool_result', 'content': '<local-command-stdout>' + HIGH}]}})
    says('Effort level set to auto')
    says('Set model to `claude-opus-5-6`')
    says(HIGH, at=time.time() - 7200)
    step('high')
    check("not a pick: a tool's answer that quotes /effort, /effort auto, /model with no effort, an /effort from before "
          'the process started', auto() and SERVER['sent'] == ['medium'], log_lines())

    # --- hands off ------------------------------------------------------------------------------------------------
    server_copy()
    fresh()
    with eh.state() as s:
        s['paused'] = True
    step('high')
    check('Auto effort off: a level that differs changes nothing', auto() and not SERVER['sent'] and rec()['level'] == 'high')
    fresh()
    edit(manual=True)
    step('high')
    check('on Manual: a level that differs changes nothing', rec()['manual'] is True and not SERVER['sent'] and rec()['level'] == 'high')
finally:
    for p in procs:
        p.kill()
    api.shutdown()
    shutil.rmtree(T, ignore_errors=True)
print('%d failed' % len(failed) if failed else 'all passed')
sys.exit(1 if failed else 0)
