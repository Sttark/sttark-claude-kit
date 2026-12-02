"""Test the automatic capture of questions and agent findings (Resources/hooks/daylog.py hooks) and the restore
at every start (startup, clear, compact, resume: the state file, today's Open items, the pending questions and
the latest findings), on copies only: a temp kit folder, a temp log, temp git repos and fake transcripts. No model
calls. Run: /usr/bin/python3 tools/capture-test.py"""
import json, os, shutil, subprocess, sys, tempfile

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
ENV = dict(os.environ, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_DAYLOG_DATE='2026-11-09',
           HOME=os.path.join(tmp, 'home'), STTARK_TRASH_DIR=os.path.join(tmp, 'trash'))   # a temp HOME and Trash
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


def ask(questions, response, cwd=BINS):
    return hook(dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion', session_id='s1', cwd=cwd,
                     tool_input={'questions': questions}, tool_response=response))


# ---- 1. AskUserQuestion ----
Q1 = {'question': 'Should the label count round down or up?', 'header': 'Rounding',
      'options': [{'label': 'Down', 'description': 'whole labels only'}, {'label': 'Up', 'description': 'never short'}]}
ask([Q1], {'questions': [Q1], 'answers': {Q1['question']: 'Down'}})
p = pending()
check('ask: question text verbatim', 'Should the label count round down or up?' in p)
check('ask: options saved', 'Down' in p and 'Up' in p and 'whole labels only' in p)
check('ask: answer saved with a timestamp', 'answer: Down' in p and '2026-11-09' in p)
check('ask: in the Pending with Cole section', '## Pending with Cole' in p)
Q2 = {'question': 'Drop the dark mode toggle?', 'options': [{'label': 'Yes'}, {'label': 'No'}]}
ask([Q2], {'questions': [Q2], 'answers': {}})
check('ask: no answer saved as unanswered', 'Drop the dark mode toggle?' in pending() and 'unanswered' in pending())
Q3 = {'question': 'String shaped answer?', 'options': [{'label': 'A'}]}
ask([Q3], 'User has answered your questions: "String shaped answer?"="A". You can now continue.')
check('ask: string tool response answer found', 'answer: A' in pending())
ask([{'question': 'Denied one?', 'options': []}], 'The user doesn\'t want to proceed with this tool use.')
check('ask: a denied or odd response is unanswered', 'Denied one?' in pending())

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

# ---- 3. plain-text questions at Stop ----
msg = 'Here is the plan.\nIt has three steps.\n\nWhat I need from you:\n- Which printer is the default?\n- Is Friday the deadline?'
hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS, transcript_path=transcript('t2.jsonl', msg)))
p = pending()
check('stop: What I need from you text saved', 'Which printer is the default?' in p and 'Is Friday the deadline?' in p)
check('stop: saved as unanswered plain text', 'plain text' in p)
n = p.count('Which printer is the default?')
hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS, transcript_path=transcript('t2.jsonl', msg)))
check('stop: same message twice is saved once', pending().count('Which printer is the default?') == n)
hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS,
          transcript_path=transcript('t3.jsonl', 'Done with the fix.\nShould I also update the docs?')))
check('stop: a question line alone is saved', 'Should I also update the docs?' in pending())
before = pending()
hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS, transcript_path=transcript('t4.jsonl', 'All done. No questions.')))
check('stop: no question, nothing saved', pending() == before)
check('stop: missing transcript does not crash', hook(dict(hook_event_name='Stop', session_id='s1', cwd=BINS,
                                                          transcript_path='/nonexistent/x.jsonl')) is None)

# ---- 4. resolution on the next prompt ----
hook(dict(hook_event_name='UserPromptSubmit', session_id='s1', cwd=BINS, prompt='Use the Zebra. ' + 'x' * 400))
p = pending()
check('prompt: plain-text entries marked answered in prompt at HH:MM',
      'answered in prompt at ' in p and p.count('answered in prompt at ') == 4)
check('prompt: first 300 chars of the prompt saved, not more', 'Use the Zebra. ' + 'x' * 285 in p and 'x' * 286 not in p)
check('prompt: unanswered AskUserQuestion entries are resolved too (4 entries in all)', 'Drop the dark mode toggle?' in p and 'status: unanswered' not in p)

# ---- 5. SessionStart restore ----
SIDS = iter(range(1, 10000))


def start(source, cwd=BINS):
    # a new session id each time: the same session, source and text twice count as one start (two hook entries)
    return hook(dict(hook_event_name='SessionStart', session_id='n%d' % next(SIDS), source=source, cwd=cwd))


out = start('clear')
ctx = out['hookSpecificOutput']['additionalContext'] if out else ''
check('clear: Pending with Cole injected', 'Pending with Cole' in ctx and 'Drop the dark mode toggle?' in ctx)
check('clear: findings pointers injected', 'findings' in ctx and '-validator.md' in ctx)
check('clear: the instruction is there', 'Raise unanswered items before new work' in ctx)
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
check('cap: unanswered items come first', 'Big question' in ctx)

# ---- keep every open item and the last 50 answered, archive the rest ----
for i in range(60):
    ask([{'question': 'Many %d?' % i, 'options': []}], {'answers': {'Many %d?' % i: 'ok'}})
p = pending()
pend_part = p.split('## Findings')[0]
check('keep: all 15 open items stay, whatever their age', pend_part.count('status: unanswered') == 15)
check('keep: the last 50 answered entries stay, no more', pend_part.count('\n- [') - 15 == 50)
arch = os.path.join(STATES, 'bins.archive.md')
check('keep: older answered entries moved to the archive file', os.path.exists(arch) and 'Many 0?' in open(arch).read()
      and 'Many 0?' not in p and 'Many 59?' in p and 'Many 10?' in p and 'Many 9?' not in p)
check('keep: no open item went to the archive', 'status: unanswered' not in open(arch).read())

# ---- 7. worktree uses the main repo name ----
ask([{'question': 'Worktree question?', 'options': []}], {'answers': {'Worktree question?': 'yes'}}, cwd=WT)
check('worktree: saved under the main repo name', 'Worktree question?' in pending('mainrepo')
      and not os.path.exists(os.path.join(STATES, 'feature-wt.pending.md')))
check('worktree: restore from the worktree', 'Worktree question?' in (start('clear', cwd=WT) or {'hookSpecificOutput': {'additionalContext': ''}})['hookSpecificOutput']['additionalContext'])

# ================= round 2 =================
R2 = repo('round2')
FD2 = os.path.join(STATES, 'round2', 'findings')


def stop_text(text, cwd=R2, name='t'):
    n = [0]
    return hook(dict(hook_event_name='Stop', session_id='s2', cwd=cwd, transcript_path=transcript('r2-%s.jsonl' % name, text)))


def prompt(text, cwd=R2):
    return hook(dict(hook_event_name='UserPromptSubmit', session_id='s2', cwd=cwd, prompt=text))


def ask2(questions, response, event='PostToolUse'):
    return hook(dict(hook_event_name=event, tool_name='AskUserQuestion', session_id='s2', cwd=R2,
                     tool_input={'questions': questions}, tool_response=response))


# ---- P1: only a typed prompt resolves ----
stop_text('Plan ready.\nWhich branch should I use?', name='p1')
NOT_TYPED = ['/clear', '/loop 5m check', 'Result <task-notification> agent done </task-notification>', '<agent-message from=x>hi</agent-message>',
             'Another Claude session sent a message: do x', '[SYSTEM NOTIFICATION] build done', '<side-sessions-event>x</side-sessions-event>',
             '<ci-monitor-event>x</ci-monitor-event>', '<scheduled-task name=a>x</scheduled-task>',
             '<command-name>/foo</command-name>', '', '   \n ']
for t in NOT_TYPED:
    prompt(t)
check('P1: no non-typed prompt resolves anything (%d kinds)' % len(NOT_TYPED), 'answered in prompt' not in pending('round2'))
prompt('Use main.')
check('P1: a typed prompt resolves', 'answered in prompt at ' in pending('round2') and 'Use main.' in pending('round2'))

# ---- P2-a: string answers ----
QA = [{'question': 'Q1 ship it?', 'options': [{'label': 'A1'}]}, {'question': 'Q2 when?', 'options': [{'label': 'A2'}]}]
ask2(QA, 'The user answered: "Q1 ship it?"="A1", "Q2 when?"="A2". Read the answers carefully and continue.')
p = pending('round2')
check('P2-a: "The user answered:" form, two answers', 'answer: A1\n' in p and 'answer: A2\n' in p)
QB = [{'question': 'QB1 ok?', 'options': []}, {'question': 'QB2 where?', 'options': []}]
ask2(QB, 'User has answered your questions: "QB1 ok?"="yes, but \\"only\\" on Fridays", "QB2 where?"="if we did not make this branch, then just steal it". You can now continue.')
p = pending('round2')
check('P2-a: answer with commas and escaped quotes kept whole', 'answer: yes, but \\"only\\" on Fridays\n' in p)
check('P2-a: unescaped comma answer, last one, ends at the final ". "', 'answer: if we did not make this branch, then just steal it\n' in p)
ask2([{'question': 'QC1 who?', 'options': []}], 'Your questions have been answered: "QC1 who?"="she said "no", then left". Continue.')
check('P2-a: "Your questions have been answered:" with embedded quotes', 'answer: she said "no", then left\n' in pending('round2'))
ask2([{'question': 'QD1 dict?', 'options': []}], {'answers': {'QD1 dict?': 'dict wins'}})
check('P2-a: dict path still first', 'answer: dict wins' in pending('round2'))
ask2([{'question': 'QE unanswered?', 'options': []}], {'answers': {}})
prompt('Yes do QE.')
pe = pending('round2')
check('P2-a: an unanswered AskUserQuestion entry is resolved by the next typed prompt',
      'QE unanswered?' in pe and 'Yes do QE.' in pe.split('QE unanswered?')[1])

# ---- P2-b: empty agent_type ----
n0 = len(os.listdir(FD2)) if os.path.isdir(FD2) else 0
for at in ('', None):
    d = dict(hook_event_name='SubagentStop', session_id='s2', cwd=R2, last_assistant_message='prompt suggestion text')
    if at is not None:
        d['agent_type'] = at
    hook(d)
check('P2-b: empty or missing agent_type saves nothing', (len(os.listdir(FD2)) if os.path.isdir(FD2) else 0) == n0
      and 'prompt suggestion text' not in pending('round2'))

# ---- P2-c: noisy question detection ----
before = pending('round2')
for i, t in enumerate(['Fixed.\n```\nx = a if b else c  # why?\n```\nDone.', '## Why did it fail?\nBecause of x.',
                       'What I need from you: nothing. All done.', 'What I need from you\n- Nothing now', 'What I need from you:\nNone.',
                       '| Q | A |\n| why? | because? |', '> quoted question?\nok', '`only code?`\nok']):
    stop_text(t, name='c%d' % i)
check('P2-c: fenced, heading, table, quote, inline-code and "nothing" cases save no entry', pending('round2') == before)
stop_text('All good.\nWhich do you want next?', name='cr')
check('P2-c: a real closing question is still saved', 'Which do you want next?' in pending('round2'))

# ---- P2-d: PostToolUseFailure ----
ask2([{'question': 'Esc question?', 'options': [{'label': 'Y'}]}], None, event='PostToolUseFailure')
check('P2-d: PostToolUseFailure saved as unanswered', 'Esc question?' in pending('round2')
      and 'answer: unanswered' in pending('round2').split('Esc question?')[1].split('\n- [')[0])

# ---- P3: double capture ----
ask2([{'question': 'Which colour for the button?', 'options': []}], {'answers': {}})
stop_text('Done.\nWhich colour for the button?', name='dc')
check('P3: plain-text copy of an open AskUserQuestion is not saved again', pending('round2').count('Which colour for the button?') == 1)

# ---- P3: pruning ----
os.makedirs(FD2, exist_ok=True)
for i in range(60):
    open(os.path.join(FD2, '2020010100%04d-old.md' % i), 'w').write('x')
hook(dict(hook_event_name='SubagentStop', session_id='s2', cwd=R2, agent_type='Explore', last_assistant_message='new report'))
fs = sorted(os.listdir(FD2))
check('P3: findings folder keeps the newest 50', len(fs) == 50 and any(f.endswith('-Explore.md') for f in fs) and '202001010000000-old.md' not in fs)
arch = os.path.join(STATES, 'round2.archive.md')
open(arch, 'w').write(''.join('(Pending with Cole)\n- [2020-01-01 00:00] old %d\n  body\n' % i for i in range(600)))
for i in range(70):
    ask2([{'question': 'overflow %d?' % i, 'options': []}], {'answers': {'overflow %d?' % i: 'ok'}})
a = open(arch).read()
check('P3: archive capped at the newest 500 entries', a.count('\n- [') + (1 if a.startswith('- [') else 0) == 500 and 'old 0\n' not in a and 'old 599' in a)

# ---- P3: resolve with nothing open does not lock or rewrite ----
R3 = repo('round3')
prompt('hello', cwd=R3)
check('P3: no pending file, no lock file made', not os.path.exists(os.path.join(STATES, 'round3.pending.md.lock'))
      and not os.path.exists(os.path.join(STATES, 'round3.pending.md')))
ask([{'question': 'done q?', 'options': []}], {'answers': {'done q?': 'k'}}, cwd=R3)
pp = os.path.join(STATES, 'round3.pending.md')
os.utime(pp, (1000000000, 1000000000))
prompt('another prompt', cwd=R3)
check('P3: nothing open, file not rewritten', int(os.path.getmtime(pp)) == 1000000000)

# ---- P3: transcript fallback ----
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
hook(dict(hook_event_name='Stop', session_id='s4', cwd=R4, transcript_path=tr_lines('f1.jsonl', rows)))
check('P3: a turn with no new text saves nothing (old text is not re-read)', pending('round4') == '')
rows2 = rows[:3] + [('assistant', [{'type': 'text', 'text': 'New turn.\nNew question here?'}])]
hook(dict(hook_event_name='Stop', session_id='s4', cwd=R4, transcript_path=tr_lines('f2.jsonl', rows2)))
check('P3: text after the last typed message is saved', 'New question here?' in pending('round4') and 'Old question' not in pending('round4'))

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
    check('%s: gives the pending question and the latest finding' % src, 'Which printer is the default at the press?' in c
          and '-validator.md' in c and 'Raise unanswered items before new work' in c)
    check('%s: lead line names the source; no /clear text' % src, c.startswith('Restored at session start (%s) (Sttark orchestrator):' % src)
          and 'after /clear' not in c)
    check('%s: each part once (no duplicate text)' % src, c.count('branch: feat-labels') == 1 and c.count('Bulk edit | feature') == 1
          and c.count('Which printer is the default at the press?') == 1 and c.count('Pending with Cole (saved') == 1)
check('the unanswered question comes before the answered one', restored('startup').index('Which printer') < restored('startup').index('Round down or up?'))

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
    check('cap (%s): the pending questions still come, unanswered first' % src, 'Big restore question 11?' in c or 'Big restore question 0?' in c)
big = ''.join('x%d ' % i for i in range(30000))
open(STATE6, 'w').write(big)
check('cap: a state file of one huge line is cut too', 0 < len(restored('startup', cwd=R6)) <= 6000)

# missing or broken files never crash a hook
R7 = repo('restore7')
STATE7 = dl('state-path', '--repo', 'restore7', cwd=R7)
dl('open', '--repo', 'restore7', '--item', 'Only open item | feature | state: x', cwd=R7)
c = restored('startup', cwd=R7)
check('missing: no state file and no pending file: the open items still come, no State file part',
      'Only open item' in c and 'State file' not in c and 'Pending with Cole' not in c)
os.makedirs(STATE7 + '.dir')
os.rename(STATE7 + '.dir', STATE7)
check('broken: the state file is a folder: no crash, the open items still come', 'Only open item' in restored('startup', cwd=R7))
os.rmdir(STATE7)
open(STATE7, 'wb').write(b'\xff\xfe\x00\x01 binary \xc3(')
check('broken: the state file is binary: no crash, the open items still come', 'Only open item' in restored('resume', cwd=R7))
open(os.path.join(STATES, 'restore7.pending.md'), 'wb').write(b'\xff\xfe\x00 garbage \x80')
check('broken: the pending file is garbage: no crash, the open items still come', 'Only open item' in restored('compact', cwd=R7))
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


def pentry(i, status, section='asked'):
    return '- [2026-11-0%d 10:%02d] asked (AskUserQuestion) | status: %s\n  question: dormant %s %d?\n  options: none\n  answer: %s' % (
        1 + i // 60, i % 60, status, status.split()[0], i, 'ok' if status == 'answered' else 'unanswered')


ents = []
for i in range(70):
    ents.append(pentry(i, 'answered'))
    if i % 10 == 0:
        ents.append(pentry(100 + i, 'unanswered'))
finds = ['- [2026-11-01 10:%02d] validator | item: f%d | full report: /x/f%d.md\n  VERDICT: PASS | f%d | ok' % (i, i, i, i) for i in range(30)]
dp = os.path.join(KIT2, 'orchestrator', 'state', 'dormant.pending.md')
open(dp, 'w').write('# Pending with Cole and findings: dormant\n\n## Pending with Cole\n' + '\n'.join(ents) + '\n\n## Findings\n' + '\n'.join(finds) + '\n')
small = os.path.join(KIT2, 'orchestrator', 'state', 'tidy.pending.md')
open(small, 'w').write('# Pending with Cole and findings: tidy\n\n## Pending with Cole\n' + pentry(1, 'answered') + '\n\n## Findings\n')
os.utime(small, (1000000000, 1000000000))
r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(dict(hook_event_name='SessionStart', session_id='k2', source='startup', cwd=tmp)),
                   capture_output=True, text=True, env=ENV2)
dt = open(dp).read()
dpend = dt.split('## Findings')[0]
check('clean-up: pending.md of another repo keeps all 7 open items', r.returncode == 0 and dpend.count('status: unanswered') == 7)
check('clean-up: pending.md keeps the last 50 answered, the older 20 go to the archive',
      dpend.count('status: answered') == 50 and 'dormant answered 19?' not in dpend and 'dormant answered 20?' in dpend
      and 'dormant answered 69?' in dpend and 'dormant answered 19?' in open(os.path.join(KIT2, 'orchestrator', 'state', 'dormant.archive.md')).read())
check('clean-up: the Findings section keeps its last 20', dt.split('## Findings')[1].count('\n- [') == 20 and 'f29' in dt and ' f9 ' not in dt)
check('clean-up: a pending.md that is within the limits is not rewritten', int(os.path.getmtime(small)) == 1000000000)

# ---- off switch and errors ----
json.dump({'orchestrator': False}, open(os.path.join(KIT, 'state.json'), 'w'))
before = pending()
ask([{'question': 'Off switch?', 'options': []}], {'answers': {}})
check('switch off: nothing saved', pending() == before)
json.dump({'orchestrator': True}, open(os.path.join(KIT, 'state.json'), 'w'))
r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(dict(hook_event_name='PostToolUse', tool_name='AskUserQuestion',
                   tool_input='bad', tool_response=None, cwd=BINS)), capture_output=True, text=True, env=ENV)
check('bad input: exit 0', r.returncode == 0)
check('all capture hook runs exited 0', all(c == 0 for c in check_exit))

shutil.rmtree(tmp, ignore_errors=True)
print('\n%d passed, %d failed' % (len(passed), len(failed)))
sys.exit(1 if failed else 0)
