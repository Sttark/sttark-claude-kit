"""Tests the working rules' Stop checks (working-rules-hook.py --check) on copies: a temp state folder and log, and
sample transcripts: the manager check, the agent queue check, the status icon check and the multiple choice check. No
model call: every sample run with --check ends with a short reply, so the STE check skips it; the longer ones call the
check's function in this process.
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
json.dump({'builders': {'cse_01Builder': {'cse': 'cse_01Builder', 'lead': 'cse_01Person', 'at': 1}}},
          open(os.path.join(d, 'state.json'), 'w'))
spec = importlib.util.spec_from_file_location('hook', HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
spec = importlib.util.spec_from_file_location('cards', os.path.join(os.path.dirname(HOOK), 'cards.py'))
cards = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cards)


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

# The multiple choice check, in this process too: while the switch is on, a reply with 2 or more open 🔴 rows, in a
# session a person talks to, asks them on the card, else it gets a note. A row marked "not now" is not open, but it
# needs the q line at the end, unless cards showed in the turn.
SERVER = 'claude --print --sdk-url https://api.example.com/v1/code/sessions/cse_01Person --session-id cse_01Person ' \
         '--input-format stream-json --output-format stream-json'
os.environ['STTARK_CLAUDE_ARGS'] = SERVER
os.environ.pop('CLAUDE_CODE_BRIDGE_SESSION_ID', None)
two = head + '| 1 | Press for the roll job | 🔴 Needs you: on the card |\n| 2 | Supplier for the cores | 🔴 Needs you: on the card |'
one = head + '| 1 | Press for the roll job | 🔴 Needs you: Press 2 or Press 4 |\n| 2 | Die order | ✅ Done |'
ask = [{'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'q1', 'name': 'AskUserQuestion',
        'input': {'questions': []}}]}},
       {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'q1', 'content': 'Press 2'}]}}]


def mc(name, text, want, before=(), args=SERVER):
    global fails
    sid = 'mc-' + name.replace(' ', '-').replace(',', '').replace(':', '')
    tp = os.path.join(d, sid + '.jsonl')
    with open(tp, 'w') as f:
        for l in [person('do a and b')] + list(before) + [{'type': 'assistant', 'message': {'content': [
                {'type': 'text', 'text': text}]}}]:
            f.write(json.dumps(l) + '\n')
    os.environ['STTARK_CLAUDE_ARGS'] = args
    hook.mc_check({'session_id': sid, 'transcript_path': tp})
    os.environ['STTARK_CLAUDE_ARGS'] = SERVER
    got = (json.load(open(os.path.join(d, 'working-notes.json'))).get(sid) or [''])[0]
    ok = (want in got) if want else not got
    fails += not ok
    print('ok   ' if ok else 'FAIL ', 'multiple choice:', name, '-> ' + (got[:60] if got else 'no note'))


mc('two red rows and no card', two, 'asked no question with AskUserQuestion')
mc('two red rows, asked on the card in the turn', two, '', before=ask)
mc('a card in an earlier turn does not count', two, 'asked no question',
   before=ask + reply() + [person('and the cores?')])
mc('one red row needs no card', one, '')
closed = ask[:1] + [{'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'q1', 'is_error': True,
                                                              'content': cards.NOTE}]}}]
typed = [person('[Sttark Claude Kit] A wait you handed to the Kit has ended.\n\n' + cards.NOTE_TYPED)]
mc('news closed the card, and no new one', two, 'News closed your question card, and your last reply had 2 open', before=closed)
mc('news closed the card, one question left and no new card', one, 'also a single question', before=closed)
mc('news closed the card in the Kit\'s own copy, and no new one', one, 'News closed your question card', before=ask[:1] + typed)
behind = [{'type': 'attachment', 'attachment': {'type': 'hook_additional_context', 'content': [cards.BEHIND]}}]
rejected = [{'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'q1', 'is_error': True,
                                                      'content': 'The user doesn\'t want to proceed with this tool use.'}]}}]
mc('news closed the card, and a hook said so', one, 'News closed your question card', before=ask[:1] + rejected + behind)
printed = [{'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'b1', 'name': 'Bash',
            'input': {'command': 'cat cards.py'}}]}},
           {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'b1',
                                                     'content': cards.NOTE + cards.NOTE_TYPED + cards.BEHIND}]}}]
mc('a command printed the words, and no card showed', one, '', before=printed)
mc('a command printed the words after an answered card', two, '', before=ask + printed)
mc('a message has the words, and no card showed', one, '', before=typed)
mc('news closed the card, then a command printed the words', one, 'News closed your question card', before=closed + printed)
mc('news closed the card, then one new card', two, '', before=closed + ask)
mc('news closed the card, and nothing is open now', head + '| 1 | Press for the roll job | ✅ Press 2 |', '', before=closed)
later = '\n| 3 | Die order | 🔴 Needs you: Die A or Die B (not now) |'
q2 = '\n\nType `q` to answer the 1 open questions.'
mc('one open row and one not now, with the q line: no note', head + '| 1 | Press for the roll job | 🔴 Needs you: Press 2 '
   'or Press 4 |' + later + q2, '')
mc('a not now row and no q line', head + '| 1 | Die order | 🔴 Needs you: Die A or Die B (not now) |', 'no `q` line')
mc('a not now row, cards shown in the turn: no q line needed', two + later, '', before=ask)
mc('two open rows and a not now row, no card and no q line: both notes', two + later, 'asked no question')
got = json.load(open(os.path.join(d, 'working-notes.json'))).get('mc-two-open-rows-and-a-not-now-row-no-card-and-no-q-line-both-notes') or ['']
ok = 'no `q` line' in got[0]
fails += not ok
print('ok   ' if ok else 'FAIL ', 'multiple choice: the note names both misses')
mc('two open rows and a not now row with the q line: the card note only', two + later + q2, 'asked no question')
mc('a builder is not checked', two, '', args=SERVER.replace('cse_01Person', 'cse_01Builder'))
mc('a claude -p run is not checked', two, '', args='claude -p "check the roll job"')
open(os.path.join(d, 'multiple-choice.off'), 'w').close()
mc('the switch off: no check', two + later, '')
os.remove(os.path.join(d, 'multiple-choice.off'))
log = open(d + '/log').read()
ok = log.count('mc     ') == 17 and 'not checked: a builder' in log and 'not checked: a claude -p run' in log \
    and 'ok: 2 open 🔴 rows, 0 not now, asked on the card' in log and 'with the q line' in log
fails += not ok
print('ok   ' if ok else 'FAIL ', 'multiple choice: log lines start with mc, for each reply it checks')
print('all passed' if not fails else '%d failed' % fails)
sys.exit(1 if fails else 0)

