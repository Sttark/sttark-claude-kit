"""Tests the open items file (README item 44): the `claude-open` command (Resources/hooks/open-items.py), the
OPEN.md it writes, its link line, the answers found in a prompt, the Stop hook's two blocks, AskUserQuestion into
the history, the restore at every start, and the `.md` type of the link server (Resources/hooks/file-links.py), on
copies only: a temp kit folder, a temp log, a temp HOME, temp git repos and worktrees. No model calls, nothing real
is read or written, no app is brought to the front.
The test people are made up. Run: /usr/bin/python3 tools/open-items-test.py"""
import atexit, contextlib, importlib.util, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.parse, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.environ.get('OPEN_ITEMS_TEST_HOOKS') or os.path.join(REPO, 'Resources', 'hooks')   # a copy, for mutation runs
OI = os.path.join(HOOKS, 'open-items.py')
DL = os.path.join(HOOKS, 'daylog.py')
FL = os.path.join(HOOKS, 'file-links.py')
passed, failed = [], []


def check(name, ok, detail=''):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok or detail == '' else '\n        ' + str(detail)[:700]))


tmp = tempfile.mkdtemp(prefix='open-items-test-')
KIT = os.path.join(tmp, 'kit')
LOG = os.path.join(tmp, 'kit.log')
HOME = os.path.join(tmp, 'home')
os.makedirs(KIT)
os.makedirs(HOME)
STATES = os.path.join(KIT, 'orchestrator', 'state')
# A fixed clock, a temp HOME and Trash, and no session of the real Claude Code: CLAUDE_PID=1 stops the walk up the
# process tree that looks for a session id.
ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE_CODE_', 'CLAUDECODE', 'CLAUDE_PID', 'STTARK_'))}
ENV.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_DAYLOG_DATE='2026-12-02', STTARK_OPEN_NOW='2026-12-02 13:05:00',
           STTARK_TRASH_DIR=os.path.join(tmp, 'trash'), HOME=HOME, CLAUDE_PID='1')
G = dict(GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t')


def at(hhmm, **more):
    return dict(ENV, STTARK_OPEN_NOW='2026-12-02 %s:00' % hhmm, **more)


def state(**kw):
    p = os.path.join(KIT, 'state.json')
    try:
        st = json.load(open(p))
    except (OSError, ValueError):
        st = {}
    st.update(kw)
    json.dump(st, open(p, 'w'))


state(orchestrator=True)


def git(*a, cwd):
    return subprocess.run(['git', '-C', cwd] + list(a), check=True, capture_output=True, text=True, env=dict(os.environ, **G)).stdout


def repo(name, commit=False):
    p = os.path.join(tmp, name)
    os.makedirs(p)
    git('init', '-q', cwd=p)
    if commit:
        git('commit', '--allow-empty', '-q', '-m', 'x', cwd=p)
    return p


def oi(*args, cwd=None, env=None):
    r = subprocess.run([sys.executable, OI] + [str(a) for a in args], cwd=cwd or BINS, env=env or ENV,
                       capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def ask(q, why='The sheet says 14 days. Purchasing asks for 30.', rec='Use 30 days.', cwd=None, env=None):
    return oi('ask', q, '--why', why, '--rec', rec, cwd=cwd, env=env)[1]


TODO_WHY = 'Only you can do this.'
TODO_STEPS = ('Do it by hand.',)
TODO_ARGS = ('--why', TODO_WHY, '--steps', TODO_STEPS[0])   # the two flags every new todo needs


def todo(text, why=TODO_WHY, steps=TODO_STEPS, cwd=None, env=None):
    args = ['todo', text, '--why', why]
    for step in steps:
        args += ['--steps', step]
    return oi(*args, cwd=cwd, env=env)[1]


def work(text, status, cwd=None, env=None):
    return oi('work', text, '--status', status, cwd=cwd, env=env)[1]


def dfiles(name):
    """The data files of the repos named `name`: <name>-<8 hex digits>.open.json in the state folder (the digits come from
    the repo's common git folder, so two repos with the same name have two files)."""
    try:
        return sorted(os.path.join(STATES, f) for f in os.listdir(STATES) if re.fullmatch(re.escape(name) + r'-[0-9a-f]{8}\.open\.json', f))
    except OSError:
        return []


def dfile(name):
    found = dfiles(name)
    return found[0] if found else None


def data(name):
    try:
        return json.load(open(dfile(name)))
    except (OSError, ValueError, TypeError):
        return {}


def items(name):
    return {i['id']: i for i in data(name).get('items', [])}


def md(top):
    try:
        return open(os.path.join(top, 'OPEN.md'), encoding='utf-8').read()
    except OSError:
        return ''


def log():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


def pending(name):
    p = os.path.join(STATES, name + '.pending.md')
    return open(p).read() if os.path.exists(p) else ''


rcs = []   # the exit code of every hook run


def hook(d, env=None):
    r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(d), capture_output=True, text=True, env=env or ENV)
    rcs.append(r.returncode)
    try:
        return json.loads(r.stdout) if r.stdout.strip() else None
    except ValueError:
        return {'unreadable': r.stdout}


def prompt(text, cwd=None, env=None, sid='s1'):
    return hook(dict(hook_event_name='UserPromptSubmit', session_id=sid, cwd=cwd or BINS, prompt=text), env)


def context(out):
    return ((out or {}).get('hookSpecificOutput') or {}).get('additionalContext') or ''


def stop(reply, cwd=None, active=False, sid='s1', env=None, **more):
    return hook(dict(hook_event_name='Stop', session_id=sid, cwd=cwd or BINS, stop_hook_active=active,
                     last_assistant_message=reply, **more), env)


def transcript(name, text):
    p = os.path.join(tmp, name)
    with open(p, 'w') as f:
        f.write(json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}}) + '\n')
    return p


SIDS = iter(range(1, 100000))


def start(source, cwd, env=None):
    # a new session id each time: the same session, source and text twice count as one start (two hook entries)
    return hook(dict(hook_event_name='SessionStart', session_id='n%d' % next(SIDS), source=source, cwd=cwd), env)


BINS = repo('bins')
os.makedirs(os.path.join(BINS, 'sub', 'dir'))
Q_DAYS = 'How many days should a supplier quote stay open?'
Q_PRINTER = 'Which printer does the press room use?'

# ---- 1. the command and the IDs ----
rc, out, err = oi('ask', Q_DAYS, '--why', 'The sheet says 14 days. Purchasing asks for 30.', '--rec', 'Use 30 days.')
check('ask prints the new ID and exits 0: Q1', (rc, out) == (0, 'Q1'), (rc, out, err))
check('a second ask prints Q2', ask(Q_PRINTER, why='Two printers are on the list.', rec='Use the Zebra.') == 'Q2')
check('todo prints A1 (each kind counts on its own)', todo('Sign the maintenance form for press 3') == 'A1')
check('work prints W1', work('Update the supplier quote page', 'build running') == 'W1')
check('the next ask is Q3, not Q1', ask('Order the spare roller now?') == 'Q3')
oi('close', 'Q3')
check('after a close the ID is never used again: Q4', ask('Book the press service day?') == 'Q4')
oi('close', 'Q4')
oi('close', 'A1')
check('the highest A closed: the next todo is A2, not A1', todo('Call the die supplier') == 'A2')
oi('close', 'W1')
check('the highest W closed: the next work is W2', work('Check the die drawings', 'with the agent') == 'W2')
OTHER = repo('other')
check('another repo counts from Q1 again', ask('Is the quote page live?', cwd=OTHER) == 'Q1')
q1 = items('bins').get('Q1', {})
check('an item stores its kind, text, why, rec, status, session and times',
      q1.get('kind') == 'ask' and q1.get('text') == Q_DAYS and q1.get('why') == 'The sheet says 14 days. Purchasing asks for 30.'
      and q1.get('rec') == 'Use 30 days.' and q1.get('status') == '' and q1.get('session') == ''
      and re.match(r'^2026-12-02 13:05', q1.get('added', '')) and not q1.get('closed'), q1)
w1 = items('bins').get('W1', {})
a1 = items('bins').get('A1', {})
check('a work item stores its status; a closed item stores when, its answer (none) and who closed it',
      w1.get('status') == 'build running' and w1.get('kind') == 'work' and re.match(r'^2026-12-02 13:05', w1.get('closed', ''))
      and w1.get('closed_by') == 'agent' and a1.get('kind') == 'todo' and a1.get('answer') == '', (w1, a1))
check('the data is KIT/orchestrator/state/<repo>-<8 hex digits>.open.json: one file for the repo', len(dfiles('bins')) == 1 and os.path.isfile(dfiles('bins')[0]), os.listdir(STATES))

# ---- 2. input that is refused ----
n0 = len(items('bins'))
rc, out, err = oi('ask', 'A question with no background?', '--rec', 'Yes.')
check('ask without --why exits 1 and makes no item', rc == 1 and out == '' and len(items('bins')) == n0, (rc, out, err))
rc, out, err = oi('ask', 'A question with no rec?', '--why', 'It is short.')
check('ask without --rec exits 1', rc == 1 and out == '', (rc, out, err))
rc, out, err = oi('ask', 'Empty background?', '--why', '  ', '--rec', 'Yes.')
check('an empty --why is refused, and the message names it', rc == 1 and '--why' in err, (rc, err))
rc, out, err = oi('ask', 'Empty rec?', '--why', 'It is short.', '--rec', '')
check('an empty --rec is refused', rc == 1 and '--rec' in err, (rc, err))
rc, out, err = oi('ask', '', '--why', 'It is short.', '--rec', 'Yes.')
check('an empty question is refused', rc == 1, (rc, err))
rc, out, err = oi('ask', 'Too long a background?', '--why', 'The press is slow. The die is old. The crew waits.', '--rec', 'Wait.')
check('a --why of 3 sentences is refused, with a clear message', rc == 1 and out == '' and '--why' in err and 'sentence' in err and '3' in err, (rc, err))
rc, out, err = oi('ask', 'Costs?', '--why', 'It costs $2.50. Time is short! Is it urgent?', '--rec', 'Yes.')
check('three sentences that end in . ! ? are three', rc == 1, (rc, err))
check('a refused ask does not use an ID: the next one is the next number', ask('One more question?') == 'Q5')
check('2 sentences are fine', ask('Two sentences?', why='The press is slow. The crew waits.') == 'Q6')
check('1 sentence with e.g. and a decimal is fine',
      ask('One sentence?', why='Purchasing wants longer quotes, e.g. 30 days, or 2.5 weeks.') == 'Q7')
check('2 sentences with e.g. before a capital word are fine',
      ask('Two with abbreviations?', why='Purchasing wants longer quotes, e.g. Zebra labels at 2.5 weeks. The sheet says 14 days.') == 'Q8')
check('a digit after a period does not start a sentence: "Fig. 3" is not a third sentence',
      ask('Two with a figure?', why='It costs 5 USD. See Fig. 3 for the die.') == 'Q9')
rc, out, err = oi('todo', '')
check('an empty todo is refused', rc == 1, (rc, err))
rc, out, err = oi('work', 'Build the page', '--status', '')
check('work with an empty --status is refused', rc == 1, (rc, err))
rc, out, err = oi('work', 'Build the page')
check('work without --status is refused', rc == 1, (rc, err))
rc, out, err = oi('nonsense')
check('an unknown command exits 1', rc == 1, (rc, err))
rc, out, err = oi('--help')
check('--help lists the commands for a session to read', rc == 0 and all(w in out for w in ('ask', 'todo', 'work', 'edit', 'close', 'show', 'link')), (rc, out[:200]))

# ---- 3. edit, close, show ----
rc, out, err = oi('edit', 'Q1', '--rec', 'Use 45 days.', '--why', 'The sheet says 14 days. Purchasing asks for 45.')
q1 = items('bins').get('Q1', {})
check('edit changes the rec and the why of a question', rc == 0 and q1.get('rec') == 'Use 45 days.' and q1.get('why', '').endswith('asks for 45.'), (rc, err, q1))
oi('edit', 'Q1', '--text', 'How many days should a quote stay open?')
check('edit changes the text', items('bins').get('Q1', {}).get('text') == 'How many days should a quote stay open?')
oi('edit', 'W2', '--status', 'with the validator', '--text', 'Check the die drawings twice')
w2 = items('bins').get('W2', {})
check('edit changes the status and the text of work', w2.get('status') == 'with the validator' and w2.get('text') == 'Check the die drawings twice')
oi('edit', 'A2', '--text', 'Call the die supplier today')
check('edit changes the text of a todo', items('bins').get('A2', {}).get('text') == 'Call the die supplier today')
check('edit does not change the ID or the time added', items('bins').get('Q1', {}).get('id') == 'Q1'
      and items('bins').get('Q1', {}).get('added', '').startswith('2026-12-02 13:05'))
for bad, why_ in ((('edit', 'Q99', '--text', 'x'), 'an unknown ID'), (('edit', 'Q3', '--text', 'x'), 'a closed item'),
                  (('edit', 'Q1'), 'no field'), (('edit', 'A2', '--status', 'x'), 'a status on a todo'),
                  (('edit', 'Q1', '--status', 'x'), 'a status on a question'), (('edit', 'W2', '--rec', 'x'), 'a rec on work'),
                  (('edit', 'Q1', '--why', 'One. Two. Three.'), 'a why of 3 sentences'), (('edit', 'Q1', '--rec', ''), 'an empty rec'),
                  (('edit', 'W2', '--status', ' '), 'an empty status')):
    rc, out, err = oi(*bad)
    check('edit refused with exit 1: %s' % why_, rc == 1 and bool(err), (rc, out, err))
check('a refused edit changed nothing', items('bins').get('Q1', {}).get('rec') == 'Use 45 days.'
      and items('bins').get('W2', {}).get('status') == 'with the validator')
oi('edit', 'q1', '--rec', 'Use 30 days.')
check('an ID in lower case is found by the command', items('bins').get('Q1', {}).get('rec') == 'Use 30 days.')
rc, out, err = oi('close', 'Q2', '--answer', 'Zebra', env=at('13:41'))
q2 = items('bins').get('Q2', {})
check('close with --answer stores the answer, the time and that the agent closed it',
      rc == 0 and q2.get('answer') == 'Zebra' and q2.get('closed', '').startswith('2026-12-02 13:41') and q2.get('closed_by') == 'agent', (rc, err, q2))
rc, out, err = oi('close', 'Q99')
check('close of an unknown ID exits 1', rc == 1 and bool(err), (rc, err))
before = json.dumps(items('bins').get('Q2', {}), sort_keys=True)
rc, out, err = oi('close', 'Q2', '--answer', 'Epson')
check('close of a closed item exits 0 and changes nothing', rc == 0 and json.dumps(items('bins').get('Q2', {}), sort_keys=True) == before, (rc, err))
rc, out, err = oi('show')
check('show gives the open items as plain text: questions with background and Rec, for you, work',
      rc == 0 and 'Q1. How many days should a quote stay open?' in out and 'Why: The sheet says 14 days. Purchasing asks for 45.' in out
      and 'Rec: Use 30 days.' in out and 'A2. Call the die supplier today' in out and 'W2. Check the die drawings twice: with the validator' in out, out)
check('show leaves out the closed items and has no markdown table or heading', 'Which printer' not in out and '|' not in out and '###' not in out, out)
rc, out, err = oi('show', cwd=OTHER)
check('show of another repo lists that repo only', 'Is the quote page live?' in out and 'Q1. How many' not in out, out)
EMPTY = repo('empty')
rc, out, err = oi('show', cwd=EMPTY)
check('show with no items says None. in each of the 3 sections', rc == 0 and out.count('None.') == 3, (rc, out))
check('show writes nothing: no data, no OPEN.md', not [f for f in os.listdir(STATES) if f.startswith('empty')] and not os.path.exists(os.path.join(EMPTY, 'OPEN.md')))

# ---- 3b. reopen: undo a close that was wrong ----
REO = repo('reopen')
ask('First question?', cwd=REO)
ask('Second question?', cwd=REO)
ask('Third question?', cwd=REO)
todo('Sign the form', cwd=REO)
work('Build the page', 'running', cwd=REO)
oi('close', 'Q2', '--answer', 'by mistake', cwd=REO, env=at('13:41'))
check('before the reopen: Q2 is closed and is in the Closed list', items('reopen').get('Q2', {}).get('closed') and '- **Q2.** Second question?: by mistake' in md(REO))
rc, out, err = oi('reopen', 'Q2', cwd=REO)
q = items('reopen').get('Q2', {})
check('reopen opens a closed item again: exit 0, "Q2 reopened"', (rc, out) == (0, 'Q2 reopened'), (rc, out, err))
check('...it is open: no closed time, no closer, no answer; its ID and text are kept',
      q.get('closed') == '' and q.get('closed_by') == '' and q.get('answer') == '' and q.get('text') == 'Second question?' and q.get('id') == 'Q2', q)
check('...OPEN.md asks it again, between Q1 and Q3, and the Closed list is empty',
      0 <= md(REO).find('### Q1.') < md(REO).find('### Q2.') < md(REO).find('### Q3.') and '## Closed (last 10)\n\nNone.' in md(REO), md(REO))
check('...IDs go on: the next ask is Q4', ask('Fourth question?', cwd=REO) == 'Q4')
before = json.dumps(data('reopen'), sort_keys=True)
rc, out, err = oi('reopen', 'q2', cwd=REO)
check('reopen of an item that is open exits 0, says so and changes nothing (an ID in lower case is found)',
      rc == 0 and 'open already' in out and json.dumps(data('reopen'), sort_keys=True) == before, (rc, out, err))
for bad, why_ in ((('reopen', 'Q99'), 'an unknown ID'), (('reopen', 'banana'), 'text that is no ID'), (('reopen',), 'no ID'),
                  (('reopen', 'Q2', 'Q3'), 'two IDs')):
    rc, out, err = oi(*bad, cwd=REO)
    check('reopen refused with exit 1: %s' % why_, rc == 1 and bool(err), (rc, out, err))
check('a refused reopen changed nothing', json.dumps(data('reopen'), sort_keys=True) == before)
oi('close', 'A1', cwd=REO)
oi('close', 'W1', '--answer', 'done', cwd=REO)
rc_a, out_a, _ = oi('reopen', 'A1', cwd=REO)
rc_w, out_w, _ = oi('reopen', 'W1', cwd=REO)
check('reopen works for an action and for work, and the work keeps its status',
      (rc_a, out_a, rc_w, out_w) == (0, 'A1 reopened', 0, 'W1 reopened') and items('reopen').get('W1', {}).get('status') == 'running'
      and '- **A1.** Sign the form' in md(REO) and '- **W1.** Build the page: running' in md(REO), md(REO))
check('reopen is logged with the ID', any(' open ' in l and 'reopen' in l and 'Q2' in l for l in log()), [l for l in log() if 'reopen' in l])

# ---- 3c. an action for the person says why it is needed and gives the exact steps ----
TS = repo('todosteps')
for args, what in ((('todo', 'Log in to GitHub for the Kit'), 'no --why and no --steps'),
                   (('todo', 'Log in to GitHub for the Kit', '--why', 'Only you can sign in.'), 'no --steps'),
                   (('todo', 'Log in to GitHub for the Kit', '--steps', '$ gh auth login'), 'no --why'),
                   (('todo', 'Log in to GitHub for the Kit', '--why', '  ', '--steps', '$ gh auth login'), 'an empty --why'),
                   (('todo', 'Log in to GitHub for the Kit', '--why', 'Only you can sign in.', '--steps', ' '), 'an empty --steps'),
                   (('todo', 'Log in to GitHub for the Kit', '--why', 'Only you can sign in.', '--steps', '$ gh auth login', '--steps', ''),
                    'one empty step among others'),
                   (('todo', 'Log in to GitHub for the Kit', '--why', 'Only you can sign in. The browser asks for a code.', '--steps', 'Sign in.'),
                    'a --why of 2 sentences (a todo needs 1 short sentence)'),
                   (('todo', 'Log in to GitHub for the Kit', '--why', 'Only you can sign in.', '--steps', '$ '), 'a step with $ and no command')):
    rc, out, err = oi(*args, cwd=TS)
    check('todo refused with exit 1 and nothing printed: %s' % what, rc == 1 and out == '' and bool(err), (rc, out, err))
rc, out, err = oi('todo', 'Log in to GitHub for the Kit', cwd=TS)
check('todo with neither flag: the message says to add both --why and --steps, as two sentences (a period between them)',
      rc == 1 and '--why' in err and '--steps' in err and 'needed --steps' not in err and '. --steps is needed' in err, err)
rc, out, err = oi('todo', 'Log in to GitHub for the Kit', '--why', 'Only you can sign in.', cwd=TS)
check('todo with no --steps: the message names --steps', rc == 1 and '--steps' in err and 'command' in err, err)
rc, out, err = oi('todo', 'Log in to GitHub for the Kit', '--steps', 'x', cwd=TS)
check('todo with no --why: the message names --why', rc == 1 and '--why' in err, err)
check('a refused todo writes nothing: no data file, no OPEN.md, and no ID used', dfiles('todosteps') == [] and md(TS) == '', os.listdir(STATES))
rc, out, err = oi('todo', 'Log in to GitHub for the Kit', '--why', 'Only you can sign in.', '--steps', '$ gh auth login', cwd=TS)
check('todo with --why and --steps prints A1 and exits 0 (so the refusals used no ID)', (rc, out) == (0, 'A1'), (rc, out, err))
a1 = items('todosteps').get('A1', {})
check('the item stores the why and the steps (a list, as given)', a1.get('kind') == 'todo' and a1.get('why') == 'Only you can sign in.'
      and a1.get('steps') == ['$ gh auth login'], a1)
check('OPEN.md: the title, then the why under it (no label, no heading), then the command in a bash block, each indented under the item',
      '## For you to do (1)\n\n- **A1.** Log in to GitHub for the Kit\n\n  Only you can sign in.\n\n  ```bash\n  gh auth login\n  ```\n\n## Work in progress'
      in md(TS), md(TS))
check('OPEN.md: no label word (Why, Steps) and no heading for the why or the steps', not re.search(r'Why:|Steps:|\*\*Why|\*\*Steps|### A1', md(TS)))
rc, out, err = oi('todo', 'Allow the Kit in System Settings', '--why', 'Only you can turn this on in macOS.',
                  '--steps', 'Open System Settings, then Privacy and Security.',
                  '--steps', '$ open "x-apple.systempreferences:com.apple.preference.security"',
                  '--steps', 'Turn on Sttark Claude Kit.', '--steps', '$ claude-open show', cwd=TS)
check('several steps: --steps more than once, each step is one entry in the data, in order', (rc, out) == (0, 'A2')
      and items('todosteps').get('A2', {}).get('steps') == ['Open System Settings, then Privacy and Security.',
                                                          '$ open "x-apple.systempreferences:com.apple.preference.security"',
                                                          'Turn on Sttark Claude Kit.', '$ claude-open show'], (rc, err, items('todosteps').get('A2')))
check('several steps: each command has its own bash block, the other steps are a numbered list, all in the order given',
      '- **A2.** Allow the Kit in System Settings\n\n  Only you can turn this on in macOS.\n\n'
      '  1. Open System Settings, then Privacy and Security.\n\n'
      '  ```bash\n  open "x-apple.systempreferences:com.apple.preference.security"\n  ```\n\n'
      '  2. Turn on Sttark Claude Kit.\n\n'
      '  ```bash\n  claude-open show\n  ```\n\n' in md(TS), md(TS))
rc, out, err = oi('todo', 'Send the proof to the customer', '--why', 'Only you have the customer\'s address.',
                  '--steps', 'Open the\nproof   in Preview.', '--steps', '2. Choose File, then Export.', '--steps', '3) $ open ~/Desktop/proof.pdf', cwd=TS)
a3 = items('todosteps').get('A3', {})
check('a step with new lines or runs of spaces is one line; a number the agent wrote in front of a step is dropped',
      a3.get('steps', [None])[0] == 'Open the proof in Preview.' and '  1. Open the proof in Preview.\n' in md(TS)
      and '  2. Choose File, then Export.\n' in md(TS) and '1. 2. ' not in md(TS) and '  ```bash\n  open ~/Desktop/proof.pdf\n  ```' in md(TS), (a3, md(TS)))
rc, out, err = oi('todo', 'Fix the shell quote', '--why', 'Only you can edit the file.', '--steps', '$ echo "```" > a.md', cwd=TS)
check('a command with three backticks gets a longer fence, so the block holds',
      '  ````bash\n  echo "```" > a.md\n  ````\n' in md(TS), md(TS))
rc, out, err = oi('todo', 'Change the double space', '--why', 'Only you can edit the file.', '--steps', '$ sed "s/a  b/c/"   a.md', cwd=TS)
check('a command keeps the spaces inside it (they can matter in quotes); a text step does not', rc == 0
      and '  ```bash\n  sed "s/a  b/c/"   a.md\n  ```\n' in md(TS) and items('todosteps').get('A5', {}).get('steps') == ['$ sed "s/a  b/c/"   a.md'],
      (rc, err, md(TS)))
rc, out, err = oi('todo', 'Two commands in one', '--why', 'Only you can edit the file.', '--steps', '$ cd src\nmake', cwd=TS)
check('a command on more than one line is refused: each command goes in its own --steps', rc == 1 and out == '' and 'one line' in err, (rc, out, err))
rc, out, err = oi('show', cwd=TS)
check('show: a todo with the why and the steps, as plain text (no markdown fence)', rc == 0 and 'A1. Log in to GitHub for the Kit' in out
      and 'Why: Only you can sign in.' in out and 'Step 1: $ gh auth login' in out and 'Step 4: $ claude-open show' in out and '```bash' not in out, out)
# an old todo (made before --why and --steps): valid, renders as before; edit adds them
OLDT = repo('oldtodo')
todo('Call the die supplier', cwd=OLDT)
if dfile('oldtodo'):
    d_ = json.load(open(dfile('oldtodo')))
    for i_ in d_['items']:
        i_['why'] = ''
        i_.pop('steps', None)
    json.dump(d_, open(dfile('oldtodo'), 'w'))
oi('work', 'Check the die drawings', '--status', 'with the agent', cwd=OLDT)   # any change writes OPEN.md again from the data
check('an old todo (no why, no steps) renders as before: one line, nothing under it',
      '## For you to do (1)\n\n- **A1.** Call the die supplier\n\n## Work in progress (1)' in md(OLDT), md(OLDT))
check('...and show prints it as one line', oi('show', cwd=OLDT)[1].startswith('Questions for you (0):\nNone.\nFor you to do (1):\nA1. Call the die supplier\nWork'),
      oi('show', cwd=OLDT)[1])
rc, out, err = oi('edit', 'A1', '--text', 'Call the die supplier today', cwd=OLDT)
check('edit of the text only leaves an old todo valid (no why or steps asked for)', rc == 0 and 'A1. Call the die supplier today' in oi('show', cwd=OLDT)[1], (rc, err))
rc, out, err = oi('edit', 'A1', '--why', 'Only you know the supplier.', '--steps', '$ open tel:5550100', '--steps', 'Ask for a new quote.', cwd=OLDT)
check('edit adds the why and the steps to an old todo', rc == 0 and items('oldtodo').get('A1', {}).get('why') == 'Only you know the supplier.'
      and items('oldtodo').get('A1', {}).get('steps') == ['$ open tel:5550100', 'Ask for a new quote.'], (rc, err, items('oldtodo').get('A1', {})))
check('...and OPEN.md shows them',
      '- **A1.** Call the die supplier today\n\n  Only you know the supplier.\n\n  ```bash\n  open tel:5550100\n  ```\n\n  1. Ask for a new quote.\n\n' in md(OLDT), md(OLDT))
rc, out, err = oi('edit', 'A1', '--steps', '$ open tel:5550111', cwd=OLDT)
check('edit --steps replaces all the steps (and keeps the why)', rc == 0 and items('oldtodo').get('A1', {}).get('steps') == ['$ open tel:5550111']
      and items('oldtodo').get('A1', {}).get('why') == 'Only you know the supplier.', items('oldtodo').get('A1', {}))
rc, out, err = oi('edit', 'A1', '--why', 'Only you know the supplier.', cwd=OLDT)
check('edit --why alone keeps the steps', rc == 0 and items('oldtodo').get('A1', {}).get('steps') == ['$ open tel:5550111'], items('oldtodo').get('A1', {}))
before = json.dumps(items('oldtodo').get('A1'), sort_keys=True)
for bad, why_ in ((('edit', 'A1', '--why', 'One. Two.'), 'a why of 2 sentences on a todo'), (('edit', 'A1', '--why', ' '), 'an empty why'),
                  (('edit', 'A1', '--steps', ' '), 'an empty step'), (('edit', 'A1', '--steps', '$ '), 'a command step with no command'),
                  (('edit', 'A1', '--rec', 'x'), 'a rec on a todo')):
    rc, out, err = oi(*bad, cwd=OLDT)
    check('edit refused with exit 1: %s' % why_, rc == 1 and bool(err), (rc, out, err))
check('a refused edit changed nothing', json.dumps(items('oldtodo').get('A1'), sort_keys=True) == before)
rc, out, err = oi('edit', 'W1', '--steps', 'x', cwd=OLDT)
check('--steps on work is refused (it is only for an action for you)', rc == 1 and 'only' in err, (rc, err))
oi('ask', 'Which die do we order?', '--why', 'Two fit. One costs more.', '--rec', 'The cheaper one.', cwd=OLDT)
rc, out, err = oi('edit', 'Q1', '--steps', 'x', cwd=OLDT)
check('--steps on a question is refused', rc == 1 and 'only' in err, (rc, err))
rc, out, err = oi('edit', 'Q1', '--why', 'Two fit. One costs more. Time is short.', cwd=OLDT)
check('a question still refuses a why of 3 sentences', rc == 1 and '3' in err, (rc, err))
rc, out, err = oi('edit', 'Q1', '--why', 'Two dies fit. One costs more.', cwd=OLDT)
check('...and 2 sentences are fine on a question', rc == 0, (rc, err))
check('a question and a work item have no steps in their data, and render as before',
      all('steps' not in i for i in items('oldtodo').values() if i.get('kind') != 'todo')
      and '### Q1. Which die do we order?\n\nTwo dies fit. One costs more.\n\n**Rec:** The cheaper one.\n\n*13:05*\n\n' in md(OLDT)
      and '- **W1.** Check the die drawings: with the agent\n' in md(OLDT), md(OLDT))
check('--help says what todo needs', all(w in oi('todo', '--help')[1] for w in ('--why', '--steps')), oi('todo', '--help')[1][:300])
check('--help and the messages write a command in single quotes (double quotes let the shell expand $VAR, $(...) and backticks)',
      'single quotes' in ' '.join(oi('todo', '--help')[1].split()) and 'single quotes' in oi('todo', 'x', cwd=TS)[2], (oi('todo', '--help')[1], oi('todo', 'x', cwd=TS)[2]))

# ---- 4. OPEN.md ----
PLANT = repo('plant')
state(sessions={'cse_01PressRoom': {'title': 'Press room labels'}})
oi('ask', Q_DAYS, '--why', 'The sheet says 14 days. Purchasing asks for 30.', '--rec', 'Use 30 days.', cwd=PLANT, env=at('13:05'))
oi('ask', Q_PRINTER, '--why', 'Two printers are on the list.', '--rec', 'Use the Zebra.', cwd=PLANT,
   env=at('13:06', CLAUDE_CODE_BRIDGE_SESSION_ID='session_01PressRoom'))
oi('todo', 'Sign the maintenance form for press 3', '--why', 'Only you can sign for the plant.',
   '--steps', '$ open ~/Desktop/press3-form.pdf', '--steps', 'Sign page 2 and send it to the office.', cwd=PLANT, env=at('13:07'))
oi('work', 'Update the supplier quote page', '--status', 'build running', cwd=PLANT, env=at('13:08'))
text = md(PLANT)
check('OPEN.md is at the top folder of the repo', os.path.isfile(os.path.join(PLANT, 'OPEN.md')))
check('the session of an item is its claude.ai id, and its name when the Kit knows it',
      items('plant').get('Q2', {}).get('session') == 'cse_01PressRoom' and items('plant').get('Q2', {}).get('session_name') == 'Press room labels'
      and items('plant').get('Q1', {}).get('session') == '', items('plant').get('Q2'))
check('OPEN.md: a question has a small italic line with the session and the time, and only the time with no session',
      '*Press room labels, 13:06*\n' in text and '\n*13:05*\n' in text, text)
oi('close', 'Q2', '--answer', 'Zebra', cwd=PLANT, env=at('13:41'))
GOLDEN = '\n'.join([
    '# Open items: plant', '',
    'Updated 13:41', '',
    '## Questions for you (1)', '',
    '### Q1. How many days should a supplier quote stay open?', '',
    'The sheet says 14 days. Purchasing asks for 30.', '',
    '**Rec:** Use 30 days.', '',
    '*13:05*', '',
    '## For you to do (1)', '',
    '- **A1.** Sign the maintenance form for press 3', '',
    '  Only you can sign for the plant.', '',
    '  ```bash',
    '  open ~/Desktop/press3-form.pdf',
    '  ```', '',
    '  1. Sign page 2 and send it to the office.', '',
    '## Work in progress (1)', '',
    '- **W1.** Update the supplier quote page: build running', '',
    '## Closed (last 10)', '',
    '- **Q2.** Which printer does the press room use?: Zebra (agent, 13:41)', '',
    '## Made for you (0)', '', 'None.', ''])
check('OPEN.md: the whole layout, markdown only', md(PLANT) == GOLDEN, md(PLANT))
check('OPEN.md has no table', not re.search(r'^\s*\|', md(PLANT), re.M))
oi('close', 'A1', cwd=PLANT, env=at('13:42'))
oi('close', 'W1', '--answer', 'live', cwd=PLANT, env=at('13:43'))
oi('close', 'Q1', '--answer', '30 days', cwd=PLANT, env=at('13:44'))
t = md(PLANT)
check('OPEN.md: an empty section says None. with count 0, and Updated shows the last change',
      '## Questions for you (0)\n\nNone.\n' in t and '## For you to do (0)\n\nNone.\n' in t and '## Work in progress (0)\n\nNone.\n' in t
      and 'Updated 13:44' in t, t)
closed = t.split('## Closed (last 10)')[-1]
check('OPEN.md: Closed lists the newest first, each with the answer, who closed it and the time',
      0 <= closed.find('**Q1.**') < closed.find('**W1.**') < closed.find('**A1.**') < closed.find('**Q2.**')
      and '- **W1.** Update the supplier quote page: live (agent, 13:43)' in closed
      and '- **A1.** Sign the maintenance form for press 3 (agent, 13:42)' in closed, closed)
MANY = repo('many')
for i in range(1, 13):
    ask('Question number %d?' % i, cwd=MANY)
for i in range(1, 13):
    oi('close', 'Q%d' % i, '--answer', 'answer %d' % i, cwd=MANY, env=at('13:%02d' % (20 + i)))
t = md(MANY)
closed_ids = re.findall(r'^- \*\*(Q\d+)\.\*\*', t, re.M)
check('OPEN.md: Closed shows the last 10, the newest first', closed_ids == ['Q%d' % i for i in range(12, 2, -1)], closed_ids)
check('the data keeps more closed items than OPEN.md shows', len([i for i in items('many').values() if i.get('closed')]) == 12)
oi('ask', 'Line one\nline   two?', '--why', 'It has\nnewlines.', '--rec', ' Yes\t ', cwd=MANY)
t = md(MANY)
check('OPEN.md: text with new lines and runs of spaces is one line each, so the layout holds',
      '### Q13. Line one line two?\n\nIt has newlines.\n\n**Rec:** Yes\n' in t, t)
LOOSE = os.path.join(tmp, 'loose folder')
os.makedirs(LOOSE)
rc, out, err = oi('ask', 'Is a folder with no repo fine?', '--why', 'There is no git here.', '--rec', 'Yes.', cwd=LOOSE)
check('outside a repo: OPEN.md is in the folder, the data is named for the folder, no git needed',
      (rc, out) == (0, 'Q1') and os.path.isfile(os.path.join(LOOSE, 'OPEN.md')) and 'Open items: loose folder' in md(LOOSE)
      and len(dfiles('loose folder')) == 1 and not os.path.exists(os.path.join(LOOSE, '.git')), (rc, err))
oi('ask', 'From a subfolder?', '--why', 'It is deep.', '--rec', 'Yes.', cwd=os.path.join(BINS, 'sub', 'dir'))
check('from a subfolder: OPEN.md is at the top of the repo, not in the subfolder',
      'From a subfolder?' in md(BINS) and not os.path.exists(os.path.join(BINS, 'sub', 'dir', 'OPEN.md')))
MINE = repo('mine')
open(os.path.join(MINE, 'OPEN.md'), 'w').write('My own notes.\n')
rc, out, err = oi('ask', 'Does it keep my file?', '--why', 'A file with that name is there.', '--rec', 'Yes.', cwd=MINE)
check('an OPEN.md that claude-open did not make is never overwritten: exit 1, nothing saved, the message says why',
      rc == 1 and 'OPEN.md' in err and open(os.path.join(MINE, 'OPEN.md')).read() == 'My own notes.\n' and items('mine') == {}, (rc, err))
os.rename(os.path.join(MINE, 'OPEN.md'), os.path.join(MINE, 'my-notes.md'))
check('and it works once that file is moved', ask('Does it work now?', cwd=MINE) == 'Q1' and md(MINE).startswith('# Open items: mine'))

# ---- 5. the exclude line, and two worktrees ----
EX = lambda top: open(os.path.join(top, '.git', 'info', 'exclude')).read() if os.path.exists(os.path.join(top, '.git', 'info', 'exclude')) else ''
check('the exclude line /OPEN.md is in the repo\'s info/exclude, once, after many commands', EX(MANY).splitlines().count('/OPEN.md') == 1, EX(MANY))
check('git does not list OPEN.md', 'OPEN.md' not in git('status', '--porcelain', '--untracked-files=all', cwd=MANY))
NONL = repo('nonl')
os.makedirs(os.path.join(NONL, '.git', 'info'), exist_ok=True)
open(os.path.join(NONL, '.git', 'info', 'exclude'), 'w').write('*.log')
ask('A repo whose exclude has no end of line?', cwd=NONL)
ask('And a second one?', cwd=NONL)
check('an exclude file with no end of line gets the line on its own line, once', EX(NONL) == '*.log\n/OPEN.md\n', EX(NONL))
NOEX = repo('noexclude')
shutil.rmtree(os.path.join(NOEX, '.git', 'info'), ignore_errors=True)
ask('A repo with no info folder?', cwd=NOEX)
ask('And again?', cwd=NOEX)
check('a repo with no info folder gets the folder and the line, once', EX(NOEX) == '/OPEN.md\n', EX(NOEX))
check('the exclude line is logged once', sum(1 for l in log() if ' open ' in l and 'exclude' in l and 'noexclude' in l) == 1, [l for l in log() if 'exclude' in l])
MAIN = repo('press', commit=True)
WT = os.path.join(tmp, 'press-feature')
git('worktree', 'add', '-q', '-b', 'feature', WT, cwd=MAIN)
ask('From the main folder?', cwd=MAIN)
todo('From the worktree', cwd=WT)
check('a worktree uses the main repo\'s name for the data', len(dfiles('press')) == 1 and not dfiles('press-feature'), os.listdir(STATES))
check('two worktrees: both OPEN.md files are written, with the same items',
      'From the main folder?' in md(MAIN) and 'From the worktree' in md(MAIN) and md(MAIN) == md(WT) and md(WT) != '', (md(MAIN)[:200], md(WT)[:200]))
check('the data keeps the top folders it wrote from', sorted(os.path.realpath(t) for t in data('press').get('tops', []))
      == sorted([os.path.realpath(MAIN), os.path.realpath(WT)]), data('press').get('tops'))
check('the exclude line is in the common git folder, once, for both folders', EX(MAIN).splitlines().count('/OPEN.md') == 1
      and os.path.isfile(os.path.join(WT, '.git')) and 'OPEN.md' not in git('status', '--porcelain', '--untracked-files=all', cwd=WT))
shutil.rmtree(WT)
rc, out, err = oi('ask', 'After the worktree went away?', '--why', 'Its folder is gone.', '--rec', 'Skip it.', cwd=MAIN)
check('a top folder that is gone is skipped: exit 0, the others are written, the folder is not made again',
      rc == 0 and 'After the worktree went away?' in md(MAIN) and not os.path.exists(WT), (rc, err))
check('and it is taken out of the list', [os.path.realpath(t) for t in data('press').get('tops', [])] == [os.path.realpath(MAIN)], data('press').get('tops'))

# ---- 6. the link line ----
def lk(top):
    """The link target claude-open link prints: the full path of the OPEN.md in `top`, as a markdown URL (a space is %20)."""
    return urllib.parse.quote(os.path.join(os.path.realpath(top), 'OPEN.md'), safe='/.')


LINKY = repo('linky')
os.makedirs(os.path.join(LINKY, 'sub', 'dir'))
state(file_links=False)
rc, out, err = oi('link', cwd=LINKY)
check('link with no items: [Open items: none](<full path of OPEN.md>), one line', (rc, out) == (0, '[Open items: none](%s)' % lk(LINKY)), (rc, out, err))
check('the link is the full path of OPEN.md: it starts with / and holds no bare OPEN.md target', out.startswith('[Open items: none](/') and '](OPEN.md)' not in out, out)
check('link makes OPEN.md when it is not there yet, so the link opens something',
      md(LINKY).startswith('# Open items: linky') and md(LINKY).count('None.') == 5 and len(dfiles('linky')) == 1, md(LINKY))
ask('First question?', cwd=LINKY)
ask('Second question?', cwd=LINKY)
todo('Sign the form', cwd=LINKY)
for s in ('first', 'second', 'third'):
    work('Part %s' % s, 'running', cwd=LINKY)
check('link: the counts, only the parts that are not zero', oi('link', cwd=LINKY)[1] == '[Open items: 2 questions, 1 for you, 3 in progress](%s)' % lk(LINKY), oi('link', cwd=LINKY))
oi('close', 'Q1', cwd=LINKY)
check('link: one question is not plural', oi('link', cwd=LINKY)[1] == '[Open items: 1 question, 1 for you, 3 in progress](%s)' % lk(LINKY))
oi('close', 'Q2', cwd=LINKY)
oi('close', 'A1', cwd=LINKY)
check('link: only work left', oi('link', cwd=LINKY)[1] == '[Open items: 3 in progress](%s)' % lk(LINKY))
for i in (1, 2, 3):
    oi('close', 'W%d' % i, cwd=LINKY)
check('link: all closed says none', oi('link', cwd=LINKY)[1] == '[Open items: none](%s)' % lk(LINKY))
todo('Only a todo', cwd=LINKY)
check('link: only a todo', oi('link', cwd=LINKY)[1] == '[Open items: 1 for you](%s)' % lk(LINKY))
check('link from a subfolder: the same full path, never a relative one', oi('link', cwd=os.path.join(LINKY, 'sub', 'dir'))[1] == '[Open items: 1 for you](%s)' % lk(LINKY))
check('link outside a repo: the full path of OPEN.md in the working folder (a space in the path is %20)',
      oi('link', cwd=LOOSE)[1].endswith('](%s)' % lk(LOOSE)) and '%20' in lk(LOOSE) and os.path.isfile(os.path.join(LOOSE, 'OPEN.md')), oi('link', cwd=LOOSE))
state(file_links=True)
rc, out, err = oi('link', cwd=LINKY)
check('link with Links to files on: only the link to OPEN.md, never a phone part',
      (rc, out) == (0, '[Open items: 1 for you](%s)' % lk(LINKY)) and ' \u00b7 ' not in out and 'phone' not in out and '8732' not in out, (rc, out, err))
ask('A change that must not add a phone part?', cwd=LINKY)
rc, out2, err = oi('link', cwd=LINKY)
check('...also after a change, and on every call', (rc, out2) == (0, '[Open items: 1 question, 1 for you](%s)' % lk(LINKY)), (rc, out2, err))
check('no link folder was made, and no URL is kept in the data',
      not os.path.isdir(os.path.join(KIT, 'links')) and not data('linky').get('urls'), (os.path.isdir(os.path.join(KIT, 'links')), data('linky').get('urls')))
state(file_links=False)
check('Links to files off: the same line, no phone part', oi('link', cwd=LINKY)[1] == out2)
state(file_links=True)
# A session in a worktree (its folder is a worktree, or it moved into an agent's worktree with a cd in Bash): the Claude app's side
# panel opens only a file inside the session's folders ("The computer running this session didn't send this
# file. It may be outside the session's folders"), and the link line is how OPEN.md shows on the Mac (a phone gets a file card instead). So the link names the OPEN.md in the session's own top folder: a real copy
# (not a symbolic link) that every write of OPEN.md keeps, and the data stays the one source. In the main checkout it is the main
# file, as before. Never a web link of the link server, whatever "Links to files" says.
WTM = repo('wtlink', commit=True)
WTX = os.path.join(WTM, '.claude', 'worktrees', 'agent-x')
git('worktree', 'add', '-q', '-b', 'agent-x', WTX, cwd=WTM)
os.makedirs(os.path.join(WTX, 'src', 'deep'))
state(file_links=False)
rc, out, err = oi('link', cwd=WTX)
check('link from a worktree inside the repo (.claude/worktrees/x), with no data yet: the full path of the OPEN.md in the worktree\'s own top folder',
      (rc, out) == (0, '[Open items: none](%s)' % lk(WTX)), (rc, out, err))
check('...the copy is a real file, not a symbolic link, and so is the main checkout\'s OPEN.md (made first, so it opens too)',
      md(WTX).startswith('# Open items: wtlink') and not os.path.islink(os.path.join(WTX, 'OPEN.md'))
      and md(WTM).startswith('# Open items: wtlink') and not os.path.islink(os.path.join(WTM, 'OPEN.md')), (md(WTX)[:60], md(WTM)[:60]))
check('...and git does not list it in the worktree or in the main checkout (the line /OPEN.md is in the common info/exclude, once)',
      'OPEN.md' not in git('status', '--porcelain', '--untracked-files=all', cwd=WTX) + git('status', '--porcelain', '--untracked-files=all', cwd=WTM)
      and open(os.path.join(WTM, '.git', 'info', 'exclude')).read().splitlines().count('/OPEN.md') == 1,
      (git('status', '--porcelain', '--untracked-files=all', cwd=WTX), open(os.path.join(WTM, '.git', 'info', 'exclude')).read()))
ask('From the main folder?', cwd=WTM)
todo('From the worktree', cwd=WTX)
check('a change made from the main folder or from the worktree: every OPEN.md has the same text, the copy included',
      md(WTX) == md(WTM) and 'From the main folder?' in md(WTX) and 'From the worktree' in md(WTX), (md(WTX)[:200], md(WTM)[:200]))
for cwd_, top_, where_ in ((WTM, WTM, 'the main folder'), (WTX, WTX, 'the worktree'), (os.path.join(WTX, 'src', 'deep'), WTX, 'a subfolder of the worktree')):
    check('link from %s: the full path of the OPEN.md in its top folder, with the same counts' % where_,
          oi('link', cwd=cwd_)[1] == '[Open items: 1 question, 1 for you](%s)' % lk(top_), oi('link', cwd=cwd_))
# the copy follows each change, and is made again when it is gone or old
ask('A question after the copy was made?', cwd=WTM)
check('the copy follows a change made from the main checkout', 'A question after the copy was made?' in md(WTX) and md(WTX) == md(WTM))
os.remove(os.path.join(WTX, 'OPEN.md'))
rc, out, err = oi('link', cwd=WTX)
check('link when the copy is gone: it is made again first, so the link opens something',
      rc == 0 and out == '[Open items: 2 questions, 1 for you](%s)' % lk(WTX) and md(WTX) == md(WTM) != '', (rc, out, err))
before_ = md(WTX)
with open(os.path.join(WTX, 'OPEN.md'), 'w') as f_:
    f_.write(before_.replace('From the worktree', 'An old text'))   # an old copy: it starts like OPEN.md, and its text is not the data's
rc, out, err = oi('link', cwd=WTX)
check('link when the copy is old (its text is not the data\'s): it is written again', rc == 0 and md(WTX) == before_ and 'An old text' not in md(WTX), (rc, err))
os.utime(os.path.join(WTX, 'OPEN.md'), None)
mtime_ = os.lstat(os.path.join(WTX, 'OPEN.md')).st_mtime_ns
time.sleep(0.05)
rc, out, err = oi('link', cwd=WTX)
check('link when the copy is current: the file is not written again', os.lstat(os.path.join(WTX, 'OPEN.md')).st_mtime_ns == mtime_, (rc, err))
for _ in range(3):
    oi('link', cwd=WTX)
check('...and the exclude line stays once, after many calls', open(os.path.join(WTM, '.git', 'info', 'exclude')).read().splitlines().count('/OPEN.md') == 1)
# an OPEN.md that the worktree tracks is never overwritten: no copy, a line in the log, and the link names the main file
WTT = repo('wttracked', commit=True)
open(os.path.join(WTT, 'OPEN.md'), 'w').write('# Open items: ours\nThe project keeps its own OPEN.md in git.\n')   # it even starts like ours
git('add', 'OPEN.md', cwd=WTT)
git('commit', '-q', '-m', 'track OPEN.md', cwd=WTT)
WTTX = os.path.join(WTT, '.claude', 'worktrees', 'agent-t')
git('worktree', 'add', '-q', '-b', 'agent-t', WTTX, cwd=WTT)
tracked_text = open(os.path.join(WTTX, 'OPEN.md')).read()
n_log = len(log())
ask('A question in a worktree that tracks OPEN.md?', cwd=WTTX)
rc, out, err = oi('link', cwd=WTTX)
check('a worktree that tracks an OPEN.md: that file is not overwritten (no copy), and the line in the log says so',
      open(os.path.join(WTTX, 'OPEN.md')).read() == tracked_text and any('tracked' in l and 'skip' in l for l in log()[n_log:]), (open(os.path.join(WTTX, 'OPEN.md')).read()[:80], log()[n_log:]))
check('...and the link then names the main checkout\'s OPEN.md, as before (there is no copy in the folder to name)',
      rc == 0 and out.endswith('](%s)' % lk(WTT)), (rc, out, err))
check('...a tracked OPEN.md in the main checkout is not overwritten either', open(os.path.join(WTT, 'OPEN.md')).read() == tracked_text)
WTN = repo('wtlink2', commit=True)
WTNX = os.path.join(WTN, '.claude', 'worktrees', 'agent-y')
git('worktree', 'add', '-q', '-b', 'agent-y', WTNX, cwd=WTN)
todo('Only from the worktree', cwd=WTNX)
rc, out, err = oi('link', cwd=WTNX)
check('link from a worktree when the main OPEN.md is missing: the main file is made first, and the link names the copy in the worktree',
      rc == 0 and out == '[Open items: 1 for you](%s)' % lk(WTNX) and 'Only from the worktree' in md(WTN) and md(WTN) == md(WTNX), (rc, out, err))
open(os.path.join(WTN, 'OPEN.md'), 'w').write('My own notes.\n')
rc, out, err = oi('link', cwd=WTNX)
check('a main OPEN.md that claude-open did not make is never overwritten, and no link is printed: exit 1',
      rc == 1 and out == '' and 'OPEN.md' in err and open(os.path.join(WTN, 'OPEN.md')).read() == 'My own notes.\n', (rc, out, err))
state(file_links=True)
rc, out, err = oi('link', cwd=WTX)
check('Links to files on, from a worktree: the same path of the copy in the worktree, never a web link',
      (rc, out) == (0, '[Open items: 2 questions, 1 for you](%s)' % lk(WTX)) and 'http' not in out and '8732' not in out, (rc, out, err))
check('...and from the main folder the main file', oi('link', cwd=WTM)[1] == '[Open items: 2 questions, 1 for you](%s)' % lk(WTM))
# Every session gets the same file link on stdout, never a web link. The phone opens that link only for a file that is on the phone,
# and SendUserFile (the file card) puts it there. So a session with SendUserFile (Claude Code has it only while a Remote Control
# client is connected) gives OPEN.md as a card and prints no link line, and one without it prints the line and sends no card: stderr
# holds one hint that says so, the same in every session. A stand-in for each kind of session gets the same stdout and the same hint.
def hint(top):
    return ('claude-open: if this session has SendUserFile, send OPEN.md with it at the end of the turn. Print no link line then. '
            'The file: %s. Without SendUserFile, end the message with the link line and send no card.' % os.path.join(os.path.realpath(top), 'OPEN.md'))


STANDINS = []
atexit.register(lambda: [p_.kill() for p_ in STANDINS])


def stand_in(*flags, **more):
    """The environment of a command that runs under a stand-in for a session's Claude Code: a process with these flags in its
    command line, its pid in CLAUDE_PID (as Claude Code does it), and any more variables."""
    p_ = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'] + list(flags), stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    STANDINS.append(p_)
    for _ in range(100):   # until ps shows the flags: the Python that starts first can hand over to another interpreter
        shown = subprocess.run(['ps', '-ww', '-o', 'args=', '-p', str(p_.pid)], capture_output=True, encoding='utf-8', errors='replace').stdout
        if flags[-1] in shown:
            break
        time.sleep(0.05)
    return dict(ENV, CLAUDE_PID=str(p_.pid), **more)


RCR = repo('rclink', commit=True)
RCX = os.path.join(RCR, '.claude', 'worktrees', 'agent-r')
git('worktree', 'add', '-q', '-b', 'agent-r', RCX, cwd=RCR)
ask('A question in a Remote Control session?', cwd=RCR)
UUID = '3c1d8c2e-9f0a-4b7e-8d55-6a1e2f7b9c10'
RC_CASES = (('CLAUDE_CODE_ENVIRONMENT_KIND=bridge', dict(ENV, CLAUDE_CODE_ENVIRONMENT_KIND='bridge')),
            ('--session-id cse_... (the child of a `claude rc` server)', stand_in('--print', '--session-id', 'cse_01TestServerChild')),
            ('--sdk-url .../v1/code/sessions/... (an older `claude rc` server)', stand_in('--print', '--sdk-url', 'https://example.test/v1/code/sessions/cse_01Old')),
            ('--remote-control (a copy the Kit starts)', stand_in('--resume', UUID, '--remote-control', '--permission-mode', 'bypassPermissions')),
            ('--remote-control in a command line that is not UTF-8', stand_in('--resume', UUID, '--remote-control', b'caf\xe9', '--end-of-flags')))
for label, env_ in RC_CASES:
    for top_, cwd_ in ((RCR, RCR), (RCX, RCX)):
        rc, out, err = oi('link', cwd=cwd_, env=env_)
        check('Remote Control session (%s), %s: stdout is the file link only, and stderr is the SendUserFile hint with the path the link names' % (label, 'main folder' if top_ == RCR else 'worktree'),
              (rc, out, err) == (0, '[Open items: 1 question](%s)' % lk(top_), hint(top_)) and 'http' not in out, (rc, out, err))
for label, env_ in (('a normal session', ENV),
                    ('a desktop app session on This computer', stand_in('--output-format', 'stream-json', '--verbose', '--resume', UUID, '--permission-mode', 'auto',
                                                                          CLAUDE_CODE_ENTRYPOINT='claude-desktop')),
                    ('a Terminal session', stand_in('--resume', UUID, '--permission-mode', 'bypassPermissions', CLAUDE_CODE_ENTRYPOINT='cli')),
                    ('a flag that only starts like --remote-control', stand_in('--remote-control-session-name-prefix', 'press'))):
    rc, out, err = oi('link', cwd=RCR, env=env_)
    check('not a Remote Control session (%s): the same file link and the same hint' % label,
          (rc, out, err) == (0, '[Open items: 1 question](%s)' % lk(RCR), hint(RCR)), (rc, out, err))
check('no data holds a web link, and claude-open never reads or makes a link folder (no urls kept)',
      not os.path.exists(os.path.join(KIT, 'links')) and not data('rclink').get('urls') and not any('link server' in l for l in log()), (data('rclink').get('urls'), [l for l in log() if 'link server' in l]))
state(file_links=False)

# ---- 7. the link server shows .md as text (claude-link by hand; claude-open link makes no web link) ----
os.environ['STTARK_KIT_DIR'] = KIT   # file-links.py reads it when it loads: its links folder is the test's
spec = importlib.util.spec_from_file_location('file_links_under_test', FL)
fl = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(fl)
    check('file-links.py: with STTARK_KIT_DIR set, its links folder is in the Kit folder', fl.ROOT == os.path.join(KIT, 'links'), fl.ROOT)
    srv = fl.Server(('127.0.0.1', 0), fl.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    svg = os.path.join(tmp, 'chart.svg')
    open(svg, 'w').write('<svg xmlns="http://www.w3.org/2000/svg"/>\n')
    page = os.path.join(tmp, 'page.html')
    open(page, 'w').write('<p>hi</p>\n')

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # no proxy for the local server

    def get(u):
        u = re.sub(r'^http://[^/]+', 'http://127.0.0.1:%d' % port, u)
        with opener.open(u, timeout=10) as r:
            return r.headers.get('Content-Type'), r.read().decode('utf-8')

    # claude-open link no longer makes a web link, but the server still shows a .md file as text, for claude-link by hand
    r = subprocess.run([sys.executable, FL, os.path.join(LINKY, 'OPEN.md')], env=ENV, capture_output=True, text=True)
    md_url = r.stdout.strip()
    ctype, body = get(md_url) if r.returncode == 0 and md_url else (None, '')
    check('a browser gets a .md file as text/plain; charset=utf-8, so it shows and does not download', ctype == 'text/plain; charset=utf-8', (r.returncode, md_url, ctype))
    check('and the text is the file as it is now', body == md(LINKY) and 'Open items: linky' in body)
    outs = []
    for f in (svg, page):
        r = subprocess.run([sys.executable, FL, f], env=ENV, capture_output=True, text=True)
        outs.append((r.returncode, r.stdout.strip()))
    check('claude-link still prints a link for any file and exits 0', all(rc_ == 0 and re.match(r'^http://[^/]+:8732/[A-Za-z0-9_-]+/\S+$', o) for rc_, o in outs), outs)
    check('other types are not changed: .svg and .html', get(outs[0][1])[0] == 'image/svg+xml' and get(outs[1][1])[0].startswith('text/html'),
          (get(outs[0][1])[0], get(outs[1][1])[0]))
    r = subprocess.run([sys.executable, FL, os.path.join(tmp, 'no-such-file.txt')], env=ENV, capture_output=True, text=True)
    check('claude-link for a file that is not there still exits 1 and says so', r.returncode == 1 and 'no such file' in r.stderr, (r.returncode, r.stderr))
    m_plain = re.search(r':8732/([A-Za-z0-9_-]+)/', outs[0][1])
    plain_tok = m_plain.group(1) if m_plain else '?'
    old = time.time() - 40 * 86400
    if os.path.isdir(os.path.join(KIT, 'links', plain_tok)):
        os.utime(os.path.join(KIT, 'links', plain_tok), (old, old))
    fl.prune()
    check('the 30-day clean-up removes an old link made by claude-link', not os.path.exists(os.path.join(KIT, 'links', plain_tok)), os.listdir(os.path.join(KIT, 'links')))
    # an old .keep file, left by an earlier build, no longer protects a link: every link older than 30 days goes
    links_dir = os.path.join(KIT, 'links')
    for name_, age_ in (('oldkept', 40), ('freshkept', 1)):
        os.makedirs(os.path.join(links_dir, name_))
        os.symlink(os.path.join(LINKY, 'OPEN.md'), os.path.join(links_dir, name_, 'OPEN.md'))
        open(os.path.join(links_dir, name_, '.keep'), 'w').close()
        t_ = time.time() - age_ * 86400
        os.utime(os.path.join(links_dir, name_), (t_, t_))
    fl.prune()
    check('the 30-day clean-up removes an old link folder that has a .keep file (an earlier build made it), though its file is there',
          not os.path.exists(os.path.join(links_dir, 'oldkept')) and os.path.exists(os.path.join(LINKY, 'OPEN.md')), os.listdir(links_dir))
    check('...and a fresh link folder with a .keep file stays', os.path.isdir(os.path.join(links_dir, 'freshkept')), os.listdir(links_dir))
    check('file-links.py has no keep code: no keep_link, unkeep_link or kept(), and make_link takes no keep',
          not any(hasattr(fl, n_) for n_ in ('keep_link', 'unkeep_link', 'kept', 'KEEP')) and 'keep' not in fl.make_link.__code__.co_varnames)
    srv.shutdown()
except Exception as e:   # no port, no Python 3.9 features: say it in the result
    check('the link server test ran', False, '%s: %s' % (type(e).__name__, e))
finally:
    os.environ.pop('STTARK_KIT_DIR', None)

# ---- 8. answers in the chat: UserPromptSubmit ----
ANS = repo('answers')
for i in range(1, 19):
    ask('Answer me %d?' % i, cwd=ANS)
for t_ in ('Sign the form', 'Pay the invoice', 'Call the die supplier'):
    todo(t_, cwd=ANS)
work('Build the page', 'running', cwd=ANS)
T = at('13:41')
UNDO = ' If this was not an answer, run claude-open reopen %s.'


def said(iid, answer):
    """The context line for an item that the person's answer closed."""
    return 'The person answered %s: %s%s It is closed in OPEN.md.' % (iid, answer, '' if answer.endswith(('.', '!', '?')) else '.') + UNDO % iid


def closed_answers():
    return {k: v.get('answer') for k, v in items('answers').items() if v.get('closed')}


out = prompt('Q1: 30 days', cwd=ANS, env=T)
q = items('answers').get('Q1', {})
check('a line that starts with an ID closes it: "Q1: 30 days"', q.get('closed', '').startswith('2026-12-02 13:41') and q.get('answer') == '30 days'
      and q.get('closed_by') == 'you', q)
check('the hook adds the context, with no person named, and the item is closed in OPEN.md',
      context(out) == said('Q1', '30 days') and out['hookSpecificOutput']['hookEventName'] == 'UserPromptSubmit', out)
check('the context says in one short sentence how to undo it', context(out).endswith(' If this was not an answer, run claude-open reopen Q1.'), context(out))
check('OPEN.md shows it closed, by you, with the time', '- **Q1.** Answer me 1?: 30 days (you, 13:41)' in md(ANS) and '### Q1.' not in md(ANS))
for text_, id_, want in (('Q2) yes', 'Q2', 'yes'), ('Q3. 30 days', 'Q3', '30 days'), ('Q4 - maybe', 'Q4', 'maybe'), ('Q5:no', 'Q5', 'no'),
                         ('q6: lower case works', 'Q6', 'lower case works'), ('3) Q7: use the old one', 'Q7', 'use the old one'),
                         ('- Q8: ok', 'Q8', 'ok'), ('2. A1: done', 'A1', 'done'), ('Q9 -  two spaces', 'Q9', 'two spaces')):
    out = prompt(text_, cwd=ANS, env=T)
    got = items('answers').get(id_, {})
    check('the line "%s" closes %s with "%s"' % (text_, id_, want), got.get('answer') == want and got.get('closed_by') == 'you'
          and context(out) == said(id_, want), (got, context(out)))
out = prompt('Q10: use the same plan as Q11 above', cwd=ANS, env=T)
check('only the ID at the start of a line closes, and the answer is the rest of the line, a later ID in it too',
      closed_answers().get('Q10') == 'use the same plan as Q11 above' and context(out) == said('Q10', 'use the same plan as Q11 above'), (closed_answers().get('Q10'), context(out)))
check('a later ID in the line closes nothing: Q11 is still open', not items('answers').get('Q11', {}).get('closed'))
out = prompt('Q12: 30 days\nsome words in between\n1) A2 - signed, A3 nope\nQ99: unknown', cwd=ANS, env=T)
check('several lines close several items, each with the rest of its line (later IDs in it too)',
      closed_answers().get('Q12') == '30 days' and closed_answers().get('A2') == 'signed, A3 nope', closed_answers())
check('one line of context for each item closed, in order',
      context(out).splitlines() == [said('Q12', '30 days'), said('A2', 'signed, A3 nope')], context(out))
check('an ID that only a later part of a line names stays open (A3), and an unknown ID is ignored (Q99)',
      not items('answers').get('A3', {}).get('closed') and 'Q99' not in context(out))
out = prompt('Look at the log:\n```\nQ17: in the code block\n```\nQ13: after the fence', cwd=ANS, env=T)
check('a line after a closed code block counts again, and the line inside the block does not',
      closed_answers().get('Q13') == 'after the fence' and 'Q17' not in closed_answers(), closed_answers())
out = prompt('Q17: before the fence\n~~~\nQ14: inside the fence\n~~~', cwd=ANS, env=T)
check('a line before a code block counts, and the line inside a tilde fence does not',
      closed_answers().get('Q17') == 'before the fence' and 'Q14' not in closed_answers(), closed_answers())
before = json.dumps(data('answers'), sort_keys=True)
for text_, why_ in (
        ('Q14 what does that mean?', 'a line that ends in ? asks about the item'), ('Q14: 30 days?', 'an answer that ends in ?'),
        ('Q99: x', 'an unknown ID'), ('Q1: again', 'a closed ID'), ('W1: done', 'a W item (only the agent closes work)'),
        ('I think Q14: yes', 'an ID that is not at the start of a line'), ('see Q14: yes', 'an ID inside a sentence'),
        ('Q14 yes', 'a bare ID and a word (no separator)'), ('Q14 seems odd', 'a bare ID that starts a sentence'),
        ('q14 yes', 'a bare ID in lower case'), ('Q14 : spaced colon', 'a space before the colon'), ('Q14', 'an ID with no answer'),
        ('Q14:', 'an ID with a colon and no answer'), ('Q14.5 is the next version', 'a decimal number after the ID'),
        ('Q14-yes', 'a hyphen with no space before it'), ('Q140: x', 'a longer number that is not an open ID'),
        ('Q14abc: x', 'letters after the number'), ('QQ14: x', 'not an ID'),
        ('> Q14: a quoted line', 'a quoted line'), ('  > Q14: an indented quote', 'an indented quote'), ('>Q14: a tight quote', 'a quote with no space'),
        ('Here is the log:\n```\nQ14: from the log\n```\nthanks', 'a line in a fenced code block'),
        ('```text\nQ14: after a language\n```', 'a fence with a language'), ('```\nQ14: a fence that is not closed', 'a fence that is not closed'),
        ('hello there', 'no ID at all'), ('/clear', 'a slash command'),
        ('<task-notification>\nQ14: yes\n</task-notification>', 'a machine message with an ID line'),
        ('Another Claude session sent a message:\nQ14: yes', 'a message from another session'), ('', 'an empty prompt')):
    out = prompt(text_, cwd=ANS, env=T)
    check('nothing closes for %s' % why_, json.dumps(data('answers'), sort_keys=True) == before and out is None, (text_, out))
prompt('Q15: ' + 'x' * 400, cwd=ANS, env=T)
check('the answer is at most 300 characters', items('answers').get('Q15', {}).get('answer') == 'x' * 300, len(items('answers').get('Q15', {}).get('answer', '')))
out = prompt('Q16: 30 days.', cwd=ANS, env=T)
check('an answer that ends in a period does not make two periods', context(out) == said('Q16', '30 days.'), context(out))
rc, out_, err = oi('reopen', 'Q1', cwd=ANS)
got = items('answers').get('Q1', {})
check('a session can undo a close that the hook made: claude-open reopen Q1 opens it again, with no answer',
      rc == 0 and got.get('closed') == '' and got.get('closed_by') == '' and got.get('answer') == '' and '### Q1. Answer me 1?' in md(ANS), (rc, err, got))
out = prompt('Q1: the real answer', cwd=ANS, env=T)
check('...and the person can answer it again', items('answers').get('Q1', {}).get('answer') == 'the real answer' and context(out) == said('Q1', 'the real answer'))
state(orchestrator=False)
before = json.dumps(data('answers'), sort_keys=True)
out = prompt('Q14: with the switch off', cwd=ANS, env=T)
check('Orchestrator off: nothing closes and nothing is added', json.dumps(data('answers'), sort_keys=True) == before and out is None)
state(orchestrator=True)
mtime = lambda f: os.path.getmtime(f) if f and os.path.exists(f) else None
before_mtime = mtime(dfile('answers'))
out = prompt('hello, no ID here', cwd=ANS, env=T)
check('a prompt with no ID does not rewrite the data', before_mtime is not None and mtime(dfile('answers')) == before_mtime)
out = prompt('Q14: that one is still open, and now it closes', cwd=ANS, env=T)
check('the item that every line above left alone closes with a proper line', closed_answers().get('Q14') == 'that one is still open, and now it closes', closed_answers().get('Q14'))
NODATA = repo('nodata')
prompt('Q1: nothing is open here', cwd=NODATA, env=T)
check('a prompt with an ID in a repo with no open items makes no data and no file', not [f for f in os.listdir(STATES) if f.startswith('nodata')]
      and not os.path.exists(os.path.join(NODATA, 'OPEN.md')))

# ---- 9. the Stop hook ----
STOPR = repo('stopper')
ask('Should the filter round down?', cwd=STOPR)
ask('Is the old form still used?', cwd=STOPR)
oi('close', 'Q2', cwd=STOPR)
STOPW = repo('stopwt', commit=True)   # a repo with a worktree: the card of the main OPEN.md or of the copy in the worktree counts
STOPX = os.path.join(STOPW, '.claude', 'worktrees', 'agent-s')
git('worktree', 'add', '-q', '-b', 'agent-s', STOPX, cwd=STOPW)
ask('Should the filter round down?', cwd=STOPX)
oi('link', cwd=STOPX)
CARD_OR_LINK = ('End the message with the line from claude-open link. If this session has SendUserFile, send OPEN.md with it instead '
                'and print no link line. Never give both.')
ASK_REASON = 'Put each question in OPEN.md with claude-open ask (question, --why, --rec). Then end the message with the line from claude-open link. ' \
             'If this session has SendUserFile, send OPEN.md with it instead and print no link line. Never give both.'
LINK_REASON = CARD_OR_LINK
BOTH_REASON = 'Give OPEN.md one way only: the card or the link, never both.'
LINK = '[Open items: 1 question](OPEN.md)'
out = stop('I built the filter.\nShould the filter round down?\n\n' + LINK, cwd=STOPR)
check('a reply that asks a question and has no open Q ID is blocked, with the reason', out == {'decision': 'block', 'reason': ASK_REASON}, out)
check('...and the block is logged', any(' open ' in l and 'stop' in l and 'block' in l for l in log()), [l for l in log() if 'stop' in l][-3:])
check('never when stop_hook_active is set: it blocks once, never loops',
      stop('I built the filter.\nShould the filter round down?\n\n' + LINK, cwd=STOPR, active=True) is None)
check('a reply that names the open question by its ID is not blocked',
      stop('Q1: Should the filter round down?\n\n' + LINK, cwd=STOPR) is None)
check('an ID that only starts like an open one does not count (Q10 is not Q1)', stop('Q10: Should the filter round down?\n\n' + LINK, cwd=STOPR) is not None)
check('a closed question\'s ID does not count', stop('Q2: Is it still used?\n\n' + LINK, cwd=STOPR) == {'decision': 'block', 'reason': ASK_REASON})
check('an ID that does not exist does not count', stop('Q77: Is it fine?\n\n' + LINK, cwd=STOPR) == {'decision': 'block', 'reason': ASK_REASON})
out = stop('Built the filter. All tests pass.', cwd=STOPR)
check('data exists and the reply does not end with the link: blocked, with the claude-open link reason',
      out and out.get('decision') == 'block' and 'claude-open link' in out.get('reason', '') and 'OPEN.md' in out['reason'], out)
check('...never when stop_hook_active is set', stop('Built the filter. All tests pass.', cwd=STOPR, active=True) is None)
for reply, why_ in (('Built the filter.\n\n' + LINK, 'the link at the end'), ('Built it.\n\n' + LINK + '\n\n\n', 'the link and blank lines after it'),
                    ('Built it.\n\n[Open items: none](../../OPEN.md)', 'a relative path to OPEN.md'),
                    ('Built it.\n\n' + LINK + ' · [phone](http://Press-Mac.local:8732/k3J9xQ2mV7pL1aTz/OPEN.md)', 'an old message that ends with the link and the phone link of an earlier build: still accepted, its tail ends in OPEN.md')):
    check('not blocked: %s' % why_, stop(reply, cwd=STOPR) is None)
# A session with SendUserFile (Remote Control connected) gives OPEN.md as a file card, in place of the link line: the Stop check
# reads this turn's tool calls in the transcript, accepts the card, and never asks for the card and the link together.
def card_tp(name, files, earlier=None, blob=False):
    """A transcript: a typed prompt (with a SendUserFile of `earlier` files before it, if any), a typed prompt that starts the
    turn, a SendUserFile of `files` in this turn (none when empty), and a reply."""
    p = os.path.join(tmp, 'card-' + name + '.jsonl')
    def call(fs):
        return {'type': 'assistant', 'message': {'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': 'toolu_c', 'name': 'SendUserFile', 'input': {'files': fs, 'caption': 'Open items'}}]}}
    rows = [{'type': 'user', 'timestamp': '2026-12-09T14:00:00.000Z', 'message': {'role': 'user', 'content': 'Start the quote page'}}]
    if earlier:
        rows.append(call(earlier))
    rows.append({'type': 'user', 'timestamp': '2026-12-09T15:00:00.000Z', 'message': {'role': 'user', 'content': 'Go on with the quote page'}})
    rows.append({'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Working.'}]}})
    if files:
        rows.append(call(files))
        rows.append({'type': 'user', 'timestamp': '2026-12-09T15:01:00.000Z', 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'toolu_c', 'content': 'sent'}]}})
        if blob:   # Claude Code copies a request to the API after a card; it can start with a hook's system-reminder
            rows.append({'type': 'api-request-blob', 'timestamp': '2026-12-09T15:02:00.000Z', 'message': {'role': 'user', 'content': [
                {'type': 'text', 'text': '<system-reminder>\nHook output: Open items (saved automatically).\n</system-reminder>'}]}})
    rows.append({'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Built the filter.'}]}})
    with open(p, 'w') as f:
        f.write(''.join(json.dumps(r) + '\n' for r in rows))
    return p


OPEN_MD = os.path.join(STOPR, 'OPEN.md')
def long_ones(text):   # ASD-STE100: at most 20 words a sentence
    return [x for x in re.split(r'(?<=[.)])\s+(?=[A-Z])', text) if len(x.split()) > 20]
check('the reasons say: the link line, or a card when the session has SendUserFile, never both; each sentence at most 20 words',
      all('SendUserFile' in r_ and 'Never give both' in r_ and 'claude-open link' in r_ and not long_ones(r_) for r_ in (ASK_REASON, LINK_REASON)), (ASK_REASON, LINK_REASON))
check('the hint on stderr: each sentence at most 20 words', not long_ones(hint(BINS)), long_ones(hint(BINS)))
check('a SendUserFile of this repo\'s OPEN.md in this turn takes the place of the link: no link at the end, not blocked',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('a', [OPEN_MD])) is None)
check('...a card of OPEN.md named with a relative path counts (the same file)',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('a1', ['OPEN.md'])) is None)
check('...in a worktree, the card of the copy in the worktree counts, and the main file counts too',
      stop('Built the filter.', cwd=STOPX, transcript_path=card_tp('a2', [os.path.join(STOPX, 'OPEN.md')])) is None
      and stop('Built the filter.', cwd=STOPX, transcript_path=card_tp('a2m', [os.path.join(STOPW, 'OPEN.md')])) is None)
check('...a card with other files too counts',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('a3', [os.path.join(tmp, 'chart.png'), OPEN_MD])) is None)
check('a card of another repo\'s OPEN.md, or of another worktree\'s, is not this repo\'s: the link is demanded',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('a4', [os.path.join(BINS, 'OPEN.md')])) == {'decision': 'block', 'reason': LINK_REASON}
      and stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('a5', [os.path.join(STOPR, '.claude', 'worktrees', 'other', 'OPEN.md')])) == {'decision': 'block', 'reason': LINK_REASON})
check('a hook-output copy of a request (api-request-blob, a user line) after the card is no typed prompt: the card still counts',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('blob', [OPEN_MD], blob=True)) is None)
check('a card and the link together: one block with the short reason (never both)',
      stop('Built the filter.\n\n' + LINK, cwd=STOPR, transcript_path=card_tp('b', [OPEN_MD])) == {'decision': 'block', 'reason': BOTH_REASON})
check('...never when stop_hook_active is set (one block for each turn)',
      stop('Built the filter.\n\n' + LINK, cwd=STOPR, transcript_path=card_tp('b2', [OPEN_MD]), active=True) is None)
check('the link and no card is not blocked (a Mac-only session)', stop('Built the filter.\n\n' + LINK, cwd=STOPR, transcript_path=card_tp('b3', [])) is None)
check('a SendUserFile of OPEN.md in an earlier turn is not this turn: the link is demanded',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('c', [], earlier=[OPEN_MD])) == {'decision': 'block', 'reason': LINK_REASON})
check('a card of another file is no card of OPEN.md: the link is demanded',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('d', [os.path.join(tmp, 'chart.png')])) == {'decision': 'block', 'reason': LINK_REASON})
check('neither a card nor the link: blocked with the reason that names both ways',
      stop('Built the filter.', cwd=STOPR, transcript_path=card_tp('e', [])) == {'decision': 'block', 'reason': LINK_REASON})
check('a transcript that cannot be read gives no card: the link is demanded',
      stop('Built the filter.', cwd=STOPR, transcript_path=os.path.join(tmp, 'no-such-card.jsonl')) == {'decision': 'block', 'reason': LINK_REASON})
check('a question with no open Q ID is still blocked when a card went out (the question reason first)',
      stop('Should it round down?', cwd=STOPR, transcript_path=card_tp('f', [OPEN_MD])) == {'decision': 'block', 'reason': ASK_REASON})
check('a link in the middle, with text after it, is blocked', stop(LINK + '\nAnd then some more text.', cwd=STOPR) is not None)
check('a link to another file is not the link to OPEN.md', stop('Done. [notes](NOTES.md)', cwd=STOPR) is not None)
check('a question and no link: one block, only the question reason (it already says to end with the link)',
      stop('Should it round down?', cwd=STOPR) == {'decision': 'block', 'reason': ASK_REASON})
FRESH = repo('fresh')
check('no OPEN.md data in the repo: a reply with no question and no link is not blocked', stop('Built the filter. All tests pass.', cwd=FRESH) is None)
check('...but a question with no ID is blocked, also with no data', stop('Should it round down?', cwd=FRESH) == {'decision': 'block', 'reason': ASK_REASON})
check('a subagent is never blocked (the input has an agent_id)', stop('Should it round down?', cwd=STOPR, agent_id='a1') is None)
state(orchestrator=False)
check('Orchestrator off: nothing', stop('Should it round down?', cwd=STOPR) is None)
state(orchestrator=True)
tp = transcript('stop-transcript.jsonl', 'I built the filter.\nShould the filter round down?')
check('the reply is read from the transcript when last_assistant_message is missing',
      hook(dict(hook_event_name='Stop', session_id='s1', cwd=STOPR, stop_hook_active=False, transcript_path=tp)) == {'decision': 'block', 'reason': ASK_REASON})
check('no reply text at all: not blocked', hook(dict(hook_event_name='Stop', session_id='s1', cwd=STOPR, transcript_path='/nonexistent/x.jsonl')) is None
      and stop('', cwd=STOPR) is None and stop('   \n', cwd=STOPR) is None)
for reply, why_ in (('Done.\n```\nx = a if b else c  # why?\n```\n\n' + LINK, 'a question mark in fenced code'),
                    ('## Why did it fail?\nBecause of x.\n\n' + LINK, 'a heading'), ('| Q | A |\n| why? | because? |\n\n' + LINK, 'a table row'),
                    ('> quoted question?\nok\n\n' + LINK, 'a quote'), ('`only code?`\nok\n\n' + LINK, 'a line of inline code'),
                    ('What I need from you: nothing. All done.\n\n' + LINK, 'What I need from you: nothing')):
    check('not a question: %s' % why_, stop(reply, cwd=STOPR) is None)
check('"What I need from you" with items is a question with no ID',
      stop('Built it.\n\nWhat I need from you:\n- Which printer is the default?\n\n' + LINK, cwd=STOPR) == {'decision': 'block', 'reason': ASK_REASON})
# the day log's own Stop check and this one give one answer, not two
hook(dict(hook_event_name='SubagentStop', session_id='sv', agent_id='a9', agent_type='validator', cwd=STOPR,
          last_assistant_message='Checked.\nVERDICT: PASS | Round down filter | 12 tests'))
out = stop('Should it round down?', cwd=STOPR, sid='sv')
check('the day log reason and the open items reason come in one block',
      out and out.get('decision') == 'block' and 'Write the day log entry for Round down filter' in out.get('reason', '')
      and ASK_REASON in out['reason'], out)
BROKEN_HOOKS = os.path.join(tmp, 'broken-hooks')
shutil.copytree(HOOKS, BROKEN_HOOKS)
open(os.path.join(BROKEN_HOOKS, 'open-items.py'), 'w').write('def (:\n')
hook_b = lambda d: subprocess.run([sys.executable, os.path.join(BROKEN_HOOKS, 'daylog.py'), '--hook'], input=json.dumps(d), capture_output=True, text=True, env=ENV)
hook(dict(hook_event_name='SubagentStop', session_id='sb', agent_id='a9', agent_type='validator', cwd=STOPR,
          last_assistant_message='Checked.\nVERDICT: PASS | Another filter | 1 test'))
r = hook_b(dict(hook_event_name='Stop', session_id='sb', cwd=STOPR, stop_hook_active=False, last_assistant_message='Should it round down?'))
check('a broken open-items.py never stops the day log check: exit 0, the day log block comes', r.returncode == 0
      and 'Write the day log entry for Another filter' in r.stdout and ASK_REASON not in r.stdout, (r.returncode, r.stdout, r.stderr[-200:]))
r = hook_b(dict(hook_event_name='UserPromptSubmit', session_id='sb', cwd=STOPR, prompt='Q1: yes'))
check('...and a prompt with an ID still exits 0', r.returncode == 0 and not r.stdout.strip(), (r.returncode, r.stdout))
check('...and the error is logged', any(re.search(r' (daylog|open) error', l) for l in log()), log()[-3:])

# ---- 10. AskUserQuestion goes into the data, answered ones into the history ----
ASKER = repo('asker')
QL = {'question': 'Should the label count round down or up?', 'header': 'Rounding',
      'options': [{'label': 'Down (Recommended)', 'description': 'whole labels only'}, {'label': 'Up', 'description': 'never short'}]}


def ask_tool(questions, response, event='PostToolUse', cwd=ASKER, sid='s2', env=None):
    return hook(dict(hook_event_name=event, tool_name='AskUserQuestion', session_id=sid, cwd=cwd,
                     tool_input={'questions': questions}, tool_response=response), env)


ask_tool([QL], {'questions': [QL], 'answers': {QL['question']: 'Down (Recommended)'}}, env=at('13:30'))
q = items('asker').get('Q1', {})
check('an answered AskUserQuestion is a Q item, closed at once with the chosen answer, by you (history)',
      q.get('text') == QL['question'] and q.get('closed', '').startswith('2026-12-02 13:30') and q.get('answer') == 'Down (Recommended)'
      and q.get('closed_by') == 'you', q)
check('...it keeps the options', 'whole labels only' in q.get('why', '') and 'never short' in q.get('why', ''), q.get('why'))
check('...OPEN.md has it under Closed and not under Questions',
      '- **Q1.** Should the label count round down or up?: Down (Recommended) (you, 13:30)' in md(ASKER) and '### Q1.' not in md(ASKER), md(ASKER))
QD = {'question': 'Drop the dark mode toggle?', 'options': [{'label': 'Yes'}, {'label': 'No (Recommended)'}]}
ask_tool([QD], {'questions': [QD], 'answers': {}}, env=at('13:31'))
q = items('asker').get('Q2', {})
check('an unanswered AskUserQuestion stays an open Q item, with the options as background and the recommended option as Rec',
      q.get('text') == QD['question'] and not q.get('closed') and 'Yes' in q.get('why', '') and q.get('rec') == 'No', q)
check('...and OPEN.md asks it under Questions for you', '### Q2. Drop the dark mode toggle?' in md(ASKER) and '**Rec:** No' in md(ASKER), md(ASKER))
ask_tool([{'question': 'Rejected one?', 'options': [{'label': 'Y'}]}], None, event='PostToolUseFailure', env=at('13:32'))
check('a rejected question (PostToolUseFailure) is an open Q item', items('asker').get('Q3', {}).get('text') == 'Rejected one?'
      and not items('asker').get('Q3', {}).get('closed'))
Q3_ = {'question': 'String shaped answer?', 'options': [{'label': 'A'}]}
ask_tool([Q3_], 'User has answered your questions: "String shaped answer?"="A". You can now continue.')
check('the string form of the answer is read too', items('asker').get('Q4', {}).get('answer') == 'A' and items('asker').get('Q4', {}).get('closed'))
QB = [{'question': 'QB1 ok?', 'options': []}, {'question': 'QB2 where?', 'options': []}]
ask_tool(QB, {'answers': {'QB1 ok?': 'yes'}})
check('two questions in one call: one answered, one open', items('asker').get('Q5', {}).get('answer') == 'yes' and items('asker').get('Q5', {}).get('closed')
      and not items('asker').get('Q6', {}).get('closed') and items('asker').get('Q6', {}).get('text') == 'QB2 where?')
check('the IDs are shared with claude-open: the next ask is Q7', ask('An ask after the tool?', cwd=ASKER) == 'Q7')
out = prompt('Q6: the second place', cwd=ASKER, sid='s2')
check('an open question from AskUserQuestion is answered by an ID line too', items('asker').get('Q6', {}).get('answer') == 'the second place', out)
check('the session of a hook item is the session id', items('asker').get('Q1', {}).get('session') == 's2', items('asker').get('Q1'))
state(sessions={'cse_01PressRoom': {'title': 'Press room labels'},
                'cse_01DieCall': {'title': 'Die supplier call', 'transcript': '/x/projects/y/sess-die-1234.jsonl'}})
ask_tool([{'question': 'Named session question?', 'options': []}], {'answers': {}}, sid='sess-die-1234')
check('for a session the Kit knows (by its transcript), the item has the claude.ai id and the name',
      items('asker').get('Q8', {}).get('session') == 'cse_01DieCall' and items('asker').get('Q8', {}).get('session_name') == 'Die supplier call', items('asker').get('Q8'))
check('nothing of it is in pending.md: no entry for AskUserQuestion any more', 'AskUserQuestion' not in pending('asker')
      and 'Should the label count' not in pending('asker'))
state(orchestrator=False)
ask_tool([{'question': 'Switch off question?', 'options': []}], {'answers': {}})
state(orchestrator=True)
check('Orchestrator off: nothing saved', 'Switch off question?' not in json.dumps(data('asker')))
r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion',
                   tool_input='bad', tool_response=None, cwd=ASKER)), capture_output=True, text=True, env=ENV)
check('bad AskUserQuestion input: exit 0', r.returncode == 0, r)
# a folder that is not a git repo: the tool's question is kept in the data, but no OPEN.md is made there
NOREPO = os.path.join(tmp, 'no repo here')
os.makedirs(NOREPO)
ask_tool([{'question': 'Question from a plain folder?', 'options': [{'label': 'Yes (Recommended)'}, {'label': 'No'}]}], {'answers': {}}, cwd=NOREPO, sid='s9')
check('AskUserQuestion outside a git repo: the item is in the data', 'Question from a plain folder?' in json.dumps(data('no repo here')), data('no repo here'))
check('...and no OPEN.md is made in that folder', not os.path.exists(os.path.join(NOREPO, 'OPEN.md')), os.listdir(NOREPO))
out = prompt('Q1: a plain answer', cwd=NOREPO, sid='s9')
check('...an answer in the chat closes it in the data and still makes no OPEN.md', items('no repo here').get('Q1', {}).get('answer') == 'a plain answer'
      and not os.path.exists(os.path.join(NOREPO, 'OPEN.md')), (out, os.listdir(NOREPO)))
rc, out, err = oi('ask', 'Asked by a command?', '--why', 'A plain folder.', '--rec', 'Yes.', cwd=NOREPO)
check('a claude-open command in that folder makes OPEN.md, with the item the tool made', rc == 0 and 'Asked by a command?' in md(NOREPO)
      and 'Question from a plain folder?' in md(NOREPO), (rc, err, md(NOREPO)[:200]))
ask_tool([{'question': 'Second plain question?', 'options': []}], {'answers': {}}, cwd=NOREPO, sid='s9')
check('where OPEN.md is already there, a hook keeps it up to date', 'Second plain question?' in md(NOREPO), md(NOREPO)[:300])

# ---- 11. the old capture has stopped ----
OLD = repo('old')
ask('An open question for the old capture test?', cwd=OLD)
stop('Plan ready.\n\nWhat I need from you:\n- Which printer is the default?\n- Is Friday the deadline?', cwd=OLD)
prompt('Use the Zebra. And answer the rest.', cwd=OLD)
hook(dict(hook_event_name='SubagentStop', session_id='s1', cwd=OLD, agent_type='Explore', last_assistant_message='Looked at the dies.\nThe drawings are old.'))
p = pending('old')
check('no "asked in plain text" entry and no "answered in prompt" marking in pending.md', 'plain text' not in p and 'answered in prompt' not in p
      and 'Which printer is the default?' not in p, p)
check('the Findings part of pending.md stays: a report from an agent is saved there', '## Findings' in p and 'Explore' in p and 'The drawings are old.' in p, p)
check('the question stays open: only an ID line, or the agent, closes it', items('old').get('Q1', {}).get('closed') in (None, '', False))

# ---- 12. the restore at every start ----
RES = repo('restore')
ask('Which die do we order?', why='Two dies fit the press. One costs more.', rec='Order the cheaper one.', cwd=RES)
ask('Is the old label stock still needed?', why='There are 40 rolls left.', rec='Keep 10 rolls.', cwd=RES)
ask('Closed question?', cwd=RES)
oi('close', 'Q3', '--answer', 'closed already', cwd=RES)
todo('Sign the maintenance form for press 3', cwd=RES)
work('Update the supplier quote page', 'build running', cwd=RES)
hook(dict(hook_event_name='SubagentStop', session_id='s1', cwd=RES, agent_type='Explore', last_assistant_message='Checked the die list.\nTwo dies fit.'))
for src in ('startup', 'compact', 'resume', 'clear'):
    o = start(src, RES)
    c = context(o)
    check('%s: gives the open questions with background and Rec' % src, 'Q1. Which die do we order?' in c and 'Why: Two dies fit the press. One costs more.' in c
          and 'Rec: Order the cheaper one.' in c and 'Q2. Is the old label stock still needed?' in c and 'Rec: Keep 10 rolls.' in c, c)
    check('%s: gives what is for the person and the work in progress' % src, 'A1. Sign the maintenance form for press 3' in c
          and 'W1. Update the supplier quote page: build running' in c, c)
    check('%s: questions first, then for you, then work; the closed one is left out' % src,
          0 <= c.find('Q1.') < c.find('A1.') < c.find('W1.') and 'Closed question?' not in c, c)
    check('%s: the instruction, the lead line, the findings pointer, and not the old pending questions' % src,
          'Raise open questions before new work' in c and c.startswith('Restored at session start (%s) (Sttark orchestrator):' % src)
          and '-Explore.md' in c and 'Pending with' not in c, c)
    check('%s: each part once' % src, c.count('Q1. Which die') == 1 and c.count('A1. Sign') == 1)
check('a repo with no open items and no findings: nothing to restore', start('startup', repo('quiet')) is None)
WTR = os.path.join(tmp, 'restore-feature')
git('worktree', 'add', '-q', '-b', 'feat-r', WTR, cwd=repo('restore-main', commit=True))
RM = os.path.join(tmp, 'restore-main')
ask('Which colour for the worktree?', cwd=RM)
check('restore in a worktree uses the main repo\'s items', 'Which colour for the worktree?' in context(start('startup', WTR)))
check('restore in a worktree names the main checkout\'s OPEN.md (the same full path claude-open link gives), not the worktree\'s',
      'the file is %s)' % os.path.join(os.path.realpath(RM), 'OPEN.md') in context(start('startup', WTR))
      and os.path.join(os.path.realpath(WTR), 'OPEN.md') not in context(start('startup', WTR)), context(start('startup', WTR)))
check('restore in the main folder names its own OPEN.md', 'the file is %s)' % os.path.join(os.path.realpath(RES), 'OPEN.md') in context(start('startup', RES)))
RS = repo('restore-steps')
todo('Log in to GitHub for the Kit', why='Only you can sign in.', steps=('$ gh auth login', 'Copy the code from the browser.'), cwd=RS)
c = context(start('startup', RS))
check('restore: a todo comes with its why and its steps, so a new session knows what the person has to do',
      'A1. Log in to GitHub for the Kit' in c and 'Why: Only you can sign in.' in c and 'Step 1: $ gh auth login' in c
      and 'Step 2: Copy the code from the browser.' in c and '```' not in c, c)
# the restore names a file only when it is there: the main checkout's OPEN.md may not exist yet when the items were made only from a worktree
RWM = repo('restore-wt-main', commit=True)
RWT = os.path.join(tmp, 'restore-wt-feature')
git('worktree', 'add', '-q', '-b', 'feat-w', RWT, cwd=RWM)
todo('Only from the worktree', cwd=RWT)
c = context(start('startup', RWT))
check('restore: items made only from a worktree (no OPEN.md in the main checkout yet): the restore names the OPEN.md that is there, not the missing main one',
      not os.path.exists(os.path.join(RWM, 'OPEN.md')) and 'the file is %s)' % os.path.join(os.path.realpath(RWT), 'OPEN.md') in c
      and os.path.join(os.path.realpath(RWM), 'OPEN.md') not in c and 'A1. Only from the worktree' in c, c)
oi('link', cwd=RWT)
c = context(start('startup', RWT))
check('...and once claude-open link has made the main OPEN.md, the restore names that one',
      'the file is %s)' % os.path.join(os.path.realpath(RWM), 'OPEN.md') in c, c)
RPL = os.path.join(tmp, 'restore plain')
os.makedirs(RPL)
ask_tool([{'question': 'Which die in a plain folder?', 'options': []}], {'answers': {}}, cwd=RPL, sid='rp1')
c = context(start('startup', RPL))
check('restore: a folder with items in the data but no OPEN.md file names no file, and still gives the items',
      not os.path.exists(os.path.join(RPL, 'OPEN.md')) and 'OPEN.md)' not in c and 'the file is' not in c
      and 'Which die in a plain folder?' in c and 'Raise open questions before new work' in c, c)
check('restore in a folder outside a repo uses the folder\'s items', 'Is a folder with no repo fine?' in context(start('startup', LOOSE)))
BIG = repo('bigrestore')
for i in range(30):
    ask('Big restore question %02d? %s' % (i, 'q' * 150), why='w' * 600, rec='r' * 200, cwd=BIG)
for i in range(10):
    work('Big work %02d' % i, 'running', cwd=BIG)
c = context(start('startup', BIG))
check('the restore stays inside the caps: at most 6,000 characters in all', 0 < len(c) <= 6000, len(c))
check('...the cut says where the rest is, and the first questions come first', 'Big restore question 00?' in c and 'Big restore question 29?' not in c
      and 'claude-open show' in c and 'more open items' in c, c[-300:])
state(orchestrator=False)
check('Orchestrator off: no restore', start('startup', RES) is None)
state(orchestrator=True)

# ---- 13. many calls at once ----
PAR = repo('par')
procs = [subprocess.Popen([sys.executable, OI, 'ask', 'Parallel question %d?' % i, '--why', 'It is a test.', '--rec', 'Yes.'], cwd=PAR, env=ENV,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(12)]
got = [p.communicate()[0].strip() for p in procs]
check('12 asks at the same time: 12 different IDs, Q1 to Q12', sorted(got, key=lambda s: int(s[1:]) if s[1:].isdigit() else 0) == ['Q%d' % i for i in range(1, 13)], got)
check('...12 items in the data, and 12 headings in OPEN.md', len(items('par')) == 12 and md(PAR).count('\n### Q') == 12, (len(items('par')), md(PAR).count('\n### Q')))
procs = [subprocess.Popen([sys.executable, OI] + a, cwd=PAR, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
         for a in ([['todo', 'Todo %d' % i, *TODO_ARGS] for i in range(6)] + [['work', 'Work %d' % i, '--status', 's'] for i in range(6)])]
got = sorted(p.communicate()[0].strip() for p in procs)
check('todo and work at the same time: A1 to A6 and W1 to W6', got == sorted(['A%d' % i for i in range(1, 7)] + ['W%d' % i for i in range(1, 7)]), got)
check('...and the data holds all 24 items with no ID twice', len(data('par').get('items', [])) == 24 and len(items('par')) == 24)
check('the data file is written whole: it is valid JSON, no temp files left', not [f for f in os.listdir(STATES) if '.tmp' in f], os.listdir(STATES))

# ---- 14. bad input, and a data file that cannot be read ----
for raw in ('', 'not json', '[]', '"x"', '5', 'null', '{'):
    r = subprocess.run([sys.executable, DL, '--hook'], input=raw, capture_output=True, text=True, env=ENV)
    check('hook input %r: exit 0, no output' % raw, r.returncode == 0 and not r.stdout.strip(), (r.returncode, r.stdout, r.stderr[-200:]))
for d_ in (dict(hook_event_name='UserPromptSubmit', prompt=5, cwd=BINS), dict(hook_event_name='UserPromptSubmit', prompt='Q1: x', cwd=7),
           dict(hook_event_name='UserPromptSubmit', prompt='Q1: x', cwd='/no/such/folder'), dict(hook_event_name='Stop', last_assistant_message=5, cwd=BINS),
           dict(hook_event_name='Stop', last_assistant_message='Should it?', cwd='/no/such/folder'),
           dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion', tool_input={'questions': ['x', 5, None]}, tool_response=[], cwd=BINS),
           dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion', tool_input={'questions': [{'question': 5, 'options': 'x'}]}, tool_response='y', cwd=BINS),
           dict(hook_event_name='SessionStart', cwd=None, source=5), dict(hook_event_name='SessionStart', cwd='/no/such/folder')):
    r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(d_), capture_output=True, text=True, env=ENV)
    check('odd hook input %s: exit 0' % json.dumps(d_)[:70], r.returncode == 0, (r.returncode, r.stderr[-200:]))
check('every hook run so far exited 0', all(c_ == 0 for c_ in rcs), [c_ for c_ in rcs if c_ != 0])
BADR = repo('badjson')
ask('A good one?', cwd=BADR)
bad_path = dfile('badjson') or os.path.join(STATES, 'badjson.open.json')
open(bad_path, 'w').write('{broken')
rc, out, err = oi('ask', 'Does it overwrite?', '--why', 'It is broken.', '--rec', 'No.', cwd=BADR)
check('a data file that cannot be read: the command exits 1 and says so, and leaves the file as it is',
      rc == 1 and 'cannot be read' in err and open(bad_path).read() == '{broken', (rc, err))
rc, out, err = oi('show', cwd=BADR)
check('show and link say it too (exit 1)', rc == 1 and oi('link', cwd=BADR)[0] == 1, (rc, err))
r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(dict(hook_event_name='UserPromptSubmit', session_id='s1', cwd=BADR, prompt='Q1: x')),
                   capture_output=True, text=True, env=ENV)
check('the hooks exit 0 on it, leave the file as it is, and log an error',
      r.returncode == 0 and open(bad_path).read() == '{broken' and any(' open ' in l and 'error' in l for l in log()), (r.returncode, r.stderr[-200:]))
for e_ in (dict(hook_event_name='Stop', session_id='s1', cwd=BADR, last_assistant_message='Should it?'),
           dict(hook_event_name='SessionStart', session_id='zz', cwd=BADR, source='startup'),
           dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion', session_id='s1', cwd=BADR, tool_input={'questions': [{'question': 'x?'}]}, tool_response={})):
    r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(e_), capture_output=True, text=True, env=ENV)
    check('%s on a data file that cannot be read: exit 0' % e_['hook_event_name'], r.returncode == 0 and open(bad_path).read() == '{broken', (r.returncode, r.stderr[-200:]))
open(bad_path, 'w').write('[1, 2]')
check('a data file that is JSON but not an object is not overwritten either', oi('ask', 'x?', '--why', 'y.', '--rec', 'z.', cwd=BADR)[0] == 1 and open(bad_path).read() == '[1, 2]')

# ---- 15. the closed history is capped, the IDs are not ----
spec = importlib.util.spec_from_file_location('open_items_under_test', OI)
os.environ.update({k: v for k, v in ENV.items() if k.startswith('STTARK_') or k in ('HOME', 'CLAUDE_PID')})
for k_ in [k for k in os.environ if k.startswith('CLAUDE_CODE_') or k.startswith('CLAUDECODE')]:
    os.environ.pop(k_)   # no real session for the items made here
try:
    om = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(om)
    om.KEEP_CLOSED = 5
    PRUNE = repo('prune')
    cwd0 = os.getcwd()
    os.chdir(PRUNE)
    ids = []
    for i in range(9):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            om.cli(['ask', 'Pruned question %d?' % i, '--why', 'Test.', '--rec', 'Yes.'])
        ids.append(buf.getvalue().strip())
        with contextlib.redirect_stdout(io.StringIO()):
            om.cli(['close', ids[-1]])
    os.chdir(cwd0)
    kept = [i for i in items('prune').values() if i.get('closed')]
    check('only the last KEEP_CLOSED closed items are kept in the data', len(kept) == 5 and ids == ['Q%d' % i for i in range(1, 10)], (len(kept), ids))
    check('the counters are kept, so no ID is used again: the next is Q10', ask('After the pruning?', cwd=PRUNE) == 'Q10')
except Exception as e:
    check('the pruning test ran', False, '%s: %s' % (type(e).__name__, e))
finally:
    os.chdir(REPO)

# ---- 16. the session of an item, from the command ----
SES = repo('sessions')
state(sessions={'cse_01Named': {'title': 'Die supplier call', 'transcript': '/x/projects/y/uuid-9999.jsonl'}})
ask('From a Remote Control session?', cwd=SES, env=at('13:05', CLAUDE_CODE_BRIDGE_SESSION_ID='session_01Named'))
ask('From a session known only by its Claude Code id?', cwd=SES, env=at('13:05', CLAUDE_CODE_SESSION_ID='uuid-9999'))
ask('From a session the Kit does not know?', cwd=SES, env=at('13:05', CLAUDE_CODE_SESSION_ID='uuid-0000'))
ask('From no session?', cwd=SES)
s = items('sessions')
check('the command finds its session as claude-wait does: the bridge id gives cse_..., with the name from the state file',
      s.get('Q1', {}).get('session') == 'cse_01Named' and s.get('Q1', {}).get('session_name') == 'Die supplier call', s.get('Q1'))
check('...the Claude Code id is mapped to the same session by its transcript', s.get('Q2', {}).get('session') == 'cse_01Named', s.get('Q2'))
check('...a session the Kit does not know is stored by its id, with no name', s.get('Q3', {}).get('session') == 'uuid-0000' and s.get('Q3', {}).get('session_name') == '', s.get('Q3'))
check('...no session is blank, and its italic line is only the time', s.get('Q4', {}).get('session') == '' and '\n*13:05*\n' in md(SES), s.get('Q4'))

# ---- 17. the install links the command ----
ikit = os.path.join(tmp, 'ikit')
ihome = os.path.join(tmp, 'ihome')
os.makedirs(os.path.join(ihome, '.claude'))
shutil.copytree(HOOKS, os.path.join(ikit, 'hooks'))
IENV = {k: v for k, v in ENV.items() if k not in ('STTARK_KIT_DIR', 'STTARK_KIT_LOG')}
IENV.update(HOME=ihome, STTARK_KIT_LOG=os.path.join(tmp, 'install.log'))
link = os.path.join(ihome, '.local', 'bin', 'claude-open')


def install(*args):
    return subprocess.run([sys.executable, os.path.join(ikit, 'hooks', 'install-hooks.py')] + list(args), capture_output=True, text=True, env=IENV)


install()
check('install-hooks.py links ~/.local/bin/claude-open to open-items.py (also with the Orchestrator switch off)',
      os.path.islink(link) and os.path.realpath(link) == os.path.realpath(os.path.join(ikit, 'hooks', 'open-items.py')), os.path.lexists(link))
r = (subprocess.run([link, '--help'], capture_output=True, text=True, env=IENV) if os.path.exists(link)
     else subprocess.CompletedProcess([link], 127, '', 'the command is not linked'))
check('the linked command runs (it finds its sibling files through the link)', r.returncode == 0 and 'ask' in r.stdout, (r.returncode, r.stderr[-200:]))
install('--remove')
check('--remove takes the link out', not os.path.lexists(link))

# ---- 18. the data is keyed by the repo's common git folder, not by the folder name alone ----
CLA, CLB = repo(os.path.join('clone-a', 'plant2')), repo(os.path.join('clone-b', 'plant2'))
check('two clones with the same folder name do not share items: each counts from Q1',
      (ask('From clone A?', cwd=CLA), ask('From clone B?', cwd=CLB)) == ('Q1', 'Q1'))
check('...each OPEN.md has its own question only', 'From clone A?' in md(CLA) and 'From clone B?' not in md(CLA)
      and 'From clone B?' in md(CLB) and 'From clone A?' not in md(CLB))
check('...two data files for the name, and the title is the folder name in both', len(dfiles('plant2')) == 2
      and md(CLA).startswith('# Open items: plant2') and md(CLB).startswith('# Open items: plant2'), os.listdir(STATES))
check('...show gives each clone its own items', 'From clone A?' in oi('show', cwd=CLA)[1] and 'From clone B?' not in oi('show', cwd=CLA)[1])
SEPD, SEP = os.path.join(tmp, 'gitdirs', 'sepmain.git'), os.path.join(tmp, 'sepmain')
os.makedirs(SEP)
os.makedirs(os.path.dirname(SEPD))
git('init', '-q', '--separate-git-dir', SEPD, SEP, cwd=tmp)
git('commit', '--allow-empty', '-q', '-m', 'x', cwd=SEP)
SEPWT = os.path.join(tmp, 'sepmain-feature')
git('worktree', 'add', '-q', '-b', 'sepfeat', SEPWT, cwd=SEP)
got = (ask('From the main folder?', cwd=SEP), ask('From its worktree?', cwd=SEPWT))
check('a repo with a separate git folder and its worktree share the data: Q1, then Q2', got == ('Q1', 'Q2'), got)
check('...one data file, none named for the worktree', len(dfiles('sepmain')) == 1 and not dfiles('sepmain-feature'), os.listdir(STATES))
check('...both OPEN.md files list both questions', md(SEP) == md(SEPWT) and 'From its worktree?' in md(SEP) and 'From the main folder?' in md(SEPWT))
ex_sep = os.path.join(SEPD, 'info', 'exclude')
check('...and the exclude line is in the separate git folder, once',
      os.path.exists(ex_sep) and open(ex_sep).read().splitlines().count('/OPEN.md') == 1, os.path.exists(ex_sep))
rc, out, err = oi('link', cwd=SEPWT)
check('a repo with a separate git folder (foo.git, no main folder to find from it): the link is the OPEN.md of the folder it is called from',
      rc == 0 and '](%s)' % lk(SEPWT) in out, (rc, out, err))

# ---- 19. a file of the first version (<name>.open.json) is used once, under its new name ----
OLDQ = {'id': 'Q7', 'kind': 'ask', 'text': 'Old question?', 'why': 'Made before the key.', 'rec': 'Keep it.', 'status': '', 'session': '',
        'session_name': '', 'added': '2026-12-01 09:00:00', 'closed': '', 'closed_by': '', 'answer': ''}


def legacy_file(name, text):
    p = os.path.join(STATES, name + '.open.json')
    json.dump({'version': 1, 'repo': name, 'counters': {'Q': 7}, 'tops': [], 'urls': {}, 'updated': '2026-12-01 09:00:00',
               'items': [dict(OLDQ, text=text)]}, open(p, 'w'))
    return p


MIG = repo('migrating')
lp = legacy_file('migrating', 'Old question?')
rc, out, err = oi('show', cwd=MIG)
check('an open items file of the first version is used for the repo: show lists its question', rc == 0 and 'Q7. Old question?' in out, (rc, out, err))
check('...it moved to the new name: the old name is gone, the new file holds the item', not os.path.exists(lp) and 'Old question?' in json.dumps(data('migrating')),
      os.listdir(STATES))
check('...the counter goes on: the next ask is Q8', ask('Next one?', cwd=MIG) == 'Q8')
OTHERMIG = repo(os.path.join('elsewhere', 'migrating'))
check('...and it moves once: another clone with the same name starts at Q1 and does not see it',
      ask('Another clone?', cwd=OTHERMIG) == 'Q1' and 'Old question?' not in md(OTHERMIG), md(OTHERMIG)[:200])
MIG2 = repo('migrating2')
lp2 = legacy_file('migrating2', 'Old restore question?')
c = context(start('startup', MIG2))
check('the restore at a start finds a file of the first version too', 'Old restore question?' in c and not os.path.exists(lp2), (c, os.listdir(STATES)))
MIG3 = repo('migrating3')
lp3 = legacy_file('migrating3', 'Old answer question?')
out = prompt('Q7: the answer', cwd=MIG3, env=T)
check('an answer in the chat finds it too', items('migrating3').get('Q7', {}).get('answer') == 'the answer' and not os.path.exists(lp3), (out, os.listdir(STATES)))
MIG4 = repo('migrating4')
lp4 = legacy_file('migrating4', 'Old stop question?')
out = stop('Q7: Old stop question?\n\n[Open items: 1 question](OPEN.md)', cwd=MIG4)
check('the Stop hook finds it too: a reply that names its open question is not blocked', out is None and not os.path.exists(lp4), (out, os.listdir(STATES)))
MIG5 = repo('migrating5')
ask('Keep this one?', cwd=MIG5)
lp5 = legacy_file('migrating5', 'Old question that must not replace it?')
rc, out, err = oi('show', cwd=MIG5)
check('a repo that has its own file keeps it: a file of the first version is not moved over it',
      rc == 0 and 'Q1. Keep this one?' in out and 'Old question that must not replace it?' not in out and os.path.exists(lp5), (rc, out, os.listdir(STATES)))
# The top folders in a file of the first version are the folders of every repo that had the name. The repo that moves the
# file keeps only its own (and its worktrees'), so two clones with one name stop writing each other's OPEN.md.
KX = repo(os.path.join('x', 'kit'), commit=True)
KY = repo(os.path.join('y', 'kit'))
KXW = os.path.join(tmp, 'x-kit-feature')
git('worktree', 'add', '-q', '-b', 'kitfeat', KXW, cwd=KX)
rp = os.path.realpath
json.dump({'version': 1, 'repo': 'kit', 'counters': {'Q': 7}, 'updated': '2026-12-01 09:00:00', 'urls': {},
           'tops': [rp(KX), rp(KXW), rp(KY), os.path.join(tmp, 'gone', 'kit')], 'items': [dict(OLDQ, text='Question of the first version?')]},
          open(os.path.join(STATES, 'kit.open.json'), 'w'))
Y_MD = '# Open items: kit\n\nThis file belongs to the clone in y.\n'
open(os.path.join(KY, 'OPEN.md'), 'w').write(Y_MD)
rc, out, err = oi('ask', 'First after the move, in x?', '--why', 'It is a clone.', '--rec', 'Yes.', cwd=KX)
kit_files = dfiles('kit')
kit_tops = [rp(t) for t in data('kit').get('tops', [])]
check('two clones with one name: the moved file keeps only the top folders of the clone that moved it, and of its worktree',
      rc == 0 and out == 'Q8' and len(kit_files) == 1 and kit_tops == [rp(KX), rp(KXW)], (rc, out, err, kit_tops))
check('...so the other clone\'s OPEN.md is not overwritten', md(KY) == Y_MD, md(KY))
check('...and the clone and its worktree both get the questions', 'Question of the first version?' in md(KX) and md(KX) == md(KXW)
      and 'First after the move, in x?' in md(KXW))
rc, out, err = oi('ask', 'First in y?', '--why', 'It is the other clone.', '--rec', 'Yes.', cwd=KY)
check('...the other clone starts its own file: Q1, its OPEN.md lists only its own question, and x is not touched',
      (rc, out) == (0, 'Q1') and len(dfiles('kit')) == 2 and 'First in y?' in md(KY) and 'Question of the first version?' not in md(KY)
      and 'First in y?' not in md(KX), (rc, out, err, md(KY)[:200]))

# ---- 20. the repo is found without git: a slow or failing git never changes the key ----
# A `git` early on PATH notes each call in CALLS, runs a line of shell (a sleep, or a failure) and then the real git.
REAL_GIT = shutil.which('git')
FAKE = os.path.join(tmp, 'fakebin')
CALLS = os.path.join(tmp, 'fake-git-calls.txt')
os.makedirs(FAKE)


def fake_git(line):
    with open(os.path.join(FAKE, 'git'), 'w') as f:
        f.write('#!/bin/sh\necho "$*" >> "%s"\n%s\n' % (CALLS, line))
    os.chmod(os.path.join(FAKE, 'git'), 0o755)


def fake_calls():
    try:
        return open(CALLS).read().splitlines()
    except OSError:
        return []


SLOWENV = dict(ENV, PATH=FAKE + os.pathsep + os.environ.get('PATH', '/usr/bin:/bin'))
fake_git('sleep 7\nexec "%s" "$@"' % REAL_GIT)
SLOWR = repo('slowrepo', commit=True)
SUBD = os.path.join(SLOWR, 'sub', 'deep')
os.makedirs(SUBD)
check('slow git, setup: the first question is made with the normal git', ask('Before the slow git?', cwd=SLOWR) == 'Q1')
slow_keys = dfiles('slowrepo')
rc, out, err = oi('ask', 'From the top, with a slow git?', '--why', 'Git needs 7 seconds.', '--rec', 'Wait.', cwd=SLOWR, env=SLOWENV)
check('a slow git, from the top folder: the same data file and the next ID (Q2)', (rc, out) == (0, 'Q2') and dfiles('slowrepo') == slow_keys,
      (rc, out, err, os.listdir(STATES)))
rc, out, err = oi('ask', 'From a subfolder, with a slow git?', '--why', 'Git needs 7 seconds.', '--rec', 'Wait.', cwd=SUBD, env=SLOWENV)
check('a slow git, from a subfolder: the same data file (Q3), and OPEN.md only at the top',
      (rc, out) == (0, 'Q3') and dfiles('slowrepo') == slow_keys and 'From a subfolder, with a slow git?' in md(SLOWR)
      and not os.path.exists(os.path.join(SLOWR, 'sub', 'OPEN.md')) and not os.path.exists(os.path.join(SUBD, 'OPEN.md')), (rc, out, err, os.listdir(STATES)))
check('...and git lists no OPEN.md as a new file', git('status', '--porcelain', cwd=SLOWR).strip() == '', git('status', '--porcelain', cwd=SLOWR))
rc, out, err = oi('link', cwd=SUBD, env=SLOWENV)
check('a slow git: link from a subfolder counts every item and gives the full path of OPEN.md at the top',
      rc == 0 and out.startswith('[Open items: 3 questions](%s)' % lk(SLOWR)), (rc, out, err))
rc, out, err = oi('show', cwd=SUBD, env=SLOWENV)
check('a slow git: show lists the same questions', rc == 0 and 'Q1. Before the slow git?' in out and 'Q3. From a subfolder, with a slow git?' in out, (rc, out))
out = prompt('Q1: answered while git is slow', cwd=SLOWR, env=SLOWENV)
check('a slow git: an answer in the chat closes the item in the same data, and is not dropped',
      items('slowrepo').get('Q1', {}).get('answer') == 'answered while git is slow' and dfiles('slowrepo') == slow_keys
      and context(out).startswith('The person answered Q1: answered while git is slow.'), (out, os.listdir(STATES)))
out = prompt('Q2: answered from a subfolder', cwd=SUBD, env=SLOWENV)
check('...also from a subfolder', items('slowrepo').get('Q2', {}).get('answer') == 'answered from a subfolder' and dfiles('slowrepo') == slow_keys, out)
out = stop('Q3 is still open. Which do you want?\n\n[Open items: 1 question](OPEN.md)', cwd=SUBD, env=SLOWENV)
check('a slow git: the Stop hook finds the repo\'s open question, so a reply that names it is not blocked', out is None, out)
QSLOW = {'question': 'Asked with the tool, while git is slow?', 'options': [{'label': 'Yes (Recommended)'}, {'label': 'No'}]}
ask_tool([QSLOW], {'answers': {}}, cwd=SUBD, env=SLOWENV, sid='slow1')
check('a slow git: AskUserQuestion from a subfolder goes into the same data, and OPEN.md only at the top',
      QSLOW['question'] in json.dumps(data('slowrepo')) and dfiles('slowrepo') == slow_keys and QSLOW['question'] in md(SLOWR)
      and not os.path.exists(os.path.join(SUBD, 'OPEN.md')), (os.listdir(STATES), os.listdir(SUBD)))
rc1, out1, _ = oi('ask', 'Separate git folder, slow git?', '--why', 'Git needs 7 seconds.', '--rec', 'Wait.', cwd=SEP, env=SLOWENV)
rc2, out2, _ = oi('ask', 'Its worktree, slow git?', '--why', 'Git needs 7 seconds.', '--rec', 'Wait.', cwd=SEPWT, env=SLOWENV)
check('a slow git: a repo with a separate git folder and its worktree still share one key (Q3, Q4)',
      (rc1, out1, rc2, out2) == (0, 'Q3', 0, 'Q4') and len(dfiles('sepmain')) == 1 and not dfiles('sepmain-feature'), (out1, out2, os.listdir(STATES)))
EQ = repo('eqrepo', commit=True)
EQW = os.path.join(tmp, 'eqrepo-feature')
git('worktree', 'add', '-q', '-b', 'eqfeat', EQW, cwd=EQ)
rc1, out1, _ = oi('ask', 'Normal repo, slow git?', '--why', 'Git needs 7 seconds.', '--rec', 'Wait.', cwd=EQ, env=SLOWENV)
rc2, out2, _ = oi('ask', 'Its worktree, slow git?', '--why', 'Git needs 7 seconds.', '--rec', 'Wait.', cwd=EQW, env=SLOWENV)
check('a slow git: a normal repo and its worktree share one key (Q1, Q2)', (rc1, out1, rc2, out2) == (0, 'Q1', 0, 'Q2') and len(dfiles('eqrepo')) == 1
      and not dfiles('eqrepo-feature'), (out1, out2, os.listdir(STATES)))
# (daylog.py asks git itself, `rev-parse --show-toplevel`, to name the day log; claude-open asks for the common git folder too)
check('claude-open never asked git: the repo was found by looking up from the folder for .git',
      [c for c in fake_calls() if c.endswith('rev-parse --show-toplevel --git-common-dir')] == [], fake_calls())

# the way up finds the same top folder and common git folder as git does
spec = importlib.util.spec_from_file_location('open_items_under_test', OI)
oim = importlib.util.module_from_spec(spec)
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG)   # the module reads them when it loads: the copies, never the real ones
try:
    spec.loader.exec_module(oim)
finally:
    os.environ.pop('STTARK_KIT_DIR', None)
    os.environ.pop('STTARK_KIT_LOG', None)
NEST = os.path.join(EQ, 'inner')
os.makedirs(NEST)
git('init', '-q', cwd=NEST)
LINKED = os.path.join(tmp, 'eqrepo-link')
os.symlink(EQ, LINKED)
for label, p in (('the top folder', EQ), ('a subfolder', SUBD), ('a worktree', EQW), ('a repo with a separate git folder', SEP),
                 ('its worktree', SEPWT), ('a repo inside a repo', NEST), ('a path through a symbolic link', LINKED)):
    says = git('rev-parse', '--show-toplevel', '--git-common-dir', cwd=p).split('\n')
    want = (os.path.realpath(says[0]), os.path.realpath(os.path.join(p, says[1])))
    try:
        loc = oim.locate(p)
        got = (loc.top, loc.common)
    except Exception as e:
        got = ('%s: %s' % (type(e).__name__, e), '')
    check('the folder above with a .git gives the same top and common git folder as git: %s' % label, got == want, (got, want))
PLAIN = os.path.join(tmp, 'a plain folder')
os.makedirs(PLAIN)
loc = oim.locate(PLAIN)
check('a folder with no .git above it, where git says it is not a repo: a plain folder (no common git folder)',
      (loc.top, loc.common, loc.name) == (os.path.realpath(PLAIN), '', 'a plain folder'), (loc.top, loc.common, loc.name))

# git that is slow, missing or broken where no .git is found: nothing is written
PSLOW = os.path.join(tmp, 'plain slow')
os.makedirs(PSLOW)
TIMEENV = dict(SLOWENV, STTARK_OPEN_GIT_TIMEOUT='1')
fake_git('sleep 3\nexec "%s" "$@"' % REAL_GIT)
files_before = sorted(os.listdir(STATES))
n_calls = len(fake_calls())
rc, out, err = oi('ask', 'Plain and slow?', '--why', 'Git needs 3 seconds.', '--rec', 'Wait.', cwd=PSLOW, env=TIMEENV)
check('git does not answer in time where no .git is above: the command exits 1 with a clear message and writes nothing',
      rc == 1 and out == '' and 'git did not answer' in err and 'Nothing was changed' in err and sorted(os.listdir(STATES)) == files_before
      and not os.path.exists(os.path.join(PSLOW, 'OPEN.md')), (rc, out, err, sorted(os.listdir(STATES)) == files_before))
check('...git was asked once, as the fallback', len(fake_calls()) == n_calls + 1, fake_calls()[n_calls:])
for cmd_ in (('show',), ('link',), ('todo', 'A plain and slow action', *TODO_ARGS)):
    rc, out, err = oi(*cmd_, cwd=PSLOW, env=TIMEENV)
    check('...also for %s' % cmd_[0], rc == 1 and 'git did not answer' in err and sorted(os.listdir(STATES)) == files_before
          and not os.path.exists(os.path.join(PSLOW, 'OPEN.md')), (rc, out, err))
n_rcs, n_log = len(rcs), len(log())
out = prompt('Q1: nobody can close this', cwd=PSLOW, env=TIMEENV)
check('a hook where git does not answer: exit 0, nothing on the screen, nothing written, and a line in the log',
      out is None and rcs[n_rcs:] == [0] and sorted(os.listdir(STATES)) == files_before
      and any('open error prompt' in l and 'git did not answer' in l for l in log()[n_log:]), (out, rcs[n_rcs:], log()[n_log:]))
ask_tool([{'question': 'Asked where git is slow?', 'options': []}], {'answers': {}}, cwd=PSLOW, env=TIMEENV, sid='slow2')
check('...also AskUserQuestion: the question is not written to a second data file, and there is no OPEN.md',
      sorted(os.listdir(STATES)) == files_before and not os.path.exists(os.path.join(PSLOW, 'OPEN.md')), (sorted(os.listdir(STATES)) == files_before, os.listdir(PSLOW)))
out = stop('Is this fine?', cwd=PSLOW, env=TIMEENV)
check('...and the Stop hook does not block on a repo it cannot find', out is None and set(rcs[n_rcs:]) == {0}, (out, rcs[n_rcs:]))
fake_git('echo "fatal: detected dubious ownership in repository at \'%s\'" >&2\nexit 128' % PSLOW)
rc, out, err = oi('todo', 'Plain and failing', *TODO_ARGS, cwd=PSLOW, env=SLOWENV)
check('git fails in another way where no .git is above: the command exits 1, says what git said, and writes nothing',
      rc == 1 and 'dubious ownership' in err and sorted(os.listdir(STATES)) == files_before and not os.path.exists(os.path.join(PSLOW, 'OPEN.md')), (rc, out, err))
os.makedirs(os.path.join(tmp, 'emptybin'))
rc, out, err = oi('todo', 'Plain and no git', *TODO_ARGS, cwd=PSLOW, env=dict(ENV, PATH=os.path.join(tmp, 'emptybin')))
check('git cannot run at all where no .git is above: the command exits 1 and writes nothing',
      rc == 1 and 'git' in err and sorted(os.listdir(STATES)) == files_before and not os.path.exists(os.path.join(PSLOW, 'OPEN.md')), (rc, out, err))
os.remove(os.path.join(FAKE, 'git'))
rc, out, err = oi('todo', 'Plain and fine', *TODO_ARGS, cwd=PSLOW)
check('with the normal git again, the same folder is a plain folder: OPEN.md is made there',
      rc == 0 and out == 'A1' and 'Plain and fine' in md(PSLOW) and len(dfiles('plain slow')) == 1, (rc, out, err))

# ---- 21. Made for you: files, pages and artifacts the session made (claude-open file, F items) ----
MF = repo('madefor')
os.makedirs(os.path.join(tmp, 'outside'))
mfdir = os.path.realpath(os.path.join(tmp, 'outside'))   # not in any repo; the real path, as the entries hold it
quote = os.path.join(mfdir, 'quote-summary.md')
open(quote, 'w').write('# Quote summary\n')
rc, out, err = oi('file', quote, 'The three supplier quotes for the die set', cwd=MF)
check('file prints the ID F1 and exits 0', (rc, out) == (0, 'F1'), (rc, out, err))
text = md(MF)
check('OPEN.md has a Made for you section (1) after the Closed section',
      '## Made for you (1)' in text and text.index('## Made for you') > text.index('## Closed'), text)
check('the entry is the ID, a Markdown link with the full path, the one line and the date',
      '- **F1.** [quote-summary.md](%s): The three supplier quotes for the die set (2026-12-02)' % urllib.parse.quote(quote, safe='/.') in text, text)
rc, out, err = oi('file', quote, 'Quote summary, with the lead times', cwd=MF, env=at('15:00'))
f_items = [i for i in data('madefor')['items'] if i.get('kind') == 'file']
check('the same path twice updates the entry: same ID, one entry, the new line',
      (rc, out) == (0, 'F1') and len(f_items) == 1 and f_items[0]['text'] == 'Quote summary, with the lead times'
      and md(MF).count('- **F1.**') == 1 and 'with the lead times' in md(MF), (rc, out, err, f_items))
page = 'https://artifacts.sttark.com/a/press-3-checklist'
rc, out, err = oi('file', page, 'The press 3 checklist page', cwd=MF)
check('an address gets the next ID, and the link target is the address',
      (rc, out) == (0, 'F2') and '- **F2.** [artifacts.sttark.com/a/press-3-checklist](%s): The press 3 checklist page (2026-12-02)' % page in md(MF), (rc, out, err, md(MF)))
check('the same address twice is no second entry', oi('file', page, 'The press 3 checklist', cwd=MF)[1] == 'F2'
      and sum(1 for i in data('madefor')['items'] if i.get('kind') == 'file') == 2)
rc, out, err = oi('file', os.path.join(mfdir, 'nothing-here.md'), 'A file that is not there', cwd=MF)
check('a path that is not a file: exit 1, says so, no entry', rc == 1 and 'no such file' in err
      and sum(1 for i in data('madefor')['items'] if i.get('kind') == 'file') == 2, (rc, out, err))
rc, out, err = oi('file', quote, '', cwd=MF)
check('no one line: exit 1', rc == 1 and 'needed' in err, (rc, out, err))
rc, out, err = oi('file', quote, cwd=MF)
check('no description at all: exit 1', rc == 1, (rc, out, err))
check('F items are not open questions or work: the link line counts them nowhere, show lists them apart',
      '[Open items: none](' in oi('link', cwd=MF)[1] and 'Made for you (2):' in oi('show', cwd=MF)[1]
      and 'F1.' in oi('show', cwd=MF)[1], oi('link', cwd=MF))
check('edit refuses an F item and names claude-open file',
      oi('edit', 'F1', '--text', 'x', cwd=MF)[0] == 1 and 'claude-open file' in oi('edit', 'F1', '--text', 'x', cwd=MF)[2])
rc, out, err = oi('close', 'F2', cwd=MF)
check('close F2 removes the entry; it is not in Closed', rc == 0 and 'F2' not in md(MF) and '## Made for you (1)' in md(MF)
      and 'F2' not in json.dumps([i for i in data('madefor')['items'] if i.get('closed')]), (rc, out, err, md(MF)))
check('a second close of F2: no item F2 (exit 1)', oi('close', 'F2', cwd=MF)[0] == 1)
check('the ID is not used again: the next file is F3', oi('file', page, 'The press 3 checklist page again', cwd=MF)[1] == 'F3')
check('reopen of an F item is refused', oi('reopen', 'F3', cwd=MF)[0] == 1)
rc, out, err = oi('file', 'https://artifacts.sttark.com/a/a(b) c', 'A page with brackets in its address', cwd=MF)
check('an address with a space or brackets still makes a link that works in Markdown',
      rc == 0 and '(https://artifacts.sttark.com/a/a%28b%29%20c)' in md(MF), (rc, out, err, md(MF)))
# 14 days and 20 entries
MD14 = repo('mfage')
old = os.path.join(mfdir, 'old.md')
open(old, 'w').write('x')
oi('file', old, 'Made 15 days ago', cwd=MD14, env=dict(ENV, STTARK_OPEN_NOW='2026-11-17 10:00:00'))
oi('file', quote, 'Made 14 days ago', cwd=MD14, env=dict(ENV, STTARK_OPEN_NOW='2026-11-18 10:00:00'))
oi('file', page, 'Made today', cwd=MD14)
check('an entry older than 14 days is dropped when OPEN.md is written, one of 14 days stays',
      'Made 15 days ago' not in md(MD14) and 'Made 14 days ago' in md(MD14) and 'Made today' in md(MD14), md(MD14))
MD20 = repo('mf20')
for n in range(23):
    oi('file', 'https://artifacts.sttark.com/a/page-%02d' % n, 'Page number %02d' % n, cwd=MD20, env=at('%02d:%02d' % (8 + n // 60, n % 60)))
fs = [i for i in data('mf20')['items'] if i.get('kind') == 'file']
check('at most 20 entries: the 3 oldest are dropped', len(fs) == 20 and 'Page number 00' not in md(MD20) and 'Page number 02' not in md(MD20)
      and 'Page number 03' in md(MD20) and '## Made for you (20)' in md(MD20), [i['id'] for i in fs])
check('the newest entry is first in the section',
      md(MD20).index('Page number 22') < md(MD20).index('Page number 21') < md(MD20).index('Page number 03'))
EMPTY = repo('mfempty')
oi('work', 'Something', '--status', 'running', cwd=EMPTY)
check('a repo with no file entries: the section says None.', '## Made for you (0)\n\nNone.' in md(EMPTY), md(EMPTY))

# the hook: PostToolUse on SendUserFile, the artifact tools, claude-link in Bash and Write
HK = repo('hookrepo')
os.makedirs(os.path.join(HK, 'docs'))


def post(tool, tool_input, response='', cwd=None, env=None, event='PostToolUse', **more):
    return hook(dict(hook_event_name=event, tool_name=tool, session_id='mf1', cwd=cwd or HK, tool_input=tool_input,
                     tool_response=response, **more), env)


def made(name='hookrepo'):
    return [i for i in data(name).get('items', []) if i.get('kind') == 'file']


chart = os.path.join(mfdir, 'chart.png')
sheet = os.path.join(mfdir, 'sheet.pdf')
for f in (chart, sheet):
    open(f, 'w').write('x')
n_rc = len(rcs)
out = post('SendUserFile', {'files': [chart, sheet], 'caption': 'Press 3 downtime chart', 'status': 'normal'}, 'sent')
check('SendUserFile: each file is an F entry with the caption, no output', out is None and rcs[n_rc:] == [0]
      and [(i['target'], i['text']) for i in made()] == [(chart, 'Press 3 downtime chart'), (sheet, 'Press 3 downtime chart')], made())
check('...and OPEN.md lists them in the repo', 'chart.png' in md(HK) and 'sheet.pdf' in md(HK))
# OPEN.md sent as a file card (the phone opens the link only for a file it has) is not a thing made for the person
open(os.path.join(mfdir, 'OPEN.md'), 'w').write('# Open items: x\n')
n_made = len(made())
post('SendUserFile', {'files': [os.path.join(mfdir, 'OPEN.md')], 'caption': 'Open items'}, 'sent')
check('SendUserFile of an OPEN.md adds no entry in Made for you', len(made()) == n_made and not any('OPEN.md' in i['target'] for i in made()), made())
post('SendUserFile', {'files': [chart], 'caption': 'Press 3 downtime chart, week 49'}, 'sent')
check('SendUserFile with the same file again updates the entry', len(made()) == 2
      and any(i['text'] == 'Press 3 downtime chart, week 49' for i in made()), made())
post('SendUserFile', {'files': [os.path.join(mfdir, 'gone.png')]}, 'sent')
check('a file that is not there is no entry', len(made()) == 2, made())
post('SendUserFile', {'files': [chart]}, 'sent', event='PostToolUseFailure')
check('a failed tool call (PostToolUseFailure) adds nothing', len(made()) == 2)
post('mcp__claude-artifacts__publish_files', {'title': 'Press 3 checklist', 'files': [{'path': 'index.html'}]},
     {'content': [{'type': 'text', 'text': 'Published. View it at https://artifacts.sttark.com/a/hk-checklist (private).'}]})
check('publish_files: the URL from the result, the title as the line',
      any(i['target'] == 'https://artifacts.sttark.com/a/hk-checklist' and i['text'] == 'Press 3 checklist' for i in made()), made())
post('mcp__claude-artifacts__publish_version', {'artifact_id': 'x'}, {'url': 'https://artifacts.sttark.com/a/hk-checklist', 'version': 2})
check('publish_version for the same URL: no second entry', sum(1 for i in made() if 'hk-checklist' in i['target']) == 1, made())
post('mcp__claude-artifacts__publish_files', {'title': 'No link'}, {'ok': True})
check('a publish result with no URL: no entry', len(made()) == 3, made())
post('mcp__claude-artifacts__read_artifact', {'id': 'x'}, 'https://artifacts.sttark.com/a/other')
check('other claude-artifacts tools (read_artifact) add nothing', len(made()) == 3)
note = os.path.join(mfdir, 'notes.md')
open(note, 'w').write('# Notes\n')
post('Bash', {'command': 'claude-link %s' % note}, {'stdout': 'http://10.0.0.5:8732/Ab12Cd/notes.md\n'})
fl = [i for i in made() if i['target'].startswith('http://10.0.0.5')]
check('Bash claude-link <path>: an entry with the printed link, and the path kept', len(fl) == 1 and fl[0].get('path') == note
      and 'notes.md' in md(HK) and note in md(HK), made())
post('Bash', {'command': 'cd /x && claude-link "%s"' % note}, 'http://10.0.0.5:8732/Zz99Zz/notes.md')
check('claude-link in a longer command and with a plain string result: the same file, still one entry',
      len([i for i in made() if i.get('path') == note]) == 1 and len(made()) == 4, made())
post('Bash', {'command': 'ls -l %s' % note}, 'x')
post('Bash', {'command': 'echo claude-link'}, 'x')
check('other Bash commands add nothing', len(made()) == 4)
w_md = os.path.join(mfdir, 'plan.md')
open(w_md, 'w').write('# Press 3 service plan\n\nText.\n')
post('Write', {'file_path': w_md, 'content': '# Press 3 service plan'}, 'created')
wi = [i for i in made() if i['target'] == w_md]
check('Write of a .md outside a repo: an entry, the first heading as the line', len(wi) == 1 and wi[0]['text'] == 'Press 3 service plan', made())
scratch = os.path.join(tmp, 'claude-501', 'tmp', 's', 'scratchpad')
os.makedirs(scratch)
scratch = os.path.realpath(scratch)
for name_ in ('report.html', 'data.csv', 'pic.svg', 'pic.png', 'doc.pdf', 'book.xlsx'):
    open(os.path.join(scratch, name_), 'w').write('<title>x</title>')
    post('Write', {'file_path': os.path.join(scratch, name_)}, 'created')
check('Write of .html, .csv, .svg, .png, .pdf and .xlsx in a scratchpad (a tmp folder above it) counts',
      all(any(i['target'] == os.path.join(scratch, n_) for i in made()) for n_ in ('report.html', 'data.csv', 'pic.svg', 'pic.png', 'doc.pdf', 'book.xlsx')), made())
before = len(made())
skipped = [os.path.join(mfdir, rel) for rel in ('x.py', 'x.txt', 'x.swift', 'x.json')]
skipped += [os.path.join(HK, 'docs', 'readme.md'), os.path.join(HK, 'OPEN.md'),
            os.path.join(mfdir, 'tests', 'case.md'), os.path.join(mfdir, 'tmp', 'case.md'), os.path.join(mfdir, 'node_modules', 'p', 'r.md'),
            os.path.join(mfdir, '.git', 'x.md'), os.path.join(KIT, 'orchestrator', 'note.md'),
            os.path.join(HOME, '.claude', 'plans', 'plan.md')]
for f in skipped:
    os.makedirs(os.path.dirname(f), exist_ok=True)
    if not f.endswith('OPEN.md'):
        open(f, 'w').write('# x\n')
    post('Write', {'file_path': f}, 'created')
check('Write of other types, a file in the repo, a tests or tmp folder, node_modules, .git, OPEN.md, the Kit folder or ~/.claude adds nothing',
      len(made()) == before, [i['target'] for i in made()][before:])
post('Write', {'file_path': os.path.join(mfdir, 'not-written.md')}, 'created')
post('Write', {'file_path': 5}, 'created')
post('Write', 'junk', 'created')
post('SendUserFile', {'files': 'x'}, 'sent')
post('SendUserFile', {'files': [5, None, {'a': 1}]}, 'sent')
post('Bash', {'command': 5}, {'stdout': 5})
post('mcp__claude-artifacts__publish_files', 'junk', 5)
check('bad input: exit 0, no entry', set(rcs[n_rc:]) == {0} and len(made()) == before, (set(rcs[n_rc:]), len(made()), before))
# validator round: a Write in a repo, a Write by a subagent, and the smaller points
HKR = os.path.realpath(HK)
for rel, body in (('docs/guide.md', '# Guide\n'), ('README.md', '# Readme\n'), ('CHANGELOG.md', '# Log\n')):
    open(os.path.join(HK, rel), 'w').write(body)
git('add', '-A', cwd=HK)
git('commit', '-q', '-m', 'docs', cwd=HK)
n0 = len(made())
rep_md = os.path.join(HK, 'docs', 'press-report.md')
open(rep_md, 'w').write('# Press 3 report\n\nText.\n')
post('Write', {'file_path': rep_md}, {'type': 'create', 'filePath': rep_md}, agent_id='ag1')
check('P2b: a Write by a subagent (agent_id) adds nothing, also in a repo', len(made()) == n0, made())
post('Write', {'file_path': rep_md}, {'type': 'create', 'filePath': rep_md})
check('P2a: a new docs/press-report.md that the main session writes in its repo counts, with its heading as the line',
      len(made()) == n0 + 1 and any(i['target'] == os.path.join(HKR, 'docs', 'press-report.md') and i['text'] == 'Press 3 report' for i in made()), made())
post('Write', {'file_path': rep_md}, {'type': 'update', 'filePath': rep_md})
check('P2a: a second Write of the same untracked file (not tracked by git) updates the entry', len(made()) == n0 + 1, made())
for f in ('docs/guide.md', 'README.md', 'CHANGELOG.md'):
    post('Write', {'file_path': os.path.join(HK, f)}, {'type': 'update', 'filePath': os.path.join(HK, f)})
check('P2a: an edit of a tracked file (docs/guide.md, README.md, CHANGELOG.md) adds nothing', len(made()) == n0 + 1, made())
post('Write', {'file_path': os.path.join(HK, 'docs', 'guide.md')}, 'written')
check('P2a: a tracked file with no create in the result adds nothing either', len(made()) == n0 + 1, made())
os.makedirs(os.path.join(HK, 'whats-new'), exist_ok=True)
for rel in ('README.md.new', 'whats-new/note.md', 'tests/t.md', 'test/t.md', 'fixtures/t.md', 'spec/t.md', '__snapshots__/t.md', '.github/t.md',
            'node_modules/p/t.md', '.claude/t.md', 'AGENTS.md', 'CLAUDE.md', 'NEXT.md', 'README-extra.md', 'CHANGELOG-2026.md', 'src/x.py',
            'docs/data.json', 'docs/notes.txt'):
    f = os.path.join(HK, rel)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    open(f, 'w').write('# x\n')
    post('Write', {'file_path': f}, {'type': 'create', 'filePath': f})
check('P2a: a new file in a repo does not count when it is README*, CHANGELOG*, AGENTS.md, CLAUDE.md, NEXT.md, OPEN.md, in whats-new/, tests/, '
      'test/, fixtures/, spec/, __snapshots__/, .github/, node_modules/ or .claude/, or not a document type',
      len(made()) == n0 + 1, [i['target'] for i in made()][n0 + 1:])
for ext in ('docx', 'pptx'):
    f = os.path.join(mfdir, 'deck.' + ext)
    open(f, 'w').write('x')
    post('Write', {'file_path': f}, {'type': 'create'})
open(os.path.join(mfdir, 'OPEN.md'), 'w').write('# x\n')
n1 = len(made())
post('Write', {'file_path': os.path.join(mfdir, 'OPEN.md')}, {'type': 'create'})
check('a Write of a file named OPEN.md adds nothing', len(made()) == n1)
check('P3: .docx and .pptx count (outside a repo)', all(any(i['target'] == os.path.join(mfdir, 'deck.' + e) for i in made()) for e in ('docx', 'pptx')), made())
f = os.path.join(mfdir, 'fixtures', 'case.md')
os.makedirs(os.path.dirname(f))
open(f, 'w').write('# x\n')
n1 = len(made())
post('Write', {'file_path': f}, {'type': 'create'})
check('P3: a fixtures folder is skipped outside a repo too', len(made()) == n1, made())
note2 = os.path.join(mfdir, 'notes2.md')
open(note2, 'w').write('# Notes two\n')
post('Bash', {'command': 'claude-link %s "%s"' % (note, note2)}, {'stdout': 'http://10.0.0.5:8732/A1/notes.md\nhttp://10.0.0.5:8732/B2/notes2.md\n'})
check('P3: claude-link with two paths adds each path with its own link',
      any(i.get('path') == note2 and i['target'].endswith('/B2/notes2.md') for i in made())
      and any(i.get('path') == note and i['target'].endswith('/A1/notes.md') for i in made()), made())
n1 = len(made())
link_dir = os.path.join(tmp, 'linkdir')
os.symlink(mfdir, link_dir)
post('SendUserFile', {'files': [os.path.join(link_dir, 'chart.png')], 'caption': 'Chart through a link'}, 'sent')
check('P3: a path through a symbolic link is the real path: the same entry, no second one',
      len(made()) == n1 and any(i['target'] == chart and i['text'] == 'Chart through a link' for i in made()), made())
for tool_ in ('create_from_type', 'copy_file'):
    n1 = len(made())
    post('mcp__claude-artifacts__' + tool_, {'title': 'From ' + tool_}, {'content': [{'type': 'text', 'text': 'Done: https://artifacts.sttark.com/a/%s-1' % tool_}]})
    post('mcp__claude-artifacts__' + tool_, {'title': 'No url ' + tool_}, {'ok': True})
    check('P3: %s adds an entry only when its result has a URL' % tool_,
          len(made()) == n1 + 1 and any(i['target'].endswith('/%s-1' % tool_) for i in made()), made())
before = len(made())   # the checks below count from here

off_env = dict(ENV, STTARK_KIT_DIR=os.path.join(tmp, 'kit-off'))
os.makedirs(off_env['STTARK_KIT_DIR'])
json.dump({'orchestrator': False}, open(os.path.join(off_env['STTARK_KIT_DIR'], 'state.json'), 'w'))
post('SendUserFile', {'files': [sheet], 'caption': 'x'}, 'sent', env=off_env)
check('Orchestrator off: the hook adds nothing', len(made()) == before and not os.path.isdir(os.path.join(off_env['STTARK_KIT_DIR'], 'orchestrator')))
PLAINF = os.path.join(tmp, 'plainfolder')
os.makedirs(PLAINF)
post('SendUserFile', {'files': [sheet], 'caption': 'Sheet from a plain folder'}, 'sent', cwd=PLAINF)
check('outside a git repo: the entry is in the data, no OPEN.md is made there',
      any(i['text'] == 'Sheet from a plain folder' for i in made('plainfolder')) and not os.path.exists(os.path.join(PLAINF, 'OPEN.md')), made('plainfolder'))
BADF = repo('badfdata')
oi('work', 'Seed', '--status', 'x', cwd=BADF)
open(dfile('badfdata'), 'w').write('{not json')
n_log = len(log())
post('SendUserFile', {'files': [sheet], 'caption': 'x'}, 'sent', cwd=BADF)
check('an unreadable data file: the hook exits 0, logs the error, and the file is left alone',
      rcs[-1] == 0 and open(dfile('badfdata')).read() == '{not json' and any('open error' in l for l in log()[n_log:]), log()[n_log:])

# ---- 15. stale work: the session of a W item, the Stop block, the restore mark, parked work ----
def local_utc(hhmm, day='2026-12-02'):
    """A local clock time of the test day as the UTC stamp of a transcript line."""
    return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.mktime(time.strptime('%s %s' % (day, hhmm), '%Y-%m-%d %H:%M'))))


def turn_tp(name, sid, turn_at='13:00'):
    """A transcript with typed prompts at 09:00 and `turn_at` (the start of the turn), a tool result and a reply."""
    folder = os.path.join(tmp, 'proj-' + name)
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, sid + '.jsonl')
    with open(p, 'w') as f:
        f.write(json.dumps({'type': 'user', 'timestamp': local_utc('09:00'), 'message': {'role': 'user', 'content': 'Start the quote page'}}) + '\n')
        f.write(json.dumps({'type': 'user', 'timestamp': local_utc(turn_at), 'message': {'role': 'user', 'content': 'Go on with the quote page'}}) + '\n')
        f.write(json.dumps({'type': 'user', 'timestamp': local_utc('13:01'), 'message': {'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'toolu_1', 'content': 'ok'}]}}) + '\n')
        f.write(json.dumps({'type': 'assistant', 'timestamp': local_utc('13:04'), 'message': {'role': 'assistant', 'content': [
            {'type': 'text', 'text': 'Done.'}]}}) + '\n')
    return p


def agent_rec(tp, aid, age=0, finished=False, what='Build the quote page'):
    """A record of an agent of the session; `age` seconds since its last step."""
    sub = os.path.join(tp[:-len('.jsonl')], 'subagents')
    os.makedirs(sub, exist_ok=True)
    json.dump({'description': what, 'finished': finished}, open(os.path.join(sub, 'agent-%s.meta.json' % aid), 'w'))
    rec = os.path.join(sub, 'agent-%s.jsonl' % aid)
    with open(rec, 'w') as f:
        f.write(json.dumps({'type': 'assistant', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), 'entrypoint': 'sdk-cli',
                            'message': {'content': [{'type': 'tool_use', 'id': 'toolu_2', 'name': 'Bash', 'input': {'command': 'npm test'}}]}}) + '\n')
    os.utime(rec, (time.time() - age, time.time() - age))


def stale_reason(items_text):
    return ('Work items of this session did not change this turn, and no agent or background command of this session runs: %s. '
            'Close each one with `claude-open close <ID> --answer "<evidence>"`, or, when the work goes on, update its status with '
            '`claude-open edit <ID> --status "..."`. Parked work goes in the plan\'s backlog, not in OPEN.md.' % items_text)


def set_fields(name, iid, **fields):
    """Change a field of an item in the data file directly (None removes it), to make an item of an older Kit."""
    d_ = json.load(open(dfile(name)))
    for i in d_['items']:
        if i['id'] == iid:
            for k, v in fields.items():
                if v is None:
                    i.pop(k, None)
                else:
                    i[k] = v
    json.dump(d_, open(dfile(name), 'w'))


SA, SB = 'a1b2c3d4-0000-4000-8000-000000000001', 'a1b2c3d4-0000-4000-8000-000000000002'
EA, EB = at('10:00', CLAUDE_CODE_SESSION_ID=SA), at('10:00', CLAUDE_CODE_SESSION_ID=SB)
W1_LINE = 'W1 (Update the supplier quote page)'
STALE = repo('stalework')
check('work stores the session id and the time it was made', work('Update the supplier quote page', 'build running', cwd=STALE, env=EA) == 'W1'
      and items('stalework')['W1'].get('cc') == SA and items('stalework')['W1'].get('changed') == '2026-12-02 10:00:00', items('stalework').get('W1'))
check('a second session makes its own item', work('Check the die drawings', 'with the agent', cwd=STALE, env=EB) == 'W2' and items('stalework')['W2'].get('cc') == SB)
oi('edit', 'W2', '--status', 'drawings checked, waiting for the supplier', cwd=STALE, env=at('11:30', CLAUDE_CODE_SESSION_ID=SA))
w2 = items('stalework')['W2']
check('edit stores the session that edited it and the time', w2.get('cc') == SA and w2.get('changed') == '2026-12-02 11:30:00', w2)
oi('edit', 'W2', '--status', 'drawings checked', cwd=STALE, env=at('11:31'))
check('an edit with no session id leaves the session as it was and sets the time', items('stalework')['W2'].get('cc') == SA
      and items('stalework')['W2'].get('changed') == '2026-12-02 11:31:00')
oi('edit', 'W2', '--status', 'with the agent', cwd=STALE, env=at('10:00', CLAUDE_CODE_SESSION_ID=SB))   # W2 is back with session SB, at 10:00

# parked work is refused
for st_ in ('backlog', 'Backlog: waits for the new press', 'PARKED', 'parked until Monday', 'waiting, parked by the owner', 'moved to the BackLog'):
    rc, out, err = oi('work', 'Wire the label scanner', '--status', st_, cwd=STALE, env=EA)
    check('work refuses a parked status: %r' % st_, rc == 1 and out == '' and 'backlog' in err and 'plan' in err and 'OPEN.md' in err, (rc, out, err))
check('a refused status makes no item', sorted(items('stalework')) == ['W1', 'W2'], sorted(items('stalework')))
check('the refusal says to use the backlog of the plan', oi('work', 'x', '--status', 'parked', cwd=STALE, env=EA)[2]
      == "claude-open: that status says the work is parked. Put parked work in the plan's backlog section, not in OPEN.md.")
rc, out, err = oi('edit', 'W1', '--status', 'parked until Monday', cwd=STALE, env=EA)
check('edit --status refuses a parked status too, and keeps the old one', rc == 1 and 'backlog' in err and items('stalework')['W1']['status'] == 'build running', (rc, err))
check('a status with neither word is accepted', work('Order the roller', 'waiting for the supplier quote', cwd=STALE, env=EA) == 'W3')
oi('close', 'W3', cwd=STALE, env=EA)
PW = repo('parkedwords')
for st_ in ('not parked, running', 'no longer parked: the press is back', 'unparked on Monday', "isn't in the backlog now", 'taken out of the backlog', 'pulled from the backlog, running', 'running'):
    rc, out, err = oi('work', 'Wire the label scanner', '--status', st_, cwd=PW, env=EA)
    check('work accepts a status that denies it is parked: %r' % st_, rc == 0, (rc, out, err))
check('...all of them were made', len(items('parkedwords')) == 7, sorted(items('parkedwords')))
for st_ in ('not running, parked', 'waiting; parked, not started', 'Parked (not urgent)', 'not started, in the backlog', 'back in the backlog', 'backlogged', 'moved to the Backlog: waits'):
    rc, out, err = oi('work', 'Wire the label scanner', '--status', st_, cwd=PW, env=EA)
    check('work still refuses a status that says it is parked: %r' % st_, rc == 1 and 'backlog' in err, (rc, out, err))
rc, out, err = oi('edit', 'W1', '--status', 'not parked, running again', cwd=PW, env=EA)
check('edit --status accepts a status that denies it is parked', rc == 0 and items('parkedwords')['W1']['status'] == 'not parked, running again', (rc, err))

# W1 as an older Kit made it: no cc, no changed
set_fields('stalework', 'W1', cc=None, changed=None, session=SA, added='2026-12-02 10:00:00')
TPA, TPB = turn_tp('stale-a', SA), turn_tp('stale-b', SB)
BODY = 'Built the page.\n\n' + LINK
out = stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA)
check('Stop: this session\'s open work that did not change this turn, no agent running: one block that names it (an old item with no cc works)',
      out == {'decision': 'block', 'reason': stale_reason(W1_LINE)}, out)
check('...the block is logged', any(' open ' in l and 'stop block' in l and 'stale work' in l for l in log()), [l for l in log() if 'stop' in l][-2:])
out = stop(BODY, cwd=STALE, sid=SB, transcript_path=TPB)
check('Stop: the other session is blocked for its own item only (W2), never for W1', out == {'decision': 'block', 'reason': stale_reason('W2 (Check the die drawings)')}, out)
check('Stop: never when stop_hook_active is set (once per turn)', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA, active=True) is None)
check('Stop: a subagent is never blocked', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA, agent_id='a1') is None)
check('Stop: a session with no item is not blocked', stop(BODY, cwd=STALE, sid='other-session', transcript_path=turn_tp('stale-o', 'other-session')) is None)
check('Stop: with no transcript the start of the turn is unknown, so no block (fails open)', stop(BODY, cwd=STALE, sid=SA) is None
      and stop(BODY, cwd=STALE, sid=SA, transcript_path=os.path.join(tmp, 'no-such.jsonl')) is None)
out = stop('Built the page.', cwd=STALE, sid=SA, transcript_path=TPA)
check('Stop: a missing link and stale work come in one block', out and out['decision'] == 'block'
      and out['reason'] == LINK_REASON + '\n' + stale_reason(W1_LINE), out)
oi('edit', 'W1', '--status', 'quote page built, tests running', cwd=STALE, env=at('13:02', CLAUDE_CODE_SESSION_ID=SA))
check('Stop: work whose status changed in this turn is not blocked', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA) is None)
TPB2 = turn_tp('stale-blob', SA)
with open(TPB2, 'a') as f_:   # a copy of a request to the API (api-request-blob) after the prompt is no typed prompt. The turn starts where it did.
    f_.write(json.dumps({'type': 'api-request-blob', 'timestamp': local_utc('13:30'), 'message': {'role': 'user', 'content': [
        {'type': 'text', 'text': '<system-reminder>\nHook output: Open items.\n</system-reminder>'}]}}) + '\n')
check('Stop: an api-request-blob line is no typed prompt, so it does not move the start of the turn (work changed in the turn is not blocked)',
      stop(BODY, cwd=STALE, sid=SA, transcript_path=TPB2) is None)
check('Stop: in the next turn (no change in it) it is blocked again',
      (stop(BODY, cwd=STALE, sid=SA, transcript_path=turn_tp('stale-a2', SA, turn_at='14:00')) or {}).get('reason') == stale_reason(W1_LINE))
oi('edit', 'W1', '--status', 'quote page built', cwd=STALE, env=at('10:00', CLAUDE_CODE_SESSION_ID=SA))
agent_rec(TPA, 'a111', age=10)
check('Stop: an agent of the session at work: no block (the work goes on)', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA) is None)
check('Stop: an agent of session A does not stop the block of session B', (stop(BODY, cwd=STALE, sid=SB, transcript_path=TPB) or {}).get('reason', '').startswith('Work items of this session'))
agent_rec(TPA, 'a111', age=10, finished=True)
check('Stop: an agent that finished does not count: blocked', (stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA) or {}).get('reason') == stale_reason(W1_LINE))
agent_rec(TPA, 'a111', age=1200)
check('Stop: an agent that went quiet for 20 minutes (the Kit is not sure it ended): no block', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA) is None)

# stale agents: no write for 30 minutes, no notice that it ended. One block each, in the same block as stale work.
def stale_agent_reason(lines, minutes=30):
    return ('Each agent below wrote nothing for %g minutes, and no notice says that it ended:\n%s\n'
            'Stop each one with TaskStop and its ID. Write in one line what it did before it stopped. Then start the work again, '
            'or close its W item with `claude-open close <ID> --answer "<evidence>"`.' % (minutes, '\n'.join(lines)))


def line_of(what, aid, minutes):
    return '- "%s" (ID %s), quiet for %d minutes' % (what, aid, minutes)


def end_notice(tp, aid, how='notice'):
    """The session's record says an agent ended: a <task-notification> with a status, or a TaskStop call (as Claude Code
    writes a record, with no space after a colon or a comma)."""
    with open(tp, 'a') as f:
        if how == 'notice':
            f.write(json.dumps({'type': 'queue-operation', 'operation': 'enqueue', 'timestamp': local_utc('13:10'), 'content':
                                '<task-notification>\n<task-id>%s</task-id>\n<status>completed</status>\n<summary>Agent done</summary>\n</task-notification>' % aid}) + '\n')
        else:
            f.write(json.dumps({'type': 'assistant', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 1000)), 'message': {'role': 'assistant', 'content': [
                {'type': 'tool_use', 'id': 'toolu_9', 'name': 'TaskStop', 'input': {'task_id': aid}}]}}, separators=(',', ':')) + '\n')


agent_rec(TPA, 'a111', age=1860, what='Check press 4 job ticket')   # 31 minutes
out = stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA)
check('Stop: an agent quiet for 31 minutes and a stale W item: one block with both parts, the agent first',
      out == {'decision': 'block', 'reason': stale_agent_reason([line_of('Check press 4 job ticket', 'a111', 31)]) + '\n' + stale_reason(W1_LINE)}, out)
check('...it is logged with the agent', any('stop block' in l and 'stale agents a111' in l and 'stale work W1' in l for l in log()), [l for l in log() if 'stop' in l][-2:])
out = stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA)
check('Stop: the same agent at the next stop is not named again; the stale agent does not count as running, so the W item is blocked',
      out == {'decision': 'block', 'reason': stale_reason(W1_LINE)}, out)
check('Stop: never when stop_hook_active is set, also for a stale agent', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA, active=True) is None)
check('Stop: a subagent is never blocked for a stale agent', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA, agent_id='a9') is None)
mem = json.load(open(os.path.join(KIT, 'stale-named.json')))
check('the agent is remembered under the session in the Kit\'s folder', list(mem.get(SA, {})) == ['a111'], mem)

# the agent, and no W item: only the agent part
SC = 'a1b2c3d4-0000-4000-8000-000000000003'
TPC = turn_tp('stale-c', SC)
NOW_ = repo('staleagents')
agent_rec(TPC, 'c001', age=300, what='Check press 4 job ticket')
check('Stop: a fresh agent (5 minutes): no block', stop(BODY, cwd=NOW_, sid=SC, transcript_path=TPC) is None)
agent_rec(TPC, 'c001', age=1860, what='Check press 4 job ticket')
out = stop('Built the page.', cwd=NOW_, sid=SC, transcript_path=TPC)
check('Stop: the same agent quiet for 31 minutes: a block that names it with its ID and the minutes (no repo data, so no link needed)',
      out == {'decision': 'block', 'reason': stale_agent_reason([line_of('Check press 4 job ticket', 'c001', 31)])}, out)
check('Stop: the same agent at the next stop: no second block', stop('Built the page.', cwd=NOW_, sid=SC, transcript_path=TPC) is None)
agent_rec(TPC, 'c002', age=2400, what='Order the die samples')
out = stop('Built the page.', cwd=NOW_, sid=SC, transcript_path=TPC)
check('Stop: a second stale agent is named alone', out == {'decision': 'block', 'reason': stale_agent_reason([line_of('Order the die samples', 'c002', 40)])}, out)
agent_rec(TPC, 'c003', age=2400, what='Draw the label proof')
end_notice(TPC, 'c003')
agent_rec(TPC, 'c004', age=2400, what='Print the supplier list')
end_notice(TPC, 'c004', how='stop')
agent_rec(TPC, 'c005', age=2400, what='Check the rolls', finished=True)
check('Stop: agents with an end notice, a TaskStop or the finished mark are not stale', stop('Built the page.', cwd=NOW_, sid=SC, transcript_path=TPC) is None)
SD = 'a1b2c3d4-0000-4000-8000-000000000004'
check('Stop: the stale agent of another session (its transcript) is never named', stop('Built the page.', cwd=NOW_, sid=SD, transcript_path=turn_tp('stale-d', SD)) is None)
agent_rec(TPC, 'c006', age=2400, what='Check the rolls')
check('Stop: that session\'s own stale agent is named, with the minutes set by STTARK_STALE_AGENT_MIN reaching the text',
      (stop('Built the page.', cwd=NOW_, sid=SC, transcript_path=TPC, env=dict(ENV, STTARK_STALE_AGENT_MIN='45')) is None)
      and (stop('Built the page.', cwd=NOW_, sid=SC, transcript_path=TPC, env=dict(ENV, STTARK_STALE_AGENT_MIN='20')) or {}).get('reason')
      == stale_agent_reason([line_of('Check the rolls', 'c006', 40)], minutes=20))
check('Stop: no transcript: no stale agent block (fails open)', stop('Built the page.', cwd=NOW_, sid=SC) is None)

# P1: the notice that an agent ended is older than the last 4 MB of a long session's record
SF = 'a1b2c3d4-0000-4000-8000-000000000006'
TPF = turn_tp('stale-f', SF)
with open(TPF, 'a') as f:
    f.write(json.dumps({'type': 'queue-operation', 'timestamp': local_utc('09:30'), 'content':
                        '<task-notification>\n<task-id>f001</task-id>\n<status>killed</status>\n</task-notification>'}) + '\n')
with open(TPF, 'a') as f:
    for _ in range(5000):
        f.write(json.dumps({'type': 'assistant', 'timestamp': local_utc('13:03'), 'message': {'role': 'assistant', 'content': [
            {'type': 'text', 'text': 'x' * 1000}]}}) + '\n')
agent_rec(TPF, 'f001', age=2400, what='Check press 4 job ticket')
check('Stop: an agent whose end notice is before the last 4 MB of the record is not stale', os.path.getsize(TPF) > 4 * 1024 * 1024
      and stop('Built the page.', cwd=NOW_, sid=SF, transcript_path=TPF) is None)
agent_rec(TPF, 'f002', age=2400, what='Order the die samples')
check('Stop: an agent with no notice anywhere in that long record is named, the other one is not',
      stop('Built the page.', cwd=NOW_, sid=SF, transcript_path=TPF) == {'decision': 'block', 'reason': stale_agent_reason([line_of('Order the die samples', 'f002', 40)])})

# an agent that a SendMessage continued after its end notice did not end (as running_agents() counts it); a notice after its last write ended it
SK = 'a1b2c3d4-0000-4000-8000-000000000008'
TPK = turn_tp('stale-k', SK)


def notice_at(tp, aid, secs_ago):
    with open(tp, 'a') as f:   # compact, as Claude Code writes a record: the Kit reads the time from "timestamp":"..."
        f.write(json.dumps({'type': 'queue-operation', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - secs_ago)),
                            'content': '<task-notification>\n<task-id>%s</task-id>\n<status>killed</status>\n</task-notification>' % aid},
                           separators=(',', ':')) + '\n')


def timed_agent(tp, aid, age, what):
    agent_rec(tp, aid, age=age, what=what)
    rec = os.path.join(tp[:-len('.jsonl')], 'subagents', 'agent-%s.jsonl' % aid)
    open(rec, 'w').write(json.dumps({'type': 'assistant', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - age)),
                                     'message': {'content': []}}, separators=(',', ':')) + '\n')
    os.utime(rec, (time.time() - age, time.time() - age))


timed_agent(TPK, 'k001', 2400, 'Check press 4 job ticket')   # last write 40 minutes ago
notice_at(TPK, 'k001', 3000)                                  # notice 50 minutes ago: before that write, so a SendMessage went on with it
timed_agent(TPK, 'k002', 2400, 'Order the die samples')
notice_at(TPK, 'k002', 2000)                                  # notice 33 minutes ago: after its last write, so it ended
out = stop('Built the page.', cwd=NOW_, sid=SK, transcript_path=TPK)
check('Stop: an agent continued after its end notice is stale (named); one whose notice is after its last write is not',
      out == {'decision': 'block', 'reason': stale_agent_reason([line_of('Check press 4 job ticket', 'k001', 40)])}, out)
check('the record\'s notices are kept in ended-tasks.json, read once and then only what is new',
      json.load(open(os.path.join(KIT, 'ended-tasks.json')))[TPK]['size'] == os.path.getsize(TPK))

# P2a: work of a session that ended, or got a new session id after /clear, is named in any other session of the repo
ODIR = os.path.join(tmp, 'claude-orphans')
os.makedirs(os.path.join(ODIR, 'projects', '-Users-name-src'))
OA, OB, OC, OD = ('b1b2c3d4-0000-4000-8000-00000000000%d' % i for i in range(1, 5))


def session_file(sid, age):
    p = os.path.join(ODIR, 'projects', '-Users-name-src', sid + '.jsonl')
    open(p, 'w').write(json.dumps({'type': 'user', 'message': {'role': 'user', 'content': 'x'}}) + '\n')
    os.utime(p, (time.time() - age, time.time() - age))


session_file(OA, 3 * 86400)   # ended 3 days ago
session_file(OB, 600)         # at work now
session_file(OC, 5 * 86400)   # ended, but its item changed today
OENV = dict(ENV, STTARK_CLAUDE_DIR=ODIR)
ORP = repo('orphans')
work('Update the supplier quote page', 'build running', cwd=ORP, env=dict(EA, CLAUDE_CODE_SESSION_ID=OA))
work('Check the die drawings', 'with the agent', cwd=ORP, env=dict(EA, CLAUDE_CODE_SESSION_ID=OB))
work('Order the label rolls', 'waiting for the quote', cwd=ORP, env=dict(EA, CLAUDE_CODE_SESSION_ID=OC))
work('Draw the press 4 layout', 'drawn, not checked', cwd=ORP, env=dict(EA, CLAUDE_CODE_SESSION_ID=OD))   # OD has no transcript at all
work('Wire the scanner', 'started', cwd=ORP, env=dict(EA, CLAUDE_CODE_SESSION_ID=''))                     # no known owner
for n_ in ('W1', 'W2', 'W4', 'W5'):
    set_fields('orphans', n_, changed='2026-11-30 10:00:00')   # 2 days and 3 hours before the test clock
set_fields('orphans', 'W3', changed='2026-12-02 12:00:00')
set_fields('orphans', 'W5', cc=None, session='')
ORPHANS = ('Work items of a session that wrote nothing for 24 hours, with no change for 24 hours: %s. If the work of an item ended, '
           'close it with `claude-open close <ID> --answer "<evidence>"`. If the work goes on, take the item over with '
           '`claude-open edit <ID> --status "..."`.')
SG, SH, SI = ('c1b2c3d4-0000-4000-8000-00000000000%d' % i for i in range(1, 4))
out = stop(BODY, cwd=ORP, sid=SG, env=OENV)
check('Stop: work of a session with no write for 24 hours (and none for the item): named in another session, once each; a live session, a changed item, an item with no owner are left out',
      out == {'decision': 'block', 'reason': ORPHANS % 'W1 (Update the supplier quote page), W4 (Draw the press 4 layout)'}, out)
check('Stop: the same session is not told again', stop(BODY, cwd=ORP, sid=SG, env=OENV) is None)
check('Stop: another session of the repo is told once, too', (stop(BODY, cwd=ORP, sid=SH, env=OENV) or {}).get('reason') == ORPHANS % 'W1 (Update the supplier quote page), W4 (Draw the press 4 layout)')
check('...the block is logged', any('stop block' in l and 'work of ended sessions W1 W4' in l for l in log()))
oi('edit', 'W1', '--status', 'taken over: quote page still open', cwd=ORP, env=dict(EA, CLAUDE_CODE_SESSION_ID=SH))
check('edit sets the session that edits it (cc) and the time', items('orphans')['W1'].get('cc') == SH and items('orphans')['W1']['changed'] == '2026-12-02 10:00:00', items('orphans')['W1'])
check('Stop: an item that a session took over is no longer named; the other one is', (stop(BODY, cwd=ORP, sid=SI, env=OENV) or {}).get('reason') == ORPHANS % 'W4 (Draw the press 4 layout)')
oi('close', 'W4', '--answer', 'drawn and checked', cwd=ORP, env=dict(EA, CLAUDE_CODE_SESSION_ID=SH))
check('Stop: a closed item is not named', stop(BODY, cwd=ORP, sid='c1b2c3d4-0000-4000-8000-00000000000d', env=OENV) is None)
# an own stale item, a stale agent and orphans: one block, in the order agents, own work, other sessions' work
ORP2 = repo('orphans2')
work('Check press 4 job ticket', 'waiting', cwd=ORP2, env=dict(EA, CLAUDE_CODE_SESSION_ID=OD))
set_fields('orphans2', 'W1', changed='2026-11-30 10:00:00')
work('Fix the die list', 'in progress', cwd=ORP2, env=dict(EA, CLAUDE_CODE_SESSION_ID=SA))
set_fields('orphans2', 'W2', changed='2026-12-02 10:00:00')
TPA2 = turn_tp('stale-a3', SA)
agent_rec(TPA2, 'a333', age=1860, what='Build the quote page')
out = stop(BODY, cwd=ORP2, sid=SA, transcript_path=TPA2, env=OENV)
check('Stop: a stale agent, an own stale item and an item of an ended session: one block with the three parts in that order',
      out == {'decision': 'block', 'reason': stale_agent_reason([line_of('Build the quote page', 'a333', 31)]) + '\n'
              + stale_reason('W2 (Fix the die list)') + '\n' + ORPHANS % 'W1 (Check press 4 job ticket)'}, out)

# P3a: a message that a machine writes as a user message does not start the turn
SE = 'a1b2c3d4-0000-4000-8000-000000000007'
MM = repo('machinemsgs')
work('Update the supplier quote page', 'build running', cwd=MM, env=dict(EA, CLAUDE_CODE_SESSION_ID=SE))
oi('edit', 'W1', '--status', 'quote page built', cwd=MM, env=at('13:02', CLAUDE_CODE_SESSION_ID=SE))


def machine_tp(name, extra):
    """A record with a typed prompt at 13:00 and then `extra` user entries: (time, content, flags)."""
    p = turn_tp(name, SE)
    with open(p, 'a') as f:
        for hhmm, content, flags in extra:
            f.write(json.dumps(dict({'type': 'user', 'timestamp': local_utc(hhmm), 'message': {'role': 'user', 'content': content}}, **flags)) + '\n')
    return p


MACHINE = [('13:20', '[Sttark Claude Kit] Check-in: Tell me in one or two lines how your work in the background goes.', {}),
           ('13:21', 'Stop hook feedback:\n[~/.claude/hooks/open-items]: End the message with the line that claude-open link prints.', {}),
           ('13:22', 'This session is being continued from a previous conversation that ran out of context. Summary: ...', {'isCompactSummary': True}),
           ('13:23', [{'type': 'text', 'text': 'Caveat: The messages below were generated by the user while running local commands.'}], {'isMeta': True}),
           ('13:24', '<task-notification><task-id>a1</task-id><status>completed</status></task-notification>', {})]
check('Stop: the turn starts at the last typed message, so a check-in, a Stop hook\'s feedback, a compaction summary and a notice after it do not start a turn: no block',
      stop(BODY, cwd=MM, sid=SE, transcript_path=machine_tp('machine-a', MACHINE), env=OENV) is None)
check('Stop: a message that the person typed after the edit does start a new turn: the item did not change in it, so blocked',
      (stop(BODY, cwd=MM, sid=SE, transcript_path=machine_tp('machine-b', MACHINE + [('13:30', 'Now check the die list', {})]), env=OENV) or {}).get('reason')
      == stale_reason('W1 (Update the supplier quote page)'))
shutil.rmtree(TPA[:-len('.jsonl')])
oi('close', 'W1', '--answer', 'done', cwd=STALE, env=EA)
check('Stop: a closed item is not named', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA) is None)
STALE2 = repo('stalework2')
work('Fix the die list', 'in progress', cwd=STALE2, env=EA)
check('Stop: each repo keeps its own items (session A has none open in the first repo, one in the second)', stop(BODY, cwd=STALE, sid=SA, transcript_path=TPA) is None
      and (stop(BODY, cwd=STALE2, sid=SA, transcript_path=TPA) or {}).get('reason') == stale_reason('W1 (Fix the die list)'))
state(orchestrator=False)
check('Orchestrator off: no stale block', stop(BODY, cwd=STALE2, sid=SA, transcript_path=TPA) is None)
state(orchestrator=True)
check('Stop: a transcript with no typed prompt gives no block', stop(BODY, cwd=STALE2, sid=SA, transcript_path=transcript('notypedprompt.jsonl', 'Done.')) is None)

# the restore marks work with no change for more than 24 hours
RST = repo('restorestale')
work('Old die list', 'waiting for the supplier', cwd=RST, env=EA)
set_fields('restorestale', 'W1', added='2026-11-29 10:00:00', changed='2026-11-29 10:00:00')   # 3 days and 3 hours before the test clock
work('Day old quote', 'waiting', cwd=RST, env=EA)
set_fields('restorestale', 'W2', added='2026-12-01 12:00:00', changed='2026-12-01 12:00:00')   # 25 hours
work('Fresh press check', 'running', cwd=RST, env=at('12:00'))
ask('Which die do we order?', cwd=RST)
set_fields('restorestale', 'Q1', added='2026-11-20 09:00:00')
work('Old item from before the change', 'waiting for a part', cwd=RST, env=at('12:00'))
set_fields('restorestale', 'W4', changed=None, added='2026-11-30 12:00:00')   # no `changed` field: the day it was added counts (2 days)
c = context(start('startup', RST))
check('restore: work with no change for more than 3 days is marked', 'W1. Old die list: waiting for the supplier (no change for 3 days)' in c, c)
check('restore: 25 hours is 1 day', 'W2. Day old quote: waiting (no change for 1 day)' in c, c)
check('restore: work changed in the last 24 hours has no mark', 'W3. Fresh press check: running' in c and 'W3. Fresh press check: running (' not in c, c)
check('restore: an old item with no changed field counts from the day it was added', 'W4. Old item from before the change: waiting for a part (no change for 2 days)' in c, c)
check('restore: a question is never marked', 'Q1. Which die do we order?' in c and 'no change for' not in c.split('Q1.')[1].split('\n')[0], c)
check('OPEN.md and show are not changed by the mark', '(no change for' not in md(RST) and '(no change for' not in oi('show', cwd=RST)[1])

shutil.rmtree(tmp, ignore_errors=True)
print('\n%d passed, %d failed' % (len(passed), len(failed)))
sys.exit(1 if failed else 0)
