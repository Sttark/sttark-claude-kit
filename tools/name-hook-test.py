#!/usr/bin/python3
"""Tests the name hook (Resources/hooks/name-hook.py) on the first prompt after a resume, when Claude Code passes no
session_title: it takes the name from the transcript's last custom-title, else from the Kit's record, and names a
session from the start only when it has no name anywhere. A stand-in replaces the model call; the state is a
temporary Kit folder. Run: /usr/bin/python3 tools/name-hook-test.py"""
import importlib.util, io, json, os, sys, tempfile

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

CSE = 'cse_01TESTpressjobboard0001'
asks, named, pushed = [], [], []
nh.ask_model = lambda system, ask: (asks.append(system), 'Press Board')[1]
nh.push_later = lambda sid, name: pushed.append((sid, name))
eh.own_cse = lambda local_id, transcript=None: CSE
eh.limit_for = lambda *a: None
fails = 0


def check(what, ok, got=''):
    global fails
    print(('ok    ' if ok else 'FAIL  ') + what + ('' if ok else f'\n      got: {got}'))
    fails += 0 if ok else 1


def transcript(*titles):
    p = os.path.join(TMP, 't%d.jsonl' % len(os.listdir(TMP)))
    with open(p, 'w') as f:
        f.write(json.dumps({'type': 'user', 'message': {'role': 'user', 'content': 'Fix the press 2 job board'}}) + '\n')
        for t in titles:
            f.write(json.dumps({'type': 'custom-title', 'customTitle': t, 'sessionId': 'x'}) + '\n')
    return p


def hook(path, title='', prompt='Continue from where you left off.'):
    old = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = io.StringIO(json.dumps({'session_id': 'x', 'transcript_path': path, 'prompt': prompt,
                                                    'session_title': title})), io.StringIO()
    try:
        nh.main()
        return sys.stdout.getvalue()
    finally:
        sys.stdin, sys.stdout = old


def reset(auto=None, record=None):
    asks.clear(); pushed.clear()
    with eh.state() as s:
        s['auto_names'] = {CSE: auto} if auto else {}
        s['name_prompts'] = {}
        s['sessions'] = {CSE: {'title': record}} if record else {}


reset()
out = hook(transcript('Press 2', 'Press 2 Labels'))
check("a person's name in the transcript: no model call, no new name", not asks and not out.strip() and not pushed, out)

reset(auto='Press Board')
out = hook(transcript('Press Board'))
check("the hook's own name in the transcript: a recheck count, no new name",
      not asks and not out.strip() and eh.peek().get('name_prompts', {}).get(CSE) == 1, (out, eh.peek().get('name_prompts')))

reset(record='Press 2')
out = hook(transcript())
check("no custom-title, a title in the Kit's record: no new name", not asks and not out.strip(), out)

reset()
out = hook(transcript(), prompt='Fix the press 2 job board')
check('no name anywhere: named from the start, as before',
      len(asks) == 1 and json.loads(out)['hookSpecificOutput']['sessionTitle'] == 'Press Board', out)

reset()
out = hook(transcript('Press 2'), title='Press 2')
check('a session_title from Claude Code is used as before', not asks and not out.strip(), out)

print(f'\n{fails} failed' if fails else '\nall passed')
sys.exit(1 if fails else 0)
