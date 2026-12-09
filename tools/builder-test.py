#!/usr/bin/python3
"""Tests claude-builder and claude-send (Resources/hooks/builder.py) on copies: a temp state folder and log, a temp home
(HOME, so ~/.local/bin and ~/.claude are test folders), a copy of ~/.claude.json (STTARK_CLAUDE_JSON) and a stand-in for
Claude Code (STTARK_CHAT_CLAUDE) that records its command line, writes the new session's conversation with its first
prompt, and records a Remote Control link, as Claude Code does. The builders run in real screens with test ids
(kit-<random>), quit at the end with the Kit's own quit_screen(). claude-send's start (wait.py bring_back()) is replaced
by a recorder, so no session starts or changes. No model is called, and no real session, server or ~/.claude.json is
touched. Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/builder-test.py"""
import contextlib, importlib.util, io, json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
T = os.path.realpath(tempfile.mkdtemp(prefix='builder-test-'))  # Claude Code records a folder by its real path
HOME = os.path.join(T, 'home')
KIT, LOG, CJ = os.path.join(T, 'kit'), os.path.join(T, 'log'), os.path.join(T, 'claude.json')
CDIR = os.path.join(HOME, '.claude')
RUNS, FAKE = os.path.join(T, 'runs.jsonl'), os.path.join(T, 'claude')
REPO, OTHER = os.path.join(T, 'press-board'), os.path.join(T, 'other-repo')
for d in (KIT, os.path.join(CDIR, 'projects'), os.path.join(CDIR, 'sessions'), REPO, OTHER):
    os.makedirs(d)
for r in (REPO, OTHER):
    subprocess.run(['git', 'init', '-q', r], check=True)
with open(CJ, 'w') as f:
    json.dump({'projects': {}}, f)
for k in ('CLAUDE_PID', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_CODE_BRIDGE_SESSION_ID'):
    os.environ.pop(k, None)
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_CLAUDE_JSON=CJ, STTARK_CHAT_CLAUDE=FAKE,
                  STTARK_CLAUDE_DIR=CDIR, STTARK_BUILDER_WAIT='20', HOME=HOME)

with open(FAKE, 'w') as f:  # the stand-in for Claude Code
    f.write(f'''#!/usr/bin/python3
import json, os, re, sys, time
args = sys.argv[1:]
cid, cwd = args[args.index('--session-id') + 1], os.getcwd()
with open({RUNS!r}, 'a') as f:
    f.write(json.dumps({{'cid': cid, 'cwd': cwd, 'args': args}}) + '\\n')
title = args[args.index('--name') + 1]
proj = os.path.join({CDIR!r}, 'projects', re.sub(r'[^A-Za-z0-9]', '-', cwd))
os.makedirs(proj, exist_ok=True)
tp = os.path.join(proj, cid + '.jsonl')
link = 'session_01Test' + cid.replace('-', '')[:16]
with open(tp, 'a') as f:  # as Claude Code writes it: the first prompt, then the link
    f.write(json.dumps({{'type': 'user', 'sessionId': cid, 'cwd': cwd, 'message': {{'role': 'user', 'content': args[-1]}}}}) + '\\n')
    if 'NoLink' not in title:
        f.write(json.dumps({{'type': 'bridge-session', 'sessionId': cid, 'bridgeSessionId': link}}, separators=(',', ':')) + '\\n')
print('Remote Control connected', flush=True)
time.sleep(300)
''')
os.chmod(FAKE, 0o755)


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HOOKS, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


b = load('builder', 'builder.py')
eh = b.e


def no_api(*a, **k):
    raise AssertionError('the test called the Claude API')


eh.api = no_api
failed, cids = [], []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


def log_text():
    try:
        return open(LOG).read()
    except OSError:
        return ''


def runs():
    try:
        return [json.loads(l) for l in open(RUNS)]
    except OSError:
        return []


def state():
    return json.load(open(os.path.join(KIT, 'state.json')))


def out_of(fn, *a):
    o, er = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(er):
        code = fn(*a)
    return code, o.getvalue(), er.getvalue()


# a lead session and a target session that this Mac knows (the app's list in the state file)
LEAD_SID, LEAD = '11111111-2222-4333-8444-555555555555', 'cse_01LeadPressBoardAbc'
TGT_SID, TGT = 'abcdef12-3456-4789-8abc-def012345678', 'cse_01TargetJobBoardXyz'
TWIN_SID, TWIN = 'abcdef99-0000-4000-8000-000000000000', 'cse_01TwinSessionQrs'
sessions = {}
for sid, cse, title in ((LEAD_SID, LEAD, 'Press 2 job board'), (TGT_SID, TGT, 'Press 2 Builder'),
                        (TWIN_SID, TWIN, 'Supplier quote')):
    proj = os.path.join(CDIR, 'projects', '-test-' + sid[:4])
    os.makedirs(proj, exist_ok=True)
    tp = os.path.join(proj, sid + '.jsonl')
    with open(tp, 'w') as f:
        f.write(json.dumps({'type': 'user', 'cwd': REPO, 'message': {'role': 'user', 'content': 'hello'}}) + '\n')
    sessions[cse] = {'title': title, 'transcript': tp}
with open(os.path.join(KIT, 'state.json'), 'w') as f:
    json.dump({'sessions': sessions}, f)

try:
    # --- claude-builder: the start ----------------------------------------------------------------------------------
    os.environ.update(CLAUDE_CODE_SESSION_ID=LEAD_SID, CLAUDE_CODE_BRIDGE_SESSION_ID='session_' + LEAD[4:])
    spec = os.path.join(T, 'spec.md')
    with open(spec, 'w') as f:
        f.write('Add the roll count to the press 2 board. Done when the page shows it.\n')
    code, out, err = out_of(b.builder_main, [REPO, spec])
    r = runs()[-1] if runs() else {}
    cid, args = r.get('cid', ''), r.get('args', [])
    cids.append(cid)
    title = 'press-board Builder'
    check('the builder starts with exit 0', code == 0, out + err)
    check('a new session: --session-id with a fresh UUID, no --resume',
          bool(b.load('limit-hook').UUID.fullmatch(cid)) and '--resume' not in args, args)
    check('its title is "<project> Builder" when no --title, as --name and --remote-control',
          args[args.index('--name') + 1] == title and args[args.index('--remote-control') + 1] == title, args)
    check('it runs in the folder, with bypass permissions', r.get('cwd') == REPO
          and args[args.index('--permission-mode') + 1] == 'bypassPermissions', r)
    hold = json.loads(args[args.index('--settings') + 1]) if '--settings' in args else {}
    check('its first turn waits for the connectors (connector_hold())',
          hold == json.loads(eh.connector_hold()), args)
    cj = json.load(open(CJ))
    check('its folder is trusted first, and the first-run questions answered',
          (cj['projects'].get(REPO) or {}).get('hasTrustDialogAccepted') is True and cj.get('hasCompletedOnboarding') is True, cj)
    first = args[-1]
    check('the first prompt: the builder, the skill, the lead id and title, claude-send, then the spec',
          first.startswith('[Sttark Claude Kit] You are the builder. Load the sttark-lead-and-builder skill. Your lead is '
                           f'the session "Press 2 job board" ({LEAD}); report to it with claude-send {LEAD} "<message>".')
          and first.rstrip().endswith('Done when the page shows it.'), first)
    link = 'cse_01Test' + cid.replace('-', '')[:16]
    check('it prints the Remote Control id, the title and the screen', f'session: {link}' in out and title in out
          and f'screen: kit-{cid[:8]}' in out, out)
    check('it runs in a screen named kit-<first 8 of its id>', bool(eh.screen_ids('kit-' + cid[:8])))
    s = state()
    a = ((s.get('keep') or {}).get('alone') or {}).get(link) or {}
    check('the Kit keeps it running on its own (keep.alone, own)', a.get('own') is True and a.get('title') == title, a)
    bd = (s.get('builders') or {}).get(cid) or {}
    check('the state remembers the builder, its repo and lead', bd.get('cse') == link and bd.get('repo') == REPO
          and bd.get('lead') == LEAD and bd.get('lead_title') == 'Press 2 job board', bd)
    check('its title is in the session record', ((s['sessions'].get(link)) or {}).get('title') == title)
    typed = (s.get('typed') or {}).get(link) or []
    check('its first prompt is kept until the session answers (typed)', len(typed) == 1
          and typed[0].get('source') == 'claude-builder', typed)
    sw = json.load(open(os.path.join(KIT, 'same-work.json')))
    check('One session for the same work never asks in a builder', cid in sw.get('checked', {}), sw)
    lt = log_text()
    check('logged: builder start and builder link', f'builder start  {cid[:8]} "{title}"' in lt
          and f'builder link   {link} "{title}" is up' in lt, lt[-600:])

    # --title, --lead and --model
    code, out, err = out_of(b.builder_main, [OTHER, 'Fix the quote page.', '--title', 'Quote Builder', '--lead', TWIN,
                                            '--model', 'sonnet'])
    r2 = runs()[-1]
    cids.append(r2['cid'])
    a2 = r2['args']
    check('--title, --lead and --model go in', code == 0 and a2[a2.index('--name') + 1] == 'Quote Builder'
          and a2[a2.index('--model') + 1] == 'sonnet' and f'"Supplier quote" ({TWIN})' in a2[-1], (code, err, a2))
    code, out, err = out_of(b.builder_main, [OTHER, 'x', '--model', 'bad model; rm'])
    check('a bad model name is refused', code == 1 and 'not a model name' in err, err)
    code, out, err = out_of(b.builder_main, [HOME, 'x'])
    check('the home folder is refused', code == 1 and 'home folder' in err, err)
    code, out, err = out_of(b.builder_main, [os.path.join(T, 'nope'), 'x'])
    check('a folder that is not there is refused', code == 1 and 'no folder' in err, err)
    code, out, err = out_of(b.builder_main, [REPO, '   '])
    check('an empty spec is refused', code == 1 and 'empty' in err, err)
    code, out, err = out_of(b.builder_main, [REPO, 'x', '--lead', 'cse_01NoSuchLeadSession123'])
    check('an unknown --lead is refused', code == 1 and 'no session' in err, err)

    # no link in time
    b.LINK_WAIT = 3
    n = len(runs())
    code, out, err = out_of(b.builder_main, [REPO, 'x', '--title', 'NoLink Builder'])
    cids.append(runs()[-1]['cid'] if len(runs()) > n else '')
    check('no link in time: exit 1, says so, logs nolink', code == 1 and 'no Remote Control link' in err
          and 'builder nolink' in log_text(), err)
    b.LINK_WAIT = 20

    # --- claude-builder --list ---------------------------------------------------------------------------------------
    code, out, err = out_of(b.builder_main, ['--list'])
    check('--list prints each builder that runs, with its id and title', code == 0 and link in out and title in out
          and 'Quote Builder' in out and ' runs ' in out, out)
    code, out, err = out_of(b.builder_main, ['--list', REPO])
    check('--list <folder> prints only that repository\'s builders', link in out and 'Quote Builder' not in out, out)
    os.makedirs(os.path.join(REPO, 'sub'))
    code, out, err = out_of(b.builder_main, ['--list', os.path.join(REPO, 'sub')])
    check('--list <a folder inside the repository> finds it too', link in out, out)
    with eh.state() as st:
        st['sessions'].setdefault(link, {})['app'] = {'archived': True}
    code, out, err = out_of(b.builder_main, ['--list', REPO])
    check('an archived builder is not listed', link not in out and title not in out, out)
    check('a builder with no link yet, whose screen runs, is listed as such', '(no link yet)  NoLink Builder  runs' in out, out)
    with eh.state() as st:
        st['sessions'][link].pop('app')

    # --- claude-send ---------------------------------------------------------------------------------------------------
    sw_mod = b.load('same-work')
    sent, mode = [], {'busy': False}

    def fake_bring_back(w, prompt):
        if mode['busy']:
            raise RuntimeError('busy')
        sent.append((w, prompt))
        return True
    sw_mod.bring_back = fake_bring_back
    real_load = b.load
    b.load = lambda name: sw_mod if name == 'same-work' else real_load(name)
    sw_mod.elsewhere = lambda cid, live: False
    me = {'sid': LEAD_SID, 'cse': LEAD, 'title': 'Press 2 job board'}
    line = f'[Sttark Claude Kit] A message from the session "Press 2 job board" ({LEAD}), not from the person. ' \
           f'Answer with claude-send {LEAD} "<message>".'
    for form in (TGT, 'session_' + TGT[4:], TGT_SID, TGT_SID[:8], 'press 2 BUILDER'):
        sent.clear()
        try:
            res, why, t = b.send(form, 'The spec is live.', me)
        except b.Bad as x:
            res, t = 'error: %s' % x, {}
        w, p = sent[0] if sent else ({}, '')
        check(f'claude-send {form}: typed into the target', res == 'typed' and w.get('cse') == TGT
              and w.get('transcript') == sessions[TGT]['transcript'] and w.get('source') == 'claude-send', (res, w))
    check('the message starts with the sender line (title and id), then the text',
          p.split('\n')[0] == line and p.split('\n\n', 1)[1].strip() == 'The spec is live.', p)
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
    sent.clear()
    os.environ.update(CLAUDE_CODE_SESSION_ID=LEAD_SID, CLAUDE_CODE_BRIDGE_SESSION_ID='session_' + LEAD[4:])
    code, out, err = out_of(b.send_main, [TGT, msg])
    check('claude-send <session> <file>: the file\'s text, the sender from this session, exit 0, "Typed in"',
          code == 0 and out.startswith('Typed in:') and sent and sent[0][1].startswith(line)
          and 'CI fails on the lint step.' in sent[0][1], (code, out, err))

    # a session in a turn: the message waits, and the next one goes after it
    mode['busy'] = True
    sent.clear()
    code, out, err = out_of(b.send_main, [TGT, 'first'])
    code2, out2, err2 = out_of(b.send_main, [TGT, 'second'])
    q = sw_mod.read()['queue']
    check('a session in a turn: exit 0, "Queued", the message waits in the queue', code == 0 and out.startswith('Queued:')
          and len([x for x in q.values() if x['target']['cse'] == TGT]) == 2, (out, q.keys()))
    check('a message waits behind one sent before, in order', code2 == 0 and 'sent before' in out2, out2)
    sw_mod.deliver()
    check('the minute check holds the next message while the first waits', len(sent) == 0
          and len(sw_mod.read()['queue']) == 2)
    mode['busy'] = False
    sw_mod.deliver()
    texts = [p.split('\n\n', 1)[1].strip() for _, p in sent]
    check('when the turn ends, the minute check sends both, in order', texts == ['first', 'second']
          and not sw_mod.read()['queue'], texts)
    check('logged as a message, not as a first prompt',
          'got a message from Press 2 job board, which waited' in log_text(), log_text()[-400:])
    sw_mod.DRY = True
    res, why, t = b.send(TGT, 'dry', me)
    check('STTARK_SAME_DRY sends nothing', res == 'typed' and 'dry' in why, why)
    sw_mod.DRY = False

    # the commands' names
    bin_ = os.path.join(T, 'bin')
    os.makedirs(bin_)
    for name in ('claude-builder', 'claude-send'):
        os.symlink(os.path.join(HOOKS, 'builder.py'), os.path.join(bin_, name))
        p = subprocess.run([os.path.join(bin_, name), '--help'], capture_output=True, text=True)
        check(f'{name} --help prints its own usage', p.returncode == 0 and p.stdout.startswith(f'usage: {name} '), p.stdout[:80])

    # --- the links in ~/.local/bin ----------------------------------------------------------------------------------
    ih = load('ih', 'install-hooks.py')
    ih.set_links(True)
    hb = os.path.join(HOME, '.local/bin')
    check('install puts claude-builder and claude-send in ~/.local/bin, linked to builder.py',
          all(os.path.realpath(os.path.join(hb, n)) == os.path.realpath(os.path.join(HOOKS, 'builder.py'))
              for n in ('claude-builder', 'claude-send')), os.listdir(hb))
    ih.set_links(False)
    check('--remove takes them out', not any(os.path.lexists(os.path.join(hb, n)) for n in ('claude-builder', 'claude-send')),
          os.listdir(hb))
finally:
    for c in cids:
        if c:
            eh.quit_screen('kit-' + c[:8])
    left = [c for c in cids if c and eh.screen_ids('kit-' + c[:8])]
    check('quit_screen() ends every test screen', not left, left)

print('\n%d failed' % len(failed) if failed else '\nall passed')
sys.exit(1 if failed else 0)
