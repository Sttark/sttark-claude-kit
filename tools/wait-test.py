#!/usr/bin/python3
"""Tests claude-wait on copies: a temporary state folder, log and home folder, STTARK_WAIT_DRY so nothing is brought
back or sent, and a stand-in for gh (STTARK_WAIT_GH) that answers from a file of made-up pull requests, so no real
pull request is read. Checks the times it reads, that --by and --why are needed, the list, cancel, and that the minute
check ends a time wait, a deadline, a merged and a closed pull request and keeps an open one. Then the updated wait
on a pull request: what it keeps when it is set, each kind of change that ends it, one time, what does not end it
(no change, checks that failed already, checks that pass, the session's own commit and comment), the deadline, and a
gh read that fails.
Run from the repo root: /usr/bin/python3 tools/wait-test.py"""
import datetime as dt, importlib.util, json, os, subprocess, sys, tempfile, time

HOOK = os.path.abspath('Resources/hooks/wait.py')
d = tempfile.mkdtemp(prefix='kit-wait-')
home = os.path.join(d, 'home')
os.makedirs(home)
# The stand-in for gh: it answers `gh pr view <n> -R <repo> --json <fields>` with those fields of the pull request in
# gh.json, and `gh api ... repos/<repo>/pulls/<n>/comments --jq ...` with its review comments, one a line, as that
# --jq prints them. "fail" (view, inline) makes that read fail. Each call goes in gh.calls.
GH, PRS, CALLS = os.path.join(d, 'gh'), os.path.join(d, 'gh.json'), os.path.join(d, 'gh.calls')
open(GH, 'w').write('''#!/usr/bin/python3
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
a = sys.argv[1:]
open(os.path.join(d, 'gh.calls'), 'a').write(' '.join(a) + '\\n')
if a[:2] == ['pr', 'view']:
    key, part = '%s#%s' % (a[a.index('-R') + 1], a[2]), 'view'
elif a[:1] == ['api']:
    x = next(x for x in a if x.startswith('repos/')).split('?')[0].split('/')
    key, part = '%s/%s#%s' % (x[1], x[2], x[4]), 'inline'
else:
    sys.exit('the stand-in for gh does not know: ' + ' '.join(a))
p = json.load(open(os.path.join(d, 'gh.json'))).get(key)
if p is None or p.get('fail') == part:
    sys.exit('HTTP 502: Bad Gateway (the stand-in for gh)')
if part == 'view':
    print(json.dumps({k: p['view'].get(k) for k in a[a.index('--json') + 1].split(',')}))
else:
    for c in p.get('inline') or []:
        print(json.dumps({'id': c['id'], 'who': (c.get('user') or {}).get('login'), 'text': (c.get('body') or '')[:400],
                          'url': c.get('html_url')}))
''')
os.chmod(GH, 0o755)
CSE = 'cse_01WAITTEST'  # the session the test runs as, by name and link in the state, so nothing asks the server
SESSION = {'title': 'Press 4 job board', 'url': 'https://claude.ai/code/session_01WAITTEST'}
os.environ['STTARK_ALERTS_START'] = 'off'  # as on a Mac, also when this test runs on Linux
OWN = dict(STTARK_KIT_DIR=d, STTARK_KIT_LOG=os.path.join(d, 'log'), HOME=home, STTARK_WAIT_GH=GH,
           CLAUDE_CODE_BRIDGE_SESSION_ID='session_01WAITTEST', CLAUDE_CODE_SESSION_ID='sid-wait-test')
env = dict({k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE_CODE_', 'CLAUDECODE', 'CLAUDE_PID'))},
           STTARK_WAIT_DRY='1', **OWN)
json.dump({'sessions': {CSE: dict(SESSION)}}, open(os.path.join(d, 'state.json'), 'w'))
REPO = 'sttark-labels/press-board'
LINK = 'https://github.com/%s/pull/' % REPO


def pull(n, state='OPEN', **k):
    """A made-up pull request as gh pr view --json gives it."""
    return dict({'state': state, 'title': 'Roll count on the job board', 'url': LINK + str(n), 'mergedAt': None,
                 'mergedBy': None, 'closedAt': None, 'headRefOid': '', 'commits': [], 'comments': [], 'reviews': [],
                 'statusCheckRollup': []}, **k)


def gh_has(prs):
    json.dump(prs, open(PRS, 'w'))


gh_has({REPO + '#7': {'view': pull(7, 'MERGED', mergedBy={'login': 'sam-slitter'})}, REPO + '#3': {'view': pull(3, 'CLOSED')},
        REPO + '#5': {'view': pull(5)}})


def run(*a):
    r = subprocess.run(['/usr/bin/python3', HOOK] + list(a), capture_output=True, text=True, env=env)
    return r.returncode, r.stdout + r.stderr


os.environ.update(OWN)  # the module in this process too
spec = importlib.util.spec_from_file_location('w', HOOK)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
thu = dt.datetime(2026, 11, 12, 16, 0)
assert dt.datetime.fromtimestamp(w.when('2 weekdays', thu)).weekday() == 0, 'Thursday + 2 weekdays is Monday'
assert w.when('+4h', thu) == (thu + dt.timedelta(hours=4)).timestamp()
assert dt.datetime.fromtimestamp(w.when('9:00', thu)).day == 13, 'a past clock time is tomorrow'
assert w.when('2026-11-16 17:00') == dt.datetime(2026, 11, 16, 17, 0).timestamp()

assert run('pr', REPO + '#7', 'merged', '--why', 'x')[0] == 2, '--by is needed'
assert run('pr', REPO + '#7', 'merged', '--by', '+1d')[0] == 2, '--why is needed'
assert run('pr', REPO + '#7', 'merged', '--by', '+1d', '--why', 'merged one')[0] == 0
assert run('pr', REPO + '#3', 'closed', '--by', '+1d', '--why', 'closed one')[0] == 0
assert not os.path.exists(CALLS), 'a merged or a closed wait reads nothing when it is set'
assert run('at', '+0m', '--why', 'time one')[0] == 0
code, out = run('email-reply', 'abc', '--by', '+1d', '--what', "Sample Co's reply", '--why', 'reply one')
assert code == 0 and 'handoff line' in out and "Sample Co's reply" in out, out
assert 'I am watching' not in out.replace('never write "I am watching"', ''), out
assert 'from 7 AM to 9 PM only, every 10 minutes for 3 hours, then every 30 minutes, then every hour after a day' in out, out
assert 'claude-mail sign-in' in out, 'a wait on your own mailbox through the model check prints the sign-in step: ' + out
assert "this session's alerts are off" in out and 'turn on the bell' in out and 'keeps a note for you in the Kit app' in out, out
s = json.load(open(os.path.join(d, 'state.json')))
own = [v for v in s['waits'].values() if v['why'] == 'reply one'][0]['cse']
s.setdefault('alerts', {})[own] = {'on': True}
s['reach'] = {'ways': ['chat'], 'chat': 'https://chat.example/hook'}
json.dump(s, open(os.path.join(d, 'state.json'), 'w'))
code, out = run('pr', REPO + '#7', 'merged', '--by', '+1d', '--why', 'alerts on')
assert code == 0 and 'pull request %s#7 on GitHub every 5 minutes' % REPO in out and 'alerts you by Google Chat' in out, out
assert 'turn on the bell' not in out and 'claude-mail' not in out, out
s = json.load(open(os.path.join(d, 'state.json')))
s['alerts'].pop(own)
s.pop('reach')
s['waits'] = {k: v for k, v in s['waits'].items() if v['why'] != 'alerts on'}
json.dump(s, open(os.path.join(d, 'state.json'), 'w'))
s = json.load(open(os.path.join(d, 'state.json')))
late = [k for k, v in s['waits'].items() if v['why'] == 'reply one'][0]
s['waits'][late]['by'] = time.time() - 1
json.dump(s, open(os.path.join(d, 'state.json'), 'w'))
assert len(run('--list')[1].strip().splitlines()) == 4
code, out = run('--check')
assert 'pull request %s#7 "Roll count on the job board" was merged by sam-slitter' % REPO in out, out
assert 'pull request %s#3 "Roll count on the job board" was closed without a merge' % REPO in out, out
calls = open(CALLS).read().splitlines()
assert sorted(calls) == ['pr view %s -R %s --json state,mergedAt,mergedBy,closedAt,url,title' % (n, REPO) for n in '37'], \
    'a merged and a closed wait: one gh read each, as before: %r' % calls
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
for words in ('claude-wait pr <owner/repo#n> merged|closed', 'claude-wait pr <owner/repo#n> updated',
              'a new commit, a comment, a review, a review comment, checks that turn to\n          failed, a merge or a close',
              'set it again while you still watch the pull request', 'email-reply <thread id> --from <sender>',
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


class Effort(Nothing):
    """effort-hook.py: here each conversation is its own file (copy_file())."""
    copy_file = staticmethod(lambda transcript: transcript)


w.load = lambda n: LimitHook if n == 'limit-hook' else Notify if n == 'notify' else Effort() if n == 'effort-hook' else Nothing()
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

# --- a pull request wait, merged or closed, as before: one gh read, and what ends it
for want, state, ends in (('merged', 'MERGED', 'was merged by sam-slitter'), ('merged', 'CLOSED', 'was closed without a merge'),
                          ('closed', 'CLOSED', 'was closed without a merge'), ('closed', 'MERGED', 'was merged'),
                          ('merged', 'OPEN', ''), ('closed', 'OPEN', '')):
    gh_has({REPO + '#7': {'view': pull(7, state, mergedBy={'login': 'sam-slitter'} if state == 'MERGED' else None)}})
    open(CALLS, 'w').close()
    x = {'kind': 'pr', 'target': REPO + '#7', 'want': want}
    happened, words = w.check_pr(x)
    assert happened == bool(ends) and ends in words and x['url'] == LINK + '7', (want, state, happened, words)
    assert len(open(CALLS).read().splitlines()) == 1, (want, state, open(CALLS).read())

# --- claude-wait pr <owner/repo#n> updated: the first change after the wait is set brings the session back, one time
T = REPO + '#12'
A, B = 'a41c9e7' + '0' * 33, 'b7c4e2d' + '1' * 33  # commits
conv = os.path.join(d, 'press-4.jsonl')  # the session's own conversation


def commit(sha, text, who='dana-press'):
    return {'oid': sha, 'messageHeadline': text, 'authors': [{'login': who, 'name': 'Press 4 lead'}]}


def comment(n, text, who='lee-inks'):
    return {'id': 'IC_%d' % n, 'author': {'login': who}, 'body': text, 'url': '%s12#issuecomment-%d' % (LINK, n)}


def review(n, state, text='', who='sam-slitter'):
    return {'id': 'PRR_%d' % n, 'author': {'login': who}, 'body': text, 'state': state}


def inline(n, text, who='sam-slitter'):
    return {'id': n, 'user': {'login': who}, 'body': text, 'html_url': '%s12#discussion_r%d' % (LINK, n)}


def run_check(name, state='IN_PROGRESS', conclusion='', at='2026-11-12T16:00:00Z'):
    return {'__typename': 'CheckRun', 'name': name, 'workflowName': 'CI', 'status': state, 'conclusion': conclusion,
            'startedAt': at}


def first(**k):
    """The pull request as it is when the wait is set: one commit, one comment, one review, one review comment, and
    a check that runs."""
    return {'view': pull(12, **dict({'headRefOid': A, 'commits': [commit(A, 'Count rolls by lane')],
                                     'comments': [comment(1001, 'The count is right on press 2.')],
                                     'reviews': [review(2001, 'COMMENTED', 'I read the lane part.')],
                                     'statusCheckRollup': [run_check('build')]}, **k)),
            'inline': [inline(3001, 'Use the lane number here.')]}


def watch_it(pr=None, said=(), **wait):
    """A new state with the session only, `pr` as the pull request is now, and the wait set by the command itself, as a
    session sets it. `said` goes in the session's conversation first. Returns the wait's id."""
    json.dump({'sessions': {CSE: dict(SESSION, transcript=conv)}}, open(w.STATE, 'w'))
    with open(conv, 'w') as f:
        for line in ('Watch the roll count pull request.',) + tuple(said):
            f.write(json.dumps({'type': 'user', 'message': {'content': line}}) + '\n')
    gh_has({T: pr or first()})
    code, out = run('pr', T, 'updated', '--by', '+1d', '--why', 'tomorrow: the reviewer reads it within a day')
    assert code == 0 and 'every 5 minutes' in out and 'set it again' in out, out
    wid, = w.peek()['waits']
    if wait:
        w.change(lambda s: s['waits'][wid].update(wait))
    open(CALLS, 'w').close()
    open(w.LOG, 'w').close()
    brought.clear()
    sent.clear()
    return wid


def minute(wid):
    """The minute check, with the pull request due for its read. Returns the prompt that brought the session back
    in it, or ''."""
    w.change(lambda s: s['waits'][wid].update(read_at=0) if wid in s['waits'] else None)
    n = len(brought)
    w.check()
    assert len(brought) - n <= 1, brought[n:]
    return brought[-1][1] if len(brought) > n else ''


def ends(name, now, *words, **k):
    """`now` is the pull request at the next read: it brings the session back one time, with `words` in the prompt."""
    wid = watch_it(k.pop('pr', None), **k)
    gh_has({T: now})
    p = minute(wid)
    assert p and all(x in p for x in words), '%s: %s' % (name, p or open(w.LOG).read())
    assert ('pull request %s "Roll count on the job board" changed: ' % T) in p and (LINK + '12)') in p, (name, p)
    assert p.startswith('[Sttark Claude Kit] A wait you handed to the Kit has ended. pull request ') and w.NOTIFY in p, (name, p)
    assert '(id %s)' % wid in p and 'tomorrow: the reviewer reads it within a day' in p, (name, p)
    assert w.peek()['waits'][wid]['stage'] == 'back', name
    assert not minute(wid) and not minute(wid), '%s: it ends one time' % name
    return p


def stays(name, now, **k):
    """`now` is the pull request at the next read: the wait stays open, and nothing comes back."""
    wid = watch_it(k.pop('pr', None), **k)
    gh_has({T: now})
    assert not minute(wid) and not minute(wid), '%s: %s' % (name, brought)
    x = w.peek()['waits'][wid]
    assert x.get('stage') is None and not x.get('failing') and not sent, (name, x)
    return wid


# what the wait keeps when it is set: ids and SHAs, the state of the checks and the pull request's state
wid = watch_it()
x = w.peek()['waits'][wid]
assert x['want'] == 'updated' and x['cse'] == CSE and x['transcript'] == conv and x['url'] == LINK + '12', x
assert x['base'] == {'state': 'OPEN', 'head': A, 'checks': 'pending', 'commits': [A], 'comments': ['IC_1001'],
                     'reviews': ['PRR_2001'], 'inline': ['3001']}, x['base']
assert 'pull request %s updated' % T in run('--list')[1]
# a pull request that can't be read when the wait is set: the command fails with the reason, and sets no wait
for part in ('view', 'inline'):
    json.dump({'sessions': {CSE: dict(SESSION)}}, open(w.STATE, 'w'))
    gh_has({T: dict(first(), fail=part)})
    code, out = run('pr', T, 'updated', '--by', '+1d', '--why', 'x')
    assert code == 1 and 'No wait is set' in out and 'HTTP 502' in out and 'Run the command again' in out, (part, code, out)
    assert not w.peek().get('waits'), part

# no change: the wait stays, and each check is two gh reads
wid = stays('no change', first())
assert [c.split()[0] for c in open(CALLS).read().splitlines()] == ['pr', 'api'] * 2, open(CALLS).read()
assert w.peek()['waits'][wid]['base'] == x['base']

# each kind of change ends it one time, and the prompt says who, what, a short part of the text and the link.
# The commit is from the login that the session and its person share: the login alone never hides a change.
SET_AGAIN = 'This wait is over. If you still watch this pull request, set a new wait: claude-wait pr %s updated' % T
ends('a new commit', first(headRefOid=B, commits=[commit(A, 'Count rolls by lane'), commit(B, 'Skip the test rolls')]),
     'dana-press pushed a commit: "Skip the test rolls" (b7c4e2d)', SET_AGAIN)
long = 'Can the count skip the test rolls?\n\nThe press 4 crew runs two of them at each start, and ' + 'they are scrap. ' * 30
p = ends('a new comment', first(comments=[comment(1001, 'The count is right on press 2.'), comment(1002, long)]),
         'lee-inks wrote a comment: "Can the count skip the test rolls? The press 4 crew runs two of them at each start',
         '…" (%s12#issuecomment-1002)' % LINK, SET_AGAIN)
assert 'they are scrap. ' * 9 not in p, 'a long comment is cut to a line or so: ' + p
ends('a new review', first(reviews=[review(2001, 'COMMENTED', 'I read the lane part.'),
                                    review(2002, 'CHANGES_REQUESTED', 'The lane total is off by one.')]),
     'sam-slitter sent a review, changes requested: "The lane total is off by one."', SET_AGAIN)
ends('a review that was not sent yet when the wait was set', first(reviews=[review(2001, 'COMMENTED'), review(2002, 'APPROVED')]),
     'sam-slitter sent a review, approved', pr=first(reviews=[review(2001, 'COMMENTED'), review(2002, 'PENDING')]))
ends('a new review comment', dict(first(), inline=[inline(3001, 'Use the lane number here.'), inline(3002, 'This loop counts the core twice.')]),
     'sam-slitter wrote a review comment: "This loop counts the core twice." (%s12#discussion_r3002)' % LINK, SET_AGAIN)
ends('the checks turn to failed', first(statusCheckRollup=[run_check('build', 'COMPLETED', 'FAILURE'), run_check('lint', 'COMPLETED', 'SUCCESS')]),
     'its checks failed: build (', SET_AGAIN)
ends('a status that fails', first(statusCheckRollup=[{'__typename': 'StatusContext', 'context': 'deploy preview', 'state': 'ERROR'}]),
     'its checks failed: deploy preview (')
p = ends('merged', first(state='MERGED', mergedBy={'login': 'sam-slitter'}), 'changed: it was merged by sam-slitter (')
assert 'set a new wait' not in p, 'a merged pull request needs no new wait: ' + p
p = ends('closed', first(state='CLOSED'), 'changed: it was closed without a merge (')
assert 'set a new wait' not in p, p
# several changes in one interval: each one is named, briefly
p = ends('a commit, a comment and failed checks at once',
         first(headRefOid=B, commits=[commit(A, 'Count rolls by lane'), commit(B, 'Skip the test rolls', 'lee-inks')],
               comments=[comment(1001, 'The count is right on press 2.'), comment(1002, 'Pushed the fix for the test rolls.')],
               statusCheckRollup=[run_check('build', 'COMPLETED', 'FAILURE')]),
         'lee-inks pushed a commit: "Skip the test rolls" (b7c4e2d); lee-inks wrote a comment: "Pushed the fix for the test '
         'rolls." (%s12#issuecomment-1002); its checks failed: build (%s12)' % (LINK, LINK))
many = ends('more changes than it names', first(comments=[comment(1001, 'x')] + [comment(1100 + i, 'Roll %d is short.' % i) for i in range(9)]),
            'Roll 5 is short.', '; and 3 more changes (')
assert 'Roll 6 is short.' not in many, many

# what does not end it: checks that pass, checks that failed already when the wait was set, a comment that went away
stays('pending to success', first(statusCheckRollup=[run_check('build', 'COMPLETED', 'SUCCESS')]))
failed = first(statusCheckRollup=[run_check('build', 'COMPLETED', 'FAILURE')])
wid = stays('checks that failed already', failed, pr=failed)
assert w.peek()['waits'][wid]['base']['checks'] == 'failure'
stays('checks that failed already, and one more fails', first(statusCheckRollup=[run_check('build', 'COMPLETED', 'FAILURE'),
                                                                               run_check('lint', 'COMPLETED', 'FAILURE')]), pr=failed)
stays('a comment that was deleted', first(comments=[]))
# checks that failed, ran again and fail again: that is a change to failed (the wait keeps each read that ends nothing)
wid = stays('the failed check runs again', first(statusCheckRollup=[run_check('build', 'COMPLETED', 'FAILURE'),
                                                                    run_check('build', at='2026-11-12T16:20:00Z')]), pr=failed)
assert w.peek()['waits'][wid]['base']['checks'] == 'pending', 'the newest run of a check counts'
gh_has({T: first(statusCheckRollup=[run_check('build', 'COMPLETED', 'FAILURE'),
                                    run_check('build', 'COMPLETED', 'FAILURE', '2026-11-12T16:20:00Z')])})
assert 'its checks failed: build (' in minute(wid)

# the session's own commit and comment: their SHA and link are in its own conversation, so they end nothing; a change
# by someone else after them still ends it, and only that one is named
push = 'To github.com:%s.git\n   a41c9e7..b7c4e2d  roll-count -> roll-count' % REPO
own = first(headRefOid=B, commits=[commit(A, 'Count rolls by lane'), commit(B, 'Skip the test rolls')],
            comments=[comment(1001, 'The count is right on press 2.'), comment(1002, 'Pushed the fix.', 'dana-press')])
wid = watch_it()
open(conv, 'a').write(json.dumps({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': push}]}}) + '\n'
                      + json.dumps({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': LINK + '12#issuecomment-1002'}]}}) + '\n')
gh_has({T: own})
assert not minute(wid), 'the session\'s own commit and comment end nothing: %r' % brought
x = w.peek()['waits'][wid]
assert x.get('stage') is None and x['base']['head'] == B and x['base']['comments'] == ['IC_1001', 'IC_1002'], x
gh_has({T: dict(own, inline=[inline(3001, 'Use the lane number here.'), inline(3002, 'Good fix.')])})
p = minute(wid)
assert 'changed: sam-slitter wrote a review comment: "Good fix."' in p and 'Skip the test rolls' not in p and 'Pushed the fix' not in p, p
# a SHA at the start of a line (git log --oneline) counts too: a line break is the two characters \n in the file
stays('the session read its own commit in a log', first(headRefOid=B, commits=[commit(A, 'Count rolls by lane'), commit(B, 'Skip the test rolls')]),
      said=('The last commits:\nb7c4e2d Skip the test rolls\na41c9e7 Count rolls by lane',))
# the same commit and comment, not in the conversation (a person pushed them by hand with the same login): they end it
ends('a commit and a comment from the same login, not in the conversation', own,
     'dana-press pushed a commit: "Skip the test rolls"', 'dana-press wrote a comment: "Pushed the fix."')
# hex inside a longer word (the id of a line) is not the commit, and the link of comment 10020 is not comment 1002
ends('a SHA and a link that only look alike', own, 'dana-press pushed a commit', 'dana-press wrote a comment',
     said=('"uuid":"0b7c4e2d-1111-4111-8111-b7c4e2d99999" xb7c4e2d b7c4e2dz', LINK + '12#issuecomment-10020'))
# a branch that goes back to an older commit ends it, also when that commit is in the conversation (from its first push)
two = first(headRefOid=B, commits=[commit(A, 'Count rolls by lane'), commit(B, 'Skip the test rolls')])
ends('the branch goes back', first(), 'its branch now ends at commit a41c9e7, which is not a new one', pr=two,
     said=('[roll-count a41c9e7] Count rolls by lane',))
# no conversation on this Mac: nothing is the session's own
ends('no conversation to read', own, 'dana-press pushed a commit', transcript=os.path.join(d, 'gone.jsonl'),
     said=(push, LINK + '12#issuecomment-1002'))

# the deadline brings the session back, as for the other pull request waits
wid = watch_it(by=time.time() - 1)
p = minute(wid)
assert 'The deadline came: pull request %s updated has not happened' % T in p and 'Find out first whether it happened' in p, p

# a gh read that fails ends nothing and changes nothing; the next read that works ends it
changed = first(comments=[comment(1001, 'The count is right on press 2.'), comment(1002, 'Roll 3 is short.')])
for part in ('view', 'inline'):
    wid = watch_it()
    before = w.peek()['waits'][wid]['base']
    gh_has({T: dict(changed, fail=part)})
    assert not minute(wid), (part, brought)
    x = w.peek()['waits'][wid]
    assert x.get('stage') is None and x['base'] == before and 'HTTP 502' in x['failing'] and not sent, (part, x)
    assert 'check failed' in open(w.LOG).read(), part
    gh_has({T: changed})
    assert 'lee-inks wrote a comment: "Roll 3 is short."' in minute(wid), part
    assert 'check works again' in open(w.LOG).read(), part

# the command the waits skill gives for an ask that the person drops until a set time: it runs, and names the ask
json.dump({'sessions': {CSE: dict(SESSION)}}, open(w.STATE, 'w'))
code, out = run('at', '+2d', '--what', 'The slitter blade quote', '--why', 'Ask the supplier for the quote again')
assert code == 0 and 'The slitter blade quote' in out and 'handoff line' in out, out
assert run('at', '+2d', '--what', 'The slitter blade quote')[0] == 2, 'a time wait needs --why'
print('ok')
