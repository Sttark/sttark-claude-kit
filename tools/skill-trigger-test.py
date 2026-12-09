#!/usr/bin/python3
"""Tests the skill trigger hook (Resources/hooks/skill-trigger-hook.py) on copies: a temporary Kit folder, log and home
folder, and stubbed memory readings (STTARK_MEMORY_READING). Each trigger loads its skill as additionalContext, once per
session and once per agent, again after a compact; calls that only look like a trigger load nothing; the memory guard
denies an Agent start or a heavy Bash call near the memory limit (Mac and Linux readings), lets it through below the
thresholds, with its switch off and with the working rules off, and never denies another call; and install-hooks.py
adds and removes the hook entries with the working rules switch. No model calls.
Run: /usr/bin/python3 tools/skill-trigger-test.py"""
import importlib.util, json, os, re, subprocess, sys, tempfile, time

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
    return re.findall(r'Sttark skill (sttark-[a-z-]+), loaded', out.get('additionalContext', ''))


def reset():
    for f in ('skill-triggers.json', 'memory-reading.json', 'state.json', 'working-rules.off'):
        try:
            os.remove(os.path.join(tmp, f))
        except OSError:
            pass


h = load(HOOK, 'trigger')
inst = load(INSTALL, 'install')

# Each trigger loads its skill, as context for the model, with no permission decision.
CASES = [
    ('an Agent start', {'tool_name': 'Agent', 'tool_input': {'prompt': 'x'}}, ['sttark-agents']),
    ('a Task start (the older name)', {'tool_name': 'Task', 'tool_input': {'prompt': 'x'}}, ['sttark-agents']),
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
    ('a background git push loads both', bash('git push', ti={'run_in_background': True}),
     ['sttark-repo-work', 'sttark-heavy-jobs']),
]
for what, data, want in CASES:
    reset()
    out = run(data)
    check('%s loads %s' % (what, ', '.join(want)), loaded(out) == want and 'permissionDecision' not in out
          and out.get('hookEventName') == 'PreToolUse', out)
reset()
both = run(bash('git push', ti={'run_in_background': True})).get('additionalContext', '')
check('two skills in one answer stay under 8,000 characters (%d)' % len(both), 0 < len(both) < 8000)
check('the text is the skill without its front matter and the Kit\'s mark',
      'name: sttark-repo-work' not in both and 'sttark-claude-kit-skill' not in both and '# Repo work' in both)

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
    ('a Read', {'tool_name': 'Read', 'tool_input': {'file_path': '/x'}}),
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
check('a call that is not heavy is never denied (git push loads its skill)', 'permissionDecision' not in out
      and loaded(out) == ['sttark-repo-work'], out)
check('a denied call records no skill, so the skill goes in at the next start that runs',
      loaded(run({'tool_name': 'Agent', 'tool_input': {}})) == ['sttark-agents'])
check('each deny is logged with the tag "memory"',
      re.search(r'memory sess-1 stopped Agent: memory pressure critical', open(LOG).read()), open(LOG).read()[-300:])
json.dump({'memory_guard': False}, open(os.path.join(tmp, 'state.json'), 'w'))
check('with the Memory guard switch off, nothing is denied', 'permissionDecision' not in run(bash('make'), reading=CRIT))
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
      all(m.match(t) for t in ('Bash', 'Agent', 'Task', 'mcp__abc__gchat_send_message', 'mcp__abc__create_draft'))
      and not any(m.match(t) for t in ('Read', 'Edit', 'WebFetch', 'mcp__abc__gmail_search')))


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
