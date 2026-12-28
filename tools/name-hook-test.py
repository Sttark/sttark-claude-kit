#!/usr/bin/python3
"""Tests whose name a session has, and what the name hook (Resources/hooks/name-hook.py) does with it: only a name that
the person typed is fixed (effort-hook.py own_name()). The state is a temporary Kit folder, the conversations are
made-up files with Claude Code's custom-title.json, and stand-ins replace the model call and the sessions API.
Run: /usr/bin/python3 tools/name-hook-test.py"""
import importlib.util, io, json, os, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, 'Resources', 'hooks')
TMP = tempfile.mkdtemp(prefix='name-hook-test-')
for k in ('CLAUDE_PID', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_BRIDGE_SESSION_ID'):
    os.environ.pop(k, None)
os.environ.update(STTARK_KIT_DIR=os.path.join(TMP, 'kit'), STTARK_KIT_LOG=os.path.join(TMP, 'kit.log'),
                  STTARK_CLAUDE_DIR=os.path.join(TMP, 'claude'), STTARK_NOTIFY_DRY='1', STTARK_EFFORT_DRY='1')
os.makedirs(os.environ['STTARK_KIT_DIR'], exist_ok=True)

spec = importlib.util.spec_from_file_location('name_hook', os.path.join(HOOKS, 'name-hook.py'))
nh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nh)
eh = nh.effort

CSE, LEAD, CHILD = 'cse_01TESTpressjobboard0001', 'cse_01TESTlead000000000002', 'cse_01TESTchild00000000003'
PEER = 'Another Claude session sent a message:\n[Sttark Claude Kit] A message from the session "Press 2" (%s), not from ' \
       'the person. Answer with claude-send %s.\n\n' % (LEAD, LEAD)
asks, answers, pushed, renames, server = [], [], [], [], {}
nh.ask_model = lambda system, ask: (asks.append((system, ask)), answers.pop(0) if answers else 'Press Board')[1]
nh.push_later = lambda sid, name: pushed.append((sid, name))
eh.own_cse = lambda local_id, transcript=None: CSE
eh.limit_for = lambda *a: None
eh.sse = lambda: types.SimpleNamespace(
    session=lambda c: dict(server), rename=lambda c, t: (renames.append((c, t)), server.update(title=t)))
fails = 0


def check(what, ok, got=''):
    global fails
    print(('ok    ' if ok else 'FAIL  ') + what + ('' if ok else f'\n      got: {got}'))
    fails += 0 if ok else 1


def user(text, **kv):
    return dict({'type': 'user', 'message': {'role': 'user', 'content': text}}, **kv)


def transcript(*titles, first='Fix the press 2 job board', lines=(), named=None, by=None, at=None, remote=False):
    """A conversation: the prompt `first`, `lines`, custom-title lines (`titles`), and Claude Code's custom-title.json with
    `named` and who gave it. `remote`: where a server session's conversation is."""
    folder = tempfile.mkdtemp(dir=TMP)
    p = os.path.join(folder, 'c1', 'remote-control', 'c1.jsonl') if remote else os.path.join(folder, 'c1.jsonl')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f:
        for d in [user(first), *lines]:
            f.write(json.dumps(d) + '\n')
        for t in titles:
            f.write(json.dumps({'type': 'custom-title', 'customTitle': t, 'sessionId': 'x'}) + '\n')
    if named:
        typed(p, named, by, at)
    return p


def typed(p, title, by='remote', at=None):
    d = os.path.dirname(os.path.dirname(p)) if '/remote-control/' in p else p[:-len('.jsonl')]
    os.makedirs(d, exist_ok=True)
    rec = {'customTitle': title, 'at': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(at or time.time()))}
    with open(os.path.join(d, 'custom-title.json'), 'w') as f:
        json.dump(dict(rec, by=by) if by else {'customTitle': title}, f)


def hook(path, title='', prompt='Continue from where you left off.', **kv):
    """One prompt: the new name the hook gives, or ''."""
    old = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = io.StringIO(json.dumps(dict({'session_id': 'x', 'transcript_path': path, 'prompt': prompt,
                                                         'session_title': title}, **kv))), io.StringIO()
    try:
        nh.main()
        out = sys.stdout.getvalue()
    finally:
        sys.stdin, sys.stdout = old
    return json.loads(out)['hookSpecificOutput']['sessionTitle'] if out.strip() else ''


def reset(auto=None, record=None, builders=None, **state):
    asks.clear(); answers.clear(); pushed.clear(); renames.clear(); server.clear()
    with eh.state() as s:
        s.clear()
        s.update(auto_names={CSE: auto} if auto else {}, name_prompts={}, handles_checked=1,
                 sessions={CSE: dict(record)} if record else {}, builders=builders or {}, **state)


def reads(path, title, on=True):
    """The Kit reads the title on the server (fetch_title()): the log's words for a new one, else ''."""
    server.update(title=title, connection_status='connected' if on else 'disconnected')
    said = []
    follow, eh.follow_lead = eh.follow_lead, lambda sid, t, why: said.append(why)
    with eh.state() as s:
        s['sessions'].setdefault(CSE, {})['transcript'] = path
    try:
        eh.fetch_title(CSE)
    finally:
        eh.follow_lead = follow
    return said[0] if said else ''


def rec():
    return eh.peek()['sessions'][CSE]


def older(secs):
    with eh.state() as s:
        x = s['sessions'][CSE]
        x.update({k: x[k] - secs for k in ('title_first', 'title_read') if k in x})


def own():
    return eh.own_name(eh.peek(), CSE)


AUTO = 'Activity tab "Show more" button'

# --- the app's automatic title -------------------------------------------------------------------------------------
for remote in (False, True):
    reset()
    p = transcript(remote=remote)
    answers[:] = ['WAIT', 'Press Board']
    got = hook(p, prompt='Do we need the "Show more" now?')
    reads(p, AUTO)
    check('an automatic title after WAIT: the next prompt names the session' + (' (a server session)' if remote else ''),
          got == '' and own() == '' and hook(p, prompt='Put it on the press 2 board') == 'Press Board'
          and pushed == [(CSE, 'Press Board')], (got, own(), pushed))
check('... and it is no handle', not eh.peek().get('handles'), eh.peek().get('handles'))

reset()
p = transcript()
reads(p, 'Job board fix')
check('an automatic title before the first prompt: the first prompt names the session', hook(p) == 'Press Board', asks)

reset()
p = transcript()
reads(p, 'Job board')
older(3600)
check('an automatic title that changes late, with Claude Code connected: not the person\'s, and the log says so',
      reads(p, 'Job board') == '' and reads(p, 'Job board for press 2') == 'the Claude app gave it a new automatic title'
      and own() == '' and hook(p) == 'Press Board', (own(), rec()))
reset()
p = transcript()
reads(p, 'Mac session', on=False)
check('... also in the first minutes of a session, before Claude Code is connected',
      reads(p, 'Job board') == 'the Claude app gave it a new automatic title' and own() == '', rec())
typed(p, 'Job board', 'carried')
check('an automatic title that Claude Code carries to a new link is not the person\'s', own() == '', own())

# --- the person's name -----------------------------------------------------------------------------------------------
reset()
p = transcript()
reads(p, AUTO)
typed(p, 'Fabrica')
check('the person renames it in the Claude app: fixed, a handle, and the log says who',
      reads(p, 'Fabrica') == 'the person renamed it in the Claude app' and hook(p, title='Fabrica') == '' and not asks
      and eh.peek()['handles'] == ['Fabrica'], (asks, eh.peek().get('handles')))
long_name = 'Press 2 label stock for the spring order, all of the sizes'
typed(p, long_name)
reads(p, long_name)
check('... also to a long name, which is no handle', hook(p, title=long_name) == '' and not asks and own() == long_name
      and eh.peek()['handles'] == ['Fabrica'], (own(), eh.peek()['handles']))
check('... and on the first prompt after a resume, with no session_title', hook(p) == '' and not asks, asks)

reset(auto='Press Board')
p = transcript(named='Press Board', by='hook')
typed(p, 'Plates', 'command')
reads(p, 'Press Board')
check('/rename in Claude Code is the person\'s too, also while the server shows the old name', hook(p) == ''
      and own() == 'Plates' and not asks, own())
typed(p, AUTO, 'remote')
reads(p, AUTO)
check('a typed name with the words of an automatic title is the person\'s', own() == AUTO, own())

reset()
p = transcript()
reads(p, AUTO)
older(3600)
check('a title that changed when Claude Code possibly did not run: the person possibly typed it, so it stays',
      reads(p, 'Plates', on=False).endswith('possibly renamed it') and hook(p) == '' and not asks and own() == 'Plates'
      and reads(p, 'Plates') == '' and own() == 'Plates', (own(), rec()))
reset(record={'title': 'Plates', 'server_title': 'Plates', 'title_before': AUTO})
p = transcript()
check('... in a record from before this too, also after the next read', own() == 'Plates' and reads(p, 'Plates') == ''
      and own() == 'Plates' and hook(p) == '', (own(), rec()))

reset()
check("a custom-title line with no custom-title.json (an older Claude Code): the person's, unless the Kit gave it",
      hook(transcript('Press 2', 'Press 2 Labels')) == '' and hook(transcript('Press 2'), title='Press 2') == ''
      and hook(transcript(named='Press 2')) == '' and not asks, asks)

# --- the Kit's own name -----------------------------------------------------------------------------------------------
reset(auto='Press Board')
check("the hook's own name: a count, no model call", hook(transcript('Press Board')) == '' and not asks
      and eh.peek()['name_prompts'] == {CSE: 1}, eh.peek()['name_prompts'])
reset()
p = transcript(named='Press Board', by='hook')
got = [hook(p, title='Press Board') for _ in range(3)]
check("... with no record of it (an older link): the hook takes it as its own, and looks at the 3rd prompt",
      got == ['', '', ''] and len(asks) == 1 and asks[0][0] == nh.RENAMER and not eh.peek().get('handles'),
      (got, len(asks), eh.peek()))
reset(auto='Press Board')
p = transcript(named='Plates', by='remote', at=time.time() - 3600)
reads(p, 'Press Board')
check('a name of the Kit that came after the typed one, on the server: the Kit\'s', own() == ''
      and hook(p, title='Plates') == '' and eh.peek()['name_prompts'] == {CSE: 1}, own())
reset()
check('no name anywhere: named from the start', hook(transcript(), prompt='Fix the press 2 job board') == 'Press Board',
      asks)

reset(auto='Press Board')
p = transcript(named='Press Board', by='hook')
reads(p, 'Job board fix')
nh.time = types.SimpleNamespace(time=time.time, sleep=lambda secs: typed(p, 'Plates') if secs == 15 else None)
nh.push(CSE, 'Press Board')
check('the person renames it while the hook waits to set its name in the app: their name stays', renames == [], renames)
typed(p, 'Press Board', 'hook')
nh.time.sleep = lambda secs: None
nh.push(CSE, 'Press Board')
nh.time = time
check('... else the hook sets its name there', renames == [(CSE, 'Press Board')], renames)

# --- a session that another session started with --title ------------------------------------------------------------
TITLE = 'Kit · Live first, checks after'
SPEC = '[Sttark Claude Kit] Work in /tmp/kit.\n\nMake the checks faster.'


def given(**kv):
    return {CSE: dict({'cse': CSE, 'title': TITLE, 'start': '', 'work': '', 'auto': False, 'lead': LEAD,
                       'lead_title': 'Fabrica', 'at': time.time()}, **kv)}


reset(builders=given())
p = transcript(first=SPEC)
reads(p, TITLE)
got = [hook(p, prompt=q) for q in [SPEC] + [PEER + 'And the tests.'] * 14
       + ['<task-notification>done</task-notification>']]
check('--title with only messages from its lead: it keeps the title, with no model call',
      not any(got) and not asks and own() == '' and not eh.peek().get('handles'), (got, asks))
answers[:] = ['Sttark Claude Kit']
got = [hook(p, prompt=q) for q in ('<!-- reply 1 -->\n> The checks\n\nyes', PEER + 'Done.', 'drop it', PEER + 'Live.',
                                   'Now the names of sessions')]
check('--title, and the person talks with it: a look at the 3rd prompt that they typed',
      got == ['', '', '', '', 'Sttark Claude Kit'] and len(asks) == 1 and asks[0][0] == nh.RENAMER
      and f'Current name: {TITLE}' in asks[0][1] and '- Make the checks faster.' in asks[0][1] and pushed == [(CSE, 'Sttark Claude Kit')], (got, asks))
b = eh.peek()['builders'][CSE]
check('... its record has the new name, and the old one still counts as the Kit\'s',
      b['title'] == 'Sttark Claude Kit' and b['was'] == [TITLE] and own() == '', b)
answers[:] = ['KEEP']
got = [hook(p, title='Sttark Claude Kit', prompt=q) for q in ('a', 'b', PEER + 'c', 'c')]
check('... then the looks go on, at the 6th', got == ['', '', '', ''] and len(asks) == 2, (got, len(asks)))

reset(builders=given())
p = transcript(first=SPEC, lines=[user('Prompt %d' % i, origin={'kind': 'human'}) for i in range(6)])
answers[:] = ['Sttark Claude Kit']
check('--title, in a session that the person talked with before the Kit counted: a look at its next prompt',
      hook(p, prompt='yes') == 'Sttark Claude Kit' and hook(p, title='Sttark Claude Kit', prompt='go') == ''
      and len(asks) == 1, (asks, eh.peek()['name_prompts']))
reset(builders=given())
p = transcript(first=SPEC, named='Live first', by='remote')
check('--title, then renamed by the person: fixed', not any(hook(p, prompt='Prompt') for _ in range(12)) and not asks
      and eh.peek()['handles'] == ['Live first'], asks)
reset(builders=given(start='Fabrica · ', work='Live first', title='Fabrica · Live first'))
p = transcript()
check('--work: it keeps its title, also when the person talks with it', not any(hook(p, prompt='Prompt')
                                                                               for _ in range(12)) and not asks, asks)
reset(builders=given(done_at=time.time()))
check('a builder that is done keeps its title', not any(hook(p, prompt='Prompt') for _ in range(12)) and not asks, asks)

# --- what the hook tells the model of the work -----------------------------------------------------------------------
repo = os.path.join(TMP, 'home', 'press-board')
os.makedirs(os.path.join(repo, '.git'))
home, os.environ['HOME'] = os.environ.get('HOME', ''), os.path.join(TMP, 'home')
reset(builders={CHILD: {'cse': CHILD, 'lead': CSE, 'folder': '/x/plate-store', 'repo': '/x/plate-store', 'at': 1}})
p = transcript(lines=[{'type': 'assistant', 'message': {'role': 'assistant', 'content': [
    {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'cd ~/press-board && git log'}}]}}])
hook(p, prompt='And this?', cwd=os.path.join(TMP, 'home'))
check('a prompt that does not show the topic: the model gets the repositories of the session and of its builders',
      'Facts: the session works in the repository press-board; its builders work in plate-store.' in asks[0][1], asks)
reset()
hook(transcript(), prompt='And this?', cwd=os.path.join(TMP, 'home'))
check('... and no such line when there are none', 'Facts:' not in asks[0][1], asks)
os.environ['HOME'] = home

# --- handles from before --------------------------------------------------------------------------------------------
reset(record={'title': 'Stock advice', 'server_title': 'Stock advice'},
      builders=dict(given(cse=CHILD, title='press-board Builder')),
      handles=['Stock advice', 'press-board Builder', 'Fabrica', 'Roof plan', 'Press Board'])
other = 'cse_01TESTother00000000004'
with eh.state() as s:
    s.pop('handles_checked')
    s['sessions'][other] = {'title': 'Roof plan', 'server_title': 'Roof plan',
                            'transcript': transcript(named='Roof plan')}
hook(transcript(), prompt='Hello')
check('once: a handle from an automatic title or a builder\'s title goes; the person\'s, and one with no source, stay',
      eh.peek()['handles'] == ['Fabrica', 'Roof plan', 'Press Board'] and eh.peek().get('handles_checked'),
      eh.peek()['handles'])

print(f'\n{fails} failed' if fails else '\nall passed')
sys.exit(1 if fails else 0)
