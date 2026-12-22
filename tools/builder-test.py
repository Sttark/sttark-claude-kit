#!/usr/bin/python3
"""Tests claude-builder and claude-send (Resources/hooks/builder.py) on copies: a temp state folder and log, a temp home
(HOME, so ~/.local/bin and ~/.claude are test folders), and a stand-in for the sessions API (STTARK_SESSIONS_API: a
small HTTP server in this process that records each request, makes sessions, holds the messages it is told to, and
archives). A stand-in `claude` (a small C program that only waits) runs as this Mac's Remote Control server
(`claude rc`, in a test server folder), and the stand-in API starts it as the server's child for a session at its
first message (--print --sdk-url .../sessions/<cse>), as the real server does. A builder from before builders ran on
the server runs as a Kit copy in a real screen with a test id, quit at the end. A stand-in `gh` (STTARK_GH) gives the
open pull requests for claude-builder --status and the lead's prompt hook, which read the builders' events from the
stand-in API. The real server, the real API, gh, the Keychain and the person's own processes and screens are never
used. No model is called. Prints each case and the status texts; exits 1 if any fails.
Run: /usr/bin/python3 tools/builder-test.py"""
import contextlib, http.server, importlib.util, io, json, os, re, resource, signal, subprocess, sys, tempfile, threading, \
    time, types, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
T = os.path.realpath(tempfile.mkdtemp(prefix='builder-test-'))
HOME = os.path.join(T, 'home')
KIT, LOG = os.path.join(T, 'kit'), os.path.join(T, 'log')
CDIR = os.path.join(HOME, '.claude')
SRV = os.path.join(T, 'src')  # the folder the stand-in server runs in, where it starts each session
REPO, OTHER = os.path.join(SRV, 'press-board'), os.path.join(SRV, 'other-repo')
OUTSIDE = os.path.realpath(tempfile.mkdtemp(prefix='builder-test-outside-'))
FAKE = os.path.join(T, 'bin', 'claude')
for d in (KIT, os.path.join(CDIR, 'projects'), os.path.join(CDIR, 'sessions'), REPO, OTHER, os.path.dirname(FAKE)):
    os.makedirs(d)
for r in (REPO, OTHER):
    subprocess.run(['git', 'init', '-q', r], check=True)
with open(os.path.join(T, 'claude.c'), 'w') as f:
    f.write('#include <unistd.h>\nint main(void) { for (;;) pause(); }\n')
if subprocess.run(['/usr/bin/cc', '-o', FAKE, os.path.join(T, 'claude.c')], capture_output=True).returncode:
    print('skip  the stand-in claude could not be built (no C compiler)')
    sys.exit(0)

# --- the stand-in sessions API ----------------------------------------------------------------------------------------
REQS, EVENTS, CHILD, ARCHIVED = [], {}, {}, set()
HOLD = {}  # cse -> cause: the stand-in holds each message to it, as Claude Code does with a peer_message_hold
SAY_FAIL, ARCHIVE_FAIL = set(), set()
NO_CHILD = set()  # titles whose session the stand-in server never starts
TITLES = {}  # cse -> the title each session was made with
NOW_TITLES = {}  # cse -> each session's title in the Claude app now: made with, or renamed to (PATCH /v1/sessions/<id>)


def child_for(cse):
    CHILD[cse] = subprocess.Popen([FAKE, '--print', '--sdk-url', BASE + '/v1/code/sessions/' + cse, '--session-id', cse])


class Api(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, code, d):
        raw = json.dumps(d).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(n) or b'null') if n else None

    def do_POST(self):
        body = self.body()
        REQS.append({'method': 'POST', 'path': self.path, 'body': body, 'headers': dict(self.headers)})
        if self.path == '/v1/sessions':
            if 'Refused' in body.get('title', ''):
                return self.answer(403, {'error': {'type': 'permission_error', 'message': 'not allowed'}})
            x = 'session_01Test' + uuid.uuid4().hex[:16]
            TITLES['cse_' + x[8:]] = NOW_TITLES['cse_' + x[8:]] = body['title']
            return self.answer(200, {'id': x, 'status': 'pending', 'environment_kind': 'bridge', 'title': body['title']})
        m = re.fullmatch(r'/v1/code/sessions/(cse_\w+)/(events|archive)', self.path)
        if not m:
            return self.answer(404, {'error': {'message': 'no such path'}})
        cse, what = m.groups()
        if what == 'archive':
            if cse in ARCHIVE_FAIL:
                return self.answer(500, {'error': {'type': 'api_error', 'message': 'try again'}})
            code = 409 if cse in ARCHIVED else 200
            ARCHIVED.add(cse)
            p = CHILD.pop(cse, None)
            if p:
                p.kill()
                p.wait()
            return self.answer(code, {})
        if cse in SAY_FAIL:
            return self.answer(500, {'error': {'type': 'api_error', 'message': 'overloaded'}})
        ev = EVENTS.setdefault(cse, [])
        for e_ in body['events']:
            ev.insert(0, {'created_at': time.time(), 'payload': e_['payload']})
            if cse in HOLD:
                ev.insert(0, {'created_at': time.time(), 'payload': {
                    'type': 'system', 'subtype': 'peer_message_hold', 'state': 'held', 'cause': HOLD[cse],
                    'message_uuid': e_['payload']['uuid']}})
        if cse in TITLES and cse not in CHILD and cse not in HOLD and TITLES[cse] not in NO_CHILD:
            child_for(cse)
        return self.answer(200, {'results': [{'event_id': uuid.uuid4().hex, 'sequence_num': len(ev)}]})

    def do_PATCH(self):  # a rename, as set-session-effort.py rename() sends it
        body = self.body()
        REQS.append({'method': 'PATCH', 'path': self.path, 'body': body, 'headers': dict(self.headers)})
        m = re.fullmatch(r'/v1/sessions/session_(\w+)', self.path)
        if not m:
            return self.answer(404, {'error': {'message': 'no such path'}})
        NOW_TITLES['cse_' + m.group(1)] = body['title']
        return self.answer(200, {})

    def do_GET(self):
        REQS.append({'method': 'GET', 'path': self.path, 'headers': dict(self.headers)})
        m = re.fullmatch(r'/v1/code/sessions/(cse_\w+)', self.path)
        if m:  # the session, as set-session-effort.py session() reads it (fetch_title())
            cse = m.group(1)
            return self.answer(200, {'id': cse, 'title': NOW_TITLES.get(cse, ''), 'session_url': BASE + '/s/' + cse,
                                     'status': 'archived' if cse in ARCHIVED else 'active'})
        m = re.fullmatch(r'/v1/code/sessions/(cse_\w+)/events\?limit=(\d+)', self.path)
        if not m:
            return self.answer(404, {'error': {'message': 'no such path'}})
        return self.answer(200, {'data': EVENTS.get(m.group(1), [])[:int(m.group(2))]})


GH = os.path.join(T, 'bin', 'gh')  # a stand-in for gh: the open pull requests of this Mac's GitHub user
with open(GH, 'w') as f:
    f.write('#!/bin/sh\necho \'[{"number": 12, "title": "Roll count on the press 2 board", "headRefName": '
            '"claude/roll-count"}, {"number": 13, "title": "Supplier quote form", "headRefName": "fix/quote-form"}]\'\n')
os.chmod(GH, 0o755)

httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Api)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % httpd.server_address[1]

for k in ('CLAUDE_PID', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_BRIDGE_SESSION_ID'):
    os.environ.pop(k, None)
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_CLAUDE_DIR=CDIR, STTARK_SESSIONS_API=BASE,
                  STTARK_BUILDER_WAIT='10', STTARK_NOTIFY_DRY='1', STTARK_GH=GH, HOME=HOME)


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HOOKS, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


b = load('builder', 'builder.py')
eh = b.e
b.POLL = 0.3
b.SEND_WAIT = 1


def no_api(*a, **k):
    raise AssertionError('the test called the Claude API')


eh.api = no_api
started = []
eh.start_screen = lambda *a, **k: started.append(a)  # a builder is never a Kit copy now
told = []
eh.tell = lambda subject, body, title, cse: told.append((subject, body, title, cse))
server = subprocess.Popen([FAKE, 'rc', '--spawn', 'same-dir'], cwd=SRV)  # this Mac's server, in the test
real_server_pid = b.server_pid
b.server_pid = lambda rows=None: real_server_pid([r for r in (rows if rows is not None else eh.ps_rows())
                                                  if r[2].startswith(FAKE)])  # never the person's own server
ENV = 'env_01TestServer'
failed, screens = [], []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


def log_text():
    try:
        return open(LOG).read()
    except OSError:
        return ''


def state():
    return json.load(open(os.path.join(KIT, 'state.json')))


def out_of(fn, *a):
    o, er = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(er):
        code = fn(*a)
    return code, o.getvalue(), er.getvalue()


def posts(path_end):
    return [r for r in REQS if r['method'] == 'POST' and r['path'].endswith(path_end)]


def kit_screens():
    out = subprocess.run(['/usr/bin/screen', '-ls'], capture_output=True, text=True).stdout
    return set(re.findall(r'\d+\.(kit-\w+)', out))


# a lead session and a target session that this Mac knows (the app's list in the state file)
LEAD_SID, LEAD = '11111111-2222-4333-8444-555555555555', 'cse_01LeadPressBoardAbc'
TGT_SID, TGT = 'abcdef12-3456-4789-8abc-def012345678', 'cse_01TargetJobBoardXyz'
TWIN_SID, TWIN = 'abcdef99-0000-4000-8000-000000000000', 'cse_01TwinSessionQrs'
sessions = {}
for sid, cse, title in ((LEAD_SID, LEAD, 'Press 2 job board'), (TGT_SID, TGT, 'Die line check'),
                        (TWIN_SID, TWIN, 'Supplier quote')):
    NOW_TITLES[cse] = title
    proj = os.path.join(CDIR, 'projects', '-test-' + sid[:4])
    os.makedirs(proj, exist_ok=True)
    tp = os.path.join(proj, sid + '.jsonl')
    with open(tp, 'w') as f:
        f.write(json.dumps({'type': 'user', 'cwd': REPO, 'message': {'role': 'user', 'content': 'hello'}}) + '\n')
    sessions[cse] = {'title': title, 'transcript': tp}
with open(os.path.join(KIT, 'state.json'), 'w') as f:
    json.dump({'sessions': sessions, 'keep': {'envs': [ENV], 'woke': {}, 'alone': {}}}, f)

try:
    # --- claude-builder: the start ----------------------------------------------------------------------------------
    os.environ.update(CLAUDE_CODE_SESSION_ID=LEAD_SID, CLAUDE_CODE_BRIDGE_SESSION_ID='session_' + LEAD[4:])
    spec = os.path.join(T, 'spec.md')
    with open(spec, 'w') as f:
        f.write('Add the roll count to the press 2 board. Done when the page shows it.\n')
    code, out, err = out_of(b.builder_main, [REPO, spec, '--work', 'Roll count'])
    title = 'Press 2 job board · Roll count'
    made = posts('/v1/sessions')
    c = made[-1] if made else {'body': {}, 'headers': {}}
    check('the builder starts with exit 0', code == 0, out + err)
    check('it makes the session through the API: the title "<lead title> · <work>" (--work), this Mac\'s server env, '
          'the app\'s body',
          len(made) == 1 and c['body'] == {'title': title, 'events': [], 'environment_id': ENV,
                                           'session_context': {'sources': []}, 'tags': []}, c['body'])
    h = {k.lower(): v for k, v in c['headers'].items()}
    check('with the sessions headers and anthropic-client-feature: ccr', h.get('anthropic-client-feature') == 'ccr'
          and h.get('anthropic-beta') == 'ccr-byoc-2025-07-29' and h.get('anthropic-version') == '2023-06-01'
          and h.get('authorization') == 'Bearer test', h)
    link = next((k for k, x in TITLES.items() if x == title), '')
    said = posts('/v1/code/sessions/%s/events' % link)
    p = (said[-1]['body']['events'][0]['payload'] if said else {})
    check('it posts the first prompt as a user message to that session', len(said) == 1 and p.get('type') == 'user'
          and p.get('session_id') == link and p.get('parent_tool_use_id') is None
          and p.get('message', {}).get('role') == 'user' and bool(p.get('uuid')), p)
    first = p.get('message', {}).get('content', '')
    lines = first.split('\n')
    check('its first line: work in the repo folder, cd there first, read CLAUDE.md and AGENTS.md, as the server starts '
          'in its own folder', lines[0] == f'[Sttark Claude Kit] Work in {REPO}. This session starts in {SRV}, so run '
          f'cd {REPO} first, and read the CLAUDE.md and AGENTS.md there: they do not load by themselves here.', lines[0])
    check('then: the builder, the skill, the lead id and title, claude-send, then the spec',
          lines[1].startswith('[Sttark Claude Kit] You are the builder. Load the sttark-lead-and-builder skill. Your lead '
                              f'is the session "Press 2 job board" ({LEAD}); report to it with claude-send {LEAD} '
                              '"<message>".') and first.rstrip().endswith('Done when the page shows it.'), first)
    check('it prints the id, the title and the link', f'session: {link}' in out and title in out
          and 'https://claude.ai/code/session_' + link[4:] in out, out)
    more = 'Can another part start now? Start a builder for each part that waits for nothing and shares no files with ' \
           'a part that runs.'
    check('its last line, in the lead\'s own session: can another part start now?', out.splitlines()[-1:] == [more], out)
    check('it waits for the server\'s Claude Code for it (--sdk-url .../sessions/<cse>)', b.child(link) != [], link)
    s = state()
    check('no Kit copy: no kit- screen started and no keep.alone entry', not started
          and not (s.get('keep') or {}).get('alone'), (started, s.get('keep')))
    bd = (s.get('builders') or {}).get(link) or {}
    check('the state remembers it: cse, title, folder, repo, lead, kind server, the start and the work',
          bd.get('cse') == link and bd.get('title') == title and bd.get('folder') == REPO and bd.get('repo') == REPO
          and bd.get('lead') == LEAD and bd.get('lead_title') == 'Press 2 job board' and bd.get('kind') == 'server'
          and bd.get('at') and bd.get('start') == 'Press 2 job board · ' and bd.get('work') == 'Roll count'
          and bd.get('auto') is False, bd)
    check('its title is in the session record, so claude-send finds it by name',
          ((s['sessions'].get(link)) or {}).get('title') == title)
    lt = log_text()
    check('logged: builder start and builder up', f'builder start  {link} "{title}" on the server ({ENV})' in lt
          and f'builder up     {link} "{title}" runs on the server' in lt, lt[-600:])

    # --title, --lead, --model, and no lead
    code, out, err = out_of(b.builder_main, [OTHER, 'Fix the quote page.', '--title', 'Quote page fix', '--lead', TWIN,
                                            '--model', 'sonnet'])
    qlink = next((k for k, x in TITLES.items() if x == 'Quote page fix'), '')
    qfirst = posts('/v1/code/sessions/%s/events' % qlink)[-1]['body']['events'][0]['payload']['message']['content'] \
        if qlink else ''
    check('a start for another lead (--lead) does not end with that line', code == 0 and 'another part' not in out, out)
    check('--title and --lead go in', code == 0 and f'"Supplier quote" ({TWIN})' in qfirst, (code, err, qfirst[:200]))
    check('--model is not used, and says so; it is not in the spec', 'model is not used' in err and 'sonnet' not in qfirst
          and posts('/v1/sessions')[-1]['body'] == {'title': 'Quote page fix', 'events': [], 'environment_id': ENV,
                                                    'session_context': {'sources': []}, 'tags': []}, (err, qfirst))
    long_lead = {'title': 'Reprint the 4 by 6 shipping labels for the press 3 job and check the die line'}
    t = b.default_title(long_lead, REPO, 'Roll count')
    check('a long lead title is cut, so the work always shows',
          t.endswith('… · Roll count') and len(t) <= b.LEAD_CHARS + len(' · Roll count')
          and t.startswith('Reprint the 4 by 6 shipping labels'), t)
    check('no lead, or a lead with no title: "<project> · <work>"',
          b.default_title({}, REPO, 'Roll count') == 'press-board · Roll count'
          and b.default_title({'cse': LEAD, 'title': ''}, REPO, 'Roll count') == 'press-board · Roll count')
    check('no --work: "<lead title> · new build" until the name hook names it',
          b.default_title({'title': 'Press 2 job board'}, REPO) == 'Press 2 job board · new build',
          b.default_title({'title': 'Press 2 job board'}, REPO))
    import io, importlib.util as ilu
    nspec = ilu.spec_from_file_location('name_hook_t', os.path.join(HOOKS, 'name-hook.py'))
    nh = ilu.module_from_spec(nspec)
    nspec.loader.exec_module(nh)
    named = []
    nh.name_it = lambda data, sid: named.append(sid)
    bcse = next(iter(TITLES))
    for sid in (bcse, 'cse_' + 'N' * 24):
        nh.effort.session_id = lambda tp=None, sid=sid: sid
        nh.effort.limit_for = lambda *a: None
        old_stdin = sys.stdin
        sys.stdin = io.StringIO(json.dumps({'session_id': 'x', 'transcript_path': '', 'prompt': 'hi'}))
        try:
            nh.main()
        finally:
            sys.stdin = old_stdin
    check('"Name sessions automatically" leaves alone a builder whose lead named its work (--work), and names another '
          'session', named == ['cse_' + 'N' * 24], (named, bcse))
    # A server session's first prompt: the transcript has no bridge-session line yet, so session_id() names nothing,
    # and the hook gets only the local conversation id. Claude Code's own record of the process gives the cse: its
    # bridgeSessionId, or the --session-id that the process runs with.
    os.makedirs(os.path.join(CDIR, 'sessions'), exist_ok=True)
    holder = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', '--session-id', bcse])
    named.clear()
    try:
        for local, rec in (('11111111-0000-5000-8000-000000000001',
                            {'bridgeSessionId': 'session_' + bcse[4:]}),
                           ('11111111-0000-5000-8000-000000000002', {'pid': holder.pid}),
                           ('11111111-0000-5000-8000-000000000003', {'bridgeSessionId': 'session_' + 'N' * 24})):
            with open(os.path.join(CDIR, 'sessions', '%s.json' % local[-1]), 'w') as f:
                json.dump(dict(rec, sessionId=local), f)
            nh.effort.session_id = lambda tp=None: None
            old_stdin = sys.stdin
            sys.stdin = io.StringIO(json.dumps({'session_id': local, 'transcript_path': '', 'prompt': 'hi'}))
            try:
                nh.main()
            finally:
                sys.stdin = old_stdin
    finally:
        holder.kill()
    check('on a builder\'s first prompt (only its local conversation id is known), the name hook still knows it, by '
          'its bridgeSessionId or by its process\'s --session-id; another session still gets a name',
          named == ['cse_' + 'N' * 24], named)
    lead_env = {k: os.environ.pop(k) for k in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_BRIDGE_SESSION_ID')}
    code, out, err = out_of(b.builder_main, [OTHER, 'Count the rolls on press 1.'])
    os.environ.update(lead_env)
    check('started with no lead session: "<project> · new build", told to report to the person', code == 0
          and posts('/v1/sessions')[-1]['body']['title'] == 'other-repo · new build'
          and 'You have no lead session' in posts('/events')[-1]['body']['events'][0]['payload']['message']['content'],
          (code, err))
    check('... and no line about another part', 'another part' not in out, out)

    # a repo outside the server's folder that a symlink in it reaches: the builder works through the link
    linked = os.path.join(OUTSIDE, 'projects', 'hvac')
    os.makedirs(linked)
    subprocess.run(['git', 'init', '-q', linked], check=True)
    os.symlink(os.path.join(OUTSIDE, 'projects'), os.path.join(SRV, 'projects'))
    for given in (linked, os.path.join(SRV, 'projects', 'hvac')):
        code, out, err = out_of(b.builder_main, [given, 'Add a heartbeat to the press 2 board.', '--work', 'Heartbeat'])
        first = posts('/events')[-1]['body']['events'][0]['payload']['message']['content'] if code == 0 else ''
        check(f'a repo outside the server\'s folder that a symlink in it reaches ({given}): the builder starts and '
              'works through the link', code == 0 and 'Work in %s.' % os.path.join(SRV, 'projects', 'hvac') in first,
              (code, err, first[:200]))
    os.remove(os.path.join(SRV, 'projects'))
    with eh.state() as st:  # these two builders are not part of the tests below
        for k in [k for k, v in st['builders'].items() if v.get('folder') == os.path.join(SRV, 'projects', 'hvac')]:
            st['builders'].pop(k)

    # refusals, before any request
    n = len(REQS)
    code, out, err = out_of(b.builder_main, [OUTSIDE, 'x'])
    check('a folder outside the server\'s folder with no symlink to it: the refusal gives the ln -s that fixes it',
          code == 1 and 'ln -s %s %s' % (OUTSIDE, os.path.join(SRV, os.path.basename(OUTSIDE))) in err, err)
    for args, words, name in (([OUTSIDE, 'x'], 'is not in it', 'a folder outside the server\'s folder'),
                              ([HOME, 'x'], 'home folder', 'the home folder'),
                              ([os.path.join(T, 'nope'), 'x'], 'no folder', 'a folder that is not there'),
                              ([REPO, '   '], 'empty', 'an empty spec'),
                              ([REPO, 'x', '--lead', 'cse_01NoSuchLeadSession123'], 'no session', 'an unknown --lead')):
        code, out, err = out_of(b.builder_main, args)
        check(f'{name} is refused, with exit 1 and why', code == 1 and words in err
              and 'Do the work in this session' in err, err)
    check('a refusal makes no request', len(REQS) == n, REQS[n:])

    # no server, no env, the API refuses, a held first prompt, no Claude Code in time
    b.server_pid = lambda rows=None: 0
    code, out, err = out_of(b.builder_main, [REPO, 'x'])
    check('no server runs: exit 1, says so, no request', code == 1 and 'no Remote Control server' in err
          and len(REQS) == n, err)
    b.server_pid = lambda rows=None: real_server_pid([r for r in (rows if rows is not None else eh.ps_rows())
                                                      if r[2].startswith(FAKE)])
    with eh.state() as st:
        st['keep']['envs'] = []
    code, out, err = out_of(b.builder_main, [REPO, 'x'])
    check('no env learned yet: exit 1, says so', code == 1 and 'not learned' in err and len(REQS) == n, err)
    with eh.state() as st:
        st['keep']['envs'] = ['env_01OldServer', ENV]
    real_chats, real_ps = eh.open_chats, eh.processes
    eh.open_chats = lambda pages=3: [
        {'id': 'cse_01OldChat', 'environment_id': 'env_01OldServer', 'environment_kind': 'bridge',
         'last_event_at': '2026-12-09T10:00:00Z'},
        {'id': link, 'environment_id': ENV, 'environment_kind': 'bridge', 'last_event_at': '2026-12-01T10:00:00Z'}]
    eh.processes = lambda: '%s rc --spawn same-dir\n%s --print --sdk-url %s/v1/code/sessions/%s --session-id %s\n' % (
        FAKE, FAKE, BASE, link, link)
    check('two envs: the one whose server runs a session now', b.server()[0] == ENV, b.server())
    eh.open_chats, eh.processes = real_chats, real_ps
    with eh.state() as st:
        st['keep']['envs'] = [ENV]
    code, out, err = out_of(b.builder_main, [REPO, 'x', '--title', 'Refused start'])
    check('the API refuses the session: exit 1, with its answer', code == 1 and 'Claude refused the session (HTTP 403'
          in err and 'not allowed' in err, err)
    real_create = b.api().create

    class HoldApi:  # the stand-in holds the first message of the next session, as Claude Code does
        def __getattr__(self, k):
            return getattr(eh.sse(), k)

        def create(self, env, title):
            code, cse, d = real_create(env, title)
            HOLD[cse] = 'no-mode-asserted'
            return code, cse, d
    b.api = lambda: HoldApi()
    code, out, err = out_of(b.builder_main, [REPO, 'x', '--title', 'Held start'])
    hlink = next((k for k, x in TITLES.items() if x == 'Held start'), '')
    check('Claude Code holds the first prompt: exit 1, with its reason, and the session is archived',
          code == 1 and "Claude Code's reason: no-mode-asserted" in err and hlink in ARCHIVED
          and hlink not in state().get('builders', {}), (err, hlink, ARCHIVED))
    b.api = lambda: eh.sse()
    NO_CHILD.add('Stuck start')
    b.START_WAIT = 2
    code, out, err = out_of(b.builder_main, [REPO, 'x', '--title', 'Stuck start'])
    slink = next((k for k, x in TITLES.items() if x == 'Stuck start'), '')
    check('no Claude Code in time: exit 1, says so, archives the session, remembers no builder',
          code == 1 and 'started no Claude Code' in err and slink in ARCHIVED and slink not in state().get('builders', {})
          and f'builder nostart {slink} "Stuck start"' in log_text(), (err, slink))
    b.START_WAIT = 10

    # --- claude-builder --list ---------------------------------------------------------------------------------------
    code, out, err = out_of(b.builder_main, ['--list'])
    check('--list prints each builder, with its id, title and "runs"', code == 0 and f'{link}  {title}  runs' in out
          and 'Quote page fix' in out and 'Held start' not in out and 'Stuck start' not in out, out)
    code, out, err = out_of(b.builder_main, ['--list', REPO])
    check('--list <folder> prints only that repository\'s builders', link in out and 'Quote page fix' not in out, out)
    os.makedirs(os.path.join(REPO, 'sub'))
    code, out, err = out_of(b.builder_main, ['--list', os.path.join(REPO, 'sub')])
    check('--list <a folder inside the repository> finds it too', link in out, out)
    with eh.state() as st:
        st['sessions'].setdefault(link, {})['app'] = {'archived': True}
    code, out, err = out_of(b.builder_main, ['--list', REPO])
    check('an archived builder is not listed', link not in out, out)
    with eh.state() as st:
        st['sessions'][link].pop('app')

    # --- claude-send ---------------------------------------------------------------------------------------------------
    me = {'sid': LEAD_SID, 'cse': LEAD, 'title': 'Press 2 job board'}
    line = f'[Sttark Claude Kit] A message from the session "Press 2 job board" ({LEAD}), not from the person. ' \
           f'Answer with claude-send {LEAD} "<message>".'
    for form in (TGT, 'session_' + TGT[4:], TGT_SID, TGT_SID[:8], 'die LINE check'):
        n = len(posts('/v1/code/sessions/%s/events' % TGT))
        try:
            res, cause, t = b.send(form, 'The spec is live.', me)
        except b.Bad as x:
            res, t = 'error: %s' % x, {}
        got = posts('/v1/code/sessions/%s/events' % TGT)
        check(f'claude-send {form}: posted to the target through the API', res == 'sent' and len(got) == n + 1, res)
    p = got[-1]['body']['events'][0]['payload']
    check('the message is a user message that starts with the sender line (title and id), then the text',
          p['type'] == 'user' and p['session_id'] == TGT and p['message']['content'].split('\n')[0] == line
          and p['message']['content'].split('\n\n', 1)[1].strip() == 'The spec is live.', p)
    check('claude-send reads the target\'s events for a hold', any(r['method'] == 'GET' and TGT in r['path']
                                                                  for r in REQS))
    code, out, err = out_of(b.send_main, [link, 'Next spec: the roll count on press 3 too.'])
    check('claude-send to the builder by its cse: exit 0, "Sent"', code == 0 and out.startswith('Sent:'), (out, err))
    for form, words in (('abcdef', 'matches 2 sessions'), ('cse_01NoSuchSessionHere999', 'no session'),
                        ('Not A Session', 'no session')):
        try:
            b.send(form, 'x', me)
            check(f'claude-send {form} is refused', False, 'it went')
        except b.Bad as x:
            check(f'claude-send {form} is refused: {words}', words in str(x), str(x))
    try:
        b.send(LEAD, 'x', me)
        check('a message to this session itself is refused', False, 'it went')
    except b.Bad as x:
        check('a message to this session itself is refused', 'this session' in str(x), str(x))
    msg = os.path.join(T, 'msg.md')
    with open(msg, 'w') as f:
        f.write('Blocked: CI fails on the lint step.\n')
    code, out, err = out_of(b.send_main, [TGT, msg])
    c = posts('/v1/code/sessions/%s/events' % TGT)[-1]['body']['events'][0]['payload']['message']['content']
    check('claude-send <session> <file>: the file\'s text, the sender from this session, exit 0',
          code == 0 and c.startswith(line) and 'CI fails on the lint step.' in c, (code, out, err))
    SAY_FAIL.add(TGT)
    code, out, err = out_of(b.send_main, [TGT, 'x'])
    check('the API refuses the message: exit 1, with its answer', code == 1 and 'HTTP 500' in err
          and 'overloaded' in err, err)
    SAY_FAIL.discard(TGT)
    HOLD[TWIN] = 'mode-mismatch'
    told.clear()
    code, out, err = out_of(b.send_main, [TWIN, 'Please send the die line.'])
    check('a held message: exit 1, Claude Code\'s reason to the caller in one line', code == 1
          and "Claude Code's reason: mode-mismatch" in err and len(err.strip().splitlines()) == 1, err)
    check('... and to the person, once, on that session (tell())', len(told) == 1 and told[0][3] == TWIN
          and 'mode-mismatch' in told[0][1], told)
    check('... and logged', f'builder held   {TWIN} "Supplier quote" Claude Code holds a message from Press 2 job '
          'board (mode-mismatch)' in log_text(), log_text()[-300:])
    sw = b.load('same-work').read()
    check('nothing goes in the same-work queue, and nothing is typed', not sw['queue']
          and not (state().get('typed') or {}), (sw['queue'], state().get('typed')))
    held_rec = [x for x in (state().get('held') or {}).values() if x.get('to') == TWIN]
    check('... and kept in `held` in the state file, for the sender\'s status', len(held_rec) == 1
          and held_rec[0]['from'] == LEAD and held_rec[0]['cause'] == 'mode-mismatch', state().get('held'))
    HOLD.pop(TWIN)

    # --- claude-builder --status, and the lead's prompt hook ---------------------------------------------------------
    now = time.time()

    def iso(t):  # the API's created_at
        return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t)) + '.482913Z'

    def ev(t, payload):
        return {'created_at': iso(t), 'payload': payload}

    def said(t, text):
        return ev(t, {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}})

    def bash(t, command):
        return ev(t, {'type': 'assistant', 'message': {'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': 'toolu_' + uuid.uuid4().hex[:8], 'name': 'Bash', 'input': {'command': command}}]}})

    def user(t, text, mid=None):
        return ev(t, {'type': 'user', 'uuid': mid or str(uuid.uuid4()), 'message': {'role': 'user', 'content': text}})

    def from_line(title, cse):
        return f'[Sttark Claude Kit] A message from the session "{title}" ({cse}), not from the person. ' \
               f'Answer with claude-send {cse} "<message>".'

    def cc_record(pid, status, since, sid):  # Claude Code's own record of the copy, as it writes it
        with open(os.path.join(CDIR, 'sessions', '%d.json' % pid), 'w') as f:
            json.dump({'pid': pid, 'sessionId': sid, 'status': status, 'statusUpdatedAt': int(since * 1000)}, f)

    def transcript(sid, lines):
        tp = os.path.join(CDIR, 'projects', '-test-src-press-board', sid + '.jsonl')
        os.makedirs(os.path.dirname(tp), exist_ok=True)
        with open(tp, 'w') as f:
            f.write(''.join(json.dumps(x) + '\n' for x in lines))
        return tp

    check('an event\'s time: the API\'s ISO time, or a number', abs(b.at_of({'created_at': iso(now)}) - int(now)) < 1
          and b.at_of({'created_at': 1700000000.5}) == 1700000000.5)
    for cmd, want, name in (
            (f'claude-send {LEAD} "Spec 4 is live." && echo sent', 'Spec 4 is live.', 'quoted, then && echo'),
            (f"claude-send {LEAD} \"$(cat <<'EOF'\nBlocked: CI fails.\nThe lint step.\nEOF\n)\"",
             'Blocked: CI fails.\nThe lint step.', 'a heredoc'),
            (f'claude-send {LEAD} {msg}', 'Blocked: CI fails on the lint step.', 'a file'),
            (f'cd {REPO} && claude-send "Press 2 job board" \'By its name.\'', 'By its name.', 'the lead by its name'),
            (f'claude-send {LEAD[:10]} "By a start of its id."', 'By a start of its id.', 'a start of the id')):
        got = b.sent_by(cmd, {'cse': LEAD, 'title': 'Press 2 job board'})
        check(f'a claude-send to the lead in a Bash call ({name}): its message', got == want, repr(got))
    check('a claude-send to another session is not a report to the lead',
          b.sent_by(f'claude-send {TGT} "x"', {'cse': LEAD, 'title': 'Press 2 job board'}) is None)

    # the builder in a turn, with agents: its own record says busy; its events and its conversation on this Mac
    BSID, QSID = str(uuid.uuid4()), str(uuid.uuid4())
    bpid, qpid = b.child(link)[0], b.child(qlink)[0]
    cc_record(bpid, 'busy', now - 1190, BSID)
    transcript(BSID, [{'type': 'assistant', 'message': {'role': 'assistant', 'content': [
        {'type': 'text', 'text': 'Opened https://github.com/example/press-board/pull/12'}]}}])
    EVENTS[link] = [
        said(now - 60, 'Opening the pull request for the roll count.'),
        bash(now - 600, f'claude-send {LEAD} "Spec 4 is live: the roll count shows on the press 2 board." && echo ok'),
        said(now - 700, 'Tests pass on the roll count.'),
        said(now - 900, 'Starting the roll count spec.'),
        said(now - 1000, 'An older line that is not in the status.'),
        user(now - 1200, from_line('Press 2 job board', LEAD) + '\n\nNext spec: the roll count on press 3 too.'),
        ev(now - 1300, {'type': 'result', 'subtype': 'success'}),
        said(now - 1400, 'Done with the last spec.')]
    WORK = {link: {'agents': [{'id': 'a1b2c3', 'what': 'Build the roll count column', 'start': now - 480}],
                   'commands': [{'id': 'b7x2', 'what': 'Run the board tests', 'start': now - 120}],
                   'monitors': [{'id': 'm4k9', 'what': 'CI on pull request 12', 'start': now - 300}]}}
    real_work = eh.copy_work
    eh.copy_work = lambda tp, cse='', which=None, rows=None, tasks=None: (
        WORK.get(cse, {'agents': [], 'commands': [], 'monitors': []}), {})
    code, out, err = out_of(b.builder_main, ['--status', link])
    print('\n    --- claude-builder --status, a builder in a turn with agents ---\n    '
          + out.rstrip().replace('\n', '\n    ') + '\n')
    lines = out.splitlines()
    check('--status <builder>: exit 0, the builder named first', code == 0 and lines
          and lines[0] == f'Builder "{title}" ({link}), in press-board:', (code, out, err))
    check('... in a turn, since its first message after its last turn ended (20 min)',
          f'- In a turn since {eh.hm(now - 1200)} (20 min ago).' in out, out)
    check('... the agents, background commands and Monitors at work, with their names and ages',
          'At work: 1 agent: "Build the roll count column" (8 min); 1 background command: "Run the board tests" '
          '(2 min); 1 Monitor: "CI on pull request 12" (5 min).' in out, out)
    check('... the last 3 things it said, with times, newest last',
          f'    {eh.hm(now - 900)}: Starting the roll count spec.\n    {eh.hm(now - 700)}: Tests pass on the roll count.'
          f'\n    {eh.hm(now - 60)}: Opening the pull request for the roll count.' in out
          and 'older line' not in out, out)
    check('... its last report to its lead, from its claude-send call',
          f'- Its last report to its lead, {eh.hm(now - 600)} (10 min ago): Spec 4 is live: the roll count shows on '
          'the press 2 board.' in out, out)
    check('... its open pull requests: only those its conversation names (gh)',
          '- Open pull requests: #12 "Roll count on the press 2 board".' in out and '#13' not in out, out)
    check('... no message waits', 'waits' not in out, out)

    # an idle builder: its last report came to the lead's own conversation; a message to it waits 2 min
    cc_record(qpid, 'idle', now - 175, QSID)
    transcript(QSID, [])
    with open(sessions[TWIN]['transcript'], 'a') as f:
        f.write(json.dumps({'type': 'user', 'timestamp': iso(now - 240), 'message': {'role': 'user', 'content':
                from_line('Quote page fix', qlink) + '\n\nThe quote page is live.'}}) + '\n')
    EVENTS[qlink] = [user(now - 120, from_line('Supplier quote', TWIN) + '\n\nAdd the freight line.'),
                     ev(now - 180, {'type': 'result', 'subtype': 'success'}),
                     said(now - 200, 'The quote page is live.')]
    code, out, err = out_of(b.builder_main, ['--status', 'Quote page fix'])
    print('    --- claude-builder --status, an idle builder with a message that waits ---\n    '
          + out.rstrip().replace('\n', '\n    ') + '\n')
    check('an idle builder: idle since its last turn ended, nothing at work',
          f'- Idle since {eh.hm(now - 180)} (3 min ago). No agent, background command or Monitor runs in it.' in out, out)
    check('... its last report, from the lead\'s own conversation', f'- Its last report to its lead, {eh.hm(now - 240)} '
          '(4 min ago): The quote page is live.' in out, out)
    check('... a message to it that waits, and why', f'- A message waits, since {eh.hm(now - 120)} (2 min ago): a '
          'message from "Supplier quote" to it has no answer: Claude Code started no turn for it.' in out, out)
    check('... no pull request of its own', '- Open pull requests: none.' in out, out)

    # messages that wait more than 5 minutes: one to the builder that Claude Code holds, one from it to its lead
    hmid, lmid = str(uuid.uuid4()), str(uuid.uuid4())
    EVENTS[link][5:5] = [ev(now - 410, {'type': 'system', 'subtype': 'peer_message_hold', 'state': 'held',
                                        'cause': 'mode-mismatch', 'message_uuid': hmid}),
                         user(now - 420, from_line('Press 2 job board', LEAD) + '\n\nAlso the die line.', hmid)]
    EVENTS[LEAD] = [ev(now - 380, {'type': 'system', 'subtype': 'peer_message_hold', 'state': 'held',
                                   'cause': 'no-mode-asserted', 'message_uuid': lmid})]
    with eh.state() as st:
        st['held'][lmid] = {'to': LEAD, 'to_title': 'Press 2 job board', 'from': link, 'from_title': title,
                            'cause': 'no-mode-asserted', 'at': now - 385}
    code, out, err = out_of(b.builder_main, ['--status'])  # this lead's builders
    print('    --- claude-builder --status, with messages that wait more than 5 min ---\n    '
          + out.rstrip().replace('\n', '\n    ') + '\n')
    lines = out.splitlines()
    check('--status with no builder: each builder of this lead, no other', code == 0 and link in out
          and qlink not in out and 'other-repo · new build' not in out, out)
    check('a message that waits more than 5 min goes first, with the reason: one to the builder that Claude Code holds',
          lines[1:2] == [f'- A message waits 6 min, more than 5 min: a message from "Press 2 job board" to it: Claude '
                         f'Code holds it (mode-mismatch); since {eh.hm(now - 410)}.'], lines[:3])
    check('... and one from the builder to its lead, still held in the lead\'s events',
          lines[2:3] == [f'- A message waits 6 min, more than 5 min: its message to "Press 2 job board": Claude Code '
                         f'holds it (no-mode-asserted); since {eh.hm(now - 380)}.'], lines[:3])

    # the lead's prompt hook
    lead_data = {'hook_event_name': 'UserPromptSubmit', 'session_id': LEAD_SID, 'prompt': 'What is the status?',
                 'transcript_path': sessions[LEAD]['transcript']}
    bridge = os.environ.pop('CLAUDE_CODE_BRIDGE_SESSION_ID')
    n = len(REQS)
    text = b.prompt_hook(lead_data)
    print('    --- the text the prompt hook adds in the lead ---\n    ' + text.replace('\n', '\n    ') + '\n')
    check('the hook adds the status of each builder the session leads', text.startswith(b.HOOK_HEAD)
          and f'Builder "{title}" ({link})' in text and qlink not in text, text)
    check('... short: a few lines for each builder, the long waits first', len(text.splitlines()) <= 9
          and text.splitlines()[2].startswith('- A message waits 6 min, more than 5 min') and 'It said: ' in text, text)
    check('... the long waits logged once', log_text().count(f'builder status {link}') == 2, log_text()[-600:])
    k = len(REQS)
    b.prompt_hook(lead_data)
    check('a prompt within 30 s gives it again with no request', len(REQS) == k and k > n, REQS[k:])
    b.prompt_hook(dict(lead_data, prompt=from_line(title, link) + '\n\nSpec 5 is live.'))
    check('... but a message from the builder reads it again at once',
          any(r['method'] == 'GET' and link in r['path'] for r in REQS[k:]), REQS[k:])
    check('... and the long waits are not logged again', log_text().count(f'builder status {link}') == 2)
    k = len(REQS)
    got = b.prompt_hook({'hook_event_name': 'UserPromptSubmit', 'session_id': TGT_SID, 'prompt': 'hi',
                         'transcript_path': sessions[TGT]['transcript']})
    check('the hook adds nothing in a session that leads no builder, and makes no request', got == ''
          and len(REQS) == k, got)
    got = b.prompt_hook({'hook_event_name': 'UserPromptSubmit', 'session_id': TWIN_SID, 'prompt': 'hi',
                         'transcript_path': sessions[TWIN]['transcript']})
    check('... and a lead gets its own builders only', f'({qlink})' in got and link not in got, got)
    os.remove(b.STATUS_FILE)
    eh.copy_work = real_work
    # its own work, in processor time: the clock also counts what else this computer does. Claude Code stops it at 10 s
    used = lambda: sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2])
    t0 = used()
    r = subprocess.run([os.path.join(HOOKS, 'builder.py'), '--prompt-hook'], input=json.dumps(lead_data),
                       capture_output=True, text=True, timeout=10)
    took = used() - t0
    hs = json.loads(r.stdout or '{}').get('hookSpecificOutput') or {}
    check('builder.py --prompt-hook as Claude Code runs it: the status as additionalContext, with under 2 s of work',
          r.returncode == 0 and hs.get('hookEventName') == 'UserPromptSubmit'
          and f'Builder "{title}"' in hs.get('additionalContext', '') and took < 2, (took, r.stdout[:300], r.stderr))
    r = subprocess.run([os.path.join(HOOKS, 'builder.py'), '--prompt-hook'], capture_output=True, text=True,
                       input=json.dumps({'session_id': TGT_SID, 'prompt': 'hi',
                                         'transcript_path': sessions[TGT]['transcript']}), timeout=20)
    check('... and nothing at all in another session', r.returncode == 0 and r.stdout == '', r.stdout)
    os.environ['CLAUDE_CODE_BRIDGE_SESSION_ID'] = bridge
    del EVENTS[link][5:7]  # no message waits for it now
    cc_record(bpid, 'idle', now, BSID)

    # --- claude-builder --done -------------------------------------------------------------------------------------
    def claude_record(pid, status, waiting=''):  # Claude Code's own record of the copy, as it writes it
        with open(os.path.join(CDIR, 'sessions', '%d.json' % pid), 'w') as f:
            json.dump({'pid': pid, 'sessionId': 'x', 'status': status, **({'waitingFor': waiting} if waiting else {})}, f)

    code, out, err = out_of(b.builder_main, ['--done', TGT])
    check('--done refuses a session that is not a builder', code == 1 and 'not a builder' in err, err)
    pid = b.child(link)[0]
    claude_record(pid, 'busy', 'a tool permission')
    code, out, err = out_of(b.builder_main, ['--done', link])
    check('--done refuses while it waits on the person', code == 1 and 'waits on the person' in err
          and link not in ARCHIVED and not state()['builders'][link].get('done_pending'), err)
    claude_record(pid, 'idle')
    with eh.state() as st:
        st.setdefault('waits', {})['wtest1'] = {'id': 'wtest1', 'cse': link, 'stage': 'out'}
    code, out, err = out_of(b.builder_main, ['--done', link])
    check('--done refuses while it has an open claude-wait', code == 1 and 'open claude-wait' in err, err)
    with eh.state() as st:
        st['waits'].pop('wtest1')
    n = len(posts('/archive'))
    code, out, err = out_of(b.builder_main, ['--done', title])  # by its full name, as claude-send takes it
    s = state()
    check('--done on an idle builder: exit 0, "Archived", archived through the API', code == 0
          and out.startswith('Archived:') and posts('/archive')[n:] and posts('/archive')[-1]['path']
          == '/v1/code/sessions/%s/archive' % link and posts('/archive')[-1]['body'] == {}, (out, err))
    check('its record gets done_at, and the server\'s Claude Code for it ended', bool(s['builders'][link].get('done_at'))
          and not b.child(link), s['builders'][link])
    check('logged: builder done, archived', f'builder done   {link} "{title}" its lead ended it; archived through the '
          'API' in log_text(), log_text()[-400:])
    code, out, err = out_of(b.builder_main, ['--list'])
    check('--list does not show a builder that is done', link not in out, out)
    try:
        b.send(link, 'one more spec', me)
        check('claude-send refuses a builder that is done', False, 'it went')
    except b.Bad as x:
        check('claude-send refuses a builder that is done', 'work is done' in str(x), str(x))
    code, out, err = out_of(b.builder_main, ['--done', link])
    check('--done twice says it is done already', code == 1 and 'done already' in err, err)
    got = b.prompt_hook(lead_data)
    check('the hook adds nothing in a lead whose builder is done', got == '', got)

    # --force on a builder at work, and an archive that fails
    claude_record(b.child(qlink)[0], 'busy')
    ARCHIVE_FAIL.add(qlink)
    code, out, err = out_of(b.builder_main, ['--done', qlink, '--force'])
    check('an archive the API refuses: exit 1, with why', code == 1 and 'did not archive' in err and 'HTTP 500' in err,
          err)
    ARCHIVE_FAIL.discard(qlink)
    with eh.state() as st:
        st['builders'][qlink].pop('done_at')
    code, out, err = out_of(b.builder_main, ['--done', qlink, '--force'])
    check('--force archives a builder that works', code == 0 and out.startswith('Archived:') and qlink in ARCHIVED,
          (out, err))
    check('logged with --force and why', '--force (its turn runs' in log_text(), log_text()[-400:])

    # --done in the builder's turn, as a lead runs it at the builder's last report: archived when the turn ends
    def started_builder(spec, work):
        out_of(b.builder_main, [REPO, spec, '--work', work])
        c = list(TITLES)[-1]
        return c, NOW_TITLES[c], b.child(c)[0]

    def in_turn(pid, since, cse, agents=()):  # its own record, and its conversation on this Mac for copy_work()
        sid = str(uuid.uuid4())
        cc_record(pid, 'busy', since, sid)
        transcript(sid, [{'type': 'assistant', 'message': {'role': 'assistant', 'content': [
            {'type': 'text', 'text': 'Reported to the lead.'}]}}])
        WORK[cse] = {'agents': [{'id': 'p' + str(i), 'what': w, 'start': time.time()} for i, w in enumerate(agents)],
                     'commands': [], 'monitors': []}
        return sid

    eh.copy_work = lambda tp, cse='', which=None, rows=None, tasks=None: (
        WORK.get(cse, {'agents': [], 'commands': [], 'monitors': []}), {})
    plink, ptitle, ppid = started_builder('Fix the label count on the press 2 board.', 'Label count')
    psid = in_turn(ppid, time.time() - 300, plink)
    n = len(posts('/archive'))
    code, out, err = out_of(b.builder_main, ['--done', plink])
    rec = state()['builders'][plink]
    check('--done while only its turn runs: exit 0, it ends its turn now and the Kit archives it at the turn\'s end',
          code == 0 and out == f'"{ptitle}" ends its turn now; the Kit archives it when the turn ends.\n' and err == ''
          and plink not in ARCHIVED and len(posts('/archive')) == n, (code, out, err))
    check('... its record gets done_pending {at, by: lead}, no done_at', rec.get('done_pending', {}).get('by') == 'lead'
          and rec['done_pending'].get('at') and not rec.get('done_at'), rec)
    check('... logged: builder pend', f'builder pend   {plink} "{ptitle}" its lead ended it while its turn runs: the '
          'Kit archives it when the turn ends' in log_text(), log_text()[-400:])
    pat = eh.hm(rec['done_pending']['at'])
    code, out, err = out_of(b.builder_main, ['--status', plink])
    check('--status says it archives when its turn ends', f'- Archives when its turn ends: its lead ran claude-builder '
          f'--done at {pat}.' in out, out)
    got = b.prompt_hook(lead_data)
    check('... the builder line in front of the lead\'s prompt too', f'Builder "{ptitle}"' in got
          and f'- Archives when its turn ends: its lead ran claude-builder --done at {pat}.' in got, got)
    check('the minute check leaves it while its turn runs', b.pending_done() == [] and plink not in ARCHIVED
          and state()['builders'][plink].get('done_pending'), state()['builders'][plink])
    cc_record(ppid, 'idle', time.time(), psid)
    ARCHIVE_FAIL.add(plink)
    check('its turn ends and the archive fails: still open with done_pending, to go at the next check',
          b.pending_done() == [] and plink not in ARCHIVED and state()['builders'][plink].get('done_pending')
          and not state()['builders'][plink].get('done_at'), state()['builders'][plink])
    ARCHIVE_FAIL.discard(plink)
    real_realign, b.realign = b.realign, lambda: []
    b.minute()
    b.realign = real_realign
    rec = state()['builders'][plink]
    check('the next minute check archives it, with no 4 h wait: done_at, no done_pending, as its lead\'s archive',
          plink in ARCHIVED and rec.get('done_at') and not rec.get('done_pending') and not rec.get('kit_done')
          and not b.child(plink), rec)
    check('... logged: its lead ended it when its turn ended', f'builder done   {plink} "{ptitle}" its lead ended it at '
          f'{pat}, when its turn ended; archived through the API' in log_text(), log_text()[-500:])
    check('... and the lead gets no note that the Kit archived it', 'The Kit archived builder' not in b.prompt_hook(lead_data))

    p2, p2title, p2pid = started_builder('Show the roll width on the press 2 board.', 'Roll width')
    p2sid = in_turn(p2pid, time.time() - 300, p2, ['Build the roll width column'])
    code, out, err = out_of(b.builder_main, ['--done', p2])
    check('--done while its turn runs and an agent works: refused as before', code == 1 and 'still works: its turn '
          'runs; 1 agent' in err and not state()['builders'][p2].get('done_pending') and p2 not in ARCHIVED, err)
    in_turn(p2pid, time.time() - 300, p2)
    code, out, err = out_of(b.builder_main, ['--done', p2])
    WORK[p2] = {'agents': [{'id': 'p9', 'what': 'Check the roll width page', 'start': time.time()}], 'commands': [],
                'monitors': []}
    check('pending, then a new agent: done_pending goes, not archived', code == 0 and b.pending_done() == []
          and not state()['builders'][p2].get('done_pending') and p2 not in ARCHIVED, state()['builders'][p2])
    check('... logged with the new work', f'builder pend   {p2} "{p2title}" not archived at its turn\'s end: new work: '
          '1 agent' in log_text(), log_text()[-400:])
    WORK.pop(p2)
    code, out, err = out_of(b.builder_main, ['--done', p2])
    later = time.time() + 2
    cc_record(p2pid, 'busy', later, p2sid)
    check('pending, then a new turn after the --done: done_pending goes, not archived', code == 0
          and b.pending_done() == [] and not state()['builders'][p2].get('done_pending') and p2 not in ARCHIVED
          and f'not archived at its turn\'s end: new work: a new turn since {eh.hm(later)}' in log_text(),
          (state()['builders'][p2], log_text()[-300:]))
    in_turn(p2pid, time.time() - 300, p2)
    code, out, err = out_of(b.builder_main, ['--done', p2])
    b.send(p2, 'One more spec: the roll width on press 3 too.', me)
    check('pending, then a message from its lead: done_pending goes', code == 0
          and not state()['builders'][p2].get('done_pending') and f'builder pend   {p2} "{p2title}" not archived at '
          f'its turn\'s end: it got a message from Press 2 job board' in log_text(), log_text()[-400:])
    out_of(b.builder_main, ['--done', p2])
    code, out, err = out_of(b.builder_main, ['--done', p2, '--force'])
    rec = state()['builders'][p2]
    check('--force on a pending builder in its turn archives it now, as before', code == 0 and out.startswith('Archived:')
          and p2 in ARCHIVED and rec.get('done_at') and not rec.get('done_pending'), (out, err, rec))
    WORK.pop(p2, None)
    WORK.pop(plink, None)
    eh.copy_work = real_work

    # an old builder: a Kit copy in keep.alone, from before builders ran on the server
    ocid, olink = str(uuid.uuid4()), 'cse_01OldKitCopyBuilder01'
    otp = os.path.join(CDIR, 'projects', '-old', ocid + '.jsonl')
    os.makedirs(os.path.dirname(otp))
    with open(otp, 'w') as f:
        f.write(json.dumps({'type': 'user', 'cwd': REPO, 'message': {'role': 'user', 'content': 'x'}}) + '\n')
    oname = 'kit-' + ocid[:8]
    screens.append(oname)
    subprocess.run(['/usr/bin/screen', '-dmS', oname, FAKE, '--session-id', ocid, '--name', 'Old copy builder',
                    '--remote-control', 'Old copy builder'])
    time.sleep(1)
    with eh.state() as st:
        st['keep']['alone'][olink] = {'transcript': otp, 'title': 'Old copy builder', 'at': time.time(), 'own': True}
        st['sessions'][olink] = {'title': 'Old copy builder', 'transcript': otp}
        st['builders'][ocid] = {'cid': ocid, 'cse': olink, 'title': 'Old copy builder', 'folder': REPO, 'repo': REPO,
                                'lead': LEAD, 'lead_title': 'Press 2 job board', 'at': time.time(), 'transcript': otp}
    code, out, err = out_of(b.builder_main, ['--list', REPO])
    check('--list shows an old builder too, and that its Kit copy runs', f'{olink}  Old copy builder  runs' in out, out)
    code, out, err = out_of(b.builder_main, ['--done', olink])
    s = state()
    check('--done on an old builder: out of keep.alone, its Kit copy ended, archived through the API', code == 0
          and olink not in s['keep']['alone'] and not b.runs(ocid, s['builders'][ocid]) and oname not in kit_screens()
          and olink in ARCHIVED and s['builders'][ocid].get('done_at'), (out, err, s['keep']['alone'].keys()))

    # a builder on the server that runs in a Kit copy now (claude-wait, or two wakes that brought nothing)
    scid, slink = str(uuid.uuid4()), 'cse_01ServerBuilderKitCopy1'
    stp = os.path.join(CDIR, 'projects', '-srv', scid + '.jsonl')
    os.makedirs(os.path.dirname(stp))
    with open(stp, 'w') as f:
        f.write(json.dumps({'type': 'user', 'cwd': REPO, 'message': {'role': 'user', 'content': 'x'}}) + '\n')
    sname = 'kit-' + scid[:8]
    screens.append(sname)
    subprocess.run(['/usr/bin/screen', '-dmS', sname, FAKE, '--resume', scid, '--remote-control', 'Server builder'])
    time.sleep(1)
    with eh.state() as st:
        st['keep']['alone'][slink] = {'transcript': stp, 'title': 'Server builder', 'at': time.time()}
        st['sessions'][slink] = {'title': 'Server builder', 'transcript': stp}
        st['builders'][slink] = {'cse': slink, 'title': 'Server builder', 'folder': REPO, 'repo': REPO, 'kind': 'server',
                                 'lead': LEAD, 'lead_title': 'Press 2 job board', 'at': time.time(), 'transcript': stp}
    check('a server builder in a Kit copy: its copy runs before --done', sname in kit_screens()
          and eh.copies(slink, scid), kit_screens())
    code, out, err = out_of(b.builder_main, ['--done', slink])
    s = state()
    check('--done on a server builder in a Kit copy: out of keep.alone, its Kit copy ended, archived through the API',
          code == 0 and slink not in s['keep']['alone'] and not eh.copies(slink, scid) and sname not in kit_screens()
          and slink in ARCHIVED and s['builders'][slink].get('done_at'), (out, err, kit_screens()))
    check('... and logged with the copy it ended', f'builder done   {slink} "Server builder" its lead ended it; ended its '
          'Kit copy (1 process)' in log_text(), log_text()[-400:])

    # --- one builder for each build: more builders in one repo, and the name hook names the work ------------------
    def first_of(cse):
        return posts('/v1/code/sessions/%s/events' % cse)[0]['body']['events'][0]['payload']['message']['content']

    code, out, err = out_of(b.builder_main, [REPO, 'Show the roll count on the press 2 board.', '--work', 'Roll count'])
    r1 = list(TITLES)[-1]
    check('the title of a builder that is done is free again', code == 0 and TITLES[r1] == title, (TITLES[r1], err))
    code, out, err = out_of(b.builder_main, [REPO, 'Add the label sizes to the press 2 board.'])
    r2 = list(TITLES)[-1]
    check('a second builder in the same repository starts, with no refusal and no warning', code == 0 and err == ''
          and out.startswith('Builder started: Press 2 job board · new build\n'), (code, out, err))
    code, out, err = out_of(b.builder_main, [REPO, 'Fix the width of the label size column.'])
    r3 = list(TITLES)[-1]
    check('a third, with no --work too: its title is not the title of the second',
          code == 0 and err == '' and TITLES[r3] == 'Press 2 job board · new build 2', (TITLES[r3], err))
    s = state()
    check('a builder with no --work: the name hook names it (auto), with the lead\'s start',
          s['builders'][r2].get('auto') is True and s['builders'][r2].get('start') == 'Press 2 job board · '
          and s['builders'][r2].get('work') == '', s['builders'][r2])
    code, out, err = out_of(b.builder_main, ['--list', REPO])
    print('\n    --- claude-builder --list <repo> with three builders of one lead ---\n    '
          + out.rstrip().replace('\n', '\n    ') + '\n')
    check('--list shows the work and the lead of each builder', code == 0
          and f'{r1}  Press 2 job board · Roll count  runs' in out
          and f'    work "Roll count", lead "Press 2 job board" ({LEAD}), folder {REPO}' in out
          and f'{r2}  Press 2 job board · new build  runs' in out
          and f'    work not named yet, lead "Press 2 job board" ({LEAD}), folder {REPO}' in out, out)

    asks, answers, pushed = [], [], []
    nh.ask_model = lambda system, ask: (asks.append((system, ask)), answers.pop(0))[1]
    nh.push_later = lambda sid, name: pushed.append((sid, name))
    nh.BUILDER_WAIT = 1

    def hook(cse, prompt, title=''):  # the name hook as Claude Code runs it in the builder: its sessionTitle
        nh.effort.session_id = lambda tp=None: cse
        old_stdin = sys.stdin
        sys.stdin = io.StringIO(json.dumps({'session_id': 'x', 'transcript_path': '', 'prompt': prompt,
                                            'session_title': title}))
        try:
            code, out, err = out_of(nh.main)
        finally:
            sys.stdin = old_stdin
        return json.loads(out)['hookSpecificOutput']['sessionTitle'] if out.strip() else ''

    answers[:] = ['Label sizes']
    got = hook(r2, first_of(r2))
    s = state()
    check('no --work: the name hook names the work from the first prompt (the spec, not the Kit\'s lines), and keeps '
          'the lead\'s start', got == 'Press 2 job board · Label sizes' and len(asks) == 1
          and asks[0][0] == nh.BUILDER_NAMER and 'Add the label sizes to the press 2 board.' in asks[0][1]
          and '[Sttark Claude Kit]' not in asks[0][1], (got, asks))
    check('... in the builder\'s record, its session, and the Claude app', s['builders'][r2]['title'] == got
          and s['builders'][r2]['work'] == 'Label sizes' and s['sessions'][r2]['title'] == got
          and pushed == [(r2, got)], (s['builders'][r2], pushed))
    answers[:] = ['Label sizes']
    got3 = hook(r3, first_of(r3))
    check('no two open builders of one lead get the same title: the hook picks another name, with the same start',
          got3 == 'Press 2 job board · Label sizes 2' and 'Press 2 job board · Label sizes' in asks[-1][1]
          and state()['builders'][r3]['work'] == 'Label sizes 2', (got3, asks[-1][1][:300]))
    with eh.state() as st:
        st.setdefault('name_prompts', {})[r2] = 1
    n = len(asks)
    hook(r2, from_line('Press 2 job board', LEAD) + '\n\nAlso the die lines.', got)
    check('a builder the hook named: no second look on its 2nd prompt', len(asks) == n, asks[n:])
    answers[:] = ['Press 2 job board · Die lines']
    got = hook(r2, from_line('Press 2 job board', LEAD) + '\n\nNow only the die lines.', got)
    check('... on its 3rd, a second look: it renames it when the work moved, and keeps the start',
          got == 'Press 2 job board · Die lines' and asks[-1][0] == nh.BUILDER_RENAMER
          and 'Current name: Label sizes' in asks[-1][1] and state()['builders'][r2]['work'] == 'Die lines',
          (got, asks[-1:]))
    n = len(asks)
    check('it leaves alone a builder whose lead gave --work: no model call',
          hook(r1, first_of(r1)) == '' and len(asks) == n)
    t0 = time.time()
    check('a builder\'s first prompt with no record of the builder in time: left alone, no model call',
          hook('cse_01NotRecordedYet00000', first_of(r1)) == '' and len(asks) == n and time.time() - t0 >= 1)
    code, out, err = out_of(b.builder_main, ['--list', REPO])
    check('--list shows the work names the hook gave', f'{r2}  Press 2 job board · Die lines  runs' in out
          and 'work "Die lines"' in out and 'work "Label sizes 2"' in out, out)

    # --- a work name that is the lead's title; builders follow their lead's new title ---------------------------------
    check('a work name that is the lead\'s title, whole or as cut, gives "<lead title> · Builder"',
          b.default_title({'title': 'Press 2 job board'}, REPO, 'press 2  JOB board') == 'Press 2 job board · Builder'
          and b.default_title(long_lead, REPO, b.one_line(long_lead['title'], b.LEAD_CHARS))
          == b.title_start(long_lead, REPO) + 'Builder', b.default_title(long_lead, REPO, long_lead['title']))
    code, out, err = out_of(b.builder_main, [REPO, 'Run the whole press 2 board.', '--work', 'Press 2 job board'])
    r4 = list(TITLES)[-1]
    check('... at the start (claude-builder --work)', code == 0 and TITLES[r4] == 'Press 2 job board · Builder'
          and state()['builders'][r4]['work'] == 'Builder', (TITLES[r4], err))
    code, out, err = out_of(b.builder_main, [REPO, 'Move the press 2 board to its new page.'])
    r5 = list(TITLES)[-1]
    answers[:] = ['Press 2 job board']
    got = hook(r5, first_of(r5))
    check('... when the name hook names the work, made unique among the lead\'s open builders too',
          got == 'Press 2 job board · Builder 2' and state()['builders'][r5]['work'] == 'Builder 2', got)

    def patched(cse):
        return [r['body']['title'] for r in REQS if r['method'] == 'PATCH' and r['path'] == '/v1/sessions/session_'
                + cse[4:]]

    def follows():
        return [l for l in log_text().splitlines() if ' builder follow ' in l]

    eh.fetch_title(LEAD)
    check('the Kit keeps the title it last read from the server', state()['sessions'][LEAD].get('server_title')
          == 'Press 2 job board', state()['sessions'][LEAD])
    with eh.state() as st:  # the name hook named the lead, and this is its 3rd prompt: a second look
        st.setdefault('auto_names', {})[LEAD] = 'Press 2 job board'
        st.setdefault('name_prompts', {})[LEAD] = 2
    answers[:] = ['Press 2 roll counts']
    pushed.clear()
    got = hook(LEAD, 'Now only the roll counts, for each shift.', 'Press 2 job board')
    check('the name hook renames the lead, whose work moved', got == 'Press 2 roll counts'
          and pushed == [(LEAD, got)], (got, pushed))
    reads = []

    def nap(secs):  # while push() waits to set the lead's name in the app, the minute check reads the lead's title
        eh.fetch_title(LEAD)
        reads.append(state()['sessions'][LEAD]['server_title'])
    nh.time = types.SimpleNamespace(sleep=nap, time=time.time)
    try:
        nh.push(LEAD, 'Press 2 roll counts')  # the name hook's --push process
    finally:
        nh.time = time
    s = state()
    want = {r1: 'Press 2 roll counts · Roll count', r2: 'Press 2 roll counts · Die lines',
            r3: 'Press 2 roll counts · Label sizes 2', r4: 'Press 2 roll counts · Builder',
            r5: 'Press 2 roll counts · Builder 2'}
    print('\n    --- the name hook renames the lead "Press 2 job board" to "Press 2 roll counts" ---\n    '
          + '\n    '.join(l.split(' builder ', 1)[-1] for l in follows()) + '\n')
    check('the name hook renames a lead: each open builder takes "<new lead title> · <its work>", in the Claude app',
          all(NOW_TITLES[c] == t and patched(c) == [t] for c, t in want.items()), {c: NOW_TITLES[c] for c in want})
    check('... and in its record (title, lead_title, start; the old title in `was`) and its session',
          all(s['builders'][c]['title'] == t and s['builders'][c]['lead_title'] == 'Press 2 roll counts'
              and s['builders'][c]['start'] == 'Press 2 roll counts · ' and s['sessions'][c]['title'] == t
              and s['builders'][c]['was'] == ['Press 2 job board' + t[len('Press 2 roll counts'):]]
              for c, t in want.items())
          and s['builders'][r2]['work'] == 'Die lines' and s['auto_names'][r2] == want[r2], s['builders'][r2])
    check('... logged, a line starting "builder follow" for each', len(follows()) == 5 and all(
        f'builder follow {c} "Press 2 job board{t[len("Press 2 roll counts"):]}" -> "{t}": its lead {LEAD} is now '
        f'"Press 2 roll counts" (the name hook renamed it)' in log_text() for c, t in want.items()), follows())
    check('a builder that is done is not renamed', patched(link) == [] and NOW_TITLES[link] == title
          and s['builders'][link]['title'] == title and s['builders'][link]['lead_title'] == 'Press 2 job board',
          s['builders'][link])
    check('the lead\'s new name reaches the Claude app; the old title the app still showed meanwhile, and the Kit\'s '
          'own new one, are no rename by the person', NOW_TITLES[LEAD] == 'Press 2 roll counts'
          and reads == ['Press 2 job board', 'Press 2 roll counts'] and len(follows()) == 5, (reads, follows()))

    with eh.state() as st:
        st['name_prompts'][r2] = 5
    answers[:] = ['Plate sizes']
    got = hook(r2, from_line('Press 2 roll counts', LEAD) + '\n\nNow the plate sizes.', 'Press 2 job board · Die lines')
    check('a builder\'s work name still changes when its work moves, with the new start; the title Claude Code still '
          'has from before its lead\'s rename is the Kit\'s, not one set by hand',
          got == 'Press 2 roll counts · Plate sizes' and asks[-1][0] == nh.BUILDER_RENAMER
          and 'Current name: Die lines' in asks[-1][1], (got, asks[-1:]))

    NOW_TITLES[r3] = 'Label sizes, by hand'
    eh.fetch_title(r3)  # the person renamed this builder in the Claude app, and the Kit read it
    NOW_TITLES[LEAD] = 'Press 2 label stock'  # then the person renames the lead in the Claude app
    eh.fetch_title(LEAD)
    s = state()
    want = {r1: 'Press 2 label stock · Roll count', r2: 'Press 2 label stock · Plate sizes',
            r4: 'Press 2 label stock · Builder', r5: 'Press 2 label stock · Builder 2'}
    check('the person renames a lead in the Claude app (a title the Kit did not give it): its builders follow, in the '
          'app and in their records', all(NOW_TITLES[c] == t and s['builders'][c]['title'] == t
                                          and s['builders'][c]['lead_title'] == 'Press 2 label stock'
                                          for c, t in want.items()), {c: NOW_TITLES[c] for c in want})
    check('... logged as the person\'s rename', f'builder follow {r1} "Press 2 roll counts · Roll count" -> '
          f'"Press 2 label stock · Roll count": its lead {LEAD} is now "Press 2 label stock" (the person renamed it in '
          'the Claude app)' in log_text(), follows()[-5:])
    check('a builder the person renamed keeps its name', NOW_TITLES[r3] == 'Label sizes, by hand'
          and patched(r3) == ['Press 2 roll counts · Label sizes 2'] and s['builders'][r3]['lead_title']
          == 'Press 2 label stock' and f'builder follow {r3} keeps "Label sizes, by hand": the person named it'
          in log_text(), (patched(r3), s['builders'][r3]))

    code, out, err = out_of(b.builder_main, ['--done', r4, '--force'])
    NOW_TITLES[LEAD] = 'Roll count'
    eh.fetch_title(LEAD)
    s = state()
    check('at a lead\'s rename, a builder whose work is the new lead title gets "<lead title> · Builder"',
          NOW_TITLES[r1] == 'Roll count · Builder' and s['builders'][r1]['work'] == 'Builder'
          and NOW_TITLES[r5] == 'Roll count · Builder 2' and NOW_TITLES[r2] == 'Roll count · Plate sizes',
          {c: NOW_TITLES[c] for c in (r1, r2, r5)})
    check('... and the builder that is done now keeps its title', code == 0
          and NOW_TITLES[r4] == 'Press 2 label stock · Builder' and s['builders'][r4]['title'] == NOW_TITLES[r4]
          and len(patched(r4)) == 2, (code, err, patched(r4)))

    # --- a builder title in the Kit's form, set by hand, is the Kit's ----------------------------------------------
    eh.fetch_title(r2)  # the Kit read "Roll count · Plate sizes" from the server
    with eh.state() as st:  # a record from before builders followed their lead: its old title, start and lead title
        st['builders'][r2].update(title='Press 2 label stock · Plate sizes', start='Press 2 label stock · ',
                                  lead_title='Press 2 label stock')
    NOW_TITLES[r2] = 'Roll count · Plate checks'  # its lead renamed it by hand: "<the lead's title then> · <work>"
    with eh.state() as st:
        got = eh.took_title(st, r2, NOW_TITLES[r2])
    check('a builder\'s new title in the Kit\'s form, "<its lead\'s title> · <work>", is no rename by the person',
          got == '' and state()['sessions'][r2]['server_title'] == 'Roll count · Plate checks', got)
    NOW_TITLES[r5] = 'Press 2 die lines · Width check'  # the lead renamed this one to its own next title, by hand
    eh.fetch_title(r5)
    n5 = len(patched(r5))
    NOW_TITLES[LEAD] = 'Press 2 die lines'  # then the lead's own new title
    eh.fetch_title(LEAD)
    s = state()
    check('at the lead\'s next rename, a builder renamed by hand in the Kit\'s form with the lead\'s title before '
          'follows its lead, with the work of that title', NOW_TITLES[r2] == 'Press 2 die lines · Plate checks'
          and s['builders'][r2]['title'] == NOW_TITLES[r2] and s['builders'][r2]['start'] == 'Press 2 die lines · '
          and s['builders'][r2]['work'] == 'Plate checks' and s['builders'][r2]['lead_title'] == 'Press 2 die lines'
          and 'Press 2 label stock · Plate sizes' in s['builders'][r2]['was'], s['builders'][r2])
    check('... and one in the form with the lead\'s new title keeps it, now in its record', NOW_TITLES[r5] ==
          'Press 2 die lines · Width check' and len(patched(r5)) == n5 and s['builders'][r5]['title'] == NOW_TITLES[r5]
          and s['builders'][r5]['work'] == 'Width check' and s['builders'][r5]['start'] == 'Press 2 die lines · ',
          s['builders'][r5])
    check('... logged: the Kit takes each as its own', f'builder follow {r2} takes "Roll count · Plate checks" as its '
          f'title from the Kit, not "Press 2 label stock · Plate sizes"' in log_text()
          and f'builder follow {r5} takes "Press 2 die lines · Width check"' in log_text(), follows()[-6:])
    check('... the builder the person renamed keeps its name', NOW_TITLES[r3] == 'Label sizes, by hand', NOW_TITLES[r3])

    with eh.state() as st:  # from before: the lead renamed it by hand to "<its title now> · <work>", its record is old
        st['builders'][r1].update(title='Roll count · Builder', start='Roll count · ', lead_title='Roll count')
    NOW_TITLES[r1] = 'Press 2 die lines · Roll count check'
    got = b.realign()
    s = state()
    check('once at the update: an open builder whose title on the server has the Kit\'s form gets its record in line '
          '(title, start, work, lead_title)', got == [(r1, 'Roll count · Builder', NOW_TITLES[r1])]
          and s['builders'][r1]['title'] == NOW_TITLES[r1] and s['builders'][r1]['start'] == 'Press 2 die lines · '
          and s['builders'][r1]['work'] == 'Roll count check' and s['builders'][r1]['lead_title'] == 'Press 2 die lines'
          and s['sessions'][r1]['title'] == NOW_TITLES[r1] and s.get('builders_realigned'), (got, s['builders'][r1]))
    check('... one the person renamed is left as it is, and it runs once', s['builders'][r3]['title'] != NOW_TITLES[r3]
          and b.realign() == [], s['builders'][r3])
    NOW_TITLES[LEAD] = 'Press 2 roll stock'
    eh.fetch_title(LEAD)
    check('... so it follows its lead from then on', NOW_TITLES[r1] == 'Press 2 roll stock · Roll count check',
          NOW_TITLES[r1])

    # --- a builder whose work is done: "looks done" in its lead's status, and the Kit's own archive after 4 h -------
    t9 = time.time()
    eh.copy_work = lambda tp, cse='', which=None, rows=None, tasks=None: (
        WORK.get(cse, {'agents': [], 'commands': [], 'monitors': []}), {})
    WORK.clear()

    def idle_for(cse, secs, status_='idle', pr=False):
        """The builder's own record, conversation and events: its last turn ended `secs` ago."""
        sid = str(uuid.uuid4())
        cc_record(b.child(cse)[0], status_, t9 - secs, sid)
        transcript(sid, [{'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text':
                          'Opened https://github.com/example/press-board/pull/12' if pr else 'The page is live.'}]}}])
        EVENTS[cse] = [ev(t9 - secs, {'type': 'result', 'subtype': 'success'}),
                       said(t9 - secs - 10, 'The roll count check is live. Nothing is left.'),
                       user(t9 - secs - 600, from_line('Press 2 roll counts', LEAD) + '\n\nAdd the roll count check.')]

    def lines_of(cse):
        return b.status(cse, state()['builders'][cse], False, 5, False, '', time.time())['lines']

    looks = f'- Looks done: run claude-builder --done {r1}, unless you have more work for it now.'
    idle_for(r1, 2700)
    got = b.status(r1, state()['builders'][r1], True, 5, False, '', time.time())['lines']
    print('\n    --- claude-builder --status, a builder idle 45 min with nothing left ---\n    ' + '\n    '.join(got) + '\n')
    check('a builder idle 45 min with no open pull request, agent, wait or waiting message: its status says it looks '
          'done, and when the Kit archives it', got[-1] == looks + ' If it stays so and you send it nothing, the Kit '
          f'archives it at {eh.hm(t9 - 2700 + b.AUTO_DONE)}.', got)
    text = b.prompt_hook(lead_data)
    check('... in its lead\'s prompt too', looks in text, text)
    idle_for(r1, 2700, pr=True)
    check('not with an open pull request', not any('Looks done' in x for x in lines_of(r1)), lines_of(r1))
    idle_for(r1, 2700)
    wmid = str(uuid.uuid4())
    with eh.state() as st:
        st['held'][wmid] = {'to': LEAD, 'to_title': 'Press 2 roll counts', 'from': r1, 'from_title': NOW_TITLES[r1],
                            'cause': 'no-mode-asserted', 'at': t9 - 120}
    EVENTS[LEAD].insert(0, ev(t9 - 115, {'type': 'system', 'subtype': 'peer_message_hold', 'state': 'held',
                                         'cause': 'no-mode-asserted', 'message_uuid': wmid}))
    got = lines_of(r1)
    check('not with a message that waits', any('A message waits' in x for x in got)
          and not any('Looks done' in x for x in got), got)
    with eh.state() as st:
        st['held'].pop(wmid)
    idle_for(r1, 2700, 'busy')
    check('not in a turn', not any('Looks done' in x for x in lines_of(r1)), lines_of(r1))
    idle_for(r1, 1200)
    check('not idle under 30 min', not any('Looks done' in x for x in lines_of(r1)), lines_of(r1))

    idle_for(r1, 5 * 3600)
    lmsg = str(uuid.uuid4())
    with eh.state() as st:
        st['builders'][r1]['at'] = t9 - 6 * 3600
        st['held'][lmsg] = {'to': r1, 'to_title': NOW_TITLES[r1], 'from': LEAD, 'from_title': 'Press 2 roll counts',
                            'cause': 'no-mode-asserted', 'at': t9 - 3 * 3600}
    n = len(posts('/archive'))
    check('the Kit does not archive a builder idle 5 h when its lead sent it a message 3 h ago', b.idle_done() == []
          and len(posts('/archive')) == n and r1 not in ARCHIVED and not state()['builders'][r1].get('done_at'))
    k = len(REQS)
    check('... and reads it in full again only after 10 min', b.idle_done() == []
          and not any(r1 in r['path'] for r in REQS[k:]), REQS[k:])
    with eh.state() as st:
        st['held'].pop(lmsg)
        st['builders'][r1]['idle_check'] = 0
    eh.builder_module = lambda: b  # the minute check (track()) runs builder.py minute()
    eh.check_builders()
    s = state()
    title1 = NOW_TITLES[r1]
    why = 'idle 5 h with nothing left, and its lead sent it nothing in 4 h'
    check('a builder idle 4 h or more with nothing left, and nothing from its lead in those 4 h: the minute check '
          'archives it, as --done does', r1 in ARCHIVED and posts('/archive')[n:] and s['builders'][r1].get('done_at')
          and s['builders'][r1].get('kit_done', {}).get('why') == why and not b.child(r1), s['builders'][r1])
    check('... logged: builder done, the Kit did it, and why', f'builder done   {r1} "{title1}" the Kit ended it: {why}; '
          'archived through the API' in log_text(), log_text()[-500:])
    text = b.prompt_hook(lead_data)
    note = f'The Kit archived builder "{title1}" ({r1}) at {eh.hm(s["builders"][r1]["done_at"])}: {why}. Tell the ' \
           'person in one line.'
    print('    --- the lead\'s next prompt after the Kit archived its builder ---\n    '
          + text.replace('\n', '\n    ') + '\n')
    check('the lead\'s next prompt says so, once', note in text and note not in b.prompt_hook(lead_data), text)
    code, out, err = out_of(b.builder_main, ['--status', r1])
    check('--status says the Kit archived it', f'- Done: the Kit archived it at {eh.hm(s["builders"][r1]["done_at"])}'
          in out and why in out, out)

    wt = load('wait', 'wait.py')  # the person brings it back from the Archived page
    wt.bring_back = lambda w, why_: True
    wt.BACK_WAIT = 0
    atp = os.path.join(CDIR, 'projects', '-test-src-press-board', 'archived-builder.jsonl')
    open(atp, 'w').close()
    with open(eh.ARCHIVED, 'w') as f:
        json.dump({'items': [{'cse': r1, 'title': title1, 'transcript': atp, 'folder': REPO}]}, f)
    with open(os.path.join(T, 'archived-test.json'), 'w') as f:
        json.dump({'sessions': [{'id': r1, 'status': 'archived'}]}, f)
    os.environ['STTARK_ARCHIVED_TEST'] = os.path.join(T, 'archived-test.json')
    try:
        out_of(wt.unarchive, r1, 'window')
    finally:
        os.environ.pop('STTARK_ARCHIVED_TEST')
    ARCHIVED.discard(r1)
    child_for(r1)
    idle_for(r1, 5 * 3600)
    s = state()
    check('Unarchive on the Archived page: it is its lead\'s builder again, and the Kit records that the person '
          'brought it back', not s['builders'][r1].get('done_at') and s['builders'][r1].get('unarchived_at')
          and f'builder back   {r1} "{title1}" the person brought it back from the archive (window)' in log_text(),
          s['builders'][r1])
    with eh.state() as st:
        st['builders'][r1]['idle_check'] = 0
    n = len(posts('/archive'))
    check('... the Kit never archives it again, and its status does not say it looks done', b.idle_done() == []
          and len(posts('/archive')) == n and r1 not in ARCHIVED and not any('Looks done' in x for x in lines_of(r1)),
          lines_of(r1))

    # --- the line in a lead's status when only one builder runs for 45 min or more, once for each builder ------------
    only = '- Only this builder runs. Can another part start now, or does a part wait for you?'
    tgt_data = {'hook_event_name': 'UserPromptSubmit', 'session_id': TGT_SID, 'prompt': 'What is the status?',
                'transcript_path': sessions[TGT]['transcript']}
    lead_env = {k: os.environ[k] for k in ('CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_BRIDGE_SESSION_ID')}
    os.environ.update(CLAUDE_CODE_SESSION_ID=TGT_SID, CLAUDE_CODE_BRIDGE_SESSION_ID='session_' + TGT[4:])
    o1, o1title, o1pid = started_builder('Check the die line on each proof.', 'Die line proofs')

    def asks(secs=46 * 60, **rec):
        """The lead's next prompt, its statuses read again, with builder o1 started `secs` ago: whether it has the line."""
        with eh.state() as st:
            st['builders'][o1].update(rec, at=time.time() - secs)
        if os.path.exists(b.STATUS_FILE):
            os.remove(b.STATUS_FILE)
        text = b.prompt_hook(tgt_data)
        assert f'({o1})' in text, text
        return only in text.splitlines()

    in_turn(o1pid, time.time() - 300, o1)
    check('a lead\'s only builder, at work, started 44 min ago: no line yet', not asks(44 * 60))
    o2, o2title, o2pid = started_builder('Print the die line report.', 'Die line report')
    in_turn(o2pid, time.time() - 300, o2)
    check('two open builders, both started 46 min ago: no line', not asks())
    with eh.state() as st:
        st['builders'][o2]['done_at'] = time.time()
    sid_ = str(uuid.uuid4())
    cc_record(o1pid, 'idle', time.time() - 600, sid_)
    transcript(sid_, [])
    WORK.pop(o1, None)
    EVENTS[o1] = [ev(time.time() - 600, {'type': 'result', 'subtype': 'success'}), said(time.time() - 610, 'Live.')]
    check('the only builder is idle: no line', not asks())
    cc_record(o1pid, 'idle', time.time() - 2400, sid_)
    EVENTS[o1] = [ev(time.time() - 2400, {'type': 'result', 'subtype': 'success'}), said(time.time() - 2410, 'Live.')]
    check('the only builder looks done: no line', not asks() and any('Looks done' in x for x in lines_of(o1)),
          lines_of(o1))
    EVENTS[o1] = []
    claude_record(o1pid, 'busy', 'a tool permission')
    check('the only builder waits on the person: no line', not asks())
    in_turn(o1pid, time.time() - 300, o1)
    check('its lead ended it, and its turn still runs (done_pending): no line',
          not asks(done_pending={'at': time.time(), 'by': 'lead'}))
    with eh.state() as st:
        st['builders'][o1].pop('done_pending')
    check('a lead\'s only builder, at work, started 46 min ago: the line', asks())
    check('... logged', f'builder status {o1} "{o1title}" its lead {TGT} was told: only this builder runs' in log_text(),
          log_text()[-300:])
    check('... once: not at the next prompt, also when its status is read again',
          only not in b.prompt_hook(tgt_data) and not asks() and not asks(3 * 3600))
    o3, o3title, o3pid = started_builder('Show the die line on the job page.', 'Die line page')
    with eh.state() as st:
        st['builders'][o1]['done_at'] = time.time()
    o1, o1title, o1pid = o3, o3title, o3pid
    in_turn(o1pid, time.time() - 300, o1, ['Draw the die line'])
    cc_record(o1pid, 'idle', time.time() - 60, json.load(open(os.path.join(CDIR, 'sessions', f'{o1pid}.json')))['sessionId'])
    check('the next builder gets it too, once; an agent at work after its turn counts as work', asks() and not asks())
    os.environ.update(lead_env)
    eh.copy_work = real_work

    # the commands' names
    bin_ = os.path.join(T, 'linkbin')
    os.makedirs(bin_)
    for name in ('claude-builder', 'claude-send'):
        os.symlink(os.path.join(HOOKS, 'builder.py'), os.path.join(bin_, name))
        r = subprocess.run([os.path.join(bin_, name), '--help'], capture_output=True, text=True)
        check(f'{name} --help prints its own usage', r.returncode == 0 and r.stdout.startswith(f'usage: {name} '),
              r.stdout[:80])

    # --- the links in ~/.local/bin ----------------------------------------------------------------------------------
    ih = load('ih', 'install-hooks.py')
    ih.set_links(True)
    hb = os.path.join(HOME, '.local/bin')
    check('install puts claude-builder and claude-send in ~/.local/bin, linked to builder.py',
          all(os.path.realpath(os.path.join(hb, n)) == os.path.realpath(os.path.join(HOOKS, 'builder.py'))
              for n in ('claude-builder', 'claude-send')), os.listdir(hb))
    hooks = {}
    ih.set_lead(hooks, True)
    ih.set_lead(hooks, True)
    entry = [h for g in hooks.get('UserPromptSubmit', []) for h in g['hooks']]
    check('install adds the lead\'s prompt hook once: builder.py --prompt-hook', len(entry) == 1
          and entry[0]['command'] == '"%s" --prompt-hook' % os.path.join(HOOKS, 'builder.py'), entry)
    ih.set_lead(hooks, False)
    check('... and --remove takes it out', not hooks, hooks)
    ih.set_links(False)
    check('--remove takes them out', not any(os.path.lexists(os.path.join(hb, n)) for n in ('claude-builder', 'claude-send')),
          os.listdir(hb))
finally:
    for name in screens:
        eh.quit_screen(name)
    for p in list(CHILD.values()) + [server]:
        p.kill()
        p.wait()
    httpd.shutdown()
    left = [n for n in screens if eh.screen_ids(n)]
    check('every test screen and process ended', not left, left)

print('\n%d failed' % len(failed) if failed else '\nall passed')
sys.exit(1 if failed else 0)
