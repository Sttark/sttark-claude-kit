"""Test the day log (Resources/hooks/daylog.py), its hooks, the restore at every start, the clean-up of old day
logs and findings (to a test Trash), the inline-guard exemption and the install (install-hooks.py, also that an
old rotation hook entry and an old clear-only restore entry go), on copies only: a temp kit folder, a temp log,
a temp Trash, temp git repos, fake transcripts and a temp HOME. No model calls.
Run: /usr/bin/python3 tools/daylog-test.py"""
import json, os, shutil, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, 'Resources', 'hooks')
DL = os.path.join(HOOKS, 'daylog.py')
GUARD = os.path.join(HOOKS, 'inline-guard.py')
passed, failed = [], []


def check(name, ok, detail=''):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok or not detail else '\n' + detail))


tmp = tempfile.mkdtemp(prefix='daylog-test-')
KIT = os.path.join(tmp, 'kit')
LOG = os.path.join(tmp, 'kit.log')
os.makedirs(KIT)
# a temp HOME and Trash in the base environment too: a hook run here must never reach the real ~/.Trash
ENV = dict(os.environ, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_DAYLOG_DATE='2026-11-09',
           HOME=os.path.join(tmp, 'envhome'), STTARK_TRASH_DIR=os.path.join(tmp, 'envtrash'))
os.makedirs(ENV['HOME'])


def switch(on):
    p = os.path.join(KIT, 'state.json')
    try:
        st = json.load(open(p))
    except (OSError, ValueError):
        st = {}
    st['orchestrator'] = on
    json.dump(st, open(p, 'w'))


def git_repo(name):
    p = os.path.join(tmp, name)
    os.makedirs(p)
    subprocess.run(['git', '-C', p, 'init', '-q'], check=True, capture_output=True)
    return p


BINS, LABELS = git_repo('bins'), git_repo('labels')
NOREPO = os.path.join(tmp, 'norepo')
os.makedirs(NOREPO)


def cli(*args, cwd=NOREPO, env=None):
    r = subprocess.run([sys.executable, DL] + list(args), capture_output=True, text=True, cwd=cwd, env=env or ENV)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def day(d='2026-11-09'):
    p = os.path.join(KIT, 'daylog', d + '.md')
    return open(p).read() if os.path.exists(p) else None


def hook(data, env=None):
    r = subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(data), capture_output=True, text=True,
                       env=env or ENV)
    return json.loads(r.stdout) if r.stdout.strip() else None


def log():
    return open(LOG).read().splitlines() if os.path.exists(LOG) else []


# ---- the file ----
rc, out, err = cli('add', '--repo', 'bins', '--kind', 'done', '--text', 'Fix label count rounding | bug | PASS | evidence: 48 tests | pr: u | asana: none')
check('add exits 0 with one line', rc == 0 and out.count('\n') == 0 and 'bins' in out and err == '')
t = day()
check('template: header, asana line, repo section, Done', t.startswith('# Day log 2026-11-09\nasana-synced: no\n\n## bins\n### Done\n- ')
      and t.endswith('| Fix label count rounding | bug | PASS | evidence: 48 tests | pr: u | asana: none\n'))
import re
check('line has HH:MM time', re.search(r'^- \d\d:\d\d \| Fix label', t, re.M) is not None)
cli('add', '--repo', 'bins', '--kind', 'dropped', '--text', 'Dark mode toggle | why: not needed now | by: you')
cli('add', '--repo', 'bins', '--kind', 'decision', '--text', 'Label counts round down | why: whole labels | by: you')
cli('add', '--repo', 'bins', '--kind', 'kicked', '--text', 'Bin search filter | feature | FAIL | gap: empty query | retry: yes')
rc, _, _ = cli('open', '--repo', 'bins', '--item', 'Bulk edit | feature | state: grilling round 2')
heads = re.findall(r'^### (.*)$', day(), re.M)
check('subsections in order whatever the write order', heads == ['Done', 'Kicked back', 'Decisions', 'Dropped', 'Open'])
check('each kind lands in its subsection', '### Kicked back\n- ' in day() and '### Decisions\n- ' in day()
      and '### Dropped\n- ' in day() and '### Open\n- Bulk edit | feature | state: grilling round 2\n' in day())
cli('open', '--repo', 'bins', '--item', 'A | x | state: s', '--item', 'B | y | state: t')
check('open replaces the list', day().split('### Open\n')[1] == '- A | x | state: s\n- B | y | state: t\n')
cli('open', '--repo', 'bins')
check('open with no item clears the list', '### Open' not in day())
cli('add', '--kind', 'done', '--text', 'Loose | chore | PASS | evidence: e', cwd=LABELS)
cli('add', '--kind', 'decision', '--text', 'D | why: w | by: you')
cli('add', '--kind', 'done', '--text', 'Rel | chore | PASS | evidence: e', cwd=os.path.join(LABELS))
check('--repo defaults to the cwd repo', '## labels\n### Done\n- ' in day())
check('outside a repo: General, and it comes last', re.findall(r'^## (.*)$', day(), re.M) == ['bins', 'labels', 'General'])
rc, out, err = cli('add', '--kind', 'done', '--text', '   ')
check('empty text is an error on stderr, exit 1', rc == 1 and out == '' and 'empty' in err)
rc, out, err = cli('add', '--kind', 'bogus', '--text', 'x')
check('bad kind: exit 1, stderr', rc == 1 and err != '')
rc, out, err = cli('nope')
check('bad command: exit 1', rc == 1 and err != '')
p = cli('path')[1]
check('path prints today\'s file', p == os.path.join(KIT, 'daylog', '2026-11-09.md'))
check('path of a new day with --create makes the file',
      cli('path', '--create', env=dict(ENV, STTARK_DAYLOG_DATE='2026-11-12'))[1].endswith('2026-11-12.md')
      and day('2026-11-12') == '# Day log 2026-11-12\nasana-synced: no\n')
os.remove(os.path.join(KIT, 'daylog', '2026-11-12.md'))
rc, out, _ = cli('show', '--repo', 'labels')
check('show --repo prints one section', rc == 0 and out.startswith('## labels') and 'bins' not in out and 'General' not in out)
cli('open', '--repo', 'labels', '--item', 'X | feature | state: s')
check('show --open prints the Open items', cli('show', '--open', '--repo', 'labels')[1] == '- X | feature | state: s')
check('show --open, cwd repo default', cli('show', '--open', cwd=LABELS)[1] == '- X | feature | state: s')
check('show: whole file', cli('show')[1].startswith('# Day log 2026-11-09') and '## General' in cli('show')[1])
check('show --open with nothing', cli('show', '--open', '--repo', 'zzz')[1] == 'No open items.')
sp = cli('state-path', '--repo', 'bins')[1]
check('state-path', sp == os.path.join(KIT, 'orchestrator', 'state', 'bins.md') and os.path.isdir(os.path.dirname(sp)))
check('state-path defaults to the cwd repo', cli('state-path', cwd=LABELS)[1].endswith('state/labels.md'))

# ---- synced ----
rc, out, err = cli('synced', '2026-11-09')
t = day()
check('synced sets asana-synced: yes for that day and keeps the lines',
      rc == 0 and 'asana-synced: yes' in t and 'Fix label count rounding' in t and '## General' in t and '2026-11-09' in out)
check('synced twice is harmless', cli('synced', '2026-11-09')[0] == 0 and day().count('asana-synced: yes') == 1)
rc, out, err = cli('synced', '2026-10-01')
check('synced on a day with no file fails and creates nothing', rc == 1 and 'no day log' in err.lower() and day('2026-10-01') is None)
check('synced rejects a bad date', cli('synced', 'tomorrow')[0] == 1 and cli('synced')[0] == 1)
cli('add', '--repo', 'bins', '--kind', 'decision', '--text', 'D2 | why: w | by: you')
check('a decision after synced keeps the flag', 'asana-synced: yes' in day())
cli('add', '--repo', 'bins', '--kind', 'done', '--text', 'After sync | chore | PASS | evidence: e')
check('add Done after synced: that repo is not synced, the others stay', 'asana-synced: labels' in day() and 'asana-synced: yes' not in day())
odd = os.path.join(KIT, 'daylog', '2026-13-45.md')
open(odd, 'w').write('# Day log 2026-13-45\nasana-synced: no\n')
rc, _, err = cli('synced', '2026-13-45')
check('synced rejects an impossible date even when a file exists', rc == 1 and 'YYYY-MM-DD' in err and 'no' in open(odd).read())
os.remove(odd)

# ---- synced per repo ----
E15 = dict(ENV, STTARK_DAYLOG_DATE='2026-11-15')
cli('add', '--repo', 'alpha', '--kind', 'done', '--text', 'A1 | chore | PASS | evidence: e', env=E15)
cli('add', '--repo', 'beta', '--kind', 'done', '--text', 'B1 | chore | PASS | evidence: e', env=E15)
cli('add', '--repo', 'beta', '--kind', 'decision', '--text', 'D | why: w | by: you', env=E15)
d15 = lambda: day('2026-11-15')
check('per repo: a new day says no', 'asana-synced: no' in d15())
rc, out, err = cli('synced', '2026-11-15', '--repo', 'alpha')
check('per repo: synced --repo A marks only A', rc == 0 and 'asana-synced: alpha\n' in d15(), out + err + d15())
cli('add', '--repo', 'beta', '--kind', 'done', '--text', 'B2 | chore | PASS | evidence: e', env=E15)
check('per repo: a Done in B leaves A synced', 'asana-synced: alpha\n' in d15(), d15())
cli('add', '--repo', 'alpha', '--kind', 'done', '--text', 'A2 | chore | PASS | evidence: e', env=E15)
check('per repo: a Done in A takes A out', 'asana-synced: no\n' in d15(), d15())
rc, out, err = cli('synced', '2026-11-15', '--repo', 'alpha', '--repo', 'beta')
check('per repo: two --repo flags mark both, line says yes', rc == 0 and 'asana-synced: yes\n' in d15(), d15())
cli('add', '--repo', 'gamma', '--kind', 'done', '--text', 'G1 | chore | PASS | evidence: e', env=E15)
check('per repo: a new repo with Done after yes is not synced, A and B stay', 'asana-synced: alpha, beta\n' in d15(), d15())
cli('add', '--repo', 'alpha', '--kind', 'done', '--text', 'A3 | chore | PASS | evidence: e', env=E15)
rc, out, err = cli('synced', '2026-11-15')
check('per repo: no --repo marks every repo with Done entries', rc == 0 and 'asana-synced: yes\n' in d15(), d15())
rc, out, err = cli('synced', '2026-11-15', '--repo', 'nosuch')
check('per repo: a bad --repo fails and changes nothing', rc == 1 and 'nosuch' in err and 'asana-synced: yes\n' in d15())
cli('add', '--repo', 'beta', '--kind', 'decision', '--text', 'D2 | why: w | by: you', env=E15)
check('per repo: a decision keeps the flag', 'asana-synced: yes\n' in d15())
old = os.path.join(KIT, 'daylog', '2026-11-16.md')
open(old, 'w').write('# Day log 2026-11-16\nasana-synced: yes\n\n## alpha\n### Done\n- 10:00 | Old | chore | PASS | evidence: e\n\n## beta\n### Done\n- 10:01 | Old2 | chore | PASS | evidence: e\n')
E16 = dict(ENV, STTARK_DAYLOG_DATE='2026-11-16')
check('old format: yes reads as all repos synced (show keeps it)', 'asana-synced: yes\n' in cli('show', env=E16)[1] + '\n')
cli('add', '--repo', 'beta', '--kind', 'done', '--text', 'New | chore | PASS | evidence: e', env=E16)
check('old format: a Done in beta leaves alpha synced', 'asana-synced: alpha\n' in day('2026-11-16'), day('2026-11-16'))
os.remove(old)

# ---- synced: odd repo names, no Done ----
E17 = dict(ENV, STTARK_DAYLOG_DATE='2026-11-17')
d17 = lambda: day('2026-11-17')
cli('add', '--repo', 'my repo', '--kind', 'done', '--text', 'S1 | chore | PASS | evidence: e', env=E17)
cli('add', '--repo', 'a,b', '--kind', 'done', '--text', 'C1 | chore | PASS | evidence: e', env=E17)
cli('add', '--repo', 'yes', '--kind', 'done', '--text', 'Y1 | chore | PASS | evidence: e', env=E17)
cli('add', '--repo', 'No', '--kind', 'done', '--text', 'N1 | chore | PASS | evidence: e', env=E17)
before = d17()
for bad in ('a,b', 'yes', 'No', 'YES'):
    rc, out, err = cli('synced', '2026-11-17', '--repo', bad, env=E17)
    check('synced rejects the repo name %r, no change' % bad, rc == 1 and err and d17() == before, err)
rc, out, err = cli('synced', '2026-11-17', '--repo', 'my repo', env=E17)
check('synced accepts a repo name with a space', rc == 0 and 'asana-synced: my repo\n' in d17(), out + err + d17())
cli('add', '--repo', 'my repo', '--kind', 'decision', '--text', 'D | why: w | by: you', env=E17)
check('a name with a space survives a later add', 'asana-synced: my repo\n' in d17())
E18 = dict(ENV, STTARK_DAYLOG_DATE='2026-11-18')
cli('add', '--repo', 'alpha', '--kind', 'decision', '--text', 'D | why: w | by: you', env=E18)
b18 = day('2026-11-18')
rc, out, err = cli('synced', '2026-11-18', env=E18)
check('synced with no --repo and no Done entries exits 1 and changes nothing', rc == 1 and 'Done' in err and day('2026-11-18') == b18, err)

# ---- carry forward ----
cli('open', '--repo', 'bins', '--item', 'Carry me | feature | state: grilling')
cli('open', '--repo', 'General', '--item', 'Gen item | chore | state: s')
os.rename(os.path.join(KIT, 'daylog', '2026-11-09.md'), os.path.join(KIT, 'daylog', '2026-11-05.md'))
shutil.copy(os.path.join(KIT, 'daylog', '2026-11-05.md'), os.path.join(KIT, 'daylog', '2026-11-02.md'))
E12 = dict(ENV, STTARK_DAYLOG_DATE='2026-11-12')
cli('add', '--repo', 'bins', '--kind', 'done', '--text', 'New day | chore | PASS | evidence: e', env=E12)
t = day('2026-11-12')
check('new day carries Open items from the latest earlier file, skipping missing days',
      '### Open\n- Carry me | feature | state: grilling\n' in t and '## General\n### Open\n- Gen item' in t)
check('carry-forward leaves Done lines behind', t.count('### Done') == 1 and 'Fix label count' not in t)
check('carry-forward: asana flag starts as no', 'asana-synced: no' in t)
check('show on a day without a file reads the carried items without creating it',
      cli('show', '--open', '--repo', 'bins', env=dict(ENV, STTARK_DAYLOG_DATE='2026-11-13'))[1].startswith('- Carry me')
      and day('2026-11-13') is None)
os.remove(os.path.join(KIT, 'daylog', '2026-11-12.md'))
os.rename(os.path.join(KIT, 'daylog', '2026-11-05.md'), os.path.join(KIT, 'daylog', '2026-11-09.md'))

# ---- lock under parallel writes ----
procs = [subprocess.Popen([sys.executable, DL, 'add', '--repo', 'par', '--kind', 'done', '--text', 'item %d-%d' % (i, j)],
                          env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
         for i in range(5) for j in range(8)]
for pr in procs:
    pr.wait()
mine = re.findall(r'\| item \d-\d$', day(), re.M)
check('40 parallel writes from separate processes: no lost lines', len(mine) == 40 and len(set(mine)) == 40)

# ---- verdict recorder ----
switch(True)
PEND = lambda: json.load(open(os.path.join(KIT, 'state.json'))).get('daylog_pending', {})


def stop_validator(last=None, handback=None, sid='s1', cwd=BINS, agent='validator', final=None):
    d = dict(hook_event_name='SubagentStop', session_id=sid, agent_id='a1', agent_type=agent, cwd=cwd)
    if last is not None:
        d['last_assistant_message'] = last
    if handback is not None or final is not None:
        p = os.path.join(tmp, 'tr%d.jsonl' % len(os.listdir(tmp)))
        with open(p, 'w') as f:
            blocks = [{'type': 'text', 'text': final or 'ok'}]
            if handback is not None:
                blocks.append({'type': 'tool_use', 'name': 'SubagentHandback', 'input': {'message': handback}})
            f.write(json.dumps({'message': {'role': 'assistant', 'content': blocks}}) + '\n')
        d['agent_transcript_path'] = p
    return hook(d)


stop_validator(last='Report\n\nVERDICT: PASS | Pending label thing | 48 tests, page-check ok')
e = PEND()['s1'][0]
check('verdict PASS recorded', e['item'] == 'Pending label thing' and e['verdict'] == 'PASS'
      and e['evidence'] == '48 tests, page-check ok' and e['repo'] == 'bins' and isinstance(e['at'], float))
stop_validator(handback='Findings...\n`VERDICT: FAIL | Bin search filter | empty query returns all bins`\n', sid='s2', cwd=LABELS)
e = PEND()['s2'][0]
check('verdict FAIL recorded from the SubagentHandback message, backticks stripped',
      e['verdict'] == 'FAIL' and e['item'] == 'Bin search filter' and e['evidence'] == 'empty query returns all bins'
      and e['repo'] == 'labels')
stop_validator(final='x\nVERDICT: PASS | From transcript text | ev', sid='s3')
check('verdict from the last transcript text', PEND()['s3'][0]['item'] == 'From transcript text')
before = json.dumps(PEND(), sort_keys=True)
stop_validator(last='All good, no verdict line here.', sid='s4')
stop_validator(last='VERDICT: PASS | Not last | e\nand then more text', sid='s4')
stop_validator(last='VERDICT: PASS | Wrong agent | e', sid='s4', agent='implementer')
check('a report without the verdict line (or not last, or not a validator) records nothing',
      json.dumps(PEND(), sort_keys=True) == before)
check('log: verdict lines', any(l[20:].startswith('daylog verdict s1') for l in log())
      and any('no VERDICT line' in l for l in log()))
stop_validator(last='VERDICT: PASS | pending LABEL thing | newer', sid='s1')
check('same item again replaces, not duplicates', len(PEND()['s1']) == 1 and PEND()['s1'][0]['evidence'] == 'newer')
switch(False)
stop_validator(last='VERDICT: PASS | Switch off | e', sid='s5')
check('switch off: nothing recorded', 's5' not in PEND())
switch(True)

# ---- Stop check ----
def stop(sid='s1', active=False):
    return hook(dict(hook_event_name='Stop', session_id=sid, stop_hook_active=active, cwd=BINS))


check('Stop with no pending item allows', stop('nobody') is None)
out = stop('s1')
check('Stop blocks when the entry is missing, with the command',
      out and out['decision'] == 'block' and out['reason'].startswith('Write the day log entry for pending LABEL thing: claude-daylog add --repo bins --kind done --text ')
      and "'pending LABEL thing | task | PASS | evidence: newer'" in out['reason'])
check('PASS command exact', out['reason'].endswith("claude-daylog add --repo bins --kind done --text 'pending LABEL thing | task | PASS | evidence: newer'"))
out = stop('s2')
check('FAIL item: kind kicked, gap', out and '--repo labels --kind kicked' in out['reason'] and 'FAIL | gap: empty query returns all bins' in out['reason']
      and out['reason'].endswith("--text 'Bin search filter | task | FAIL | gap: empty query returns all bins'"))
cli('add', '--repo', 'bins', '--kind', 'done', '--text', ' Pending Label Thing  | bug | PASS | evidence: ok')
check('Stop allows once written (case and spaces ignored) and drops it', stop('s1') is None and 's1' not in PEND())
cli('add', '--repo', 'labels', '--kind', 'done', '--text', 'Bin search filter | feature | PASS | evidence: wrong section')
check('an entry in the wrong subsection or repo does not count; stop_hook_active still checks and counts as the 2nd block', stop('s2', active=True) is not None)
check('gives up after 2 blocks: allows and drops', stop('s2') is None and 's2' not in PEND())
check('log: block and give up lines', any('daylog block s2' in l for l in log()) and any('gave up on Bin search filter' in l for l in log()))
# a Stop in another session does not touch this one
stop_validator(last='VERDICT: PASS | Other | e', sid='sx')
check('other sessions are left alone', stop('sy') is None and 'sx' in PEND())
# errors allow
keep = open(os.path.join(KIT, 'state.json')).read()
open(os.path.join(KIT, 'state.json'), 'w').write('{broken')
check('broken state file: allows', stop('sx') is None)
open(os.path.join(KIT, 'state.json'), 'w').write(keep)
r = subprocess.run([sys.executable, DL, '--hook'], input='not json', capture_output=True, text=True, env=ENV)
check('bad input allows', r.returncode == 0 and not r.stdout.strip())

# ---- SessionStart ----
SIDS = iter(range(1, 10000))


def start(source, cwd=BINS, sid=None):
    # a new session id for each call: two starts of one session with the same text count as one (see below)
    return hook(dict(hook_event_name='SessionStart', session_id=sid or 'c%d' % next(SIDS), source=source, cwd=cwd))


cli('open', '--repo', 'bins', '--item', 'Bulk edit | feature | state: grilling round 2')
open(cli('state-path', '--repo', 'bins')[1], 'w').write('# Orchestrator state: bins\nbranch: orchestrator\nnext command: start validator\n')
out = start('clear')
ctx = out['hookSpecificOutput']['additionalContext']
check('clear: lead line, state file and Open items',
      out['hookSpecificOutput']['hookEventName'] == 'SessionStart'
      and ctx.startswith('Restored at session start (clear) (Sttark orchestrator):') and 'next command: start validator' in ctx
      and '- Bulk edit | feature | state: grilling round 2' in ctx)
for s in ('startup', 'compact', 'resume'):
    o = start(s)
    c = o['hookSpecificOutput']['additionalContext'] if o else ''
    check('%s: the same restore as clear (lead line, state file, Open items)' % s,
          c.startswith('Restored at session start (%s) (Sttark orchestrator):' % s) and 'next command: start validator' in c
          and '- Bulk edit | feature | state: grilling round 2' in c and "Today's open items (bins)" in c)
check('outside a repo (General): startup, resume and compact give only the General Open items, no state file',
      all('Gen item' in (start(s, cwd=NOREPO) or {'hookSpecificOutput': {'additionalContext': ''}})['hookSpecificOutput']['additionalContext']
          and 'Bulk edit' not in start(s, cwd=NOREPO)['hookSpecificOutput']['additionalContext'] for s in ('startup', 'resume', 'compact')))
ctx = start('clear', cwd=LABELS)['hookSpecificOutput']['additionalContext']
check('clear in another repo: only its own Open items, no state file', 'Bulk edit' not in ctx and 'X | feature' in ctx
      and 'State file' not in ctx)
check('startup in another repo: only its own Open items, no state file',
      'Bulk edit' not in start('startup', cwd=LABELS)['hookSpecificOutput']['additionalContext'])
check('clear with nothing to restore: nothing', start('clear', cwd=git_repo('empty')) is None)
check('startup with nothing to restore: nothing', start('startup', cwd=git_repo('empty2')) is None)
switch(False)
check('switch off: nothing', start('clear') is None and start('startup') is None)
switch(True)
# two hook entries that both run for one start give the text once: the second one says nothing
two = [subprocess.Popen([sys.executable, DL, '--hook'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=ENV)
       for _ in range(2)]
payload = json.dumps(dict(hook_event_name='SessionStart', session_id='dup1', source='startup', cwd=BINS))
outs = [p.communicate(payload)[0] for p in two]
check('two entries for one start: the restore comes once (run in parallel)',
      sum(1 for o in outs if o.strip()) == 1 and sum(o.count('next command: start validator') for o in outs) == 1)
o1 = hook(dict(hook_event_name='SessionStart', session_id='dup2', source='resume', cwd=BINS))
o2 = hook(dict(hook_event_name='SessionStart', session_id='dup2', source='resume', cwd=BINS))
check('two entries, one after the other: the second says nothing', o1 is not None and o2 is None)
o3 = hook(dict(hook_event_name='SessionStart', session_id='dup2', source='compact', cwd=BINS))
check('the same session with another source is a new start', o3 is not None)
o4 = hook(dict(hook_event_name='SessionStart', session_id='exp1', source='startup', cwd=BINS))
SEEN_FILE = os.path.join(KIT, 'orchestrator', 'restore-seen.json')


def age_record(secs):
    d = json.load(open(SEEN_FILE))
    json.dump({k: t - secs for k, t in d.items()}, open(SEEN_FILE, 'w'))


check('dedupe record: the same start again at once is held back',
      o4 is not None and hook(dict(hook_event_name='SessionStart', session_id='exp1', source='startup', cwd=BINS)) is None)
age_record(5)
check('dedupe record: 5 seconds old, the same start is still held back',
      hook(dict(hook_event_name='SessionStart', session_id='exp1', source='startup', cwd=BINS)) is None)
age_record(6)
o5 = hook(dict(hook_event_name='SessionStart', session_id='exp1', source='startup', cwd=BINS))
check('dedupe record: 11 seconds old, it has expired and the start is given again', o5 is not None)
check('dedupe record: the expired record is dropped from the file', len(json.load(open(SEEN_FILE))) <= 2)
check('one restore holds each part once', o1['hookSpecificOutput']['additionalContext'].count('Orchestrator state: bins') == 1
      and o1['hookSpecificOutput']['additionalContext'].count('next command: start validator') == 1
      and o1['hookSpecificOutput']['additionalContext'].count('- Bulk edit | feature | state: grilling round 2') == 1)

# ---- clean-up of old day logs and findings ----
import time as _time, datetime as _dt


def stamp_of(d, hour=12):
    y, m, dd = map(int, d.split('-'))
    return _time.mktime((y, m, dd, hour, 0, 0, 0, 0, -1))


class CKit:
    """A kit folder, a Trash folder and a fake today of its own."""
    def __init__(self, name, date='2026-11-09', state=None):
        self.kit, self.trash = os.path.join(tmp, name), os.path.join(tmp, name + '-trash')
        os.makedirs(os.path.join(self.kit, 'daylog'))
        os.makedirs(self.trash)
        self.date = date
        self.write_state(dict({'orchestrator': True}, **(state or {})))

    def write_state(self, st):
        json.dump(st, open(os.path.join(self.kit, 'state.json'), 'w'))

    def state(self):
        return json.load(open(os.path.join(self.kit, 'state.json')))

    def env(self, **kw):
        e = dict(ENV, STTARK_KIT_DIR=self.kit, STTARK_TRASH_DIR=self.trash, STTARK_DAYLOG_DATE=self.date,
                 STTARK_KIT_LOG=os.path.join(self.kit, 'kit.log'))
        e.update(kw)
        return {k: v for k, v in e.items() if v is not None}

    def day(self, d, synced='no', done=(), opens=None, text=None):
        lines = ['# Day log ' + d, 'asana-synced: ' + synced]
        for r in done:
            lines += ['', '## ' + r, '### Done', '- 10:00 | thing in %s | task | PASS | evidence: e' % r]
        for r, items in (opens or {}).items():
            lines += ['', '## ' + r, '### Open'] + ['- ' + i for i in items]
        open(os.path.join(self.kit, 'daylog', d + '.md'), 'w').write(text if text is not None else '\n'.join(lines) + '\n')

    def finding(self, repo, name, mtime=None):
        fd = os.path.join(self.kit, 'orchestrator', 'state', repo, 'findings')
        os.makedirs(fd, exist_ok=True)
        path = os.path.join(fd, name)
        open(path, 'w').write('# validator | item | 2026-01-01 10:00\n\nreport\n')
        if mtime:
            os.utime(path, (mtime, mtime))
        return path

    def run(self, event='SessionStart', cwd=BINS, source='startup', env=None):
        d = dict(hook_event_name=event, session_id='ck%d' % next(SIDS), cwd=cwd)
        if event == 'SessionStart':
            d['source'] = source
        return subprocess.run([sys.executable, DL, '--hook'], input=json.dumps(d), capture_output=True, text=True,
                              env=env or self.env())

    def days(self):
        return sorted(f for f in os.listdir(os.path.join(self.kit, 'daylog')) if f.endswith('.md'))

    def trashed(self):
        return sorted(os.listdir(self.trash))

    def findings(self, repo):
        fd = os.path.join(self.kit, 'orchestrator', 'state', repo, 'findings')
        return sorted(os.listdir(fd)) if os.path.isdir(fd) else []

    def log(self):
        p = os.path.join(self.kit, 'kit.log')
        return open(p).read().splitlines() if os.path.exists(p) else []


def rd(path):
    try:
        return open(path).read()
    except OSError:
        return ''


def clean(r):
    return r.returncode == 0 and 'Traceback' not in r.stderr


ck = CKit('ck1')
for d in ('2026-09-01', '2026-10-09', '2026-10-10', '2026-11-08', '2026-11-09'):
    ck.day(d)
r = ck.run()
check('clean-up: day logs older than 30 days go to the Trash; 30 days old and newer stay',
      ck.days() == ['2026-10-10.md', '2026-11-08.md', '2026-11-09.md'] and ck.trashed() == ['2026-09-01.md', '2026-10-09.md'])
check('clean-up: the hook exits 0 and says nothing of it to the session', clean(r) and r.stdout.strip() == '')
check('clean-up: the moved file is whole (a move, not a delete)',
      rd(os.path.join(ck.trash, '2026-09-01.md')).startswith('# Day log 2026-09-01'))
check('clean-up: the last-run date is saved in the kit state file', ck.state().get('daylog_cleanup_day') == '2026-11-09'
      and ck.state().get('orchestrator') is True)
check('clean-up: logged', any('daylog cleanup' in l and '2 day logs' in l for l in ck.log()))
ck.day('2026-08-01')
ck.run()
check('clean-up: runs once a day (an old file made after the run stays, also at another start)', '2026-08-01.md' in ck.days())
ck.run(event='Stop')
check('clean-up: the Stop hook counts as the same run', '2026-08-01.md' in ck.days())
ck.date = '2026-11-10'
ck.run(event='Stop')
check('clean-up: the next day it runs again (from the Stop hook too)',
      ck.days() == ['2026-11-08.md', '2026-11-09.md'] and ck.state().get('daylog_cleanup_day') == '2026-11-10'
      and len(ck.trashed()) == 4)

# the Trash name is unique
ck = CKit('ck2')
ck.day('2026-09-01')
open(os.path.join(ck.trash, '2026-09-01.md'), 'w').write('already in the Trash')
ck.run()
check('clean-up: a name already in the Trash is not overwritten (unique name)',
      len(ck.trashed()) == 2 and open(os.path.join(ck.trash, '2026-09-01.md')).read() == 'already in the Trash'
      and any(open(os.path.join(ck.trash, f)).read().startswith('# Day log 2026-09-01') for f in ck.trashed()))

# daylog_keep_days
ck = CKit('ck3', state={'daylog_keep_days': 7})
for d in ('2026-11-01', '2026-11-02', '2026-11-08', '2026-10-01'):
    ck.day(d)
ck.run()
check('daylog_keep_days 7: 8 days old goes, 7 days old stays', ck.days() == ['2026-11-02.md', '2026-11-08.md'])
ck = CKit('ck4', state={'daylog_keep_days': 0})
for d in ('2026-11-07', '2026-11-08', '2026-11-09'):
    ck.day(d)
ck.run()
check('daylog_keep_days 0: every day before today goes, today never', ck.days() == ['2026-11-09.md'])
for n, (label, val) in enumerate((('a word', 'abc'), ('negative', -3), ('true', True), ('a fraction', 0.5), ('null', None), ('a list', [1]))):
    ck = CKit('ck5-%d' % n, state={'daylog_keep_days': val})
    for d in ('2026-10-09', '2026-10-10'):
        ck.day(d)
    ck.run()
    check('daylog_keep_days %s: the default of 30 is used' % label, ck.days() == ['2026-10-10.md'])
ck = CKit('ck5-text', state={'daylog_keep_days': '10'})
for d in ('2026-10-29', '2026-10-30'):
    ck.day(d)
ck.run()
check('daylog_keep_days "10" (a number as text) counts', ck.days() == ['2026-10-30.md'])

# switch off: nothing
ck = CKit('ck6', state={'orchestrator': False})
ck.day('2026-09-01')
ck.run()
check('clean-up: nothing with the Orchestrator switch off', ck.days() == ['2026-09-01.md'] and ck.trashed() == [])

# Asana sync in use: only a day marked synced goes
ck = CKit('ck7')
ck.day('2026-09-01', synced='yes', done=['bins'])
ck.day('2026-09-02', synced='no', done=['bins'])
ck.day('2026-09-03', synced='bins', done=['bins', 'labels'])
ck.day('2026-09-04', synced='no')
ck.day('2026-09-05', synced='bins', done=['bins'])
ck.day('2026-11-08', synced='no', done=['bins'])
ck.run()
check('sync in use: an old day marked synced goes; an unsynced one with Done work and a partly synced one stay',
      ck.days() == ['2026-09-02.md', '2026-09-03.md', '2026-11-08.md']
      and '2026-09-01.md' in ck.trashed() and '2026-09-05.md' in ck.trashed())
check('sync in use: an old day with no Done entries in any repo (nothing for Asana) goes too',
      '2026-09-04.md' in ck.trashed() and '2026-09-04.md' not in ck.days() and len(ck.trashed()) == 3)
ck = CKit('ck7b')
ck.day('2026-09-01', synced='yes', done=['bins'])
ck.day('2026-09-02', synced='no', opens={'bins': ['Only open | feature | state: x']})
ck.day('2026-09-03', synced='no', text='# Day log 2026-09-03\nasana-synced: no\n\n## bins\n### Decisions\n- 10:00 | D | why: w | by: you\n')
ck.day('2026-09-04', synced='no', done=['bins'])
ck.run(cwd=NOREPO)
check('sync in use: days with only Open items or only Decisions go; a day with Done work stays',
      ck.days() == ['2026-09-04.md'] and len(ck.trashed()) == 3)
ck = CKit('ck8')
ck.day('2026-09-02', synced='no', done=['bins'])
ck.day('2026-11-08', synced='yes', done=['bins'])
ck.run()
check('sync in use (a recent day is marked): an old unsynced day stays', ck.days() == ['2026-09-02.md', '2026-11-08.md'])
ck = CKit('ck9')
ck.day('2026-09-02', synced='no', done=['bins'])
ck.day('2026-09-04', synced='no')
ck.day('2026-11-08', synced='no', done=['bins'])
ck.run()
check('no sync in use (no day marked): old unsynced days go', ck.days() == ['2026-11-08.md'] and len(ck.trashed()) == 2)

check('base environment: HOME and the Trash are temp folders, never the real ones',
      ENV['HOME'].startswith(tmp) and ENV['STTARK_TRASH_DIR'].startswith(tmp) and os.path.expanduser('~') != ENV['HOME'])

# the sign that sync is in use lasts: a flag in the kit state file, so moving the synced days does not clear it
ck = CKit('ck20')
ck.day('2026-09-01', synced='yes', done=['bins'])
ck.day('2026-09-10', synced='no', done=['bins'])
ck.date = '2026-10-12'
ck.run()
check('sync flag: 09-01 (synced) goes, 09-10 (unsynced, Done work) stays; the clean-up saves asana_sync_used',
      ck.days() == ['2026-09-10.md'] and ck.trashed() == ['2026-09-01.md'] and ck.state().get('asana_sync_used') is True)
for d in ('2026-10-13', '2026-11-09', '2026-12-31', '2027-03-01'):
    ck.date = d
    ck.run()
check('sync flag: on later days, with no synced day left, the unsynced day with Done work still stays',
      ck.days() == ['2026-09-10.md'] and ck.trashed() == ['2026-09-01.md'] and ck.state().get('asana_sync_used') is True)
ck = CKit('ck21')
ck.day('2026-09-01', done=['bins'])
rc, out, err = cli('synced', '2026-09-01', env=ck.env())
check('sync flag: `claude-daylog synced` saves asana_sync_used in the kit state file (the other keys stay)',
      rc == 0 and ck.state().get('asana_sync_used') is True and ck.state().get('orchestrator') is True)
os.remove(os.path.join(ck.kit, 'daylog', '2026-09-01.md'))
ck.day('2026-09-02', synced='no', done=['bins'])
ck.day('2026-09-03', synced='no')
ck.run()
check('sync flag: set by the command alone (no synced day left), an old unsynced day with Done work stays; one with none goes',
      ck.days() == ['2026-09-02.md'] and ck.trashed() == ['2026-09-03.md'])
ck = CKit('ck22')
ck.day('2026-09-02', synced='no', done=['bins'])
ck.run()
check('sync flag: never set (no day was ever marked), old unsynced days go', ck.days() == [] and ck.state().get('asana_sync_used') is None)
ck = CKit('ck23')
ck.day('2026-09-01', done=['bins'])
open(os.path.join(ck.kit, 'state.json'), 'w').write('{broken')
rc, out, err = cli('synced', '2026-09-01', env=ck.env())
check('sync flag: a broken state file is not overwritten by `synced`; the command still works',
      rc == 0 and open(os.path.join(ck.kit, 'state.json')).read() == '{broken' and 'asana-synced: yes' in rd(os.path.join(ck.kit, 'daylog', '2026-09-01.md')))

# a syncer that is slow: no unsynced day with Done work is ever moved (keep 8 days, sync every 20 days, 45 days run)
ck = CKit('ck24', state={'daylog_keep_days': 8})
start_day = _dt.date(2026, 9, 1)
unsynced, moved_ok = [], True
for i in range(45):
    dd = start_day + _dt.timedelta(days=i)
    ck.date = dd.isoformat()
    ck.day(ck.date, done=['bins'])
    unsynced.append(ck.date)
    if i in (3, 23, 43):   # the syncs: day 4, 24 and 44
        for u in unsynced:
            if i == 3:
                cli('synced', u, env=ck.env())   # the first one by the command: it saves the flag
            else:
                ck.day(u, synced='yes', done=['bins'])
        unsynced = []
    ck.run(event='Stop')
    missing = [u for u in unsynced if u + '.md' not in ck.days()]
    if missing:
        moved_ok = False
        print('  slow sync: unsynced day moved on %s: %s' % (ck.date, missing))
        break
check('slow sync (45 days): no unsynced day with Done work is moved on any day', moved_ok)
trashed_text = ''.join(rd(os.path.join(ck.trash, f)) for f in ck.trashed())
check('slow sync: the synced days did go to the Trash, and no unsynced one is among them',
      len(ck.trashed()) > 20 and 'asana-synced: no' not in trashed_text)
check('slow sync: the flag stays saved', ck.state().get('asana_sync_used') is True)

# findings
ck = CKit('ck10')
ck.day('2026-11-09')
ck.finding('bins', '20260901-101010-validator.md')
ck.finding('bins', '20261105-101010-validator.md')
ck.finding('bins', 'nodate-old.md', stamp_of('2026-09-03'))
ck.finding('bins', 'nodate-new.md', stamp_of('2026-11-08'))
ck.finding('labels', '20260801-101010-Explore.md')
ck.finding('labels', '20260901-101010-validator.txt')
ck.run()
check('findings: old reports in every repo folder go to the Trash; recent ones and other file types stay',
      ck.findings('bins') == ['20261105-101010-validator.md', 'nodate-new.md']
      and ck.findings('labels') == ['20260901-101010-validator.txt']
      and ck.trashed() == ['20260801-101010-Explore.md', '20260901-101010-validator.md', 'nodate-old.md'])
ck = CKit('ck11', state={'daylog_keep_days': 5})
ck.finding('bins', '20261103-101010-validator.md')
ck.finding('bins', '20261105-101010-validator.md')
ck.run()
check('findings: daylog_keep_days counts too (6 days old goes, 4 days old stays)', ck.findings('bins') == ['20261105-101010-validator.md'])
ck = CKit('ck12', state={'daylog_keep_days': 0})
ck.finding('bins', '20261108-101010-validator.md')
ck.finding('bins', '20261109-101010-validator.md')
ck.run()
check('findings: with 0 days, yesterday goes and today stays', ck.findings('bins') == ['20261109-101010-validator.md'])

# the Open items of an old day are carried to today before the old file goes
ck = CKit('ck13')
ck.day('2026-09-01', opens={'bins': ['Old item | feature | state: waiting']})
ck.run(cwd=NOREPO)
check("carry-forward: the newest old day goes to the Trash, but today's file keeps its Open items",
      ck.days() == ['2026-11-09.md'] and '- Old item | feature | state: waiting' in rd(os.path.join(ck.kit, 'daylog', '2026-11-09.md'))
      and ck.trashed() == ['2026-09-01.md'])

# the Trash is ~/.Trash of HOME when no test folder is named
ck = CKit('ck14')
ck.day('2026-09-01')
h2 = os.path.join(tmp, 'home-trash')
os.makedirs(h2)
ck.run(env=ck.env(HOME=h2, STTARK_TRASH_DIR=None))
check('Trash: with no test variable it is ~/.Trash', os.path.isdir(os.path.join(h2, '.Trash'))
      and os.listdir(os.path.join(h2, '.Trash')) == ['2026-09-01.md'] and ck.days() == [])

# missing or broken things never crash a hook
ck = CKit('ck15')
shutil.rmtree(os.path.join(ck.kit, 'daylog'))
check('broken: no day log folder: exit 0, no output', clean(ck.run()) and ck.run().stdout.strip() == '')
check('broken: no day log folder (Stop): exit 0', clean(ck.run(event='Stop')))
ck = CKit('ck16')
os.makedirs(os.path.join(ck.kit, 'daylog', '2026-01-01.md'))
ck.day('2026-09-01')
ck.day('2026-09-02', text='\x00 not a day log at all\n')
open(os.path.join(ck.kit, 'daylog', '2026-09-03.md'), 'wb').write(b'\xff\xfe\x00 binary')
ck.day('2026-09-04')
os.chmod(os.path.join(ck.kit, 'daylog', '2026-09-04.md'), 0)
ck.finding('bins', '2026-nonsense.md')
ck.finding('bins', '20269999-999999-validator.md')
r = ck.run()
os.chmod(os.path.join(ck.kit, 'daylog', '2026-09-04.md'), 0o644)
check('broken: a folder named like a day log, a garbled file and an unreadable one: exit 0, no traceback, the rest still works',
      clean(r) and os.path.isdir(os.path.join(ck.kit, 'daylog', '2026-01-01.md'))
      and '2026-09-01.md' in ck.trashed() and '2026-09-04.md' in ck.days())
ck = CKit('ck17')
ck.day('2026-09-01')
shutil.rmtree(ck.trash)
open(ck.trash, 'w').write('i am a file, not a folder')
r = ck.run()
check('broken: the Trash cannot be used: the file stays, exit 0, logged', clean(r) and ck.days() == ['2026-09-01.md']
      and any('daylog' in l and 'cleanup' in l for l in ck.log()))
ck = CKit('ck18')
ck.day('2026-09-01')
os.chmod(os.path.join(ck.kit, 'daylog'), 0o555)
r = ck.run()
os.chmod(os.path.join(ck.kit, 'daylog'), 0o755)
check('broken: a day log folder that cannot be changed: exit 0', clean(r))
ck = CKit('ck19')
ck.day('2026-09-01')
open(os.path.join(ck.kit, 'state.json'), 'w').write('{broken')
r = ck.run()
check('broken: a broken state file: exit 0, nothing moved', clean(r) and ck.days() == ['2026-09-01.md'])

# ---- inline guard exemption ----
def guard(cmd, sid='g1'):
    r = subprocess.run([sys.executable, GUARD], input=json.dumps(dict(hook_event_name='PreToolUse', session_id=sid,
                       tool_name='Bash', tool_input={'command': cmd})), capture_output=True, text=True, env=ENV)
    return 'deny' in r.stdout


check('guard: claude-daylog commands are never lookups', not any(guard(c) for c in [
    'claude-daylog add --repo x --kind done --text "a | b; c"'] * 5 + ['claude-daylog show', '~/.local/bin/claude-daylog open --item x',
    'timeout 5 claude-daylog path --create', 'claude-daylog show && claude-daylog path']))
check('guard: claude-daylog with another lookup still counts', guard('claude-daylog show; cat a', 'g2') is False
      and guard('claude-daylog show; cat a', 'g2') is False and guard('claude-daylog show; cat a', 'g2') is True)
check('guard: a long run is still denied next to it', guard('claude-daylog show; make') is True)

# ---- install ----
home = os.path.join(tmp, 'home')
ikit = os.path.join(tmp, 'ikit')
os.makedirs(os.path.join(home, '.claude'))
shutil.copytree(HOOKS, os.path.join(ikit, 'hooks'))
SET = os.path.join(home, '.claude', 'settings.json')
json.dump({'hooks': {'SubagentStop': [{'hooks': [{'type': 'command', 'command': 'other-hook.sh'}]}],
                     'Stop': [{'hooks': [{'type': 'command', 'command': 'other-stop.sh'}]}]}}, open(SET, 'w'))
IENV = dict(os.environ, HOME=home)
IENV.pop('STTARK_KIT_DIR', None)


def install(*args):
    return subprocess.run([sys.executable, os.path.join(ikit, 'hooks', 'install-hooks.py')] + list(args),
                          capture_output=True, text=True, env=IENV).stdout.strip()


def entries(event):
    return [g for g in json.load(open(SET)).get('hooks', {}).get(event, [])
            if any('daylog.py' in h['command'] for h in g['hooks'])]


def cmds(event):
    return [h['command'] for g in json.load(open(SET)).get('hooks', {}).get(event, []) for h in g['hooks']]


install()
check('switch off: no daylog entries', all(entries(e) == [] for e in ('SubagentStop', 'Stop', 'SessionStart', 'PostToolUse', 'PostToolUseFailure', 'UserPromptSubmit')))
check('--status daylog false', json.loads(install('--status'))['daylog'] is False)
stop_before = cmds('Stop')
out = install('--orchestrator', 'on')
check('--orchestrator on: output ends with daylog on, prod on (no rotation word)', out.endswith('daylog on, prod on') and 'rotation' not in out)
sg, st, ss = entries('SubagentStop'), entries('Stop'), entries('SessionStart')
check('SubagentStop: one entry, no matcher (all agents), quoted command with --hook',
      len(sg) == 1 and 'matcher' not in sg[0] and sg[0]['hooks'][0]['command'].startswith('"')
      and sg[0]['hooks'][0]['command'].endswith('daylog.py" --hook'))
check('Stop: one entry, no matcher; SessionStart: one entry, matcher startup|clear|compact|resume',
      len(st) == 1 and 'matcher' not in st[0] and len(ss) == 1 and ss[0]['matcher'] == 'startup|clear|compact|resume')
pt, up, pf = entries('PostToolUse'), entries('UserPromptSubmit'), entries('PostToolUseFailure')
check('PostToolUse: a daylog entry with matcher AskUserQuestion and one for the files made for the person; UserPromptSubmit: one, no matcher',
      len(pt) == 2 and pt[0]['matcher'] == 'AskUserQuestion' and 'SendUserFile' in pt[1]['matcher'] and len(pf) == 1 and pf[0]['matcher'] == 'AskUserQuestion' and len(up) == 1 and 'matcher' not in up[0])
check('--status daylog true', json.loads(install('--status'))['daylog'] is True)
check('the kit own Stop hook (working rules --check, async) and other Stop hooks are unaffected',
      any(c.endswith('working-rules-hook.py" --check') for c in cmds('Stop')) and 'other-stop.sh' in cmds('Stop'))
install()
check('launch run keeps one entry each', len(entries('SubagentStop')) == 1 and len(entries('Stop')) == 1
      and len(entries('SessionStart')) == 1)
check('other hooks stay in order', cmds('Stop')[0] == 'other-stop.sh' and cmds('SubagentStop')[0] == 'other-hook.sh')
out = install('--orchestrator', 'off')
check('--orchestrator off: removed, output says daylog off, prod off', out.endswith('daylog off, prod off') and 'rotation' not in out
      and all(entries(e) == [] for e in ('SubagentStop', 'Stop', 'SessionStart', 'PostToolUse', 'PostToolUseFailure', 'UserPromptSubmit')))
check('other Stop and SubagentStop hooks left alone', cmds('Stop')[0] == 'other-stop.sh' and 'other-hook.sh' in cmds('SubagentStop'))
check('the working-rules Stop hook is still there after off', any('working-rules-hook.py' in c for c in cmds('Stop')))
install('--orchestrator', 'on')
install('--remove')
check('--remove removes them', all(entries(e) == [] for e in ('SubagentStop', 'Stop', 'SessionStart', 'PostToolUse', 'PostToolUseFailure', 'UserPromptSubmit')))

# ---- permission allow rule ----
RULE = 'Bash(claude-daylog:*)'
OPEN_RULE = 'Bash(claude-open:*)'   # the kit adds this one next to it (README item 44)
SHOW_RULE = 'Bash(claude-show:*)'   # and this one (README, A file in another folder: claude-show)


NO_ARCHIVE = ('mcp__claude-code-remote__archive_session', 'mcp__ccd_session_mgmt__archive_session')


def perms():
    # the permissions without the deny entries the Kit always adds (no archive tools): what these tests are about
    p = json.load(open(SET)).get('permissions')
    if not isinstance(p, dict):
        return p
    p = dict(p)
    deny = [t for t in p.get('deny') or [] if t not in NO_ARCHIVE]
    if deny:
        p['deny'] = deny
    else:
        p.pop('deny', None)
    return p or None


def raw():
    return json.load(open(SET))


check('allow: removed after --remove, and no permissions key was left behind', perms() is None)
install('--orchestrator', 'on')
check('allow: added once with the switch on, permissions created', perms() == {'allow': [RULE, OPEN_RULE, SHOW_RULE]})
install()
install('--orchestrator', 'on')
check('allow: not duplicated on launch or a second on', perms()['allow'].count(RULE) == 1)
check('--status daylog_allow true', json.loads(install('--status'))['daylog_allow'] is True)
install('--orchestrator', 'off')
check('allow: gone with the switch off, empty permissions the kit made is dropped',
      perms() is None and json.loads(install('--status'))['daylog_allow'] is False)
d = raw()
d['permissions'] = {'allow': ['Bash(git status:*)'], 'deny': ['Bash(rm:*)']}
json.dump(d, open(SET, 'w'))
install('--orchestrator', 'on')
check('allow: own rules kept, ours appended', perms() == {'allow': ['Bash(git status:*)', RULE, OPEN_RULE, SHOW_RULE], 'deny': ['Bash(rm:*)']})
install('--orchestrator', 'off')
check('allow: off removes only ours; own allow and deny untouched', perms() == {'allow': ['Bash(git status:*)'], 'deny': ['Bash(rm:*)']})
install('--orchestrator', 'on')
install('--remove')
check('allow: --remove removes only ours', perms() == {'allow': ['Bash(git status:*)'], 'deny': ['Bash(rm:*)']})
d = raw()
d['permissions'] = {'allow': [], 'deny': ['Bash(rm:*)']}
json.dump(d, open(SET, 'w'))
install('--orchestrator', 'on')
install('--orchestrator', 'off')
check('allow: a person own empty allow list stays empty', perms() == {'allow': [], 'deny': ['Bash(rm:*)']})
d = raw()
d.pop('permissions')
json.dump(d, open(SET, 'w'))
install('--orchestrator', 'on')
install('--orchestrator', 'off')

# the person's own copy of the rule is never removed
d = raw()
d['permissions'] = {'allow': [RULE, 'Bash(git status:*)']}
json.dump(d, open(SET, 'w'))
for args in (('--orchestrator', 'on'), (), (), ('--orchestrator', 'on'), ('--orchestrator', 'off'), (), ('--remove',), ()):
    install(*args)
    if [r for r in (perms() or {}).get('allow', []) if r not in (OPEN_RULE, SHOW_RULE)] != [RULE, 'Bash(git status:*)']:   # the open and show rules come and go with the switch
        break
check('allow: the person own rule survives on, launches, off and --remove', perms() == {'allow': [RULE, 'Bash(git status:*)']})
# the kit added it, then it is removed even if other rules came after
install('--orchestrator', 'off')
d = raw()
d['permissions'] = {'allow': ['Bash(git status:*)']}
json.dump(d, open(SET, 'w'))
install('--orchestrator', 'on')
d = raw()
d['permissions']['allow'].append('Bash(ls:*)')
json.dump(d, open(SET, 'w'))
install()
install('--orchestrator', 'off')
check('allow: the rule the kit added is removed, later own rules stay', perms() == {'allow': ['Bash(git status:*)', 'Bash(ls:*)']})
d = raw()
d.pop('permissions')
json.dump(d, open(SET, 'w'))
baks = len([f for f in os.listdir(os.path.dirname(SET)) if f.startswith('settings.json.bak-effort-')])
install('--orchestrator', 'on')
install('--orchestrator', 'off')
check('save: backups made in one second do not overwrite each other',
      len([f for f in os.listdir(os.path.dirname(SET)) if f.startswith('settings.json.bak-effort-')]) >= baks + 2)

# ---- I28: a worktree uses the main repo's name ----
def git(*a, cwd):
    subprocess.run(['git', '-C', cwd] + list(a), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t'))


MAIN = git_repo('mainrepo')
git('commit', '--allow-empty', '-q', '-m', 'x', cwd=MAIN)
WT = os.path.join(tmp, 'feature-wt')
git('worktree', 'add', '-q', '-b', 'feat', WT, cwd=MAIN)
os.makedirs(os.path.join(MAIN, 'sub'))
for where, label in ((MAIN, 'main repo'), (os.path.join(MAIN, 'sub'), 'main repo subfolder'), (WT, 'worktree')):
    cli('add', '--kind', 'done', '--text', 'WT %s | chore | PASS | evidence: e' % label, cwd=where)
heads = re.findall(r'^## (.*)$', day(), re.M)
check('worktree: section is the main repo name, not the worktree folder', 'mainrepo' in heads and 'feature-wt' not in heads)
check('worktree: all three runs land in one section', day().split('## mainrepo\n')[1].split('\n## ')[0].count('| WT ') == 3)
check('worktree: --repo default and show work from the worktree', 'WT worktree' in cli('show', cwd=WT)[1] or 'WT worktree' in day())

# ---- rotation hook is gone: install adds none and removes an old one ----
def rot():
    return [c for c in cmds('UserPromptSubmit') if 'rotation-hook.py' in c]


def others():
    return [c for c in cmds('UserPromptSubmit') if 'rotation-hook.py' not in c and 'daylog.py' not in c and 'inline-guard.py' not in c and 'prod-guard.py' not in c]


check('rotation: the hook file and its test are gone', not os.path.exists(os.path.join(HOOKS, 'rotation-hook.py'))
      and not os.path.exists(os.path.join(REPO, 'tools', 'rotation-test.py')))
install()
other_ups = others()
install('--orchestrator', 'on')
check('rotation: the switch on adds no rotation hook; --status has no rotation key',
      rot() == [] and 'rotation' not in json.loads(install('--status')))
OLD_ROT = '"/old/kit/hooks/rotation-hook.py"'


def put_old_rotation(also_other=True):
    d = raw()
    ups = d.setdefault('hooks', {}).setdefault('UserPromptSubmit', [])
    ups.append({'hooks': [{'type': 'command', 'command': OLD_ROT, 'timeout': 10}]})
    if also_other:
        ups.append({'hooks': [{'type': 'command', 'command': 'my-rotation-notes.sh'}, {'type': 'command', 'command': OLD_ROT}]})
    json.dump(d, open(SET, 'w'))


for label, args in (('a launch run', ()), ('--orchestrator on', ('--orchestrator', 'on')),
                    ('--orchestrator off', ('--orchestrator', 'off')), ('--remove', ('--remove',))):
    install('--orchestrator', 'on')
    put_old_rotation()
    check('rotation: an old entry is there before %s' % label, len(rot()) == 2)
    install(*args)
    check('rotation: %s takes out an old entry (also one in a group with another hook)' % label,
          rot() == [] and 'my-rotation-notes.sh' in cmds('UserPromptSubmit'))
    d = raw()
    d['hooks']['UserPromptSubmit'] = [g for g in d['hooks']['UserPromptSubmit']
                                      if not any(h['command'] == 'my-rotation-notes.sh' for h in g['hooks'])]
    json.dump(d, open(SET, 'w'))
install('--orchestrator', 'on')
install()
check('rotation: other UserPromptSubmit hooks unchanged', others() == other_ups)
d = raw()
d['hooks']['UserPromptSubmit'].append({'hooks': [{'type': 'command', 'command': '/me/bin/my-rotation-hook.py.sh'}]})
json.dump(d, open(SET, 'w'))
install()
check('rotation: a hook of the person with a similar name is left alone', '/me/bin/my-rotation-hook.py.sh' in cmds('UserPromptSubmit'))
d = raw()
d['hooks']['UserPromptSubmit'] = [g for g in d['hooks']['UserPromptSubmit'] if 'my-rotation-hook.py.sh' not in g['hooks'][0]['command']]
json.dump(d, open(SET, 'w'))
install('--orchestrator', 'off')
check('rotation: still none with the switch off; others unchanged', rot() == [] and others() == other_ups)
install('--orchestrator', 'on')
install('--remove')
check('rotation: --remove leaves none', rot() == [])

# ---- the old clear-only SessionStart entry is replaced on install ----
def sess():
    return [g for g in raw().get('hooks', {}).get('SessionStart', []) if any('daylog.py' in h['command'] for h in g['hooks'])]


install('--remove')
d = raw()
d.setdefault('hooks', {})['SessionStart'] = [
    {'matcher': 'clear', 'hooks': [{'type': 'command', 'command': '"/old/kit/hooks/daylog.py" --hook', 'timeout': 10}]},
    {'hooks': [{'type': 'command', 'command': 'other-start.sh'}]}]
json.dump(d, open(SET, 'w'))
install('--orchestrator', 'on')
check('old clear-only entry: replaced by one entry with matcher startup|clear|compact|resume (path is the new one)',
      len(sess()) == 1 and sess()[0]['matcher'] == 'startup|clear|compact|resume'
      and '/old/kit/' not in sess()[0]['hooks'][0]['command'] and 'other-start.sh' in cmds('SessionStart'))
install()
check('old clear-only entry: a launch run keeps one entry', len(sess()) == 1)
d = raw()
d['hooks']['SessionStart'].append({'matcher': 'clear', 'hooks': [{'type': 'command', 'command': '"/older/daylog.py" --hook'}]})
json.dump(d, open(SET, 'w'))
install()
check('old clear-only entry: one added later is replaced on the next run', len(sess()) == 1
      and sess()[0]['matcher'] == 'startup|clear|compact|resume')
install('--orchestrator', 'off')
check('old clear-only entry: none with the switch off; other SessionStart hook stays', sess() == [] and 'other-start.sh' in cmds('SessionStart'))

shutil.rmtree(tmp, ignore_errors=True)
print('\n%d passed, %d failed' % (len(passed), len(failed)))
sys.exit(1 if failed else 0)
