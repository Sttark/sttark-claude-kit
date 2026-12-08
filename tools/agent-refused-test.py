#!/usr/bin/python3
"""Tests that an Agent call that Claude Code refused leaves no agent in the session's list: on_agent() writes the entry
before the call runs, and when Claude Code's auto mode then refuses the call ("a hook changed this call's input after
auto mode reviewed it"), no agent starts, so no SubagentStart, SubagentStop or notice comes. The session's record has a
tool_result with `is_error` for the call; close_ended_agents() takes the entry out of the list. On copies: a temp state
folder, log and HOME, and a made-up record in Claude Code's own line shapes. Cases: a refused call goes; a normal call
(its agent has an id) stays at work until its SubagentStop, also with an error result on a call of its own; a refused call
and its retry leave only the retry, also when SubagentStart comes first (the retry never takes the refused entry by type);
entries from before `scanned` was kept (their `pos` is past the error) go on the next pass, once; a call with no result
yet stays; the race (the refused entry takes the running call's agent id by type, then loses it to the right entry, and
must still go; case 6); another session's entry is not touched; and the hook itself on SubagentStart and on a step of the session. No
model call. Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/agent-refused-test.py"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.normpath(os.path.join(HERE, '../Resources/hooks/effort-hook.py'))
T = tempfile.mkdtemp(prefix='agent-refused-test-')
HOME, KIT, LOG = (os.path.join(T, x) for x in ('home', 'kit', 'log'))
for k in [k for k in os.environ if k.startswith('CLAUDE')]:
    del os.environ[k]
os.environ.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_EFFORT_DRY='1')
os.makedirs(KIT)
os.makedirs(os.path.join(HOME, '.claude'))
spec = importlib.util.spec_from_file_location('eh', HOOK)
eh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eh)

failed = []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


SID = 'cse_01TESTrefused'
CID = 'f46255ef-2222-4333-8444-955566667777'
TP = os.path.join(T, 'projects', CID + '.jsonl')
os.makedirs(os.path.dirname(TP))
BASE = int(time.time()) - 600
REFUSAL = "Claude Code's auto mode refused this call: a hook changed this call's input after auto mode reviewed it."

X = 'toolu_01TESTrefusedX'   # refused: no agent starts
Y = 'toolu_01TESTretriedY'   # the retry: runs
Z = 'toolu_01TESTrunsZ'      # a normal call: runs
W = 'toolu_01TESTwaitsW'     # no result yet
AY, AZ = 'a5ref00000000000y', 'a5ref00000000000z'


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t)) + '.250Z'


def line(d):
    return json.dumps(d, separators=(',', ':')) + '\n'


def write(*parts):
    with open(TP, 'a') as f:
        f.write(''.join(parts))


def call(tool, t, desc):
    return line({'parentUuid': 'p', 'isSidechain': False, 'message': {'role': 'assistant', 'content': [
        {'type': 'tool_use', 'id': tool, 'name': 'Agent', 'input': {
            'description': desc, 'subagent_type': 'general-purpose', 'prompt': desc, 'effort': 'medium'}}]},
        'type': 'assistant', 'uuid': 'c' + tool, 'timestamp': iso(t)})


def result(tool, t, error, text=None, key_first=False):
    b = {'tool_use_id': tool, 'type': 'tool_result', 'content': text or (REFUSAL if error else 'Async agent launched.')}
    if error:
        b['is_error'] = True
    if key_first:  # Claude Code does not keep one order of keys
        b = dict(sorted(b.items(), key=lambda kv: kv[0] != 'is_error'))
    return line({'type': 'user', 'message': {'role': 'user', 'content': [b]}, 'uuid': 'r' + tool, 'timestamp': iso(t)})


def rows():
    return {a['tool_use_id']: a for a in (json.load(open(eh.STATE))['sessions'][SID].get('agents') or [])}


def set_state(entries):
    with open(eh.STATE, 'w') as f:
        json.dump({'paused': True, 'sessions': {
            SID: {'level': 'high', 'title_at': time.time() + 3600, 'agents': entries},
            'cse_01TESTother': {'level': 'low', 'agents': [{'tool_use_id': X, 'agent_id': None, 'type': 'general-purpose',
                                                             'started_at': time.time(), 'done_at': None}]}}}, f)


def make(tool, desc):
    eh.agent_entry(SID, {'tool_use_id': tool, 'transcript_path': TP}, 'general-purpose', desc, 'high', 'kit', 'Test.')


def other():
    return json.load(open(eh.STATE))['sessions']['cse_01TESTother']['agents']


ENV = dict(os.environ, CLAUDE_CODE_BRIDGE_SESSION_ID=SID)


def hook(d):
    return subprocess.run([sys.executable, HOOK], input=json.dumps(dict(d, session_id=CID, transcript_path=TP, cwd=T)),
                          capture_output=True, text=True, env=ENV)


def stop(aid):
    return hook({'hook_event_name': 'SubagentStop', 'agent_id': aid, 'agent_type': 'general-purpose',
                 'agent_transcript_path': os.path.join(T, 'none.jsonl')})


# refused_calls() on its own
blob = (call(X, BASE, 'Check the press 4 ink order') + result(X, BASE + 1, True)
        + call(Y, BASE + 5, 'Check the press 4 ink order') + result(Y, BASE + 6, False)
        + call(Z, BASE + 7, 'Sort the slitter blade log') + result(Z, BASE + 8, True, key_first=True)).encode()
check('refused_calls: an error result names the call; a result with no error does not',
      eh.refused_calls(blob, {X, Y}) == {X}, eh.refused_calls(blob, {X, Y}))
check('refused_calls: the key order of the result does not matter', eh.refused_calls(blob, {Z}) == {Z})
check('refused_calls: a call not asked for is left out', eh.refused_calls(blob, {Y}) == set())
check('refused_calls: no lines, no calls', eh.refused_calls(b'', {X}) == set())

# 1. A refused call goes, a normal call stays until its SubagentStop, and a call with no result stays
write(call(Z, BASE, 'Sort the slitter blade log'), result(Z, BASE + 1, False))
set_state([])
make(X, 'Check the press 4 ink order')
make(Z, 'Sort the slitter blade log')
make(W, 'Count the core stock')
write(call(X, BASE + 10, 'Check the press 4 ink order'), result(X, BASE + 11, True), call(W, BASE + 12, 'Count the core stock'))
with eh.state() as s:
    for e in s['sessions'][SID]['agents']:
        e['pos'] = 0
        if e['tool_use_id'] == Z:
            e['agent_id'] = AZ  # SubagentStart gave it its id
eh.close_ended_agents(SID, TP)
check('a refused call (an error result, no agent) goes from the list', X not in rows(), list(rows()))
check('a normal call stays at work', Z in rows() and rows()[Z]['done_at'] is None, rows())
check('a call with no result yet stays', W in rows() and rows()[W]['done_at'] is None, rows())
check("another session's entry with the same call id is not touched", len(other()) == 1 and 'scanned' not in other()[0], other())
r = stop(AZ)
check('the normal call ends with its SubagentStop', r.returncode == 0 and rows()[Z]['done_at'] and rows()[W]['done_at'] is None,
      (r, rows()))

# 2. An error result for a call whose agent has an id is not a refusal
write(result(Z, BASE + 20, True, 'The agent failed.'))
set_state([])
make(Z, 'Sort the slitter blade log')
with eh.state() as s:
    s['sessions'][SID]['agents'][0].update(agent_id=AZ, pos=0)
eh.close_ended_agents(SID, TP)
check('an error result for a call that started an agent does not take its entry out', Z in rows(), list(rows()))

# 3. A refused call and its retry: only the retry is counted
shutil.rmtree(os.path.dirname(TP))
os.makedirs(os.path.dirname(TP))
write(call(X, BASE, 'Check the press 4 ink order'))
set_state([])
make(X, 'Check the press 4 ink order')
write(result(X, BASE + 1, True), call(Y, BASE + 3, 'Check the press 4 ink order'))
make(Y, 'Check the press 4 ink order')
r = hook({'hook_event_name': 'SubagentStart', 'agent_id': AY, 'agent_type': 'general-purpose'})
check("SubagentStart for the retry: the refused entry goes, and the retry's entry gets the agent's id",
      r.returncode == 0 and list(rows()) == [Y] and rows()[Y]['agent_id'] == AY and rows()[Y]['done_at'] is None, (r, rows()))
r = stop(AY)
check('the retry ends with its SubagentStop, and it is the only entry', list(rows()) == [Y] and rows()[Y]['done_at'], rows())

# 4. Entries from before `scanned` was kept: their `pos` is past the error, the first pass reads from the start, once
size = os.path.getsize(TP)
old = {'agent_id': None, 'type': 'general-purpose', 'level': 'high', 'set_by': 'kit', 'reason': 'Test.', 'done_at': None,
       'pos': size}
set_state([dict(old, tool_use_id=X, desc='Check the press 4 ink order', started_at=BASE),
           dict(old, tool_use_id=W, desc='Count the core stock', started_at=time.time())])
reads = []
whole_lines = eh.whole_lines
eh.whole_lines = lambda path, start, end: (reads.append((start, end)), whole_lines(path, start, end))[1]
eh.close_ended_agents(SID, TP)
check('an old stale entry (agent id None, error result before its `pos`) goes on the next pass',
      list(rows()) == [W] and reads[:1] == [(0, size)], (list(rows()), reads))
check('the entry that stays is marked as read, so the next pass reads from its `pos`',
      rows()[W].get('scanned') is True, rows())
write(call(W, BASE + 30, 'Count the core stock'))
reads.clear()
eh.close_ended_agents(SID, TP)
check('the next pass reads only what the record gained', reads == [(size, os.path.getsize(TP))], reads)
reads.clear()
eh.close_ended_agents(SID, TP)
check('the next pass with nothing new reads nothing', reads == [], reads)
eh.whole_lines = whole_lines

# 5. The hook on a step of the session itself, with Auto effort off, takes a refused call's entry out too
set_state([])
make(X, 'Check the press 4 ink order')
with eh.state() as s:
    s['sessions'][SID]['agents'][0]['pos'] = 0
r = hook({'hook_event_name': 'PostToolUse', 'tool_name': 'Read', 'tool_input': {'file_path': os.path.join(T, 'notes.txt')},
          'tool_response': {}})
check("the hook: a step of the session takes the refused call's entry out", r.returncode == 0 and X not in rows(), (r, rows()))

# 6. The race: two Agent calls in one message, X refused by auto mode and Y running. SubagentStart for Y comes before X's
# error result is in the record, so X takes Y's agent id by type. The next pass gives the id to Y (Claude Code's
# meta.json names Y's call), so X loses it, and X must still go when its error result is read: it is read again from the
# start, not from a `pos` that moved past the error result while X held the id.
def race(error_first, meta_late=False):
    shutil.rmtree(os.path.dirname(TP))
    os.makedirs(os.path.dirname(TP))
    write(call(X, BASE, 'Check the press 4 ink order'), call(Y, BASE, 'Check the press 4 ink order'))
    set_state([])
    make(X, 'Check the press 4 ink order')
    make(Y, 'Check the press 4 ink order')
    with eh.state() as s:   # X is the older entry, so SubagentStart gives X the agent's id by type
        s['sessions'][SID]['agents'][0]['started_at'] -= 5
    r = hook({'hook_event_name': 'SubagentStart', 'agent_id': AY, 'agent_type': 'general-purpose',
              'agent_transcript_path': os.path.join(T, 'none.jsonl')})
    check('race: SubagentStart before the error result gives the refused entry the id (the cause)',
          r.returncode == 0 and rows()[X]['agent_id'] == AY and rows()[Y]['agent_id'] is None, (r, rows()))
    sub = os.path.join(TP[:-len('.jsonl')], 'subagents')
    os.makedirs(sub, exist_ok=True)

    def meta():
        with open(os.path.join(sub, f'agent-{AY}.meta.json'), 'w') as f:
            json.dump({'toolUseId': Y, 'agentType': 'general-purpose'}, f)
    if not meta_late:
        meta()
    if error_first:
        write(result(Y, BASE + 2, False), result(X, BASE + 3, True))
    eh.close_ended_agents(SID, TP)
    if meta_late:   # one pass ran before Claude Code wrote the agent's meta.json
        meta()
    if not error_first:
        write(result(Y, BASE + 2, False), result(X, BASE + 3, True))
    eh.close_ended_agents(SID, TP)
    eh.close_ended_agents(SID, TP)
    return rows()


r = race(True)
check('race: the error result is already in the record: the refused entry goes, the running one has the id',
      list(r) == [Y] and r[Y]['agent_id'] == AY and r[Y]['done_at'] is None, r)
r = race(False)
check('race: the error result comes after the id moved: the refused entry goes, the running one has the id',
      list(r) == [Y] and r[Y]['agent_id'] == AY and r[Y]['done_at'] is None, r)
r = race(True, True)
check("race: the error result is read in a pass before the agent's meta.json exists: the refused entry still goes",
      list(r) == [Y] and r[Y]['agent_id'] == AY and r[Y]['done_at'] is None, r)

shutil.rmtree(T)
print('all passed' if not failed else f'{len(failed)} failed')
sys.exit(1 if failed else 0)
