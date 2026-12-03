"""Test the automatic capture of agent findings and AskUserQuestion questions (Resources/hooks/daylog.py hooks) and
the restore at every start (startup, clear, compact, resume: the state file, today's Open items, the open items of
OPEN.md and the latest findings), on copies only: a temp kit folder, a temp log, temp git repos and fake
transcripts. No model calls. Run: /usr/bin/python3 tools/capture-test.py

Questions are open items now (README item 44, tools/open-items-test.py): an AskUserQuestion goes into
<repo>-<hash>.open.json, answered at once when it was answered. The plain-text questions and the "answered in prompt"
marking in <repo>.pending.md have stopped; its Findings part stays."""
import json, os, re, shutil, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, 'Resources', 'hooks')
DL = os.path.join(HOOKS, 'daylog.py')
passed, failed = [], []


def check(name, ok):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name)


tmp = tempfile.mkdtemp(prefix='capture-test-')
KIT = os.path.join(tmp, 'kit')
LOG = os.path.join(tmp, 'kit.log')
os.makedirs(KIT)
json.dump({'orchestrator': True}, open(os.path.join(KIT, 'state.json'), 'w'))
ENV = dict(os.environ, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_DAYLOG_DATE='2026-11-09', STTARK_OPEN_NOW='2026-11-09 10:00:00',
           HOME=os.path.join(tmp, 'home'), STTARK_TRASH_DIR=os.path.join(tmp, 'trash'))   # a temp HOME and Trash
for k_ in [k for k in ENV if k.startswith('CLAUDE_CODE_') or k.startswith('CLAUDECODE')] + ['CLAUDE_PID']:
    ENV.pop(k_)
ENV['CLAUDE_PID'] = '1'   # no walk up the process tree for a session id
os.makedirs(ENV['HOME'])
G = dict(GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t')


def git(*a, cwd):
    subprocess.run(['git', '-C', cwd] + list(a), check=True, capture_output=True, env=dict(os.environ, **G))


def repo(name):
    p = os.path.join(tmp, name)
    os.makedirs(p)
    git('init', '-q', cwd=p)
    return p


BINS = repo('bins')
MAIN = repo('mainrepo')
git('commit', '--allow-empty', '-q', '-m', 'x', cwd=MAIN)
WT = os.path.join(tmp, 'feature-wt')
git('worktree', 'add', '-q', '-b', 'feat', WT, cwd=MAIN)
STATES = os.path.join(KIT, 'orchestrator', 'state')


def hook(data, env=None):
    r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(data), capture_output=True, text=True,
                       env=env or ENV)
    check_exit.append(r.returncode)
    return json.loads(r.stdout) if r.stdout.strip() else None


check_exit = []


def pending(name='bins'):
    p = os.path.join(STATES, name + '.pending.md')
    return open(p).read() if os.path.exists(p) else ''


def dfile(name):
    """The data file of the repo named `name`: <name>-<8 hex digits>.open.json in the state folder (None when there is none)."""
    try:
        found = sorted(f for f in os.listdir(STATES) if re.fullmatch(re.escape(name) + r'-[0-9a-f]{8}\.open\.json', f))
    except OSError:
        return None
    return os.path.join(STATES, found[0]) if found else None


def openq(name='bins'):
    """{ID: item} of the repo's open items file."""
    try:
        return {i['id']: i for i in json.load(open(dfile(name))).get('items', [])}
    except (OSError, ValueError, TypeError):
        return {}


def text_of(name='bins'):
    """The texts of the repo's items, to look for a question."""
    return [i.get('text') for i in openq(name).values()]


def is_open(i):
    return not i.get('closed')


def ask(questions, response, cwd=BINS):
    return hook(dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion', session_id='s1', cwd=cwd,
                     tool_input={'questions': questions}, tool_response=response))


# ---- 1. AskUserQuestion ----
Q1 = {'question': 'Should the label count round down or up?', 'header': 'Rounding',
      'options': [{'label': 'Down', 'description': 'whole labels only'}, {'label': 'Up', 'description': 'never short'}]}
ask([Q1], {'questions': [Q1], 'answers': {Q1['question']: 'Down'}})
q = next((i for i in openq().values() if i.get('text') == Q1['question']), {})
check('ask: question text verbatim', q.get('text') == 'Should the label count round down or up?')
check('ask: options saved', all(s in q.get('why', '') for s in ('Down', 'Up', 'whole labels only', 'never short')))
check('ask: answered at once with the chosen answer, closed by you, with a time (history)',
      q.get('answer') == 'Down' and q.get('closed', '').startswith('2026-11-09 10:00') and q.get('closed_by') == 'you')
check('ask: nothing of it in pending.md', 'Should the label count' not in pending())
Q2 = {'question': 'Drop the dark mode toggle?', 'options': [{'label': 'Yes'}, {'label': 'No'}]}
ask([Q2], {'questions': [Q2], 'answers': {}})
q = next((i for i in openq().values() if i.get('text') == Q2['question']), {})
check('ask: no answer saved: the question stays open', q and is_open(q) and not q.get('answer'))
Q3 = {'question': 'String shaped answer?', 'options': [{'label': 'A'}]}
ask([Q3], 'User has answered your questions: "String shaped answer?"="A". You can now continue.')
q = next((i for i in openq().values() if i.get('text') == Q3['question']), {})
check('ask: string tool response answer found', q.get('answer') == 'A' and not is_open(q))
ask([{'question': 'Denied one?', 'options': []}], 'The user doesn\'t want to proceed with this tool use.')
q = next((i for i in openq().values() if i.get('text') == 'Denied one?'), {})
check('ask: a denied or odd response is an open question', q and is_open(q))


# ---- 2. SubagentStop findings ----
def transcript(name, text):
    p = os.path.join(tmp, name)
    with open(p, 'w') as f:
        f.write(json.dumps({'type': 'assistant', 'message': {'role': 'assistant',
                                                             'content': [{'type': 'text', 'text': text}]}}) + '\n')
    return p


long_report = '\n'.join(['Checked the flow.'] + ['- finding %d: something is off' % i for i in range(1, 41)]
                        + ['VERDICT: FAIL | Bin search filter | gap: empty query returns all bins'])
hook(dict(hook_event_name='SubagentStop', session_id='s1', cwd=BINS, agent_type='validator',
          last_assistant_message=long_report, agent_transcript_path=transcript('t1.jsonl', long_report)))
fdir = os.path.join(STATES, 'bins', 'findings')
files = sorted(os.listdir(fdir)) if os.path.isdir(fdir) else []
check('validator: full report in findings/<timestamp>-validator.md',
      len(files) == 1 and files[0].endswith('-validator.md') and 'finding 40' in open(os.path.join(fdir, files[0])).read())
p = pending()
check('validator: state has a pointer and the VERDICT line but not the whole report',
      files and files[0] in p and 'VERDICT: FAIL | Bin search filter' in p and 'finding 40' not in p)
st = json.load(open(os.path.join(KIT, 'state.json')))
check('validator: daylog_pending behavior unchanged', st.get('daylog_pending', {}).get('s1', [{}])[0].get('verdict') == 'FAIL')
check('validator: Findings section', '## Findings' in p)
rep = '\n'.join('line %d of the report' % i for i in range(1, 60))
hook(dict(hook_event_name='SubagentStop', session_id='s1', cwd=BINS, agent_type='Explore',
          last_assistant_message=rep))
files = sorted(os.listdir(fdir))
check('other agent: findings file named with the agent', any(f.endswith('-Explore.md') for f in files))
p = pending()
check('other agent: first 15 lines in state, not line 16', 'line 15 of the report' in p and 'line 16 of the report' not in p)
check('other agent: agent type in the entry', 'Explore' in p)

# ---- 3. plain-text questions at Stop are not saved any more (an open item is made with claude-open) ----
msg = 'Here is the plan.\nIt has three steps.\n\nWhat I need from you:\n- Which printer is the default?\n- Is Friday the deadline?'
before = pending()
hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS, transcript_path=transcript('t2.jsonl', msg)))
hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS,
          transcript_path=transcript('t3.jsonl', 'Done with the fix.\nShould I also update the docs?')))
check('stop: What I need from you text and a question line are not saved to pending.md', pending() == before
      and 'plain text' not in pending() and 'Which printer is the default?' not in pending())
check('stop: and they make no open item', not any('Which printer' in (t or '') or 'update the docs' in (t or '') for t in text_of()))
check('stop: missing transcript does not crash', hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS,
                                                          transcript_path='/nonexistent/x.jpl')) is None)

# ---- 4. a typed prompt marks nothing "answered in prompt" ----
hook(dict(hook_event_name='UserPromptSubmit', session_id='s1', cwd=BINS, prompt='Use the Zebra. ' + 'x' * 400))
p = pending()
check('prompt: pending.md has no "answered in prompt" marking', 'answered in prompt' not in p and 'Use the Zebra' not in p)
check('prompt: an open question stays open (only an ID line, or the agent, closes it)',
      all(is_open(i) for i in openq().values() if i.get('text') in ('Drop the dark mode toggle?', 'Denied one?')))

# ---- 5. SessionStart restore ----
SIDS = iter(range(1, 10000))


def start(source, cwd=BINS):
    # a new session id each time: the same session, source and text twice count as one start (two hook entries)
    return hook(dict(hook_event_name='SessionStart', session_id='n%d' % next(SIDS), source=source, cwd=cwd))


out = start('clear')
ctx = out['hookSpecificOutput']['additionalContext'] if out else ''
check('clear: the open questions are injected', 'Drop the dark mode toggle?' in ctx and 'Denied one?' in ctx)
check('clear: the open items are the ones in OPEN.md, with the options as background', 'OPEN.md' in ctx and 'whole labels' not in ctx
      and 'Yes' in ctx)
check('clear: the answered question is history, not restored', 'Should the label count round down or up?' not in ctx)
check('clear: findings pointers injected', 'findings' in ctx and '-validator.md' in ctx)
check('clear: the instruction is there', 'Raise open questions before new work' in ctx)
check('clear: the old pending questions are not restored any more', 'Pending with' not in ctx)
check('clear: hookEventName SessionStart', out and out['hookSpecificOutput']['hookEventName'] == 'SessionStart')
for s in ('startup', 'compact', 'resume'):
    o = start(s)
    check('%s: also injects' % s, bool(o) and 'Drop the dark mode toggle?' in o['hookSpecificOutput']['additionalContext'])
check('other repo: nothing', start('clear', cwd=tmp) is None)

# ---- cap ----
for i in range(15):
    ask([{'question': 'Big question %d? ' % i + 'y' * 600, 'options': [{'label': 'A'}]}], {'answers': {}})
o = start('clear')
ctx = o['hookSpecificOutput']['additionalContext']
check('cap: injected text is about 4k chars', 0 < len(ctx) <= 4600)
check('cap: the open questions come first, the cut says where the rest is', 'Big question' in ctx and 'claude-open show' in ctx)

# ---- a legacy pending file: every open entry stays, the last 50 answered stay, the rest goes to the archive ----


def pentry(i, status):
    return '- [2026-11-0%d 10:%02d] asked (AskUserQuestion) | status: %s\n  question: legacy %s %d?\n  options: none\n  answer: %s' % (
        1 + i // 60, i % 60, status, status.split()[0], i, 'ok' if status == 'answered' else 'unanswered')


LEG = repo('legacy')
legacy = [pentry(i, 'answered') for i in range(60)] + [pentry(100 + i, 'unanswered') for i in range(3)]
lp = os.path.join(STATES, 'legacy.pending.md')
open(lp, 'w').write('# Pending with Cole and findings: legacy\n\n## Pending with Cole\n' + '\n'.join(legacy) + '\n\n## Findings\n')
hook(dict(hook_event_name='SubagentStop', session_id='s1', cwd=LEG, agent_type='Explore', last_assistant_message='a new report'))
p = open(lp).read()
pend_part = p.split('## Findings')[0]
check('legacy: all 3 open entries stay, whatever their age', pend_part.count('status: unanswered') == 3)
check('legacy: the last 50 answered entries stay, no more', pend_part.count('\n- [') - 3 == 50)
arch = os.path.join(STATES, 'legacy.archive.md')
check('legacy: older answered entries moved to the archive file', os.path.exists(arch) and 'legacy answered 0?' in open(arch).read()
      and 'legacy answered 0?' not in p and 'legacy answered 59?' in p and 'legacy answered 10?' in p and 'legacy answered 9?' not in p)
check('legacy: no open entry went to the archive', 'status: unanswered' not in open(arch).read())
check('legacy: the new finding is saved in the same file', 'a new report' in p)
check('legacy: old open entries are not restored (the open items of OPEN.md take their place)', start('clear', cwd=LEG) is not None
      and 'legacy unanswered' not in json.dumps(start('startup', cwd=LEG)))

# ---- 7. worktree uses the main repo name ----
ask([{'question': 'Worktree question?', 'options': []}], {'answers': {}}, cwd=WT)
check('worktree: saved under the main repo name', 'Worktree question?' in text_of('mainrepo')
      and not [f for f in os.listdir(STATES) if f.startswith('feature-wt')])
check('worktree: restore from the worktree', 'Worktree question?' in (start('clear', cwd=WT) or {'hookSpecificOutput': {'additionalContext': ''}})['hookSpecificOutput']['additionalContext'])

# ================= round 2 =================
R2 = repo('round2')
FD2 = os.path.join(STATES, 'round2', 'findings')


def stop_text(text, cwd=R2, name='t'):
    return hook(dict(hook_event_name='Stop', session_id='s2', cwd=cwd, transcript_path=transcript('r2-%s.jsonl' % name, text)))


def prompt(text, cwd=R2):
    return hook(dict(hook_event_name='UserPromptSubmit', session_id='s2', cwd=cwd, prompt=text))


def ask2(questions, response, event='PostToolUse'):
    return hook(dict(hook_event_name=event, tool_name='AskUserQuestion', session_id='s2', cwd=R2,
                     tool_input={'questions': questions}, tool_response=response))


# ---- P1: only a typed prompt answers an open question by its ID ----
ask2([{'question': 'Which branch should I use?', 'options': []}], {'answers': {}})
NOT_TYPED = ['/clear', '/loop 5m check', 'Result <task-notification> agent done </task-notification>\nQ1: main', '<agent-message from=x>\nQ1: main</agent-message>',
             'Another Claude session sent a message: do x\nQ1: main', '[SYSTEM NOTIFICATION] build done\nQ1: main', '<side-sessions-event>\nQ1: main</side-sessions-event>',
             '<ci-monitor-event>\nQ1: main</ci-monitor-event>', '<scheduled-task name=a>\nQ1: main</scheduled-task>',
             '<command-name>/foo</command-name>\nQ1: main', '', '   \n ']
for t in NOT_TYPED:
    prompt(t)
check('P1: no non-typed prompt answers anything (%d kinds)' % len(NOT_TYPED), is_open(openq('round2').get('Q1', {'closed': 'x'})))
prompt('Q1: Use main.')
check('P1: a typed prompt with the ID answers it', openq('round2').get('Q1', {}).get('answer') == 'Use main.' and not is_open(openq('round2')['Q1']))

# ---- P2-a: string answers ----
QA = [{'question': 'Q1 ship it?', 'options': [{'label': 'A1'}]}, {'question': 'Q2 when?', 'options': [{'label': 'A2'}]}]
ask2(QA, 'The user answered: "Q1 ship it?"="A1", "Q2 when?"="A2". Read the answers carefully and continue.')


def answer_of(question):
    return next((i.get('answer') for i in openq('round2').values() if i.get('text') == question), None)


check('P2-a: "The user answered:" form, two answers', answer_of('Q1 ship it?') == 'A1' and answer_of('Q2 when?') == 'A2')
QB = [{'question': 'QB1 ok?', 'options': []}, {'question': 'QB2 where?', 'options': []}]
ask2(QB, 'User has answered your questions: "QB1 ok?"="yes, but \\"only\\" on Fridays", "QB2 where?"="if we did not make this branch, then just steal it". You can now continue.')
check('P2-a: answer with commas and escaped quotes kept whole', answer_of('QB1 ok?') == 'yes, but \\"only\\" on Fridays')
check('P2-a: unescaped comma answer, last one, ends at the final ". "', answer_of('QB2 where?') == 'if we did not make this branch, then just steal it')
ask2([{'question': 'QC1 who?', 'options': []}], 'Your questions have been answered: "QC1 who?"="she said "no", then left". Continue.')
check('P2-a: "Your questions have been answered:" with embedded quotes', answer_of('QC1 who?') == 'she said "no", then left')
ask2([{'question': 'QD1 dict?', 'options': []}], {'answers': {'QD1 dict?': 'dict wins'}})
check('P2-a: dict path still first', answer_of('QD1 dict?') == 'dict wins')
ask2([{'question': 'QE unanswered?', 'options': []}], {'answers': {}})
qe = next((i for i in openq('round2').values() if i.get('text') == 'QE unanswered?'), {})
prompt('Yes do QE.')
check('P2-a: an unanswered AskUserQuestion question stays open after a prompt with no ID', qe and is_open(qe)
      and is_open(next(i for i in openq('round2').values() if i.get('text') == 'QE unanswered?')))
prompt('%s: Yes do QE.' % qe.get('id', 'Q0'))
check('P2-a: and an ID line answers it', next((i.get('answer') for i in openq('round2').values() if i.get('text') == 'QE unanswered?'), None) == 'Yes do QE.')

# ---- P2-b: empty agent_type ----
n0 = len(os.listdir(FD2)) if os.path.isdir(FD2) else 0
for at in ('', None):
    d = dict(hook_event_name='SubagentStop', session_id='s2', cwd=R2, last_assistant_message='prompt suggestion text')
    if at is not None:
        d['agent_type'] = at
    hook(d)
check('P2-b: empty or missing agent_type saves nothing', (len(os.listdir(FD2)) if os.path.isdir(FD2) else 0) == n0
      and 'prompt suggestion text' not in pending('round2'))

# ---- P2-c: noisy question detection (the Stop check blocks a question with no ID, not these) ----
LINK = '\n\n[Open items: none](OPEN.md)'
for i, t in enumerate(['Fixed.\n```\nx = a if b else c  # why?\n```\nDone.', '## Why did it fail?\nBecause of x.',
                       'What I need from you: nothing. All done.', 'What I need from you\n- Nothing now', 'What I need from you:\nNone.',
                       '| Q | A |\n| why? | because? |', '> quoted question?\nok', '`only code?`\nok']):
    out = stop_text(t + LINK, name='c%d' % i)
    check('P2-c: not a question (case %d): no block' % i, out is None)
out = stop_text('All good.\nWhich do you want next?' + LINK, name='cr')
check('P2-c: a real closing question with no ID is blocked once', out and out.get('decision') == 'block' and 'claude-open ask' in out.get('reason', ''))

# ---- P2-d: PostToolUseFailure ----
ask2([{'question': 'Esc question?', 'options': [{'label': 'Y'}]}], None, event='PostToolUseFailure')
q = next((i for i in openq('round2').values() if i.get('text') == 'Esc question?'), {})
check('P2-d: PostToolUseFailure is an open question with no answer', q and is_open(q) and not q.get('answer'))

# ---- P3: pruning ----
os.makedirs(FD2, exist_ok=True)
for i in range(60):
    open(os.path.join(FD2, '2020010100%04d-old.md' % i), 'w').write('x')
hook(dict(hook_event_name='SubagentStop', session_id='s2', cwd=R2, agent_type='Explore', last_assistant_message='new report'))
fs = sorted(os.listdir(FD2))
check('P3: findings folder keeps the newest 50', len(fs) == 50 and any(f.endswith('-Explore.md') for f in fs) and '202001010000000-old.md' not in fs)
arch = os.path.join(STATES, 'round2.archive.md')
open(arch, 'w').write(''.join('(Findings)\n- [2020-01-01 00:00] old %d\n  body\n' % i for i in range(600)))
for i in range(30):
    hook(dict(hook_event_name='SubagentStop', session_id='s2', cwd=R2, agent_type='Explore', last_assistant_message='overflow %d' % i))
a = open(arch).read()
check('P3: archive capped at the newest 500 entries', a.count('\n- [') + (1 if a.startswith('- [') else 0) == 500 and 'old 0\n' not in a and 'old 599' in a)

# ---- P3: a prompt with nothing open does not make or lock a file ----
R3 = repo('round3')
prompt('hello', cwd=R3)
prompt('Q1: nothing is open', cwd=R3)
check('P3: no data and no pending file, no lock file made', not [f for f in os.listdir(STATES) if f.startswith('round3')])
ask([{'question': 'done q?', 'options': []}], {'answers': {'done q?': 'k'}}, cwd=R3)
op = dfile('round3') or os.path.join(STATES, 'round3.open.json')
if os.path.exists(op):
    os.utime(op, (1000000000, 1000000000))
prompt('another prompt', cwd=R3)
prompt('Q1: that one is closed already', cwd=R3)
check('P3: nothing open, file not rewritten', os.path.exists(op) and int(os.path.getmtime(op)) == 1000000000)


# ---- P3: transcript fallback: only the text after the last typed message is read ----
def tr_lines(name, rows):
    p = os.path.join(tmp, name)
    with open(p, 'w') as f:
        for role, content in rows:
            f.write(json.dumps({'type': role, 'message': {'role': role, 'content': content}}) + '\n')
    return p


R4 = repo('round4')
T = [{'type': 'text', 'text': 'Old turn.\nOld question here?'}]
rows = [('user', 'first prompt'), ('assistant', T), ('user', 'typed answer'),
        ('assistant', [{'type': 'tool_use', 'name': 'Bash', 'input': {}}]),
        ('user', [{'type': 'tool_result', 'content': 'ok'}])]
check('P3: a turn with no new text is not blocked (old text is not re-read)',
      hook(dict(hook_event_name='Stop', session_id='s4', cwd=R4, transcript_path=tr_lines('f1.jsonl', rows))) is None)
rows2 = rows[:3] + [('assistant', [{'type': 'text', 'text': 'New turn.\nNew question here?'}])]
out = hook(dict(hook_event_name='Stop', session_id='s4', cwd=R4, transcript_path=tr_lines('f2.jsonl', rows2)))
check('P3: text after the last typed message is read: its question is blocked', out and out.get('decision') == 'block')

# ================= restore at every start =================
R5 = repo('restore5')
DAYS = os.path.join(KIT, 'daylog')


def dl(*args, cwd=R5):
    r = subprocess.run([sys.executable, DL] + list(args), capture_output=True, text=True, cwd=cwd, env=ENV)
    return r.stdout.strip()


STATE5 = dl('state-path', '--repo', 'restore5')
open(STATE5, 'w').write('# Orchestrator state: restore5\nupdated: 2026-11-09 10:00\nbranch: feat-labels\n'
                        'next command: start the validator for the label count item\ncurrent item: Label count | bug | state: built\n')
dl('open', '--repo', 'restore5', '--item', 'Bulk edit | feature | state: grilling round 2', '--item', 'Dark mode | feature | state: queued')
ask([{'question': 'Which printer is the default at the press?', 'options': [{'label': 'Zebra'}, {'label': 'Epson'}]}], {'answers': {}}, cwd=R5)
ask([{'question': 'Round down or up?', 'options': [{'label': 'Down'}]}], {'answers': {'Round down or up?': 'Down'}}, cwd=R5)
hook(dict(hook_event_name='SubagentStop', session_id='s5', cwd=R5, agent_type='validator',
          last_assistant_message='Checked.\nVERDICT: PASS | Label count | 48 tests'))


def restored(source, cwd=R5):
    o = start(source, cwd=cwd)
    return o['hookSpecificOutput']['additionalContext'] if o else ''


for src in ('startup', 'compact', 'resume', 'clear'):
    c = restored(src)
    check('%s: gives the state file' % src, 'next command: start the validator for the label count item' in c
          and 'branch: feat-labels' in c and STATE5 in c)
    check('%s: gives the day log open items' % src, '- Bulk edit | feature | state: grilling round 2' in c
          and '- Dark mode | feature | state: queued' in c)
    check('%s: gives the open question and the latest finding' % src, 'Which printer is the default at the press?' in c
          and '-validator.md' in c and 'Raise open questions before new work' in c)
    check('%s: lead line names the source; no /clear text' % src, c.startswith('Restored at session start (%s) (Sttark orchestrator):' % src)
          and 'after /clear' not in c)
    check('%s: each part once (no duplicate text)' % src, c.count('branch: feat-labels') == 1 and c.count('Bulk edit | feature') == 1
          and c.count('Which printer is the default at the press?') == 1 and c.count('Raise open questions before new work') == 1)
    check('%s: the answered question is history, not restored' % src, 'Round down or up?' not in c)

# two hook entries for one start: one block in all
payload = json.dumps(dict(hook_event_name='SessionStart', session_id='twin1', source='compact', cwd=R5))
procs = [subprocess.Popen([sys.executable, DL, '--hook'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=ENV)
         for _ in range(3)]
outs = [p_.communicate(payload)[0] for p_ in procs]
check('three entries for one start (parallel): the block comes once',
      sum(1 for o in outs if o.strip()) == 1 and ''.join(outs).count('branch: feat-labels') == 1
      and ''.join(outs).count('Which printer is the default at the press?') == 1)
r1 = hook(dict(hook_event_name='SessionStart', session_id='twin2', source='startup', cwd=R5))
r2 = hook(dict(hook_event_name='SessionStart', session_id='twin2', source='startup', cwd=R5))
check('two entries one after the other: the second says nothing', r1 is not None and r2 is None)
ask([{'question': 'A new question after the first block?', 'options': []}], {'answers': {}}, cwd=R5)
r3 = hook(dict(hook_event_name='SessionStart', session_id='twin2', source='startup', cwd=R5))
check('the same session and source with new text is not held back', r3 is not None and 'A new question after the first block?' in
      r3['hookSpecificOutput']['additionalContext'])
check('a start with no session id is never held back (cannot tell two starts apart)',
      hook(dict(hook_event_name='SessionStart', source='startup', cwd=R5)) is not None
      and hook(dict(hook_event_name='SessionStart', source='startup', cwd=R5)) is not None)

# the cap
R6 = repo('restore6')
STATE6 = dl('state-path', '--repo', 'restore6', cwd=R6)
open(STATE6, 'w').write('# Orchestrator state: restore6\n' + ''.join('line %03d of the state file %s\n' % (i, 'z' * 60) for i in range(400)))
dl('open', '--repo', 'restore6', *sum((['--item', 'Open item %03d | feature | state: %s' % (i, 'q' * 80)] for i in range(80)), []), cwd=R6)
for i in range(12):
    ask([{'question': 'Big restore question %d? %s' % (i, 'y' * 700), 'options': [{'label': 'A'}]}], {'answers': {}}, cwd=R6)
for src in ('startup', 'compact', 'resume', 'clear'):
    c = restored(src, cwd=R6)
    check('cap (%s): the whole restore is at most 6,000 characters' % src, 0 < len(c) <= 6000)
    check('cap (%s): the cut state file says where the rest is' % src, 'line 000 of the state file' in c
          and 'line 399 of the state file' not in c and STATE6 in c and 'cut' in c.lower())
    check('cap (%s): the cut open items say where the rest is' % src, 'Open item 000' in c and 'Open item 079' not in c
          and 'more open items' in c)
    check('cap (%s): the open questions still come, the oldest first' % src, 'Big restore question 0?' in c)
big = ''.join('x%d ' % i for i in range(30000))
open(STATE6, 'w').write(big)
check('cap: a state file of one huge line is cut too', 0 < len(restored('startup', cwd=R6)) <= 6000)

# missing or broken files never crash a hook
R7 = repo('restore7')
STATE7 = dl('state-path', '--repo', 'restore7', cwd=R7)
dl('open', '--repo', 'restore7', '--item', 'Only open item | feature | state: x', cwd=R7)
c = restored('startup', cwd=R7)
check('missing: no state file and no open items file: the day log open items still come, no State file part',
      'Only open item' in c and 'State file' not in c and 'Pending with' not in c and 'Raise open questions' not in c)
os.makedirs(STATE7 + '.dir')
os.rename(STATE7 + '.dir', STATE7)
check('broken: the state file is a folder: no crash, the open items still come', 'Only open item' in restored('startup', cwd=R7))
os.rmdir(STATE7)
open(STATE7, 'wb').write(b'\xff\xfe\x00\x01 binary \xc3(')
check('broken: the state file is binary: no crash, the open items still come', 'Only open item' in restored('resume', cwd=R7))
open(os.path.join(STATES, 'restore7.pending.md'), 'wb').write(b'\xff\xfe\x00 garbage \x80')
check('broken: the pending file is garbage: no crash, the open items still come', 'Only open item' in restored('compact', cwd=R7))
ask([{'question': 'Question of restore seven?', 'options': []}], {'answers': {}}, cwd=R7)   # makes the open items file
open(dfile('restore7') or os.path.join(STATES, 'restore7.open.json'), 'wb').write(b'\xff\xfe\x00 garbage \x80')
check('broken: the open items file is garbage: no crash, the day log open items still come', 'Only open item' in restored('clear', cwd=R7))
open(STATE7, 'w').write('# Orchestrator state: restore7\nnext command: State seven is fine\n')
os.rename(os.path.join(DAYS, '2026-11-09.md'), os.path.join(DAYS, '2026-11-09.md.keep'))
os.makedirs(os.path.join(DAYS, '2026-11-09.md'))
c = restored('startup', cwd=R7)
check("broken: today's day log is a folder: no crash, the state file still comes, no Open items part",
      'State seven is fine' in c and "Today's open items" not in c)
os.rmdir(os.path.join(DAYS, '2026-11-09.md'))
os.rename(os.path.join(DAYS, '2026-11-09.md.keep'), os.path.join(DAYS, '2026-11-09.md'))
good = open(os.path.join(DAYS, '2026-11-09.md'), 'rb').read()
open(os.path.join(DAYS, '2026-11-09.md'), 'wb').write(b'\xff\xfe\x00 not text \x80')
c = restored('compact', cwd=R7)
check("broken: today's day log is binary: no crash, the state file still comes", 'State seven is fine' in c)
open(os.path.join(DAYS, '2026-11-09.md'), 'wb').write(good)
check('missing, broken: every hook run so far exited 0', all(c_ == 0 for c_ in check_exit))

# the daily clean-up trims a pending file of a repo nobody writes to
KIT2 = os.path.join(tmp, 'kit2')
os.makedirs(os.path.join(KIT2, 'orchestrator', 'state'))
json.dump({'orchestrator': True}, open(os.path.join(KIT2, 'state.json'), 'w'))
ENV2 = dict(ENV, STTARK_KIT_DIR=KIT2, STTARK_KIT_LOG=os.path.join(tmp, 'kit2.log'), STTARK_DAYLOG_DATE='2026-11-10')


def dentry(i, status):
    return '- [2026-11-0%d 10:%02d] asked (AskUserQuestion) | status: %s\n  question: dormant %s %d?\n  options: none\n  answer: %s' % (
        1 + i // 60, i % 60, status, status.split()[0], i, 'ok' if status == 'answered' else 'unanswered')


ents = []
for i in range(70):
    ents.append(dentry(i, 'answered'))
    if i % 10 == 0:
        ents.append(dentry(100 + i, 'unanswered'))
finds = ['- [2026-11-01 10:%02d] validator | item: f%d | full report: /x/f%d.md\n  VERDICT: PASS | f%d | ok' % (i, i, i, i) for i in range(30)]
dp = os.path.join(KIT2, 'orchestrator', 'state', 'dormant.pending.md')
open(dp, 'w').write('# Pending with Cole and findings: dormant\n\n## Pending with Cole\n' + '\n'.join(ents) + '\n\n## Findings\n' + '\n'.join(finds) + '\n')
small = os.path.join(KIT2, 'orchestrator', 'state', 'tidy.pending.md')
open(small, 'w').write('# Pending with Cole and findings: tidy\n\n## Pending with Cole\n' + dentry(1, 'answered') + '\n\n## Findings\n')
os.utime(small, (1000000000, 1000000000))
r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(dict(hook_event_name='SessionStart', session_id='k2', source='startup', cwd=tmp)),
                   capture_output=True, text=True, env=ENV2)
dt = open(dp).read()
dpend = dt.split('## Findings')[0]
check('clean-up: pending.md of another repo keeps all 7 open entries', r.returncode == 0 and dpend.count('status: unanswered') == 7)
check('clean-up: pending.md keeps the last 50 answered, the older 20 go to the archive',
      dpend.count('status: answered') == 50 and 'dormant answered 19?' not in dpend and 'dormant answered 20?' in dpend
      and 'dormant answered 69?' in dpend and 'dormant answered 19?' in open(os.path.join(KIT2, 'orchestrator', 'state', 'dormant.archive.md')).read())
check('clean-up: the Findings section keeps its last 20', dt.split('## Findings')[1].count('\n- [') == 20 and 'f29' in dt and ' f9 ' not in dt)
check('clean-up: a pending.md that is within the limits is not rewritten', int(os.path.getmtime(small)) == 1000000000)

# ---- off switch and errors ----
json.dump({'orchestrator': False}, open(os.path.join(KIT, 'state.json'), 'w'))
before = json.dumps(openq(), sort_keys=True)
before_p = pending()
ask([{'question': 'Off switch?', 'options': []}], {'answers': {}})
hook(dict(hook_event_name='SubagentStop', session_id='s1', cwd=BINS, agent_type='Explore', last_assistant_message='off switch report'))
check('switch off: nothing saved', json.dumps(openq(), sort_keys=True) == before and pending() == before_p)
json.dump({'orchestrator': True}, open(os.path.join(KIT, 'state.json'), 'w'))
r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion',
                   tool_input='bad', tool_response=None, cwd=BINS)), capture_output=True, text=True, env=ENV)
check('bad input: exit 0', r.returncode == 0)
check('all capture hook runs exited 0', all(c == 0 for c in check_exit))

shutil.rmtree(tmp, ignore_errors=True)
print('\n%d passed, %d failed' % (len(passed), len(failed)))
sys.exit(1 if failed else 0)
