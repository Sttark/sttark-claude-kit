"""Test the parallel reminder hook (Resources/hooks/parallel-hook.py) and its install (install-hooks.py), on copies
only: a temp state folder, a temp log, and a temp HOME with a temp kit folder. The clock is STTARK_PARALLEL_NOW.
No model calls, and never the real `claude` or ~/.claude/settings.json.
Run: /usr/bin/python3 tools/parallel-test.py"""
import json, os, re, shutil, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, 'Resources', 'hooks')
HOOK = os.path.join(HOOKS, 'parallel-hook.py')
SKILL = os.path.join(REPO, 'Resources', 'skills', 'orchestrate', 'SKILL.md')
passed, failed, crashed = [], [], []


def check(name, ok):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name)


tmp = tempfile.mkdtemp(prefix='parallel-test-')
KIT = os.path.join(tmp, 'kit')
LOG = os.path.join(tmp, 'kit.log')
os.makedirs(KIT)
NOW = 1_800_000_000.0
HOUR = 3600
ENV = dict(os.environ, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_PARALLEL_NOW=str(NOW))


def switch(on):
    p = os.path.join(KIT, 'state.json')
    try:
        s = json.load(open(p))
    except (OSError, ValueError):
        s = {}
    s['orchestrator'] = on
    json.dump(s, open(p, 'w'))


def raw(stdin, now=NOW, env=None):
    e = dict(env or ENV, STTARK_PARALLEL_NOW=str(now))
    return subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=e)


def run(event, sid='s1', now=NOW, **kw):
    """The hook's JSON answer, or None when it printed nothing. A run that does not exit 0 is noted in `crashed`."""
    data = dict(hook_event_name=event, session_id=sid, **kw)
    r = raw(json.dumps(data), now)
    if r.returncode != 0:
        crashed.append((event, r.returncode, r.stderr.strip()[-120:]))
        return None
    return json.loads(r.stdout) if r.stdout.strip() else None


def start(aid, sid='s1', now=NOW):
    return run('SubagentStart', sid, now, agent_id=aid, agent_type='implementer')


def stop(aid, sid='s1', now=NOW):
    return run('SubagentStop', sid, now, agent_id=aid, agent_type='implementer', stop_hook_active=False)


def turn_end(sid='s1', now=NOW, **kw):
    """The main agent's Stop, with the fields Claude Code sends."""
    return run('Stop', sid, now, stop_hook_active=kw.pop('stop_hook_active', False), **kw)


def says(out, n):
    word = 'agent' if n == 1 else 'agents'
    want = (f'You run {n} {word}. If independent items wait in your plan, start an agent for each now. '
            'If not, say in one line why not.')
    return out == {'decision': 'block', 'reason': want}


def reset():
    shutil.rmtree(os.path.join(KIT, 'parallel'), ignore_errors=True)


# --- Switch off: nothing at all
switch(False)
start('a1')
check('switch off: Stop with 1 agent is silent', turn_end() is None)
check('switch off: no state written', not os.path.exists(os.path.join(KIT, 'parallel')))
switch(True)
reset()

# --- Count
check('0 agents: silent', turn_end() is None)
check('0 agents, no agent ever seen: a Stop writes no state file', not os.path.exists(os.path.join(KIT, 'parallel')))
start('a1')
check('1 agent: fires with "You run 1 agent."', says(turn_end(), 1))
reset()
start('a1'); start('a2')
check('2 agents: fires with "You run 2 agents."', says(turn_end(), 2))
reset()
start('a1'); start('a2'); start('a3')
check('3 agents: silent', turn_end() is None)
check('4 agents: silent', (start('a4'), turn_end())[1] is None)
reset()
start('a1'); start('a2'); start('a3')
turn_end()
stop('a3')
check('3 agents silent first, then 2: fires (the silence did not use the snooze)', says(turn_end(), 2))
reset()
start('a1'); start('a1')
check('the same agent started twice counts once', says(turn_end(), 1))
reset()
start('a1'); start('a2')
stop('a2')
check('1 agent after a stop: fires with 1', says(turn_end(), 1))
reset()
start('a1')
stop('zzz')
check('a stop for an unknown agent changes nothing', says(turn_end(), 1))
reset()

# --- Who and when
start('a1')
check('a subagent Stop input (agent_id): silent', turn_end(agent_id='a9') is None)
check('...and it did not use the snooze: the main agent still gets it', says(turn_end(), 1))
reset()
start('a1')
check('stop_hook_active true: silent', turn_end(stop_hook_active=True) is None)
check('...and it did not use the snooze: the next Stop fires', says(turn_end(), 1))
reset()
start('a1')
check('stop_hook_active missing: fires', says(run('Stop', 's1', NOW), 1))
reset()

# --- Snooze
start('a1'); start('a2')
check('fires at 2 agents', says(turn_end(), 2))
check('after firing: silent at the next Stop, 2 agents still run', turn_end() is None)
stop('a1')
check('after firing: silent at 1 agent', turn_end() is None)
start('a3')
check('after firing: silent when the count rises to 2 again', turn_end() is None)
stop('a3')
start('a4')
check('after firing: silent while the count moves 2, 1, 2 with no 0', turn_end() is None)
stop('a2'); stop('a4')
check('count 0: silent', turn_end() is None)
start('b1')
check('0 then 1 new start: still silent', turn_end() is None)
start('b2')
check('0 then 2 new starts: armed, fires with 2', says(turn_end(), 2))
check('...and snoozed again after that', turn_end() is None)
reset()

start('a1'); start('a2')
turn_end()
start('a3'); stop('a1'); start('a4'); stop('a2')
start('a5')
check('many starts with no 0 in between: stays silent', turn_end() is None)
reset()

start('a1')
turn_end()
stop('a1')
start('b1'); stop('b1')
start('b2')
check('0, then 2 new starts one after the other (never 2 at once): armed, fires with 1', says(turn_end(), 1))
reset()

start('a1')
turn_end()
stop('a1')
start('b1'); start('b2'); start('b3')
check('0, then 3 new starts: armed, but 3 agents is silent', turn_end() is None)
stop('b3')
check('...and it fires when the count drops to 2 (armed, not used)', says(turn_end(), 2))
reset()

start('a1')
turn_end()
stop('a1')
check('a Stop at count 0 does not arm it by itself', turn_end() is None)
start('b1')
check('...1 new start: silent', turn_end() is None)
reset()

# --- Stale agents (over 3 hours, no stop)
OLD = NOW - 3 * HOUR - 60
start('old', now=OLD)
check('an agent over 3 hours old with no stop is not counted: silent', turn_end() is None)
start('a1')
check('stale + 1 fresh: counts 1', says(turn_end(), 1))
reset()
start('old1', now=OLD); start('old2', now=OLD); start('a1')
check('2 stale + 1 fresh: counts 1, not 3', says(turn_end(), 1))
reset()
start('edge', now=NOW - 3 * HOUR + 60)
check('an agent just under 3 hours old is counted', says(turn_end(), 1))
reset()
start('a1', now=NOW - 100); start('a2', now=NOW - 100)
check('agents are judged by their own start time: 100 s before a time 3 hours less 1 minute on, counted',
      says(turn_end(now=NOW + 3 * HOUR - 160), 2))
reset()
start('a1', now=NOW - 100); start('a2', now=NOW - 100)
check('...and 100 s before a time 3 hours + 1 minute on, dropped: 0 agents, silent',
      turn_end(now=NOW + 3 * HOUR - 40) is None)
reset()
start('a1', now=OLD); start('a2', now=OLD)
check('2 stale agents only: silent', turn_end() is None)
reset()
# a snoozed session whose last agent went stale: that is "reached 0"
start('a1', now=NOW - 2 * HOUR); start('a2', now=NOW - 2 * HOUR)
turn_end(now=NOW - 2 * HOUR)
check('snoozed, agents running: silent', turn_end(now=NOW - 2 * HOUR + 60) is None)
check('...both go stale (no stop): count reaches 0, silent', turn_end(now=NOW + HOUR + 120) is None)
start('b1', now=NOW + HOUR + 180); start('b2', now=NOW + HOUR + 180)
check('...then 2 new starts: armed again', says(turn_end(now=NOW + HOUR + 240), 2))
reset()

# --- Two sessions do not mix
start('a1', 'sA')
check('session B with 0 agents: silent, though A runs 1', turn_end('sB') is None)
check('session A fires', says(turn_end('sA'), 1))
start('b1', 'sB'); start('b2', 'sB')
check('session B fires with its own count (2), not A\'s', says(turn_end('sB'), 2))
check('session A is snoozed', turn_end('sA') is None)
stop('b1', 'sB'); stop('b2', 'sB')
start('a2', 'sA')
check('B reaching 0 does not arm A', turn_end('sA') is None)
stop('a1', 'sA'); stop('a2', 'sA')
start('a3', 'sA')
check('A: 0 then 1 new start: silent', turn_end('sA') is None)
start('a4', 'sA')
check('A: 0 then 2 new starts: armed', says(turn_end('sA'), 2))
start('b3', 'sB')
check('B: 0 then 1 new start: silent (A\'s arming is not B\'s)', turn_end('sB') is None)
PAR = os.path.join(KIT, 'parallel')
files = sorted(os.listdir(PAR)) if os.path.isdir(PAR) else []
check('one small state file for each session', files == ['sA.json', 'sB.json'])
reset()

# --- Agents that start at the same moment are all counted (the lock)
procs = [subprocess.Popen([sys.executable, HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                          env=dict(ENV, STTARK_PARALLEL_NOW=str(NOW)))
         for _ in range(12)]
for i, p in enumerate(procs):
    p.stdin.write(json.dumps({'hook_event_name': 'SubagentStart', 'session_id': 's1', 'agent_id': f'p{i}'}))
    p.stdin.close()
for p in procs:
    p.wait()
saved = json.load(open(os.path.join(KIT, 'parallel', 's1.json')))
check('12 starts at the same moment: all 12 counted', sorted(saved['agents']) == sorted(f'p{i}' for i in range(12)))
check('...and no hook of them failed', all(p.returncode == 0 for p in procs))
reset()


# --- A session id that is not safe as a file name: on a start and a stop too (not only on Stop), no file anywhere
def tree():
    """Every file under the whole test folder (the kit folder, its parent and the rest), with its size; not the log."""
    out = {}
    for d, _, fs in os.walk(tmp):
        for f in fs:
            full = os.path.join(d, f)
            if full != LOG:
                out[full] = os.path.getsize(full)
    return out


before = tree()
bad_ids = ['../x', '../../x', 'a/b', '..', '.', '...', '.hidden', '/abs', 'x/../../y', 'a\\b', 'a\x00b', 'x' * 129]
bad_runs = []
for sid in bad_ids:
    for event in ('SubagentStart', 'SubagentStop', 'Stop'):
        r = raw(json.dumps({'hook_event_name': event, 'session_id': sid, 'agent_id': 'a1', 'stop_hook_active': False}))
        if r.returncode != 0 or r.stdout.strip():
            bad_runs.append((event, sid, r.returncode, r.stdout[:40]))
check('a bad session id on SubagentStart, SubagentStop and Stop: exit 0, no output (%d ids)' % len(bad_ids),
      not bad_runs)
after = tree()
check('...and no file written anywhere in the test folder, inside parallel/ or outside it', after == before)
if after != before:
    print('   new or changed:', sorted(set(after.items()) ^ set(before.items()))[:4])

# --- Input too deeply nested for the JSON reader (RecursionError): no output, exit 0
for name, text in [('arrays', '[' * 200000 + ']' * 200000), ('objects', '{"a":' * 200000 + '1' + '}' * 200000),
                   ('a field of a Stop', '{"hook_event_name": "Stop", "session_id": "s1", "x": '
                    + '[' * 200000 + ']' * 200000 + '}')]:
    r = raw(text)
    check(f'deeply nested {name}: exit 0, no output, no traceback',
          r.returncode == 0 and not r.stdout.strip() and 'Traceback' not in r.stderr)
r = subprocess.run([sys.executable, HOOK], input=b'\xff\xfe not utf-8 \x80', capture_output=True, env=ENV)
check('input that is not UTF-8: exit 0, no output, no traceback',
      r.returncode == 0 and not r.stdout.strip() and b'Traceback' not in r.stderr)

# --- Bad or empty input never crashes and never blocks
start('a1')
BAD = ['', '   ', '\n', 'not json', '{', '[]', '[1, 2]', '"text"', '42', 'null', 'true', '{}',
       json.dumps({'hook_event_name': 'Stop'}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': None}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': 42}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': ['a']}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': ''}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': '../../etc/x'}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': 'a/b'}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': '.hidden'}),
       json.dumps({'hook_event_name': 'SubagentStart', 'session_id': 's1'}),
       json.dumps({'hook_event_name': 'SubagentStart', 'session_id': 's1', 'agent_id': 7}),
       json.dumps({'hook_event_name': 'SubagentStart', 'session_id': 's1', 'agent_id': ['x']}),
       json.dumps({'hook_event_name': 'SubagentStart', 'session_id': 's1', 'agent_id': ''}),
       json.dumps({'hook_event_name': 'SubagentStop', 'session_id': 's1', 'agent_id': None}),
       json.dumps({'hook_event_name': 'SubagentStop', 'session_id': 's1'}),
       json.dumps({'hook_event_name': 'Nope', 'session_id': 's1'}),
       json.dumps({'hook_event_name': 7, 'session_id': 's1'}),
       json.dumps({'session_id': 's1'}),
       json.dumps({'hook_event_name': 'Stop', 'session_id': 's1', 'stop_hook_active': 'yes', 'agent_id': 0})]
bad_ok = True
for text in BAD:
    r = raw(text)
    if r.returncode != 0 or r.stdout.strip():
        bad_ok = False
        print('   bad input gave', repr(text), r.returncode, r.stdout[:80], r.stderr[:80])
check('bad or empty input: exit 0 and no output for each of %d inputs' % len(BAD), bad_ok)
check('...and no file outside the state folder, no path escape',
      not os.path.exists(os.path.join(tmp, 'etc')) and not os.path.exists(os.path.join(KIT, 'etc')))
check('...and the real session was not changed: still fires with 1', says(turn_end(), 1))
reset()

os.makedirs(os.path.join(KIT, 'parallel'))
for body in ['', 'not json', '[]', '"x"', '{"agents": [1, 2], "snoozed": "yes"}', '{"agents": {"a": "late"}}',
             '{"agents": {"a": null, "b": [1]}, "new": "x", "zero": 5}']:
    open(os.path.join(KIT, 'parallel', 's1.json'), 'w').write(body)
    outs = [run('SubagentStart', 's1', agent_id='x1'), run('Stop', 's1', stop_hook_active=False)]
    ok = outs[0] is None and (outs[1] is None or outs[1].get('decision') == 'block')
    check(f'a damaged state file ({body[:24]!r}) is read as empty, no crash', ok)
    reset()
    os.makedirs(os.path.join(KIT, 'parallel'))
reset()

# The state folder cannot be made (a file is in its place): exit 0, nothing printed, an error logged
open(os.path.join(KIT, 'parallel'), 'w').write('a file, not a folder')
r1 = raw(json.dumps({'hook_event_name': 'SubagentStart', 'session_id': 's1', 'agent_id': 'a1'}))
r2 = raw(json.dumps({'hook_event_name': 'Stop', 'session_id': 's1', 'stop_hook_active': False}))
check('state folder cannot be made: exit 0 and no output, on a start and on a Stop',
      r1.returncode == 0 and not r1.stdout.strip() and r2.returncode == 0 and not r2.stdout.strip())
os.remove(os.path.join(KIT, 'parallel'))
# a state.json that cannot be read means the switch is off
open(os.path.join(KIT, 'state.json'), 'w').write('not json')
start('a1')
check('state.json damaged: switch off, silent', turn_end() is None)
switch(True)
reset()

check('no run of the hook exited with an error', not crashed)
if crashed:
    print('   first:', crashed[0])

# --- Old state files go
os.makedirs(os.path.join(KIT, 'parallel'))
oldf = os.path.join(KIT, 'parallel', 'gone.json')
open(oldf, 'w').write('{}')
os.utime(oldf, (0, 0))   # a file's time is the real clock's, not the test clock's
start('a1')
check('state files untouched for over 7 days are removed', not os.path.exists(oldf))
check('...and a current session\'s file stays', os.path.exists(os.path.join(KIT, 'parallel', 's1.json')))
reset()

# --- Log
log = open(LOG).read().splitlines() if os.path.exists(LOG) else []
check('a fire is logged with "parallel  fire"', any(l[20:].startswith('parallel  fire') for l in log))
check('an arming is logged with "parallel  armed"', any(l[20:].startswith('parallel  armed') for l in log))
check('a stale agent is logged with "parallel  stale"', any(l[20:].startswith('parallel  stale') for l in log))
check('an error is logged with "parallel  error" (state folder that cannot be made)',
      any(l[20:].startswith('parallel  error') for l in log))

# --- The skill
skill = open(SKILL).read()
m = re.search(r'^#+ Parallel check\s*\n(.*?)(?=^#+ |\Z)', skill, re.M | re.S)
check('orchestrate skill has a "Parallel check" section', bool(m))
body = (m.group(1) if m else '').lower()
check('the section: keep a list of the independent items', 'list' in body and 'independent' in body)
check('the section: when the reminder comes, start an agent for each item that does not wait on another',
      'reminder' in body and 'start an agent for each' in body and 'wait' in body)
check('the section: or give the reason in one line', 'one line' in body and 'reason' in body)
check('the section is short (at most 8 lines)', len([l for l in body.splitlines() if l.strip()]) <= 8)

# --- install-hooks.py: a temp HOME, and a temp kit folder (the parent of the hooks folder)
home = os.path.join(tmp, 'home')
ikit = os.path.join(tmp, 'ikit')
os.makedirs(os.path.join(home, '.claude'))
shutil.copytree(HOOKS, os.path.join(ikit, 'hooks'))
other = {'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'other-hook.sh'}]}],
                   'SubagentStart': [{'hooks': [{'type': 'command', 'command': 'other-start.sh'}]}]}}
SET = os.path.join(home, '.claude', 'settings.json')
json.dump(other, open(SET, 'w'))
IENV = dict(os.environ, HOME=home)
IENV.pop('STTARK_KIT_DIR', None)
EVENTS = ['Stop', 'SubagentStart', 'SubagentStop']


def install(*args):
    return subprocess.run([sys.executable, os.path.join(ikit, 'hooks', 'install-hooks.py')] + list(args),
                          capture_output=True, text=True, env=IENV).stdout.strip()


def events():
    s = json.load(open(SET))
    return sorted(e for e, gs in s.get('hooks', {}).items()
                  if any('parallel-hook.py' in h.get('command', '') for g in gs for h in g.get('hooks', [])))


def groups(event):
    return [g for g in json.load(open(SET))['hooks'][event]
            if any('parallel-hook.py' in h.get('command', '') for h in g['hooks'])]


def commands(event):
    return [h['command'] for g in json.load(open(SET))['hooks'].get(event, []) for h in g['hooks']]


install()
check('install, switch off: no parallel entries', events() == [])
check('--status parallel false', json.loads(install('--status'))['parallel'] is False)
install('--orchestrator', 'on')
check('--orchestrator on: parallel entries at Stop, SubagentStart and SubagentStop', events() == EVENTS)
check('--status parallel true', json.loads(install('--status'))['parallel'] is True)
check('each entry: a 10-second limit, no matcher, the hook in the kit folder, run once',
      all(len(groups(e)) == 1 and 'matcher' not in groups(e)[0] and len(groups(e)[0]['hooks']) == 1
          and groups(e)[0]['hooks'][0]['timeout'] == 10 and groups(e)[0]['hooks'][0]['type'] == 'command'
          and groups(e)[0]['hooks'][0]['command'] == '"%s"' % os.path.join(ikit, 'hooks', 'parallel-hook.py')
          for e in EVENTS))
check('--status: the other agent-list and the other hooks are not parallel',
      json.loads(install('--status'))['agent_list'] is True)
install()
check('launch run, switch on: one copy each', events() == EVENTS
      and json.dumps(json.load(open(SET))).count('parallel-hook.py') == 3)
check('launch run with nothing new: unchanged', install() == 'unchanged')
check('the other hooks on the same events are kept',
      'other-hook.sh' in commands('Stop') and 'other-start.sh' in commands('SubagentStart'))
check('the effort hook still has its SubagentStart and SubagentStop entries',
      any('effort-hook.py' in c for c in commands('SubagentStart')) and any('effort-hook.py' in c for c in commands('SubagentStop')))
install('--orchestrator', 'off')
check('--orchestrator off: parallel entries out', events() == [])
check('--status parallel false after off', json.loads(install('--status'))['parallel'] is False)
check('...the other hooks stay',
      'other-hook.sh' in commands('Stop') and 'other-start.sh' in commands('SubagentStart')
      and any('effort-hook.py' in c for c in commands('SubagentStop')))
json.dump({'orchestrator': True}, open(os.path.join(ikit, 'state.json'), 'w'))   # switched on by hand
install()
check('launch run brings the entries in line with the switch (on)', events() == EVENTS)
json.dump({'orchestrator': False}, open(os.path.join(ikit, 'state.json'), 'w'))
install()
check('launch run brings the entries in line with the switch (off)', events() == [])
install('--orchestrator', 'on')
install('--remove')
check('--remove: parallel entries out, switch on', events() == [])
check('--remove: the other hooks stay', 'other-hook.sh' in commands('Stop'))

shutil.rmtree(tmp)
print(f'\n{len(passed)} passed, {len(failed)} failed')
sys.exit(1 if failed else 0)
