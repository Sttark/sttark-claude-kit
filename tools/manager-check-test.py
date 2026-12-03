"""Tests the working rules' manager check (working-rules-hook.py --check) on copies: a temp state folder and log,
and sample transcripts. No model call: every sample ends with a short reply, so the STE check skips it.
Run: /usr/bin/python3 tools/manager-check-test.py"""
import json, os, subprocess, sys, tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../Resources/hooks/working-rules-hook.py')
d = tempfile.mkdtemp()
env = dict(os.environ, STTARK_KIT_DIR=d, STTARK_KIT_LOG=d + '/log')
fails = 0


def person(text):
    return {'type': 'user', 'message': {'role': 'user', 'content': text}}


def calls(n, name='Bash', side=False):
    out = []
    for i in range(n):
        e = {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 't%d' % i, 'name': name, 'input': {}}]}}
        r = {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 't%d' % i, 'content': 'ok'}]}}
        if side:
            e['isSidechain'] = r['isSidechain'] = True
        out += [e, r]
    return out


def reply():
    return [{'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Done.'}]}}]


def case(name, lines, want):
    global fails
    sid = 'sess-' + name.replace(' ', '-').replace(',', '')
    tp = os.path.join(d, sid + '.jsonl')
    with open(tp, 'w') as f:
        f.write('\n'.join(json.dumps(l) for l in lines) + '\n')
    subprocess.run([sys.executable, HOOK, '--check'], input=json.dumps(
        {'hook_event_name': 'Stop', 'session_id': sid, 'transcript_path': tp}), text=True, env=env)
    try:
        got = bool(json.load(open(os.path.join(d, 'working-notes.json'))).get(sid))
    except (OSError, ValueError):
        got = False
    ok = got == want
    fails += not ok
    print('ok   ' if ok else 'FAIL ', name, '-> note' if got else '-> no note')


note = '<task-notification>\n<task-id>a1</task-id>\n<status>completed</status>\n</task-notification>'
case('30 calls no agent', [person('fix it')] + calls(30) + reply(), True)
case('30 calls with one Agent', [person('fix it')] + calls(29) + calls(1, 'Agent') + reply(), False)
case('30 calls with SendMessage', [person('fix it')] + calls(29) + calls(1, 'SendMessage') + reply(), False)
case('5 calls', [person('fix it')] + calls(5) + reply(), False)
case('subagent calls ignored', [person('fix it')] + calls(3) + calls(20, side=True) + reply(), False)
case('earlier turns ignored', [person('a')] + calls(30) + reply() + [person('b')] + calls(2) + reply(), False)
case('a notification turn adds up', [person('a')] + calls(15) + reply() + [person(note)] + calls(15) + reply(), True)
case('noted once, not again on the next notification turn',
     [person('a')] + calls(30) + reply() + [person(note)] + calls(1) + reply(), False)
checkin = '[Sttark Claude Kit] Check-in: The label agent finished the barcode check. Next it adds the print test.'
case('a check-in from the Kit adds up too: it is not the person\'s prompt',
     [person('a')] + calls(15) + reply() + [person(checkin)] + calls(15) + reply(), True)
# The agent queue check: new work sent to an agent that runs, with SendMessage, and no new agent.
long_ = 'Scope change: add step 7, an Add chemical flow from a phone photo of a label. ' * 8


def send(text, kind='agent'):
    return [{'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 's1', 'name': 'SendMessage',
             'input': {'to': 'a1', 'message': text, 'recipient_kind': kind}}]}},
            {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 's1', 'content': 'ok'}]}}]


case('new work queued on a running agent', [person('add the photo flow')] + send(long_) + reply(), True)
case('short steer to a running agent', [person('use the red one')] + send('Use the red one, not blue.') + reply(), False)
case('new work with a new agent too', [person('add it')] + calls(1, 'Agent') + send(long_) + reply(), False)
case('queued in an earlier turn, noted once',
     [person('add it')] + send(long_) + reply() + [person(note)] + calls(1) + reply(), False)
log = open(d + '/log').read() if os.path.exists(d + '/log') else ''
ok = log.count('agents ') == 4 and 'ste    ' not in log
fails += not ok
print('ok   ' if ok else 'FAIL ', 'log: one agents line per note, no ste line')
# The status icon check, called in this process (no Stop run, so no STE model call on these longer replies).
import importlib.util
os.environ.update(STTARK_KIT_DIR=d, STTARK_KIT_LOG=d + '/log')
spec = importlib.util.spec_from_file_location('hook', HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def icons(name, text, want):
    global fails
    sid = 'icons-' + name.replace(' ', '-')
    tp = os.path.join(d, sid + '.jsonl')
    with open(tp, 'w') as f:
        f.write(json.dumps(person('do a and b')) + '\n'
                + json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': text}]}}) + '\n')
    hook.icon_check({'session_id': sid, 'transcript_path': tp})
    got = bool(json.load(open(os.path.join(d, 'working-notes.json'))).get(sid))
    ok = got == want
    fails += not ok
    print('ok   ' if ok else 'FAIL ', name, '-> note' if got else '-> no note')


head = '| # | Ask | Status |\n|---|---|---|\n'
icons('status cell with two icons', head + '| 1 | A | 🔄 In progress. Then 🔴 you select |', True)
icons('one icon per row', head + '| 1 | A | ✅ Done |\n| 2 | B | 🔴 Needs you: pick one |', False)
icons('two icons outside a table', 'A is ✅ and B is 🔄.', False)
print('all passed' if not fails else '%d failed' % fails)
sys.exit(1 if fails else 0)

