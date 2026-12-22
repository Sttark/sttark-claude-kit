#!/usr/bin/python3
"""Tests that a builder follows its lead for At the usage limit and Levels Claude can pick (limit-hook.py leads(),
mode_from(), followers(), prune(); effort-hook.py range_from(); builder.py follows()), all on copies: a temp state
folder and log, a stand-in usage file, stand-in server events and a temp HOME. Nothing real is read or written, no
session is started and no model is called.

First tools/lead-settings-cases.json, the cases that tools/lead-settings-test.swift runs on Sources/Lead.swift too, so
the hooks and the app always give the same answer. Then real hook processes: a lead at hold 100% with Settings on
credits holds its builder, also at the builder's first step, before the Kit knows its transcript; a change on the lead
ends or starts a hold of its builder, in both kinds of hold; the builder's agents follow the builder. Then what
prune() keeps, what is logged, and the words and counts. Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/lead-settings-test.py
STTARK_TEST_HOOKS=<folder> runs it on other copies of the hooks, such as the ones of an older commit."""
import datetime, importlib.util, json, os, shutil, signal, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.environ.get('STTARK_TEST_HOOKS') or os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
HOOK = os.path.join(HOOKS, 'limit-hook.py')
T = tempfile.mkdtemp(prefix='lead-settings-test-')
HOME, KIT, LOG = os.path.join(T, 'home'), os.path.join(T, 'kit'), os.path.join(T, 'log')
USAGE, EVENTS = os.path.join(T, 'usage-standin.json'), os.path.join(T, 'events.json')
for k in [k for k in os.environ if k.startswith('CLAUDE')]:
    del os.environ[k]   # no real session's ids leak in
os.environ.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_LIMIT_TEST=USAGE, STTARK_LIMIT_EVENTS=EVENTS,
                  STTARK_LIMIT_TICK='0.3', STTARK_LIMIT_CLAIM_WAIT='0.6')
WORK = os.path.join(HOME, '.claude/projects/-tmp-work')
os.makedirs(WORK)
os.makedirs(KIT)
json.dump({'data': []}, open(EVENTS, 'w'))


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HOOKS, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


lh, eh, bd = load('limit-hook'), load('effort-hook'), load('builder')
failed = []


def check(name, ok, detail=''):
    """ok: a value, or a function, so a call that the hooks under test do not have fails its own case only."""
    if callable(ok):
        try:
            ok = ok()
        except Exception as x:
            ok, detail = False, repr(x)
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


# ---- the cases that the app's lookup is tested on too ----------------------------------------------------------
print('-- the same answers as the app')


def has_range(s, c):
    return eh.range_value(((s.get('sessions') or {}).get(c) or {}).get('effort_range'))


for case in json.load(open(os.path.join(HERE, 'lead-settings-cases.json')))['cases']:
    for c, want in case['want'].items():
        def got(s=case['state'], c=c):
            return {'limit': list(lh.mode_from(s, lh.sid_of_cse(c, s), c)), 'range': list(eh.range_from(s, c)),
                    'builders': [lh.followers(s, c, lh.has_mode), lh.followers(s, c, has_range)]}
        try:
            g = got()
        except Exception as x:
            g = repr(x)
        check(f'{case["name"]}: {c}', g == want, f'{g}, not {want}')

# ---- real hook processes ---------------------------------------------------------------------------------------
LEAD, BUILD, UPPER = 'cse_01LeadPress2Board', 'cse_01BuildRollCount', 'cse_01UpperLead'
L_SID, B_SID = 'aaaaaaaa-1111-4111-8111-000000000001', 'bbbbbbbb-2222-4222-8222-000000000002'


def transcript(sid):
    p = os.path.join(WORK, sid + '.jsonl')
    with open(p, 'w') as f:
        f.write('{"type":"assistant","message":{"model":"claude-sonnet-5-5","content":[]}}\n')
    return p


TP_L, TP_B = transcript(L_SID), transcript(B_SID)


def usage(five, credits=True):
    at = lambda s: (datetime.datetime.now().astimezone() + datetime.timedelta(seconds=s)).isoformat()
    u = {'extra_usage': {'is_enabled': credits, 'spend_limit_reached': False},
         'limits': [{'kind': 'session', 'percent': five, 'resets_at': at(3600), 'scope': None},
                    {'kind': 'weekly_all', 'percent': 40, 'resets_at': at(3 * 86400), 'scope': None}]}
    json.dump(u, open(USAGE + '.tmp', 'w'))
    os.replace(USAGE + '.tmp', USAGE)
    return u


def state(**kv):
    """A lead with one builder, both known by their transcripts; kv replaces a part."""
    s = {'sessions': {LEAD: {'title': 'Press 2 job board', 'transcript': TP_L},
                      BUILD: {'title': 'Press 2 job board · Roll count', 'transcript': TP_B}},
         'builders': {BUILD: {'cse': BUILD, 'lead': LEAD, 'at': time.time(), 'kind': 'server', 'title': 'Press 2 job board · Roll count'}},
         'limit_modes': {}}
    s.update(kv)
    json.dump(s, open(os.path.join(KIT, 'state.json'), 'w'))
    return s


def setting(mode, c=LEAD, sid=L_SID, at=None, **k):
    return {c: {'mode': mode, 'cse': c, 'sid': sid, 'set_at': time.time(), **({'at': at} if at else {}), **k}}


def logtext(clear=False):
    try:
        with open(LOG) as f:
            t = f.read()
    except OSError:
        t = ''
    if clear:
        open(LOG, 'w').close()
    return t


def run(args, stdin=None, env=None):
    return subprocess.run(['/usr/bin/python3', HOOK] + args, input=stdin, capture_output=True, text=True, cwd=T,
                          env=dict(os.environ, **(env or {})), timeout=30)


def data(event, sid, tp, **k):
    return json.dumps({'hook_event_name': event, 'session_id': sid, 'transcript_path': tp, 'cwd': '/tmp/work', **k})


def told(r):
    o = (json.loads(r.stdout) if r.stdout.strip() else {}).get('hookSpecificOutput', {})
    return o.get('permissionDecisionReason') or o.get('additionalContext') or ''


def start(args, stdin=None, env=None):
    p = subprocess.Popen(['/usr/bin/python3', HOOK] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, cwd=T, env=dict(os.environ, **(env or {})))
    p.stdin.write(stdin or '')
    p.stdin.close()
    return p


def until(cond, secs=30):
    """`secs` is only for a hook that never gets there: a busy computer may take long."""
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def stop(p):
    if p.poll() is None:
        p.send_signal(signal.SIGTERM)
        p.wait(30)


def rows():
    return lh.peek().get('limit_pauses') or {}


def edit(sid=B_SID, tp=TP_B, tuid='t1', **k):
    return data('PreToolUse', sid, tp, tool_name='Edit', tool_input={'file_path': '/tmp/x'}, tool_use_id=tuid, **k)


print('-- a builder\'s hold')
state(limit_credits_all=True, limit_modes=setting('hold', at=100))
usage(100)
p = start(['--hold'], edit(tuid='a1'))
check('lead at hold 100%, Settings on credits, usage at 100%: the builder\'s step is held with no reply',
      until(lambda: B_SID + '/a1' in rows()) and p.poll() is None and rows()[B_SID + '/a1'].get('at') == 100, rows())
r = run([], edit(tuid='a1'))
check('... and the plain hook adds nothing, so no model call', told(r) == '' and r.returncode == 0, r.stdout + r.stderr)
pa = start(['--hold'], edit(tuid='a2', agent_id='agentE'))
check('the builder\'s agent holds too', until(lambda: rows().get(B_SID + '/a2', {}).get('agent') == 'agentE') and pa.poll() is None, rows())
lh.set_mode(L_SID, LEAD, 'credits')
check('the lead goes to use credits: the builder\'s held step goes on', until(lambda: p.poll() is not None) and p.stdout.read() == '')
check('... and its agent\'s', until(lambda: pa.poll() is not None))
check('... the log says it was the lead\'s setting', 'resume bbbbbbbb the lead of this session is set to always use usage credits, after 0 min'
      in logtext(), logtext())
check('... nothing was stored for the builder', BUILD not in lh.peek()['limit_modes'])
r = run([], edit(tuid='a3'))
check('... and its next step runs', told(r) == '', told(r))
lh.set_mode(L_SID, LEAD, 'hold', 100)
p = start(['--hold'], edit(tuid='a4'))
check('the lead goes back to hold 100%: the builder\'s next step is held', until(lambda: B_SID + '/a4' in rows()), rows())
lh.set_mode(B_SID, BUILD, 'credits')
check('a setting of the builder\'s own ends it, with the lead at hold', until(lambda: p.poll() is not None))
lh.set_mode(B_SID, BUILD, 'follow')
p = start(['--hold'], edit(tuid='a5'))
check('follow again: it holds as its lead', until(lambda: B_SID + '/a5' in rows()), rows())
stop(p)
p = start(['--hold'], data('UserPromptSubmit', B_SID, TP_B, prompt='Add the plate sizes', prompt_id='m1'))
check('a message to the builder at 100% is held with no reply', until(lambda: B_SID + '/prompt-m1' in rows()) and p.poll() is None, rows())
lh.set_mode(L_SID, LEAD, 'follow')
check('the lead goes to Same as Settings, which uses credits: it goes on', until(lambda: p.poll() is not None))
check('... and the log does not say that the limit is clear', 'this session now follows the menu' in logtext()
      and 'which uses usage credits at the limit' in logtext(), logtext())

print('-- the hold with the one line')
state(limit_credits_all=True, limit_modes=setting('hold', at=80))
usage(85)
logtext(clear=True)
r = run([], edit(tuid='b1'))
check('lead at hold 80%, usage at 85%: the builder says the line and waits', 'This session holds at 80% usage' in told(r)
      and 'from its lead' in told(r), told(r))
check('... the line offers credits for the builder only', 'to set it to Always use credits' in told(r), told(r))
p = start(['wait', B_SID], env={'STTARK_LIMIT_CHUNK': '60'})
check('... its wait runs', until(lambda: B_SID in rows()) and p.poll() is None, rows())
lh.set_mode(L_SID, LEAD, 'hold', 90)
check('the lead goes to hold 90%: the wait ends and says why', until(lambda: p.poll() is not None)
      and 'GO ON: the lead of this session now holds at 90%' in p.stdout.read())
state(limit_modes=setting('credits'))
usage(100)
r = run([], edit(tuid='b2'))
check('lead on credits, Settings on hold, usage at 100%: the builder goes on', told(r) == '', told(r))
lh.set_mode(L_SID, LEAD, 'follow')
r = run([], edit(tuid='b3'))
check('the lead follows Settings: the builder stops at its next step', 'Usage limit reached' in told(r), told(r))
p = start(['wait', B_SID], env={'STTARK_LIMIT_CHUNK': '60'})
until(lambda: B_SID in rows())
lh.set_mode(L_SID, LEAD, 'credits')
check('... and a change on the lead to credits ends that wait too', until(lambda: p.poll() is not None)
      and 'GO ON: the lead of this session is set to always use usage credits' in p.stdout.read())

print('-- the first step of a builder')
s = state(limit_credits_all=True, limit_modes=setting('hold', at=100))
s['sessions'][BUILD].pop('transcript')
json.dump(s, open(os.path.join(KIT, 'state.json'), 'w'))
usage(100)
NEW = {'CLAUDE_CODE_SESSION_ID': B_SID, 'CLAUDE_CODE_BRIDGE_SESSION_ID': 'session_' + BUILD[4:]}
p = start(['--hold'], data('UserPromptSubmit', B_SID, TP_B, prompt='[Sttark Claude Kit] Work in /tmp/press', prompt_id='f1'), NEW)
check('a builder whose transcript the Kit does not know yet is held at its first prompt (its id from the environment)',
      until(lambda: B_SID + '/prompt-f1' in rows()) and p.poll() is None, rows())
stop(p)
BIN = os.path.join(T, 'bin')
os.makedirs(BIN)
with open(os.path.join(BIN, 'ps'), 'w') as f:
    f.write('#!/bin/sh\necho "claude --print --session-id %s --resume x"\n' % BUILD)
os.chmod(os.path.join(BIN, 'ps'), 0o755)
p = start(['--hold'], data('UserPromptSubmit', B_SID, TP_B, prompt='[Sttark Claude Kit] Work in /tmp/press', prompt_id='f2'),
          {'CLAUDE_CODE_SESSION_ID': B_SID, 'CLAUDE_PID': '4242', 'PATH': BIN + ':' + os.environ['PATH']})
check('... and with its id from its process', until(lambda: B_SID + '/prompt-f2' in rows()) and p.poll() is None, rows())
stop(p)

state(limit_modes=setting('hold', at=100))
NEXT, seen = 'cse_01NextBuilder', []


class Api:   # the sessions API, with nothing sent
    code = 200

    def create(self, env, title, model=''):
        return 200, NEXT, {}

    def say(self, cse, text):
        seen.append((lh.mode_from(lh.peek(), '', cse), (lh.peek()['builders'].get(cse) or {}).get('auto')))
        return self.code, 'm1', {}


bd.api, bd.server, bd.child, bd.hold_of = Api, lambda: ('env_01Test', ''), lambda cse, rows=None: [1], lambda cse, mid: None
bd.archive = lambda cse: (True, '')
PRESS = os.path.join(T, 'press-board')
os.makedirs(PRESS)
bd.start(PRESS, 'Count the rolls.', lead=LEAD)
check('claude-builder records the builder before its first prompt goes out, so it has its lead\'s setting then',
      seen == [(('hold', 100, LEAD), True)] and lh.peek()['builders'][NEXT].get('message') == 'm1', seen)
Api.code = 500
try:
    bd.start(PRESS, 'Count the rolls.', lead=LEAD)
except bd.Bad:
    pass
check('... and a start that fails leaves no record', NEXT not in lh.peek()['builders'])

print('-- what is kept')
OLD = time.time() - 60 * 86400


def pruned(builders, modes, sessions=None):
    ss = {c: {'app': {'archived': True}, 'at': OLD} for c in (LEAD, UPPER)}
    ss.update(sessions or {})
    s = {'builders': builders, 'limit_modes': json.loads(json.dumps(modes)), 'sessions': ss}
    lh.prune(s)
    return set(s['limit_modes'])


old = setting('hold', sid='', at=100, set_at=OLD)
up = setting('hold', UPPER, '', at=100, set_at=OLD)
one = {BUILD: {'cse': BUILD, 'lead': LEAD, 'at': OLD}}
check('prune: an archived lead\'s setting, 60 days old, stays while a builder is not done', pruned(one, old) == {LEAD}, pruned(one, old))
check('prune: it goes when its builder is done', pruned({BUILD: dict(one[BUILD], done_at=OLD)}, old) == set())
check('prune: it goes with no builder', pruned({}, old) == set())
chain = {BUILD: one[BUILD], LEAD: {'cse': LEAD, 'lead': UPPER, 'at': OLD, 'done_at': OLD}}
check('prune: the setting of the lead\'s own lead stays too, also when the one between is done', pruned(chain, up) == {UPPER})
by_sid = {L_SID: {'mode': 'hold', 'at': 100, 'sid': L_SID, 'set_at': OLD}}
os.utime(TP_L, (OLD, OLD))
lead_tp = {LEAD: {'transcript': TP_L, 'at': OLD, 'app': {'archived': True}}}
check('prune: ... and one kept under the lead\'s conversation', pruned(one, by_sid, lead_tp) == {L_SID} and pruned({}, by_sid, lead_tp) == set())

print('-- the log')
state(limit_modes=setting('hold', at=100))
logtext(clear=True)
check('the same setting on the builder as on its lead is a change', lh.set_mode(B_SID, BUILD, 'hold', 100, 'window') is True
      and 'mode   bbbbbbbb never use credits; hold at 100% (window)' in logtext(), logtext())
check('... a second time it is not', lh.set_mode(B_SID, BUILD, 'hold', 100, 'window') is False)
check('a return to follow logs that, never the lead\'s setting as its own', lh.set_mode(B_SID, BUILD, 'follow') is True
      and logtext().strip().endswith('mode   bbbbbbbb follow its lead (command)'), logtext())
eh.set_range(BUILD, 'low', 'medium')
eh.set_range(BUILD)
eh.set_range(LEAD, 'high', 'max')
eh.set_range(LEAD)
check('range: the builder is the same as its lead again, another session as Settings', f'range  {BUILD} same as its lead (command)' in logtext()
      and f'range  {LEAD} same as Settings (command)' in logtext(), logtext())

print('-- the words')


def more(n, **kv):
    """The lead with n builders that follow it, one with a setting and a range of its own, and one that is done."""
    s = state(**kv)
    for i in range(1, n):
        s['builders'][f'cse_01More{i}'] = {'cse': f'cse_01More{i}', 'lead': LEAD, 'at': 1}
    s['builders']['cse_01Own'] = {'cse': 'cse_01Own', 'lead': LEAD, 'at': 1}
    s['builders']['cse_01Done'] = {'cse': 'cse_01Done', 'lead': LEAD, 'at': 1, 'done_at': 2}
    s['limit_modes'] = {**s['limit_modes'], **setting('hold', 'cse_01Own', '', at=50)}
    s['sessions']['cse_01Own'] = {'title': 'Label sizes', 'effort_range': {'min': 'low', 'max': 'low'}}
    json.dump(s, open(os.path.join(KIT, 'state.json'), 'w'))
    return s


def cmd(*a):
    r = run(['mode', *a])
    return r.stdout.strip() + r.stderr.strip()


def rng(*a):
    r = subprocess.run(['/usr/bin/python3', os.path.join(HOOKS, 'effort-hook.py'), '--range', *a], capture_output=True, text=True)
    return r.stdout.strip() + r.stderr.strip()


usage(100)
more(3)
r = run([], edit(L_SID, TP_L, 'w1'))
check('the line at the limit on a lead names its 3 builders, for the money', 'Type use credits to set this session and its 3 builders to '
      'Always use credits and continue now.' in told(r), told(r))
r = run([], data('UserPromptSubmit', L_SID, TP_L, prompt='use credits', prompt_id='w2'))
check('the answer to "use credits" on a lead does too', 'This session and its 3 builders are now set to: always use credits. Name the builders too.'
      in told(r) and 'picking another item there undoes it' in told(r), told(r))
check('claude-limit-mode on the lead does too', cmd(LEAD) == 'Press 2 job board (aaaaaaaa): always use credits, for this session and its 3 builders', cmd(LEAD))
check('... and --list', 'always use credits, for this session and its 3 builders (set by typed' in cmd('--list'), cmd('--list'))
check('claude-limit-mode on a builder says where the setting comes from', cmd(BUILD) ==
      'Press 2 job board · Roll count (bbbbbbbb): same as its lead "Press 2 job board" (always use credits)', cmd(BUILD))
check('... its own', cmd('cse_01Own').endswith('never use credits; hold at 50%, its own setting'), cmd('cse_01Own'))
check('... and follow takes it off', cmd('cse_01Own', 'follow').endswith('same as its lead "Press 2 job board" (always use credits)')
      and cmd(LEAD).endswith('and its 4 builders'), cmd(LEAD))
more(1, limit_modes=setting('hold', at=80))
usage(85)
r = run([], edit(L_SID, TP_L, 'w3'))
check('one builder, and a hold at 80%', 'Type use credits to set it and its builder to Always use credits' in told(r), told(r))
r = run([], data('UserPromptSubmit', B_SID, TP_B, prompt='follow the menu', prompt_id='w4'))
check('"follow the menu" typed in a builder: Claude says whose setting it has', 'This session is now set to: same as its lead '
      '"Press 2 job board" (never use credits; hold at 80%).' in told(r), told(r))
s = more(1)
s['sessions'][LEAD]['effort_range'] = {'min': 'medium', 'max': 'xhigh'}
json.dump(s, open(os.path.join(KIT, 'state.json'), 'w'))
check('claude-effort-range on a builder says where its range comes from', rng(BUILD).endswith('same as its lead "Press 2 job board" (medium to xhigh)'), rng(BUILD))
check('... and on its lead that it counts for its builder', rng(LEAD).endswith('medium to xhigh, its own range, for this session and its builder'), rng(LEAD))
check('a pick that the lead\'s range moved says so', lambda: eh.ranged('low', 'low - Simple lookup', None, BUILD)[1]
      == "medium - Simple lookup [low->medium (lead's range medium-xhigh)]", lambda: eh.ranged('low', 'low - x', None, BUILD))
check('... in the lead itself it is the session\'s', eh.ranged('low', 'low - x', None, LEAD)[1].endswith('(session range medium-xhigh)]'))
check('... the model gets only those levels', 'medium, high, xhigh' in eh.ranged_rules(eh.RULES, None, BUILD))
check('a level the person picked on the lead is not in it', eh.level_range({'sessions': {LEAD: {'manual': True, 'level': 'max'}},
      'builders': s['builders'], 'effort_range': {'min': 'low', 'max': 'high'}}, BUILD) == ('low', 'high'))
s = state(limit_modes=setting('hold', at=100))
check('claude-builder, after a start: one line on what the builder follows', lambda: bd.follows(BUILD) == 'It follows its lead for two settings. '
      'At the usage limit: never use credits; hold at 100% (from its lead). Levels Claude can pick: low to max (from Settings).')
s['builders'][BUILD]['lead'] = ''
json.dump(dict(s, limit_credits_all=True), open(os.path.join(KIT, 'state.json'), 'w'))
check('... with no lead', lambda: bd.follows(BUILD) == 'It has no lead, so it follows Settings. At the usage limit: use credits (from Settings). '
      'Levels Claude can pick: low to max (from Settings).')

shutil.rmtree(T, ignore_errors=True)
print(f'\n{len(failed)} failed' if failed else '\nall passed')
sys.exit(1 if failed else 0)
