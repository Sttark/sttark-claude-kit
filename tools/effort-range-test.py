#!/usr/bin/python3
"""Tests the person's range of levels for Auto effort (`effort_range` in the state file, the Settings row "Levels
Claude can pick") in Resources/hooks/effort-hook.py: level_range(), clamp(), ranged_rules(), ranged(), and the picks
that use them: the check at a prompt (on_prompt), the check at 10, 25 and 50 steps (on_tool), an agent's level
(on_agent) and the level for a prompt the Kit types in (wait.py pick_level()). Also what the range never changes: a
level the person picks (set_level), a session on Manual. Then a session's own range (`effort_range` in its record),
which beats the range in Settings for its picks and its agents' and falls back to it when absent or bad, and the
command claude-effort-range (effort-hook.py --range, and the link name). On copies: a temp state folder, log and HOME. The model
check, the send to the server and the read of the transcript are stand-ins, so no model is called and no session is
changed. Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/effort-range-test.py"""
import importlib.util, json, os, shutil, sys, tempfile, time


def exec_done(pid, word=b'time.sleep'):
    """Linux: wait until the stand-in's /proc/<pid>/cmdline is its own, not the test's from before its exec."""
    end = time.time() + 5
    while time.time() < end:
        try:
            if word in open('/proc/%d/cmdline' % pid, 'rb').read():
                return
        except OSError:
            pass
        time.sleep(0.02)

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
T = tempfile.mkdtemp(prefix='effort-range-test-')
HOME, KIT, LOG = (os.path.join(T, x) for x in ('home', 'kit', 'log'))
for k in [k for k in os.environ if k.startswith('CLAUDE') or k == 'STTARK_WAIT_LEVEL']:
    del os.environ[k]
os.environ.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_EFFORT_DRY='1')
os.makedirs(KIT)
os.makedirs(os.path.join(HOME, '.claude'))


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HOOKS, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


eh = load('effort-hook')
wait = load('wait')
failed = []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


answer = {'v': ('low', 'low - Simple lookup.')}
asked = []  # the system prompt each model check got
sent = []


def judge(ask, system=eh.RULES):
    asked.append(system)
    return answer['v']


eh.judge = judge
eh.send = lambda sid, level: (sent.append((sid, level)) or (200, 'ok', 'rid-1'))
eh.by_hand = lambda sid, why, d=None: False
eh.typed_waits = lambda sid: None
eh.session_process = lambda: (None, '')
eh.title_later = lambda sid, x: None
eh.time.sleep = lambda s: None
SID = 'cse_01TESTrange'
TP = os.path.join(T, 'projects', 'f46255ef-0000.jsonl')
turns = {'n': 0}


def turn(calls=10):  # a new turn each time, so the check at 10 steps runs again
    turns['n'] += 1
    return (f'turn-{turns["n"]}', 'Fix the press job report', calls, 0, '(steps)')


eh.turn_so_far = lambda path: turn()


def state(level='high', rng=None, **x):
    s = {'sessions': {SID: dict({'level': level}, **x)}}
    if rng is not None:
        s['effort_range'] = rng
    with open(eh.STATE, 'w') as f:
        json.dump(s, f)
    del sent[:]
    del asked[:]
    del eh.RANGE_LOGGED[:]


def session():
    return json.load(open(eh.STATE))['sessions'][SID]


def last_log():
    try:
        return open(LOG).read().strip().splitlines()[-1]
    except (OSError, IndexError):
        return ''


def log_lines():
    try:
        return open(LOG).read().strip().splitlines()
    except OSError:
        return []


def prompt(level, ans):
    answer['v'] = (level, ans)
    eh.on_prompt({'prompt': 'Check the label stock order', 'transcript_path': TP}, SID)


def recheck(level, ans, now='high'):
    answer['v'] = (level, ans)
    eh.on_tool({'tool_name': 'Bash', 'transcript_path': TP, 'effort': {'level': now}}, SID)


def agent(level, ans):
    answer['v'] = (level, ans)
    ti = {'description': 'Find the press files', 'prompt': 'List the press job files.', 'subagent_type': 'Explore'}
    out = eh.on_agent({'hook_event_name': 'PreToolUse', 'tool_name': 'Agent', 'tool_input': ti,
                       'effort': {'level': 'high'}, 'session_id': 'f46255ef-0000', 'cwd': T,
                       'transcript_path': TP, 'tool_use_id': 'toolu_range%d' % len(log_lines())}, SID)
    return (((out or {}).get('hookSpecificOutput') or {}).get('updatedInput') or {}).get('effort')


MID = {'min': 'medium', 'max': 'xhigh'}

# The full range: no key, and what the model sees and picks stays as it was
state()
check('no key: every level', eh.level_range() == ('low', 'max'), eh.level_range())
check('the full range: RULES and RECHECK unchanged, byte for byte',
      eh.ranged_rules(eh.RULES) is eh.RULES and eh.ranged_rules(eh.RECHECK) is eh.RECHECK)
state(rng={'min': 'low', 'max': 'max'})
check('a key with the full range: RULES unchanged', eh.ranged_rules(eh.RULES) is eh.RULES)
state()
prompt('low', 'low - Simple lookup.')
check('no key: a prompt check picks low', sent == [(SID, 'low')] and asked == [eh.RULES], (sent, asked))
check('no key: the log line is as before', last_log().endswith('change cse_01TESTrange high->low (0.0s) low - Simple lookup. | Check the label stock order'), last_log())
check('no key: the stored reason is as before', session().get('reason') == 'Simple lookup.', session())
state()
prompt('max', 'max - Earlier fixes failed.')
check('no key: a prompt check picks max', sent == [(SID, 'max')], sent)
state()
recheck('low', 'low - Only repeat edits left.')
check('no key: a recheck lowers to low', sent == [(SID, 'low')] and asked == [eh.RECHECK] and 'lower  cse_01TESTrange high->low at 10 steps' in last_log(), (sent, last_log()))
state()
check('no key: an agent starts at low', agent('low', 'low - Simple file search.') == 'low', last_log())

# A narrow range: the model is told, and every Auto pick goes into it
state(rng=MID)
check('medium-xhigh: the range', eh.level_range() == ('medium', 'xhigh'), eh.level_range())
check('medium-xhigh: clamp', [eh.clamp(x) for x in eh.LEVELS] == ['medium', 'medium', 'high', 'xhigh', 'xhigh'])
rules = eh.ranged_rules(eh.RULES)
check('medium-xhigh: RULES plus one line that names the levels',
      rules.startswith(eh.RULES) and rules[len(eh.RULES):].count('\n') == 2
      and 'only these levels: medium, high, xhigh.' in rules, rules[len(eh.RULES):])
prompt('low', 'low - Simple lookup.')
check('prompt: low -> medium is sent', sent == [(SID, 'medium')], sent)
check('prompt: the model saw the range', asked and asked[0] != eh.RULES and 'medium, high, xhigh' in asked[0])
check('prompt: the log shows both', last_log().endswith(
    'change cse_01TESTrange high->medium (0.0s) medium - Simple lookup. [low->medium (range medium-xhigh)] | Check the label stock order'), last_log())
check('prompt: the stored reason shows both', session().get('reason') == 'Simple lookup. [low->medium (range medium-xhigh)]'
      and session().get('level') == 'medium' and session().get('sent') == 'medium', session())
state(rng=MID)
prompt('max', 'max - Earlier fixes failed.')
check('prompt: max -> xhigh is sent', sent == [(SID, 'xhigh')] and '[max->xhigh (range medium-xhigh)]' in last_log(), (sent, last_log()))
state(level='xhigh', rng=MID)
prompt('max', 'max - Earlier fixes failed.')
check('prompt: max at a session on xhigh -> keep xhigh, nothing sent', sent == [] and 'keep   cse_01TESTrange xhigh' in last_log()
      and '[max->xhigh (range medium-xhigh)]' in last_log(), (sent, last_log()))
state(rng=MID)
prompt('high', 'high - Multi-step change.')
check('prompt: a pick in the range is as before', sent == [] and last_log().endswith('keep   cse_01TESTrange high (0.0s) high - Multi-step change. | Check the label stock order'), (sent, last_log()))

state(rng=MID)
recheck('low', 'low - Only repeat edits left.')
check('recheck: low -> medium', sent == [(SID, 'medium')] and 'lower  cse_01TESTrange high->medium at 10 steps' in last_log()
      and '[low->medium (range medium-xhigh)]' in last_log(), (sent, last_log()))
check('recheck: the model saw the range', asked and asked[0].startswith(eh.RECHECK) and asked[0] != eh.RECHECK)
state(level='xhigh', rng=MID)
recheck('max', 'max - Still stuck at xhigh.', now='xhigh')
check('recheck: max for a task stuck at xhigh stays xhigh (the range wins)', sent == []
      and 'steady cse_01TESTrange xhigh at 10 steps' in last_log() and '[max->xhigh (range medium-xhigh)]' in last_log(), (sent, last_log()))

state(rng=MID)
check('agent: low -> medium', agent('low', 'low - Simple file search.') == 'medium'
      and 'Explore ->medium' in last_log() and '[low->medium (range medium-xhigh)]' in last_log(), last_log())
check("agent: its entry's reason shows both", session()['agents'][-1].get('reason') == 'Simple file search. [low->medium (range medium-xhigh)]', session()['agents'][-1])
check('agent: max -> xhigh', agent('max', 'max - Deep design work.') == 'xhigh', last_log())

# A session out of the range moves in at its next check
state(level='low', rng=MID)
prompt('low', 'low - Simple lookup.')
check('a session at low moves to medium at its next prompt', sent == [(SID, 'medium')] and 'low->medium' in last_log(), (sent, last_log()))
state(level='max', rng=MID)
prompt('max', 'max - Earlier fixes failed.')
check('a session at max moves to xhigh at its next prompt', sent == [(SID, 'xhigh')] and 'max->xhigh' in last_log(), (sent, last_log()))
state(level='low', rng=MID)
recheck('low', 'low - Only repeat edits left.', now='low')
check('a session at low moves to medium at its next recheck', sent == [(SID, 'medium')] and 'raise  cse_01TESTrange low->medium' in last_log(), (sent, last_log()))

# What the range never changes
state(rng=MID)
check("set_level('low') still sets low", eh.set_level(SID, 'low') == 0 and sent == [(SID, 'low')]
      and session().get('level') == 'low' and session().get('manual') is True, (sent, session()))
state(rng=MID)
check("set_level('max') still sets max", eh.set_level(SID, 'max') == 0 and sent == [(SID, 'max')], sent)
state(level='low', rng=MID, manual=True)
prompt('max', 'max - Earlier fixes failed.')
check('Manual: no check, no send, level left at low', sent == [] and asked == [] and session().get('level') == 'low'
      and 'manual cse_01TESTrange left at low' in last_log(), (sent, last_log()))
state(level='max', rng=MID, manual=True)
recheck('low', 'low - Only repeat edits left.', now='max')
check('Manual: no recheck, level left at max', sent == [] and asked == [] and session().get('level') == 'max', (sent, session()))
state(level='low', rng=MID, manual=True)
check('Manual: an agent is left at its level', agent('high', 'high - x') is None and 'left at' in last_log(), last_log())
state(level='low', rng=MID)
with open(eh.STATE) as f:
    s = json.load(f)
s['paused'] = True
with open(eh.STATE, 'w') as f:
    json.dump(s, f)
prompt('max', 'max - x')
check('Auto effort paused: no check, no send', sent == [] and asked == [] and 'paused cse_01TESTrange left at low' in last_log(), last_log())

# Bad values: the full range, and one error line in a run
for bad in ({'min': 'xhigh', 'max': 'medium'}, {'min': 'medium'}, {'max': 'high'}, {'min': 'mid', 'max': 'high'},
            {'min': 'medium', 'max': 7}, 'medium', ['medium', 'xhigh'], None):
    state(rng=bad) if bad is not None else None
    if bad is None:  # the key there, null
        with open(eh.STATE, 'w') as f:
            json.dump({'sessions': {SID: {'level': 'high'}}, 'effort_range': None}, f)
        del eh.RANGE_LOGGED[:]
    before = len(log_lines())
    ok = eh.level_range() == ('low', 'max') and eh.ranged_rules(eh.RULES) is eh.RULES and eh.clamp('low') == 'low'
    eh.level_range()
    new = log_lines()[before:]
    want = 0 if bad is None else 1
    check(f'bad range {json.dumps(bad)}: the full range, {want} error line', ok and len(new) == want
          and all(x[20:].startswith('error  Levels Claude can pick: effort_range') for x in new), new)
state(rng={'min': 'xhigh', 'max': 'medium'})
prompt('low', 'low - Simple lookup.')
check('bad range: a prompt check picks low as with no key', (SID, 'low') in sent and '(range' not in last_log(), (sent, last_log()))

# wait.py pick_level(): the level a prompt the Kit types in starts at (the stand-in check, STTARK_WAIT_LEVEL)
os.environ['STTARK_WAIT_LEVEL'] = 'low'
state(rng=MID)
lv, why = wait.pick_level(eh, SID, TP, 'Check the label stock order')
check('typed prompt: low -> medium', lv == 'medium' and why == 'a test level [low->medium (range medium-xhigh)]', (lv, why))
os.environ['STTARK_WAIT_LEVEL'] = 'max'
lv, why = wait.pick_level(eh, SID, TP, 'x')
check('typed prompt: max -> xhigh', lv == 'xhigh', (lv, why))
state()
lv, why = wait.pick_level(eh, SID, TP, 'x')
check('typed prompt, no key: max as before', (lv, why) == ('max', 'a test level'), (lv, why))
del os.environ['STTARK_WAIT_LEVEL']

# The session's own range (effort_range in its record): it replaces the range in Settings for the session and for each
# agent it starts, and is not cut to the range in Settings
OWN = {'min': 'high', 'max': 'max'}
state(rng=MID, effort_range=OWN)
check('own range beats Settings', eh.range_of(None, SID) == ('high', 'max', 'session range') and eh.level_range(None, SID) == ('high', 'max'),
      eh.range_of(None, SID))
check('own range: another session still has the Settings range', eh.range_of(None, 'cse_01OTHER') == ('medium', 'xhigh', 'range'))
check('own range: no session given, the Settings range', eh.level_range() == ('medium', 'xhigh'))
check('own range: the model is told the session\'s levels', 'only these levels: high, xhigh, max.' in eh.ranged_rules(eh.RULES, None, SID))
prompt('low', 'low - Simple lookup.')
check('own range: prompt low -> high, not medium', sent == [] and session().get('level') == 'high'
      and '[low->high (session range high-max)]' in last_log() and 'keep   cse_01TESTrange high' in last_log(), (sent, last_log()))
check('own range: the stored reason says session range', session().get('reason') == 'Simple lookup. [low->high (session range high-max)]', session())
state(rng=MID, effort_range=OWN)
prompt('max', 'max - Earlier fixes failed.')
check('own range: prompt max stays max, over the Settings range', sent == [(SID, 'max')] and '(range' not in last_log(), (sent, last_log()))
state(level='max', rng=MID, effort_range=OWN)
recheck('medium', 'medium - Only repeat edits left.', now='max')
check('own range: recheck medium -> high', sent == [(SID, 'high')] and 'lower  cse_01TESTrange max->high at 10 steps' in last_log()
      and '[medium->high (session range high-max)]' in last_log(), (sent, last_log()))
check('own range: the recheck model saw the session levels', asked and 'high, xhigh, max' in asked[0])
state(rng=MID, effort_range=OWN)
check("own range: the session's agent low -> high", agent('low', 'low - Simple file search.') == 'high'
      and 'Explore ->high' in last_log() and '[low->high (session range high-max)]' in last_log(), last_log())
check("own range: its agent's entry says session range", session()['agents'][-1].get('reason') == 'Simple file search. [low->high (session range high-max)]',
      session()['agents'][-1])
check("own range: the session's agent max stays max", agent('max', 'max - Deep design work.') == 'max', last_log())
check("own range: the agent's model saw the session levels", asked and 'high, xhigh, max' in asked[-1], asked[-1:])
state(rng=MID, effort_range={'min': 'low', 'max': 'low'})
check('own range low-low: an agent of the session gets low', agent('max', 'max - Deep design work.') == 'low'
      and '[max->low (session range low-low)]' in last_log(), last_log())
state(rng=MID, effort_range=OWN)
answer['v'] = ('low', 'low - Simple file search.')
ti = {'description': 'Find the press files', 'prompt': 'List the press job files.', 'subagent_type': 'Explore'}
out = eh.on_agent({'hook_event_name': 'PreToolUse', 'tool_name': 'Agent', 'tool_input': ti, 'effort': {'level': 'high'},
                   'session_id': 'f46255ef-1111', 'cwd': T, 'transcript_path': TP, 'tool_use_id': 'toolu_other'}, 'cse_01OTHER')
check('own range: an agent of another session gets the Settings range', out['hookSpecificOutput']['updatedInput']['effort'] == 'medium'
      and '(range medium-xhigh)' in last_log(), last_log())
state(level='low', rng=MID, effort_range=OWN, manual=True)
prompt('max', 'max - x')
check('own range: Manual is still not checked', sent == [] and asked == [], (sent, asked))
state(rng=MID, effort_range=OWN)
check("own range: set_level('low') still sets low", eh.set_level(SID, 'low') == 0 and sent == [(SID, 'low')], sent)
os.environ['STTARK_WAIT_LEVEL'] = 'low'
state(rng=MID, effort_range=OWN)
lv, why = wait.pick_level(eh, SID, TP, 'x')
check('own range: typed prompt low -> high', (lv, why) == ('high', 'a test level [low->high (session range high-max)]'), (lv, why))
del os.environ['STTARK_WAIT_LEVEL']

# Same as Settings: no key in the record falls back to the range in Settings
state(rng=MID)
check('follow: the Settings range', eh.range_of(None, SID) == ('medium', 'xhigh', 'range'))
prompt('low', 'low - Simple lookup.')
check('follow: prompt low -> medium, range in Settings', sent == [(SID, 'medium')] and '[low->medium (range medium-xhigh)]' in last_log(), last_log())
state(effort_range=OWN)
check('own range, no Settings range: the own range', eh.level_range(None, SID) == ('high', 'max'))

# A bad session value: one error line in a run, then the range in Settings
for bad in ({'min': 'max', 'max': 'low'}, {'min': 'high'}, {'min': 'huge', 'max': 'max'}, 'high', ['high', 'max']):
    state(rng=MID, effort_range=bad)
    before = len(log_lines())
    ok = eh.level_range(None, SID) == ('medium', 'xhigh') and eh.clamp('low', None, SID) == 'medium'
    eh.level_range(None, SID)
    new = log_lines()[before:]
    check(f'bad session range {json.dumps(bad)}: the Settings range, 1 error line', ok and len(new) == 1
          and new[0][20:].startswith(f"error  {SID} Levels Claude can pick: the session's effort_range")
          and new[0].endswith('so Auto effort uses the range in Settings'), new)
state(rng=MID, effort_range={'min': 'max', 'max': 'low'})
prompt('low', 'low - Simple lookup.')
check('bad session range: a prompt uses the Settings range', sent == [(SID, 'medium')] and '(range medium-xhigh)' in last_log(), (sent, last_log()))

# The command: claude-effort-range
print('-- claude-effort-range')
import subprocess
HOOK = os.path.join(HOOKS, 'effort-hook.py')
SID_UUID = 'f46255ef-0000-4000-8000-000000000000'
os.makedirs(os.path.join(HOME, '.claude', 'projects', 'p'), exist_ok=True)
TPU = os.path.join(HOME, '.claude', 'projects', 'p', SID_UUID + '.jsonl')
open(TPU, 'w').close()


def cmd_state(**x):
    s = {'effort_range': MID, 'sessions': {
        SID: dict({'title': 'Press 3 job report', 'level': 'high', 'transcript': TPU}, **x),
        'cse_01LOCALonly': {'title': 'Supplier quote', 'level': 'high'}}}
    with open(eh.STATE, 'w') as f:
        json.dump(s, f)


def run(*args, env=None, name=None):
    e = dict(os.environ, **(env or {}))
    argv = ['/usr/bin/python3', name] if name else ['/usr/bin/python3', HOOK, '--range']
    return subprocess.run(argv + list(args), capture_output=True, text=True, env=e)


cmd_state()
r = run('cse_01TESTrange')
check('range <session>: same as Settings', r.returncode == 0 and r.stdout.strip() == 'Press 3 job report (f46255ef): same as Settings (medium to xhigh)',
      r.stdout + r.stderr)
r = run('Press 3 job report', 'high', 'extra')
check('range <name> high extra: its own', r.returncode == 0 and r.stdout.strip() == 'Press 3 job report (f46255ef): high to xhigh, its own range'
      and session()['effort_range']['min'] == 'high' and session()['effort_range']['max'] == 'xhigh' and session()['effort_range']['by'] == 'command',
      r.stdout + r.stderr)
check('range: the log line', last_log()[20:] == 'range  cse_01TESTrange high-xhigh, its own (command)', last_log())
r = run('cse_01TESTra', 'high', 'xhigh')
check('range: the same range again logs nothing', r.returncode == 0 and last_log()[20:] == 'range  cse_01TESTrange high-xhigh, its own (command)'
      and len([x for x in log_lines() if x[20:].startswith('range  ')]) == 1, log_lines()[-2:])
r = run('--list')
check('range --list', r.returncode == 0 and r.stdout.startswith('Press 3 job report (01TESTra): high to xhigh, its own range (set by command, '),
      r.stdout + r.stderr)
r = run('high', 'max', env={'CLAUDE_CODE_BRIDGE_SESSION_ID': 'session_01TESTrange', 'CLAUDE_CODE_SESSION_ID': SID_UUID})
check('range high max: this session (in a session)', r.returncode == 0 and session()['effort_range']['max'] == 'max', r.stdout + r.stderr)
r = run(env={'CLAUDE_CODE_BRIDGE_SESSION_ID': 'session_01TESTrange', 'CLAUDE_CODE_SESSION_ID': SID_UUID})
check('range: no args, this session', r.returncode == 0 and r.stdout.strip().endswith(': high to max, its own range'), r.stdout + r.stderr)
r = run('follow', env={'CLAUDE_CODE_BRIDGE_SESSION_ID': 'session_01TESTrange', 'CLAUDE_CODE_SESSION_ID': SID_UUID})
check('range follow: same as Settings again', r.returncode == 0 and 'effort_range' not in session()
      and r.stdout.strip().endswith('same as Settings (medium to xhigh)') and last_log()[20:] == 'range  cse_01TESTrange same as Settings (command)',
      r.stdout + r.stderr + last_log())
r = run('--list')
check('range --list, none', r.returncode == 0 and r.stdout.strip() == 'No session has its own range: every session uses the range in Settings (medium to xhigh).',
      r.stdout)
for args, why in ((('cse_01TESTrange', 'max', 'low'), 'lowest over highest'), (('cse_01TESTrange', 'huge', 'max'), 'not a level'),
                  (('cse_01TESTrange', 'high'), 'one level'), (('cse_01TESTrange', 'low', 'high', 'max'), 'three levels'),
                  (('cse_01NOSUCHsession',), 'no such session'), (('Nobody here',), 'no such name'), (('high', 'max'), 'not in a session')):
    cmd_state()
    r = run(*args)
    check(f'range {" ".join(args)} -> exit 2 ({why})', r.returncode == 2 and r.stderr.startswith('claude-effort-range: ')
          and 'effort_range' not in session(), r.stdout + r.stderr)
link = os.path.join(T, 'bin', 'claude-effort-range')
os.makedirs(os.path.dirname(link), exist_ok=True)
os.symlink(HOOK, link)
r = run('cse_01TESTrange', name=link)
check('called as claude-effort-range (the link name)', r.returncode == 0 and r.stdout.strip().endswith('same as Settings (medium to xhigh)'), r.stdout + r.stderr)
r = run('--help', name=link)
check('range --help', r.returncode == 0 and r.stdout.startswith('usage: claude-effort-range'))

# every ps call: a command line with bytes that are not UTF-8 (a stand-in ps on PATH) must not raise
fake_ps = os.path.join(T, 'fakebin')
os.makedirs(fake_ps)
with open(os.path.join(fake_ps, 'ps'), 'w') as f:
    f.write("#!/bin/sh\nprintf '4242 4241 S Sat Dec  5 10:00:00 2026 caf\\351 \\377\\376 --sdk-url --session-id cse_01Bytes\\n'\n")
os.chmod(os.path.join(fake_ps, 'ps'), 0o755)
saved_env = dict(os.environ)
os.environ.update(PATH=fake_ps + ':' + os.environ['PATH'], CLAUDE_PID='1')
bytes_proc = None
if sys.platform != 'darwin':  # Linux reads a pid's command line in /proc, not ps: a stand-in process with the same bytes
    bytes_proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)', b'caf\xe9', b'\xff\xfe',
                                   '--sdk-url', '--session-id', 'cse_01Bytes'])
    os.environ['CLAUDE_PID'] = str(bytes_proc.pid)
    exec_done(bytes_proc.pid)
eh2 = load('effort-hook')


def tried(fn, *a):
    try:
        return fn(*a)
    except Exception as e:
        return repr(e)


check('ps bytes: session_id gives the cse', tried(eh2.session_id) == 'cse_01Bytes', tried(eh2.session_id))
check('ps bytes: session_process gives the pid', str(tried(eh2.session_process)[0]).startswith(os.environ['CLAUDE_PID'] + ' '),
      tried(eh2.session_process))
check('ps bytes: started does not raise', tried(eh2.started, [4242]) == {}, tried(eh2.started, [4242]))
check('ps bytes: processes keeps the line', 'caf\ufffd' in str(tried(eh2.processes)), tried(eh2.processes))
check('ps bytes: ps_rows keeps the row', [r[:2] for r in tried(eh2.ps_rows)] == [(4242, 4241)], tried(eh2.ps_rows))
check('ps bytes: gone does not raise', tried(eh2.gone, [4242], 0) is False, tried(eh2.gone, [4242], 0))
check('ps bytes: in_server_copy is True', tried(eh2.in_server_copy) is True, tried(eh2.in_server_copy))
with open(os.path.join(fake_ps, 'ps'), 'w') as f:  # profile-sync.py reads ps the same way
    f.write("#!/bin/sh\nprintf '4343 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome caf\\351 \\377\\376\\n'\n")
ps_sync = load('profile-sync')
check('ps bytes: profile-sync own_chrome finds Chrome', tried(ps_sync.own_chrome) == '4343', tried(ps_sync.own_chrome))
os.environ.clear()
os.environ.update(saved_env)
if bytes_proc:
    bytes_proc.kill()
    bytes_proc.wait()

shutil.rmtree(T, ignore_errors=True)
print(f'\n{len(failed)} failed' if failed else '\nall passed')
sys.exit(1 if failed else 0)
