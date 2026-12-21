#!/usr/bin/python3
"""Tests the skill trigger hook (Resources/hooks/skill-trigger-hook.py) on copies: a temporary Kit folder, log and home
folder, and stubbed memory readings (STTARK_MEMORY_READING). Each trigger denies its call once, with the skill as the
reason, and lets the same call through next; skills too long for one deny go in as additionalContext; once per session
and once per agent, again after a compact; a file edit loads repo work only inside a git work tree; calls that only look
like a trigger load nothing; the memory guard
denies an Agent start, a builder start (claude-builder) or a heavy Bash call near the memory limit (Mac and Linux
readings), lets it through below the thresholds, with its switch off and with the working rules off, and never denies
another call; and install-hooks.py adds and removes the hook entries with the working rules switch. No model calls, and
no builder starts: the hook only reads the command.
Run: /usr/bin/python3 tools/skill-trigger-test.py"""
import contextlib, importlib.util, io, json, os, re, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, 'Resources/hooks/skill-trigger-hook.py')
INSTALL = os.path.join(ROOT, 'Resources/hooks/install-hooks.py')
tmp = tempfile.mkdtemp(prefix='kit-trigger-')
home = os.path.join(tmp, 'home')
os.makedirs(home)
LOG = os.path.join(tmp, 'log')
os.environ.update(STTARK_KIT_DIR=tmp, STTARK_KIT_LOG=LOG, HOME=home)  # before the modules load: no live path
ENV = dict(os.environ)
NORMAL = {'os': 'mac', 'level': 1, 'free_pct': 79, 'swap_used_mb': 1800, 'swap_total_mb': 3072}
fails = []


def check(what, ok, got=None):
    print(('ok    ' if ok else 'FAIL  ') + what + ('' if ok or got is None else ': %r' % (got,)))
    if not ok:
        fails.append(what)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(data, reading=NORMAL, **env):
    d = dict({'hook_event_name': 'PreToolUse', 'session_id': 'sess-1'}, **data)
    e = dict(ENV, STTARK_MEMORY_READING=json.dumps(reading), **env)
    r = subprocess.run(['/usr/bin/python3', HOOK], input=json.dumps(d), capture_output=True, text=True, env=e)
    out = r.stdout.strip()
    return json.loads(out)['hookSpecificOutput'] if out else {}


def bash(cmd, sid='sess-1', **extra):
    return dict({'tool_name': 'Bash', 'tool_input': dict({'command': cmd}, **extra.pop('ti', {})), 'session_id': sid},
                **extra)


def loaded(out):
    return re.findall(r'Sttark skill (sttark-[a-z-]+), loaded',
                      out.get('additionalContext', '') + out.get('permissionDecisionReason', ''))


def denied_once(out):
    """A deny that loads skills: the skill text first, then the line that says to send the call again."""
    r = out.get('permissionDecisionReason', '')
    return (out.get('permissionDecision') == 'deny' and r.startswith('Sttark skill ') and r.endswith(
        'Sttark Claude Kit loaded this rule for this step. Read it, then send the same call again, changed if the rule '
        'changes it.') and 'additionalContext' not in out)


def reset():
    for f in ('skill-triggers.json', 'memory-reading.json', 'state.json', 'working-rules.off'):
        try:
            os.remove(os.path.join(tmp, f))
        except OSError:
            pass


h = load(HOOK, 'trigger')
inst = load(INSTALL, 'install')

# Git work trees for the file edit triggers: a checkout (a .git folder) and a linked worktree (a .git file).
REPO_DIR = os.path.join(tmp, 'src', 'press-app')
os.makedirs(os.path.join(REPO_DIR, '.git'))
os.makedirs(os.path.join(REPO_DIR, 'pages', 'jobs'))
WT_DIR = os.path.join(tmp, 'src', 'press-app-wt')
os.makedirs(WT_DIR)
open(os.path.join(WT_DIR, '.git'), 'w').write('gitdir: %s/.git/worktrees/press-app-wt\n' % REPO_DIR)
PLAIN = os.path.join(tmp, 'notes')
os.makedirs(PLAIN)
REPO_LEAD = ['sttark-repo-work', 'sttark-lead-and-builder']


def edit(tool, path, **extra):
    key = 'notebook_path' if tool == 'NotebookEdit' else 'file_path'
    return dict({'tool_name': tool, 'tool_input': {key: path}}, **extra)


# Each trigger denies its call once, with the skill as the reason; the same call sent again goes through.
CASES = [
    ('an Agent start', {'tool_name': 'Agent', 'tool_input': {'prompt': 'x'}}, ['sttark-agents', 'sttark-lead-and-builder']),
    ('a Task start (the older name)', {'tool_name': 'Task', 'tool_input': {'prompt': 'x'}},
     ['sttark-agents', 'sttark-lead-and-builder']),
    ('an Edit inside a git work tree', edit('Edit', os.path.join(REPO_DIR, 'pages', 'jobs', 'list.js')), REPO_LEAD),
    ('a Write of a new file in a new folder of a git work tree',
     edit('Write', os.path.join(REPO_DIR, 'pages', 'new', 'cut.js')), REPO_LEAD),
    ('an Edit in a linked worktree (.git is a file)', edit('Edit', os.path.join(WT_DIR, 'README.md')), REPO_LEAD),
    ('a NotebookEdit inside a git work tree', edit('NotebookEdit', os.path.join(REPO_DIR, 'ink.ipynb')), REPO_LEAD),
    ('a relative path, read against the call\'s cwd', edit('Edit', 'pages/jobs/list.js', cwd=REPO_DIR), REPO_LEAD),
    ('git worktree add', bash('git worktree add ../press-app-wt -b label-count'), REPO_LEAD),
    ('git checkout -b', bash('cd /src/app && git checkout -b label-count'), REPO_LEAD),
    ('git -C <dir> checkout -q -B', bash('git -C /src/app checkout -q -B label-count origin/main'), REPO_LEAD),
    ('git switch -c', bash('git switch -c label-count'), REPO_LEAD),
    ('git switch --create', bash('git switch --create label-count'), REPO_LEAD),
    ('git commit', bash('git commit -m "Fix the label count"'), ['sttark-repo-work']),
    ('git -C <dir> push', bash('git -C /src/app push origin main'), ['sttark-repo-work']),
    ('gh pr create', bash('gh pr create --title "Press job list"'), ['sttark-repo-work']),
    ('gh pr merge', bash('gh pr merge 12 --squash'), ['sttark-repo-work']),
    ('a background command', bash('npm run dev', ti={'run_in_background': True}), ['sttark-heavy-jobs']),
    ('nohup', bash('nohup ./solve.sh > out.log'), ['sttark-heavy-jobs']),
    ('a command that ends in &', bash('./sim --case 3 &'), ['sttark-heavy-jobs']),
    ('make after cd and &&', bash('cd build && make -j8 2>&1 | tail -5'), ['sttark-heavy-jobs']),
    ('an OpenFOAM solver', bash('simpleFoam -parallel'), ['sttark-heavy-jobs']),
    ('a training script', bash('python3 train_model.py --epochs 3'), ['sttark-heavy-jobs']),
    ('claude-wait', bash('claude-wait pr 12 --by 17:00'), ['sttark-waits']),
    ('a Chat message', {'tool_name': 'mcp__abc__gchat_send_message', 'tool_input': {}}, ['sttark-waits']),
    ('a Gmail draft', {'tool_name': 'mcp__abc__create_draft', 'tool_input': {}}, ['sttark-waits']),
    ('an Asana comment', {'tool_name': 'mcp__abc__asana_add_comment', 'tool_input': {}}, ['sttark-waits']),
    ('an inventory save', {'tool_name': 'mcp__abc__inventory_save', 'tool_input': {}}, ['sttark-inventory-add']),
    ('an inventory read of a product link', {'tool_name': 'mcp__abc__inventory_from_link', 'tool_input': {}},
     ['sttark-inventory-add']),
    ('an inventory photo', {'tool_name': 'mcp__abc__inventory_photo', 'tool_input': {}}, ['sttark-inventory-add']),
    ('a background git push loads both', bash('git push', ti={'run_in_background': True}),
     ['sttark-repo-work', 'sttark-heavy-jobs']),
]
for what, data, want in CASES:
    reset()
    out = run(data)
    again = run(data)
    check('%s: denied once, loads %s; the same call again goes through' % (what, ', '.join(want)),
          loaded(out) == want and denied_once(out) and out.get('hookEventName') == 'PreToolUse' and again == {},
          (out.get('permissionDecision'), loaded(out), again))
reset()
both = run(bash('git push', ti={'run_in_background': True})).get('permissionDecisionReason', '')
check('two skills in one deny stay under 7,500 characters (%d)' % len(both), 0 < len(both) <= h.MAX_CONTEXT)
reset()
inv = run({'tool_name': 'mcp__abc__inventory_save', 'tool_input': {}}).get('permissionDecisionReason', '')
check('the inventory add skill fits in one deny (%d)' % len(inv),
      0 < len(inv) <= h.MAX_CONTEXT and '# Add to the shop inventory' in inv)
check('the text is the skill without its front matter and the Kit\'s mark',
      'name: sttark-repo-work' not in both and 'sttark-claude-kit-skill' not in both and '# Repo work' in both)
reset()
MOST = ['sttark-repo-work', 'sttark-lead-and-builder', 'sttark-heavy-jobs']
most_call = bash('git checkout -b cut && git push', ti={'run_in_background': True})
denies = []
for _ in range(len(MOST) + 1):
    out = run(most_call)
    if not out:
        break
    denies.append(out)
check('the most skills one real call loads (repo work, lead and builder, heavy jobs) all come in denies, each at most '
      'MAX_CONTEXT (%s), before the call goes through' % ', '.join(str(len(d.get('permissionDecisionReason', '')))
                                                                   for d in denies),
      denies and all(denied_once(d) and len(d['permissionDecisionReason']) <= h.MAX_CONTEXT for d in denies)
      and sorted(sum((loaded(d) for d in denies), [])) == sorted(MOST) and len(denies) < len(MOST) + 1, denies)
reset()
first = run(edit('Edit', os.path.join(REPO_DIR, 'a.js')))
later = [run(d) for d in (edit('Write', os.path.join(REPO_DIR, 'b.js')), bash('git checkout -b b'),
                          bash('git commit -m "Cut list"'))]
check('after the first trigger, later repo calls in the session go through', denied_once(first) and later == [{}, {}, {}],
      later)
reset()
check('an Agent after an Edit in a repo loads only the agents skill (lead and builder is in already)',
      loaded(run(edit('Edit', os.path.join(REPO_DIR, 'a.js')))) == REPO_LEAD
      and loaded(run({'tool_name': 'Agent', 'tool_input': {}})) == ['sttark-agents'])

# Skills too long for one deny: the call goes through and the skills go in as context, as many as fit.
reset()


def in_process(data, limit):
    h.MAX_CONTEXT = limit
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            h.on_tool(dict({'hook_event_name': 'PreToolUse', 'session_id': 'sess-big'}, **data))
    finally:
        h.MAX_CONTEXT = 7500
    out = buf.getvalue().strip()
    return json.loads(out)['hookSpecificOutput'] if out else {}


block = len('Sttark skill sttark-repo-work, loaded by Sttark Claude Kit for this step (follow it from now on in this '
            'session):\n\n' + h.skill_text('sttark-repo-work'))
os.environ['STTARK_MEMORY_READING'] = json.dumps(NORMAL)
out = in_process(bash('git push'), block + 10)
check('a skill that fits as context but not with the deny line: no deny, additionalContext',
      'permissionDecision' not in out and loaded(out) == ['sttark-repo-work'], out)
check('and it is marked as given', in_process(bash('git push'), block + 10) == {})
reset()
out = in_process(bash('git checkout -b cut'), block + 10)
check('two skills over the limit: the one that fits goes in as context, the other is not marked',
      'permissionDecision' not in out and loaded(out) == ['sttark-repo-work'], out)
nxt = in_process(bash('git switch -c cut2'), 7500)
check('so it loads at its next trigger, as a deny', denied_once(nxt) and loaded(nxt) == ['sttark-lead-and-builder'], nxt)
reset()
two = block + len(h.AGAIN) + 10   # repo work and the deny line fit, lead and builder does not
out = in_process(bash('git checkout -b cut'), two)
check('two skills too long for one deny: the first that fits is denied now, the other is not marked',
      denied_once(out) and loaded(out) == ['sttark-repo-work'] and len(out['permissionDecisionReason']) <= two, out)
nxt = in_process(bash('git checkout -b cut'), 7500)
check('so the same call again is denied once more with the other skill', denied_once(nxt)
      and loaded(nxt) == ['sttark-lead-and-builder'], nxt)
check('and the call after that goes through', in_process(bash('git checkout -b cut'), 7500) == {})
del os.environ['STTARK_MEMORY_READING']

# Calls that only look like a trigger load nothing.
NOT = [
    ('ls 2>&1', bash('ls -la 2>&1')),
    ('a && chain', bash('cd src && ls')),
    ('echo nohup', bash('echo nohup')),
    ('a quoted &', bash('echo "press & cut"')),
    ('a commit message that names make: repo work only', bash('git commit -m "make the list faster"')),
    ('a heredoc body with make &', bash("cat > notes.txt <<'EOF'\nmake all &\nEOF\nwc -l notes.txt")),
    ('python -m pytest', bash('python3 -m pytest tests')),
    ('a session message (not outside)', {'tool_name': 'mcp__ccd_session_mgmt__send_message', 'tool_input': {}}),
    ('an inventory save in a session tool (not outside)', {'tool_name': 'mcp__ccd_session_mgmt__inventory_save',
                                                            'tool_input': {}}),
    ('an inventory take (people also take tools)', {'tool_name': 'mcp__abc__inventory_take', 'tool_input': {}}),
    ('an inventory return (people also return tools)', {'tool_name': 'mcp__abc__inventory_return', 'tool_input': {}}),
    ('a Read', {'tool_name': 'Read', 'tool_input': {'file_path': '/x'}}),
    ('a Read inside a git work tree', {'tool_name': 'Read', 'tool_input': {'file_path': os.path.join(REPO_DIR, 'a.js')}}),
    ('an Edit outside a git work tree', edit('Edit', os.path.join(PLAIN, 'list.md'))),
    ('a Write outside a git work tree', edit('Write', os.path.join(PLAIN, 'new', 'list.md'))),
    ('an Edit with no path', {'tool_name': 'Edit', 'tool_input': {}}),
    ('git checkout of a branch', bash('git checkout main')),
    ('git switch to a branch', bash('git switch main')),
    ('git checkout -- a file', bash('git checkout -- pages/a.js')),
    ('git worktree list', bash('git worktree list')),
    ('a heredoc body with git checkout -b', bash("cat > steps.txt <<'EOF'\ngit checkout -b cut\nEOF\nwc -l steps.txt")),
]
for what, data in NOT:
    reset()
    got = loaded(run(data))
    want = ['sttark-repo-work'] if 'git commit' in json.dumps(data) else []
    check('%s: %s' % (what, ', '.join(want) or 'nothing'), got == want, got)

# Once per session, once per agent, again after a compact.
reset()
first = loaded(run(bash('git push')))
again = loaded(run(bash('git push origin main')))
agent = loaded(run(bash('git push', agent_id='agent-a1')))
agent2 = loaded(run(bash('git push', agent_id='agent-a1')))
other = loaded(run(bash('git push', sid='sess-2')))
check('a skill goes in once per session', first == ['sttark-repo-work'] and again == [], (first, again))
check('an agent gets its own copy, once', agent == ['sttark-repo-work'] and agent2 == [], (agent, agent2))
check('another session gets its own copy', other == ['sttark-repo-work'], other)
run({'hook_event_name': 'SessionStart', 'source': 'compact'})
check('after a compact the session gets the skill again, its agents too',
      loaded(run(bash('git push'))) == ['sttark-repo-work']
      and loaded(run(bash('git push', agent_id='agent-a1'))) == ['sttark-repo-work'])
check('a compact of one session leaves the others', loaded(run(bash('git push', sid='sess-2'))) == [])
check('no session id: nothing loaded, nothing recorded', loaded(run(bash('git push'), session_id='')) == [])
reset()
a1 = run(edit('Edit', os.path.join(REPO_DIR, 'a.js'), agent_id='agent-c3'))
a2 = run(edit('Edit', os.path.join(REPO_DIR, 'a.js'), agent_id='agent-c3'))
s1 = run(edit('Edit', os.path.join(REPO_DIR, 'a.js')))
check('an agent\'s first Edit in a repo is denied once, then the same call goes through; the session\'s own record is '
      'apart', denied_once(a1) and loaded(a1) == REPO_LEAD and a2 == {} and denied_once(s1), (a1, a2, s1))
log = open(LOG).read()
check('each load is logged with the tag "skills"', re.search(r'skills sess-1 loaded sttark-repo-work \(git push\)', log), log[-300:])

# The memory guard, with stubbed readings.
CRIT = {'os': 'mac', 'level': 4, 'free_pct': 30, 'swap_used_mb': 900, 'swap_total_mb': 2048}
LOW = {'os': 'mac', 'level': 2, 'free_pct': 8, 'swap_used_mb': 0, 'swap_total_mb': 0}
LOW_NORMAL = {'os': 'mac', 'level': 1, 'free_pct': 8, 'swap_used_mb': 0, 'swap_total_mb': 0}
WARN_FREE = {'os': 'mac', 'level': 2, 'free_pct': 18, 'swap_used_mb': 0, 'swap_total_mb': 0}
WARN_SWAP = {'os': 'mac', 'level': 2, 'free_pct': 40, 'swap_used_mb': 9000, 'swap_total_mb': 10240}
WARN_OK = {'os': 'mac', 'level': 2, 'free_pct': 35, 'swap_used_mb': 4000, 'swap_total_mb': 6144}
STALE_SWAP = {'os': 'mac', 'level': 1, 'free_pct': 60, 'swap_used_mb': 20000, 'swap_total_mb': 21504}
L_LOW = {'os': 'linux', 'avail_pct': 7, 'full_avg10': 0, 'swap_used_mb': 0, 'swap_total_mb': 0}
L_STALL = {'os': 'linux', 'avail_pct': 30, 'full_avg10': 25.0, 'swap_used_mb': 0, 'swap_total_mb': 0}
L_SWAP = {'os': 'linux', 'avail_pct': 15, 'full_avg10': 1.0, 'swap_used_mb': 7000, 'swap_total_mb': 8192}
L_OK = {'os': 'linux', 'avail_pct': 45, 'full_avg10': 0.5, 'swap_used_mb': 7000, 'swap_total_mb': 8192}
for name, r, deny in (('critical pressure', CRIT, True), ('warning with 8% free', LOW, True),
                      ('normal pressure with 8% free (Macs differ)', LOW_NORMAL, False),
                      ('warning with 20% free or less', WARN_FREE, True), ('warning with 8 GB swap or more', WARN_SWAP, True),
                      ('warning with free memory and little swap', WARN_OK, False),
                      ('normal pressure with old swap', STALE_SWAP, False), ('normal', NORMAL, False),
                      ('Linux: 10% available or less', L_LOW, True), ('Linux: full stalls 10% or more', L_STALL, True),
                      ('Linux: swap 80% full and 20% available or less', L_SWAP, True),
                      ('Linux: swap in use with memory available', L_OK, False),
                      ('no reading', None, False)):
    check('guard, %s: %s' % (name, 'deny' if deny else 'allow'), bool(h.near_limit(r)) == deny, h.near_limit(r))
reset()
out = run({'tool_name': 'Agent', 'tool_input': {'prompt': 'x'}}, reading=CRIT)
check('an Agent start near the limit is denied, with a reason that says to wait or run fewer',
      out.get('permissionDecision') == 'deny' and 'Wait for the running jobs' in out.get('permissionDecisionReason', '')
      and 'run fewer at the same time' in out['permissionDecisionReason'] and len(out['permissionDecisionReason']) < 2000, out)
out = run(bash('make -j8'), reading=CRIT)
check('a heavy Bash call near the limit is denied', out.get('permissionDecision') == 'deny', out)
out = run(bash('./sim &', agent_id='agent-b2'), reading=LOW)
check('an agent\'s background job near the limit is denied', out.get('permissionDecision') == 'deny', out)
out = run(bash('git push'), reading=CRIT)
check('the guard never stops a call that is not heavy (git push gets only its skill deny)', denied_once(out)
      and loaded(out) == ['sttark-repo-work'] and 'memory limit' not in out['permissionDecisionReason'], out)
out = run({'tool_name': 'Agent', 'tool_input': {}}, reading=CRIT)
check('a guard deny wins over a skill deny: it checks first and gives no skill',
      out.get('permissionDecision') == 'deny' and 'memory limit' in out.get('permissionDecisionReason', '')
      and loaded(out) == [], out)
check('a denied call records no skill, so the skill goes in at the next start that runs',
      loaded(run({'tool_name': 'Agent', 'tool_input': {}})) == ['sttark-agents', 'sttark-lead-and-builder'])
check('each deny is logged with the tag "memory"',
      re.search(r'memory sess-1 stopped Agent: memory pressure critical', open(LOG).read()), open(LOG).read()[-300:])

# The guard at a builder start. At normal memory each of these goes through with no output: no skill loads for it.
HEREDOC_SPEC = 'claude-builder ~/src/press-app "$(cat <<\'EOF\'\nDon\'t change the roll count; make it clear.\nEOF\n)" --work "Roll count"'
STARTS = [
    ('claude-builder <folder> <spec>', bash('claude-builder ~/src/press-app spec.md --work "Roll count"')),
    ('with a path in front', bash('~/.local/bin/claude-builder ~/src/press-app spec.md')),
    ('after cd and &&', bash('cd ~/src/press-app && claude-builder . spec.md --work "Roll count" 2>&1 | tail -3')),
    ('with its options first', bash('claude-builder --work "Roll count" ~/src/press-app spec.md')),
    ('after VAR=value', bash('SPEC=spec.md; KIND=x claude-builder ~/src/press-app "$SPEC"')),
    ('in a loop', bash('for p in rolls ink; do claude-builder ~/src/press-app $p.md --work "$p"; done')),
    ('in $( )', bash('id=$(claude-builder ~/src/press-app spec.md)')),
    ('with the spec as a heredoc', bash(HEREDOC_SPEC)),
    ('a spec that says --list', bash('claude-builder ~/src/press-app "Add --list and --status to the page"')),
    ('after a status', bash('claude-builder --status b1; claude-builder ~/src/press-app spec.md')),
    ('two at once with &', bash('claude-builder ~/src/press-app a.md & claude-builder ~/src/ink-app b.md & wait')),
    ('in the background', bash('claude-builder ~/src/press-app spec.md', ti={'run_in_background': True})),
    ('by an agent', bash('claude-builder ~/src/press-app spec.md', agent_id='agent-d4')),
]
for what, data in STARTS:
    reset()
    open(LOG, 'w').close()
    out = run(data, reading=CRIT)
    text = out.get('permissionDecisionReason', '')
    check('a builder start near the limit, %s: denied with the builder text and the reading, and logged' % what,
          out.get('permissionDecision') == 'deny' and text == h.DENY_BUILDER % h.near_limit(CRIT) and loaded(out) == []
          and re.search(r' memory sess-1(\.agent-d4)? stopped Bash: memory pressure critical, 30% free', open(LOG).read()),
          (out, open(LOG).read()))
    check('a builder start at normal memory, %s: goes through, and loads no skill' % what,
          run(data) == {}, run(data))
text = h.DENY_BUILDER % h.near_limit(CRIT)
check('the builder text: the reading, the part waits, start it again later, and not in this session',
      all(x in text for x in ('memory limit (memory pressure critical, 30% free, 0.9 GB swap in use)', 'This part waits',
                              'tell the person in one line', 'when a builder or a job ends',
                              'Do not do the part in this session')) and 'heavy-jobs' not in text, text)
START = STARTS[0][1]
reset()
check('a builder start at warning pressure with little free memory is denied',
      'did not start this builder' in run(START, reading=LOW).get('permissionDecisionReason', ''))
check('a builder start at warning pressure with free memory goes through', run(START, reading=WARN_OK) == {})
check('a builder start with no reading goes through', run(START, reading=None) == {})
json.dump({'memory_guard': 'critical'}, open(os.path.join(tmp, 'state.json'), 'w'))
check('set to critical only: a builder start at warning pressure goes through',
      run(START, reading=LOW) == {} and run(START, reading=WARN_SWAP) == {})
check('set to critical only: a builder start at critical pressure is denied',
      'did not start this builder' in run(START, reading=CRIT).get('permissionDecisionReason', ''))
json.dump({'memory_guard': False}, open(os.path.join(tmp, 'state.json'), 'w'))
check('with the Memory guard off, a builder start at critical pressure goes through', run(START, reading=CRIT) == {})
reset()
for cmd in ('claude-builder --list ~/src/press-app', 'claude-builder --status b1', 'claude-builder --done b1',
            'claude-builder --done b1 --force', 'claude-builder --help', 'claude-builder', 'claude-builder | head -20',
            'claude-send b1 "Start the next part: claude-builder ~/src/press-app spec.md"', 'claude-send b1 spec.md',
            'grep -rn "claude-builder ~/src" README.md', 'grep -rn claude-builder README.md docs',
            'echo "claude-builder ~/src/press-app spec.md"', 'echo claude-builder ~/src/press-app spec.md',
            'which claude-builder claude-send', 'cat ~/.local/bin/claude-builder | head -5',
            'cat > spec.md <<\'EOF\'\nclaude-builder ~/src/press-app spec.md\nEOF'):
    out = run(bash(cmd), reading=CRIT)
    check('near the limit, no builder start, goes through: %s' % cmd.replace('\n', ' / '), out == {}, out)
out = run(bash('make -j8 && claude-builder ~/src/press-app spec.md'), reading=CRIT)
check('a heavy job and a builder start in one call get the text for a heavy job',
      out.get('permissionDecisionReason') == h.DENY % h.near_limit(CRIT), out)
check('and at normal memory that call loads the heavy jobs skill',
      loaded(run(bash('make -j8 & claude-builder ~/src/press-app spec.md'))) == ['sttark-heavy-jobs'])
reset()

L_CRIT = {'os': 'linux', 'avail_pct': 4, 'full_avg10': 0, 'swap_used_mb': 0, 'swap_total_mb': 0}
L_CRIT_STALL = {'os': 'linux', 'avail_pct': 30, 'full_avg10': 30.0, 'swap_used_mb': 0, 'swap_total_mb': 0}
L_STALL_20 = {'os': 'linux', 'avail_pct': 30, 'full_avg10': 20.0, 'swap_used_mb': 0, 'swap_total_mb': 0}
for name, r, deny in (('critical pressure', CRIT, True), ('warning with 8% free', LOW, False),
                      ('warning with 8 GB swap or more', WARN_SWAP, False), ('normal', NORMAL, False),
                      ('Linux: 10% available', L_LOW, False), ('Linux: 5% available or less', L_CRIT, True),
                      ('Linux: full stalls 25% or more', L_CRIT_STALL, True), ('Linux: full stalls 20%', L_STALL_20, False),
                      ('no reading', None, False)):
    check('guard set to critical only, %s: %s' % (name, 'deny' if deny else 'allow'),
          bool(h.near_limit(r, critical_only=True)) == deny, h.near_limit(r, critical_only=True))
json.dump({'memory_guard': 'critical'}, open(os.path.join(tmp, 'state.json'), 'w'))
out = run(bash('./sim &', agent_id='agent-c9'), reading=WARN_SWAP)
check('with the Memory guard set to critical only, a start at warning pressure goes through (only its skill deny)',
      denied_once(out) and 'memory limit' not in out['permissionDecisionReason'], out)
out = run({'tool_name': 'Agent', 'tool_input': {'prompt': 'y'}, 'agent_id': 'agent-c9'}, reading=CRIT)
check('with the Memory guard set to critical only, a start at critical pressure is denied',
      out.get('permissionDecision') == 'deny' and 'memory limit' in out.get('permissionDecisionReason', ''), out)
json.dump({'memory_guard': False}, open(os.path.join(tmp, 'state.json'), 'w'))
out = run(bash('make'), reading=CRIT)
check('with the Memory guard switch off, the guard denies nothing (make gets only its skill deny)',
      denied_once(out) and 'memory limit' not in out['permissionDecisionReason'], out)
reset()
open(os.path.join(tmp, 'working-rules.off'), 'w').close()
check('with the working rules off, the hook does nothing (no skill, no deny)',
      run(bash('make'), reading=CRIT) == {} and run(bash('git push')) == {})
reset()
r = subprocess.run(['/usr/bin/python3', HOOK], input='not json', capture_output=True, text=True,
                   env=dict(ENV, STTARK_MEMORY_READING=json.dumps(CRIT)))
check('bad input lets the call through, with no output', r.returncode == 0 and not r.stdout.strip())

# The cached reading: the guard reads the Mac once in CACHE seconds.
if sys.platform == 'darwin':
    reset()
    h2 = load(HOOK, 'trigger2')
    h2.READING = os.path.join(tmp, 'memory-reading.json')
    t0 = time.time(); r1 = h2.read_memory(); t1 = time.time(); r2 = h2.read_memory(); t2 = time.time()
    check('a real Mac reading has the pressure level, the free percentage and the swap (%s)' % r1,
          isinstance(r1, dict) and r1.get('level') in (1, 2, 4) and 0 <= r1.get('free_pct', -1) <= 100
          and 'swap_used_mb' in r1)
    check('the reading takes under 200 ms (about 3 ms on an idle Mac), and under 10 ms from the cache (%.1f ms, %.1f ms)'
          % ((t1 - t0) * 1000, (t2 - t1) * 1000), t1 - t0 < 0.2 and t2 - t1 < 0.01 and r2 == r1)

# The matcher and install-hooks.py.
check('install-hooks.py uses the hook\'s own matcher', inst.TRIGGER_MATCHER == h.TRIGGER_MATCHER)
m = re.compile('^(%s)$' % h.TRIGGER_MATCHER)
check('the matcher takes each trigger tool and no other tool',
      all(m.match(t) for t in ('Bash', 'Agent', 'Task', 'Edit', 'Write', 'NotebookEdit', 'mcp__abc__gchat_send_message',
                               'mcp__abc__create_draft', 'mcp__abc__inventory_save', 'mcp__abc__inventory_from_link',
                               'mcp__abc__inventory_photo'))
      and not any(m.match(t) for t in ('Read', 'Grep', 'WebFetch', 'mcp__abc__gmail_search', 'mcp__abc__inventory_take',
                                       'mcp__abc__inventory_return', 'mcp__abc__inventory_search')))


def install(*args):
    r = subprocess.run(['/usr/bin/python3', INSTALL] + list(args), capture_output=True, text=True, env=ENV)
    return (r.stdout + r.stderr).strip()


def entries(event):
    s = json.load(open(os.path.join(home, '.claude/settings.json')))
    return [(g.get('matcher'), x['command']) for g in s.get('hooks', {}).get(event, []) for x in g['hooks']
            if 'skill-trigger-hook.py' in x['command']]


install()
check('install adds the PreToolUse entry with the matcher, and the SessionStart entry for a compact',
      [e[0] for e in entries('PreToolUse')] == [h.TRIGGER_MATCHER] and [e[0] for e in entries('SessionStart')] == ['compact'])
check('--status says skill_trigger', json.loads(install('--status')).get('skill_trigger') is True)
check('a second install changes nothing', install() == 'unchanged')
install('--working', 'off')
check('the working rules switch off takes the entries out', entries('PreToolUse') == [] and entries('SessionStart') == [])
install('--working', 'on')
check('the switch on puts them back', len(entries('PreToolUse')) == 1 and len(entries('SessionStart')) == 1)
install('--remove')
check('--remove takes them out', not os.path.exists(os.path.join(home, '.claude/settings.json'))
      or (entries('PreToolUse') == [] and entries('SessionStart') == []))

print('ok' if not fails else '%d failed' % len(fails))
sys.exit(1 if fails else 0)
