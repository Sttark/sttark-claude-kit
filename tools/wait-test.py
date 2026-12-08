#!/usr/bin/python3
"""Tests claude-wait on copies: a temporary state folder and log, STTARK_WAIT_DRY so nothing is brought back or sent.
Checks the times it reads, that --by and --why are needed, the list, cancel, and that the minute check ends a time
wait, a deadline and a merged pull request (Sttark/sttark-claude-kit#83, read with gh) and keeps an open one.
Run from the repo root: /usr/bin/python3 tools/wait-test.py"""
import datetime as dt, importlib.util, json, os, subprocess, sys, tempfile, time

HOOK = os.path.abspath('Resources/hooks/wait.py')
d = tempfile.mkdtemp(prefix='kit-wait-')
env = dict(os.environ, STTARK_KIT_DIR=d, STTARK_KIT_LOG=os.path.join(d, 'log'), STTARK_WAIT_DRY='1')
json.dump({}, open(os.path.join(d, 'state.json'), 'w'))


def run(*a):
    r = subprocess.run(['/usr/bin/python3', HOOK] + list(a), capture_output=True, text=True, env=env)
    return r.returncode, r.stdout + r.stderr


os.environ.update(STTARK_KIT_DIR=d, STTARK_KIT_LOG=os.path.join(d, 'log'))  # the module in this process too
spec = importlib.util.spec_from_file_location('w', HOOK)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
thu = dt.datetime(2026, 11, 12, 16, 0)
assert dt.datetime.fromtimestamp(w.when('2 weekdays', thu)).weekday() == 0, 'Thursday + 2 weekdays is Monday'
assert w.when('+4h', thu) == (thu + dt.timedelta(hours=4)).timestamp()
assert dt.datetime.fromtimestamp(w.when('9:00', thu)).day == 13, 'a past clock time is tomorrow'
assert w.when('2026-11-16 17:00') == dt.datetime(2026, 11, 16, 17, 0).timestamp()

assert run('pr', 'Sttark/sttark-claude-kit#83', 'merged', '--why', 'x')[0] == 2, '--by is needed'
assert run('pr', 'Sttark/sttark-claude-kit#83', 'merged', '--by', '+1d')[0] == 2, '--why is needed'
assert run('pr', 'Sttark/sttark-claude-kit#83', 'merged', '--by', '+1d', '--why', 'merged one')[0] == 0
assert run('pr', 'Sttark/sttark-claude-kit#1', 'closed', '--by', '+1d', '--why', 'closed one')[0] == 0
assert run('at', '+0m', '--why', 'time one')[0] == 0
code, out = run('email-reply', 'abc', '--by', '+1d', '--what', "Sample Co's reply", '--why', 'reply one')
assert code == 0 and 'handoff line' in out and "Sample Co's reply" in out, out
s = json.load(open(os.path.join(d, 'state.json')))
late = [k for k, v in s['waits'].items() if v['why'] == 'reply one'][0]
s['waits'][late]['by'] = time.time() - 1
json.dump(s, open(os.path.join(d, 'state.json'), 'w'))
assert len(run('--list')[1].strip().splitlines()) == 4
code, out = run('--check')
assert 'was merged' in out, out
assert 'The time you set came' in out, out
assert 'The deadline came' in out, out
p = w.prompt_for(dict(s['waits'][late], cse=''), 'The deadline came', True)
assert 'ask for the go in your claude-notify message' in p and 'ask in one line' not in p and w.NOTIFY in p, \
    'a late wait asks for the go in its one claude-notify message, not in a second line: ' + p
for k, v in json.load(open(os.path.join(d, 'state.json')))['waits'].items():
    if v['why'] == 'closed one':
        assert run('--cancel', k)[0] == 0
assert len(run('--list')[1].strip().splitlines()) == 3

# --help (and no arguments) carries the forms and the advice for each channel, which the working rules leave out
code, usage = run('--help')
assert code == 0 and run()[1] == usage and usage.strip() == w.USAGE, usage[:200]
for words in ('claude-wait pr <owner/repo#n> merged|closed', 'email-reply <thread id> --from <sender>',
              '--query "from:(<the site\'s domain>)"', 'claude-mail sign-in <address>', 'claude-mail search',
              "supplier's messenger", 'claude-window', 'how\n          the call went', 'check-script <path>',
              'Exit 0 means it happened', 'only when nothing free works', 'Prefer pr, at and check-script',
              'A claude-wait at alone is wrong', 'only as the deadline (--by)', '3 weekdays', 'Monday afternoon',
              'in --why, in one line', 'safety net', 'set a wait for each answer that you need', '--cancel <id>'):
    assert words in usage, words
assert '—' not in usage and ' -- ' not in usage, 'no em-dashes or double hyphens in prose'

# the prompt that brings a session back carries the whole claude-notify instruction (the working rules do not)
w.KIT, w.STATE, w.LOG = d, os.path.join(d, 'state.json'), os.path.join(d, 'log')  # the copies, in this process too
p = w.prompt_for({'id': 'abc123', 'kind': 'at', 'at': time.time(), 'set_at': time.time() - 60, 'why': 'look at it'},
                 'The time you set came', False)
for words in ('[Sttark Claude Kit] A wait you handed to the Kit has ended.',
              'claude-notify "<subject>" "<message>" [--link <url>]', 'Reach me by', 'PushNotification tool',
              'stand alone', 'Nothing needed from you.', 'Example: "Your reporter works again',
              'in a live chat stays in the session: no claude-notify'):
    assert words in p, words

# a wake at the usage limit is held and comes after the reset; a bring-back whose first prompt never started a turn is
# tried again, then the person is told (in-process, with stand-ins for the hooks: nothing real is touched)
HELD, sent, brought = [True], [], []


class LimitHook:
    held = staticmethod(lambda sid=None, transcript=None: HELD[0])


class Notify:
    IN_KIT = 'in-kit'
    send = staticmethod(lambda *a, **k: sent.append((a, k)) or [('mail', ('x', 'y'))])


class Nothing:
    def __getattr__(self, name):
        return lambda *a, **k: None


w.load = lambda n: LimitHook if n == 'limit-hook' else Notify if n == 'notify' else Nothing()
w.bring_back = lambda x, prompt=None: brought.append((x['id'], prompt)) or True
w.DRY = False
tp = os.path.join(d, 't1.jsonl')
open(tp, 'w').write(json.dumps({'type': 'user', 'message': {'content': 'old'}}) + '\n')
wt = {'id': 't1', 'kind': 'at', 'at': time.time() - 5, 'set_at': time.time() - 3600, 'why': 'keep going', 'cse': 'cse_01TEST',
      'sid': 'sid-1', 'transcript': tp, 'title': 'Held test', 'session_url': ''}
json.dump({'waits': {'t1': dict(wt)}}, open(w.STATE, 'w'))
open(w.LOG, 'w').close()
w.check()
assert not brought and w.peek()['waits']['t1'].get('stage') is None, 'at the usage limit the wake is held'
assert 'usage limit' in open(w.LOG).read(), open(w.LOG).read()
w.check()
assert open(w.LOG).read().count('usage limit') == 1, 'the hold is logged once'
HELD[0] = False
w.check()
assert [b[0] for b in brought] == ['t1'] and 'A wait you handed to the Kit has ended' in brought[0][1], brought
assert w.peek()['waits']['t1']['stage'] == 'back', 'after the reset the wake is delivered'
assert '(id t1)' in brought[0][1], 'the prompt names its wait, so the Kit can find it in the conversation'

# the session never started a turn (its copy sat at a question, or was ended): tried again, up to BACK_TRIES
back = lambda **k: json.dump({'waits': {'t1': dict(wt, stage='back', back_at=time.time() - w.STARTED_CHECK - 5, what='x', **k)}},
                              open(w.STATE, 'w'))
back()
w.check()
x = w.peek()['waits']['t1']
assert x.get('stage') is None and x['back_tries'] == 2 and not x.get('tried_at'), x
assert 'did not start a turn' in open(w.LOG).read()
brought.clear()
w.check()
assert [b[0] for b in brought] == ['t1'] and w.peek()['waits']['t1']['stage'] == 'back', 'the next minute delivers it again'
# the prompt is in the conversation: it started, nothing more happens
open(tp, 'a').write(json.dumps({'type': 'user', 'message': {'content': brought[0][1]}}) + '\n')
back(back_tries=2)
brought.clear()
w.check()
x = w.peek()['waits']['t1']
assert x['stage'] == 'back' and x.get('started') and not brought, x
# still nothing after the last try: the Kit tells the person, and the wait ends
open(tp, 'w').write('')
back(back_tries=w.BACK_TRIES)
sent.clear()
w.check()
assert 't1' not in (w.peek().get('waits') or {}), 'the wait ends'
assert len(sent) == 1 and 'did not start' in sent[0][0][1], sent

# a retry delivers the SAME wake again at once, for every kind: no new check (an email already told is left out of the
# next one, a model check waits for 7 AM to 9 PM, a pull request and a script for their interval)
for kind in ('at', 'pr', 'email-reply', 'check-script', 'check-prompt'):
    checked = []
    real = w.CHECKS[kind]
    w.CHECKS[kind] = lambda x: checked.append(x['id']) or (False, '')
    found = {'id': 'm1', 'thread_id': 'th1'} if kind == 'email-reply' else {}
    open(tp, 'w').write('')
    json.dump({'waits': {'t1': dict(wt, kind=kind, at=time.time() + 999, stage='back', back_at=time.time() - w.STARTED_CHECK - 5,
                                    what='the %s thing happened' % kind, late=False, back_found=found,
                                    back_found_ids=['m1'] if found else [], read_at=time.time())}}, open(w.STATE, 'w'))
    w.check()
    x = w.peek()['waits']['t1']
    assert x.get('stage') is None and (x.get('ready') or {}).get('what') == 'the %s thing happened' % kind, (kind, x)
    brought.clear()
    w.check()
    assert not checked, (kind, 'the check ran again')
    assert [b[0] for b in brought] == ['t1'] and w.peek()['waits']['t1']['stage'] == 'back', (kind, brought)
    assert 'the %s thing happened' % kind in brought[0][1], (kind, brought[0][1])
    w.CHECKS[kind] = real
print('ok')
