#!/usr/bin/python3
"""Tests Auto effort for messages that arrive while a turn runs (Resources/hooks/effort-hook.py). Claude Code saves such
a message as an attachment (queued_command), not as a user entry. The check at 10, 25 and 50 steps (on_tool(),
turn_so_far()): the count starts again at each message, the person's newest message is the request, the earlier ones stay
in view, and a message of another session, the Kit or a background task never takes the request's place. The check at a
prompt (on_prompt(), turn_runs()): in the middle of a turn it can raise the level and not lower it, and between turns, after
an interrupt or after a copy that stopped it works as at any prompt. The conversation it gives the model (recent()): the
person's queued messages are in it, and the prompt being judged is not there twice. On copies: a temp state folder, log
and HOME, and conversations with made-up words. The model check and the send to the server are stand-ins, so no model is
called and no session is changed. Prints each case; exits 1 if any fails. STTARK_TEST_HOOKS names another hooks folder to
test, such as one from before a change.
Run: /usr/bin/python3 tools/queued-effort-test.py"""
import importlib.util, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.environ.get('STTARK_TEST_HOOKS') or os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
T = tempfile.mkdtemp(prefix='queued-effort-test-')
HOME, KIT, LOG = (os.path.join(T, x) for x in ('home', 'kit', 'log'))
for k in [k for k in os.environ if k.startswith('CLAUDE')]:
    del os.environ[k]
os.environ.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_EFFORT_DRY='1')
os.makedirs(KIT)
os.makedirs(os.path.join(HOME, '.claude'))
spec = importlib.util.spec_from_file_location('effort_hook', os.path.join(HOOKS, 'effort-hook.py'))
eh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eh)

failed, asked, sent = [], [], []
answer = {'v': 'high'}
SID = 'cse_01TESTqueued'
TP = os.path.join(T, 'conversation.jsonl')
KITS = '[Sttark Claude Kit] '
clock = {'t': time.time() - 7200, 'n': 0}


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {str(detail)[:600]}'))
    if not ok:
        failed.append(name)


def judge(ask, system=eh.RULES):
    asked.append(ask)
    return answer['v'], answer['v'] + ' - A test reason.'


eh.judge = judge
eh.send = lambda sid, level: (sent.append(level) or (200, 'ok', 'rid-1'))
eh.by_hand = lambda sid, why, d=None: False
eh.typed_waits = lambda sid: None
eh.session_process = lambda: (None, '')
eh.title_later = lambda sid, x: None
eh.time.sleep = lambda s: None


# ---------- a conversation, as Claude Code saves it ----------

def entry(typ, **k):
    clock['t'] += 1
    clock['n'] += 1
    return dict({'type': typ, 'uuid': 'u%d' % clock['n'], 'isSidechain': False,
                 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(clock['t']))}, **k)


def user(text, kind='human', **k):  # a message that starts a turn
    return entry('user', message={'role': 'user', 'content': text}, **dict({'origin': {'kind': kind}} if kind else {}, **k))


def queued(text, kind='human', mode='prompt', **k):  # a message that Claude takes in the middle of a turn
    d = entry('attachment', attachment=dict({'type': 'queued_command', 'prompt': text, 'commandMode': mode},
                                            **dict({'origin': {'kind': kind}} if kind else {}, **k)))
    d['timestamp'] = '2026-01-05T08:00:00.000Z'  # when it was typed: before the steps that are above it in the file
    return d


def peer(text, make=queued):
    return make(KITS + text, 'peer', isMeta=True)


def notice(make=queued, kind='task-notification'):
    k = {'mode': 'task-notification'} if make is queued else {}
    return make('<task-notification> <task-id>a1</task-id> The label count finished </task-notification>', kind, **k)


def steps(n):
    out = []
    for _ in range(n):
        a = entry('assistant', message={'role': 'assistant', 'stop_reason': 'tool_use', 'content': [
            {'type': 'tool_use', 'id': 'toolu_%d' % clock['n'], 'name': 'Bash', 'input': {'command': 'ls'}}]})
        out += [a, entry('user', toolUseResult={}, message={'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': a['message']['content'][0]['id'], 'content': 'ok'}]})]
    return out


def says(text, stop='end_turn'):
    return entry('assistant', message={'role': 'assistant', 'stop_reason': stop, 'content': [{'type': 'text', 'text': text}]})


def ends(text='Done.'):
    return [says(text), entry('system', subtype='stop_hook_summary')]


def add(*rows):
    with open(TP, 'a') as f:
        for r in rows:
            f.write(''.join(json.dumps(x) + '\n' for x in (r if isinstance(r, list) else [r])))


def conv(*rows):
    """Start the conversation again with these entries; add() adds more."""
    open(TP, 'w').close()
    add(*rows)


def state(level='high', st=None, **x):
    with open(eh.STATE, 'w') as f:
        json.dump(dict({'sessions': {SID: dict({'level': level}, **x)}}, **(st or {})), f)


def session():
    return json.load(open(eh.STATE))['sessions'][SID]


def last_log():
    return (open(LOG).read().strip().splitlines() or [''])[-1] if os.path.exists(LOG) else ''


def step(pick, now='high'):
    """The hook after a step: what the model was asked, or None with no check."""
    del asked[:], sent[:]
    answer['v'] = pick
    eh.on_tool({'tool_name': 'Bash', 'transcript_path': TP, 'effort': {'level': now}}, SID)
    return asked[0] if asked else None


def prompt(text, pick):
    """The hook at a prompt, the same."""
    del asked[:], sent[:]
    answer['v'] = pick
    eh.on_prompt({'prompt': text, 'transcript_path': TP}, SID)
    return asked[0] if asked else None


def request(ask):
    """The requests in the question: (the newest, the earlier ones)."""
    head = (ask or '').split('\n\nWork so far (')[0]
    new, _, old = head.partition('Earlier requests, newest first.')
    return new, old


DEPLOY = 'Ask the web team to put the reprint fix live.'
REDESIGN = 'Think about how we can redesign the quote page and the reorder page for labels, from the start.'
SIDE = 'Do you think a price on that page is a good idea?'

# ---------- a large request during a small one ----------
conv(user(DEPLOY), steps(8), ends(), notice(user), steps(9), peer('The small change is late.'), steps(9))
state('medium')
big = queued(REDESIGN)
add(big)
prompt(REDESIGN, 'xhigh')
check('a large request in the middle of a turn raises the level at once', sent == ['xhigh'], (sent, last_log()))
add(steps(3))
check('3 steps after it there is no check, also with 29 steps since the first request', step('high', 'xhigh') is None, asked)
add(steps(7))
ask = step('xhigh', 'xhigh')
new, old = request(ask)
check('10 steps after it: a check, with that message as the newest request', REDESIGN in new and DEPLOY not in new, ask)
check('... the first request is there too, as an earlier one', DEPLOY in old and REDESIGN not in old, ask)
check('... its own count: the uuid of the queued entry, and 10 steps', session().get('checks') == {'turn': big['uuid'], 'done': [10]}
      and 'at 10 steps' in last_log() and REDESIGN[:40] in last_log(), (session(), last_log()))
add(steps(15))
a25 = step('xhigh', 'xhigh')
add(steps(25))
a50 = step('high', 'xhigh')
check('the checks at 25 and 50 steps run after it too', bool(a25 and a50) and 'at 50 steps' in last_log() and sent == ['high'],
      (last_log(), sent))

# ---------- a side question during large work ----------
conv(user(REDESIGN), steps(52))
state('xhigh', checks={'turn': 'old', 'done': [10, 25, 50]}, reason='A redesign from the start')
prompt(SIDE, 'medium')
check('a side question in the middle of a turn does not lower the level', not sent and session()['level'] == 'xhigh', (sent, session()))
line = last_log()
check('... one keep line gives the level it picked, and why it did not set it', line[20:].startswith('keep   %s xhigh (' % SID)
      and ') medium - not set now: a turn still runs' in line and 'Why medium: A test reason. | ' + SIDE in line, line)
check('... and the reason for the level stays that of the work', session().get('reason') == 'A redesign from the start', session())
add(queued(SIDE), steps(10))
ask = step('medium', 'xhigh')
new, old = request(ask)
check('10 steps after it: a check that has both the side question and the redesign',
      SIDE in new and REDESIGN in old and 'still be under way' in old, ask)
check('... which can lower the level', sent == ['medium'] and 'lower  %s xhigh->medium at 10 steps' % SID in last_log(), last_log())

# ---------- messages that are not the person's ----------
for what, row, text in (('a message of another session', peer('The order page is live.'), KITS + 'The order page is live.'),
                        ('the end of a background task', notice(), '<task-notification> The label count finished'),
                        ('a message that only has isMeta', queued('Go on with the work.', None, isMeta=True), 'Go on with the work.')):
    conv(user(REDESIGN), steps(30))
    state('xhigh', checks={'turn': 'old', 'done': [10, 25, 50]})
    add(row)
    prompt(text, 'low')
    check(what + ' does not lower the level in the middle of a turn', not sent and 'low - not set now' in last_log(), last_log())
    add(steps(9))
    none = step('high', 'xhigh')
    add(steps(1))
    ask = step('high', 'xhigh')
    check('... it starts the count again', none is None and ask and 'at 10 steps' in last_log(), (none, last_log()))
    check('... it is not the request: that is still the person\'s, with all the work since it',
          (ask or '').startswith('User request:\n' + REDESIGN + '\n\nWork so far (40 tool calls, 0 failed)'), ask)
    check('... the account of the work says that it arrived', 'A message arrived, not from the user: ' in (ask or ''), ask)
for what, row in (("the Kit's check-in", queued(KITS + 'Check-in: Tell me how your work goes.', 'peer', isMeta=True)),
                  ('a task end that no prompt hook sees', notice(kind=None)),
                  ('a line of the queue alone, which Claude did not take', dict(entry('queue-operation'), operation='enqueue', content=SIDE))):
    conv(user(REDESIGN), steps(9), row, steps(1))
    state('xhigh')
    ask = step('high', 'xhigh')
    check(what + ' does not start the count again, and is no request', (ask or '').startswith('User request:\n' + REDESIGN + '\n\n')
          and 'at 10 steps' in last_log(), (ask, last_log()))

# ---------- the forms of a message ----------
conv(user(DEPLOY), steps(5), queued([{'type': 'text', 'text': REDESIGN}, {'type': 'image', 'source': {}}]), steps(10))
state('xhigh')
new, old = request(step('xhigh', 'xhigh'))
check('a queued message in list form, with a picture', REDESIGN in new and DEPLOY in old, (new, old))
conv(user(REDESIGN), steps(5), queued([{'type': 'image', 'source': {}}]), steps(10))
state('xhigh')
new, old = request(step('xhigh', 'xhigh'))
check('a picture with no words: the request before it is there', 'a picture or a file' in new and REDESIGN in old, (new, old))
reply = '<!-- reply 2 -->\n> The quote page has three steps.\n\nMake it one step.'
conv(user(DEPLOY), steps(5), queued(reply), steps(10))
state('xhigh')
new, old = request(step('xhigh', 'xhigh'))
check('a reply to a part of an answer is the person\'s, with the comment that the app puts before it', 'Make it one step.' in new
      and DEPLOY in old, (new, old))
conv(user('First. ' + 'X' * 4000), steps(3), queued('Second. ' + 'Q' * 700), steps(3), queued('Third. ' + 'Z' * 4000), steps(10))
state('xhigh')
new, old = request(step('xhigh', 'xhigh'))
check('long requests: about 3000 characters in all, and the newest gets the most', 1900 < new.count('Z') <= 2000
      and old.count('Q') == 700 and 'First.' in old and 2900 < sum(map((new + old).count, 'XQZ')) <= 3000,
      [(new + old).count(x) for x in 'XQZ'])
conv(user(REDESIGN), steps(30), entry('system', subtype='compact_boundary'),
     user('This session is being continued from a previous conversation. The work was on labels.', None, isCompactSummary=True), steps(10))
state('xhigh')
ask = step('xhigh', 'xhigh')
check('after Claude Code compacts the conversation: a new count, and the request is still the person\'s',
      (ask or '').startswith('User request:\n' + REDESIGN) and 'at 10 steps' in last_log(), (ask, last_log()))

# ---------- a builder, which gets its work from its lead ----------
conv(peer('You are the builder. Add the roll count to the order page.', user), steps(10))
state('high')
ask = step('high')
check("a session with only its lead's messages: the message that started the turn is the request",
      (ask or '').startswith('User request:\n' + KITS + 'You are the builder.'), ask)
add(peer('Use the short name in the header.'), steps(10))
ask = step('medium')
check('... a queued one does not take its place, and the check after it can lower the level', (ask or '').startswith(
    'User request:\n' + KITS + 'You are the builder.') and 'Use the short name' in ask and sent == ['medium'], (ask, sent))

# ---------- a plain turn, and a message between turns: as before ----------
conv(user(DEPLOY), steps(9))
state('high')
check('a plain turn: no check at 9 steps', step('low') is None)
add(steps(1))
ask = step('low')
work = '\n'.join('%d. Bash {"command": "ls"}' % (i + 1) for i in range(10))
check('a plain turn: the question at 10 steps, word for word', ask == (
    f'User request:\n{DEPLOY}\n\nWork so far (10 tool calls, 0 failed):\n{work}\n\nCurrent effort: high\n\nEffort level for the rest?'), ask)
check('... and the check runs one time', sent == ['low'] and step('low') is None, sent)
for what, rows in (('after a turn that ended', [user(REDESIGN), steps(12), ends()]),
                   ('after an answer whose end mark is not there yet', [user(REDESIGN), steps(12), says('Done.')]),
                   ('after an interrupt', [user(REDESIGN), steps(12), user([{'type': 'text', 'text': '[Request interrupted by user for tool use]'}], None)]),
                   ('after an error of the API', [user(REDESIGN), steps(12), dict(says('API Error', None), isApiErrorMessage=True)]),
                   ('that is in the record already', [user(REDESIGN), steps(12), ends(), user(SIDE)]),
                   ('in a new conversation', [])):
    conv(*rows)
    state('xhigh')
    prompt(SIDE, 'medium')
    check('a message ' + what + ' can lower the level', sent == ['medium'], (sent, last_log()))
conv(user(REDESIGN), steps(12))
state('xhigh')
start = time.strftime('%a %b %d %H:%M:%S %Y', time.localtime(clock['t'] + 60))
eh.session_process, eh.level_at_start = lambda: ('4242 ' + start, 'xhigh'), lambda sid, x, launched: 'xhigh'
prompt(SIDE, 'medium')
check('a message after a copy stopped in the middle of its turn can lower the level', sent == ['medium'], (sent, last_log()))
eh.session_process = lambda: (None, '')
conv(user(REDESIGN), steps(12), steps(1)[:1])
state('xhigh')
prompt(SIDE, 'medium')
check('a step with no result yet is a turn that runs', not sent, (sent, last_log()))

# ---------- the range, Manual and paused ----------
state('max', st={'effort_range': {'min': 'medium', 'max': 'xhigh'}})
prompt(SIDE, 'low')
check('a session over its range moves into it, also in the middle of a turn, and no lower', sent == ['xhigh']
      and 'change %s max->xhigh' % SID in last_log(), (sent, last_log()))
for k, x, st in (('manual', {'manual': True}, None), ('paused', {}, {'paused': True})):
    state('xhigh', st=st, **x)
    check(k + ': no check of a queued message', prompt(SIDE, 'low') is None and not sent and (k + ' ' + SID) in last_log(), last_log())

# ---------- the conversation that the check at a prompt gets ----------
conv(user(DEPLOY), says('I will ask them.', 'tool_use'), steps(2), queued(REDESIGN), peer('The order page is live.'), notice(), steps(1),
     says('I look at the pages first.', 'tool_use'), steps(1))
got = eh.recent(TP, SIDE)
check('the queued message of the person is in the conversation, in its place', got == (
    f'User: {DEPLOY}\n\nClaude: I will ask them.\n\nUser: {REDESIGN}\n\nClaude: I look at the pages first.'), got)
add(queued(SIDE))
check('the message being judged is not there twice, when it is in the record already', eh.recent(TP, SIDE) == got, eh.recent(TP, SIDE))
conv(user(DEPLOY), says('I will ask them.', 'tool_use'), steps(1), queued(REDESIGN), queued(SIDE))
got = eh.recent(TP, SIDE)
check('... nor when another queued message is just before it', REDESIGN in got and SIDE not in got, got)
conv(user(DEPLOY), says('I asked them.'), user(SIDE))
check('... nor when it starts a turn', eh.recent(TP, SIDE) == f'User: {DEPLOY}\n\nClaude: I asked them.', eh.recent(TP, SIDE))

shutil.rmtree(T, ignore_errors=True)
print('all passed' if not failed else f'{len(failed)} failed')
sys.exit(1 if failed else 0)
