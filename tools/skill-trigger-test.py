#!/usr/bin/python3
"""Tests the skill trigger hook (Resources/hooks/skill-trigger-hook.py) on copies: a temporary Kit folder, log and home
folder, and stubbed memory readings (STTARK_MEMORY_READING). Each trigger denies its call once, with the skill as the
reason, and lets the same call through next; skills too long for one deny go in as additionalContext; once per session
and once per agent, again after a compact; a file edit, with a tool or with Bash (bash_writes.py: which files a command
writes), loads repo work only inside a git work tree; a skill whose whole text is in the session's or the agent's own
record since its last compact is not given again; calls that only look like a trigger load nothing; the memory guard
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
sys.path.insert(0, os.path.dirname(HOOK))
import bash_writes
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
IGNORES = os.path.join(tmp, 'src', 'ink-app')   # a real repo, as git says which files it ignores
subprocess.run(['git', 'init', '-q', IGNORES], check=True)
open(os.path.join(IGNORES, '.gitignore'), 'w').write('build/\n')
PY_EDIT = """python3 - <<'EOF'
def sub(path, old, new):
    s = open(path).read()
    assert s.count(old) == 1, 'a > b'
    open(path, 'w').write(s.replace(old, new))
sub('pages/jobs/list.js', 'Rolls', 'Roll count')
EOF
node --test"""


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
    ('cat > a file in a git work tree', bash("cat > pages/cut.js <<'EOF'\nlet a = 1;\nEOF", cwd=REPO_DIR), REPO_LEAD),
    ('a write after cd to a git work tree', bash('cd %s && echo ok >> notes.md' % WT_DIR, cwd=PLAIN), REPO_LEAD),
    ('tee in a git work tree', bash('echo ok | tee -a notes.md', cwd=REPO_DIR), REPO_LEAD),
    ('sed -i in a git work tree', bash("sed -i '' 's/30/45/' config.json", cwd=REPO_DIR), REPO_LEAD),
    ('perl -i in a git work tree', bash("perl -0pi -e 's/30/45/' config.json", cwd=REPO_DIR), REPO_LEAD),
    ('Python in a heredoc that writes in a git work tree', bash(PY_EDIT, cwd=REPO_DIR), REPO_LEAD),
    ('git apply in a git work tree', bash('git apply /tmp/cut.patch', cwd=REPO_DIR), REPO_LEAD),
    ('patch in a git work tree', bash('patch -p1 < /tmp/cut.patch', cwd=REPO_DIR), REPO_LEAD),
    ('a write of a file that git does not ignore', bash('echo 1 > build/a.js; echo 1 > a.js', cwd=IGNORES), REPO_LEAD),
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
    ('a Read', {'tool_name': 'Read', 'tool_input': {'file_path': '/x'}}),
    ('a Read inside a git work tree', {'tool_name': 'Read', 'tool_input': {'file_path': os.path.join(REPO_DIR, 'a.js')}}),
    ('an Edit outside a git work tree', edit('Edit', os.path.join(PLAIN, 'list.md'))),
    ('a Write outside a git work tree', edit('Write', os.path.join(PLAIN, 'new', 'list.md'))),
    ('an Edit with no path', {'tool_name': 'Edit', 'tool_input': {}}),
    ('a Bash write to a temp folder', bash("cat > /tmp/kit-none/pr.md <<'EOF'\nsed -i a > b\nEOF", cwd=REPO_DIR)),
    ('a Bash write to $(mktemp)', bash('F=$(mktemp); echo ok > "$F"', cwd=REPO_DIR)),
    ('a Bash write outside a git work tree', bash("sed -i '' 's/a/b/' list.md; echo ok > new.md", cwd=PLAIN)),
    ('a redirect to /dev/null', bash('node --test > /dev/null 2>&1', cwd=REPO_DIR)),
    ('a log in a git work tree', bash('node --test > test.log 2>&1', cwd=REPO_DIR)),
    ('a file in .git', bash('echo "Cut list" > .git/COMMIT_TEXT', cwd=REPO_DIR)),
    ('a file that git ignores', bash('mkdir -p build && echo 1 > build/new/a.js', cwd=IGNORES)),
    ('a grep for sed -i', bash("grep -rn 'sed -i' pages | head; grep '>' a.js; git log --grep 'tee a'", cwd=REPO_DIR)),
    ('a read with sed and Python', bash("sed -n 5p a.js; python3 -c \"print(open('a.js').read())\"", cwd=REPO_DIR)),
    ('git apply --check', bash('git apply --check /tmp/cut.patch', cwd=REPO_DIR)),
    ('a command with an open quote', bash('echo "ok > a.js', cwd=REPO_DIR)),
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

# Which files a Bash command writes, from its text. The session's folder is /r.
os.environ['CUT_DIR'] = '/env'
os.environ.pop('NOT_SET', None)
WRITES = [
    ('ls -la 2>&1 | head', []),
    ('echo a > b; echo c >> d; echo e >| f; make &> g; echo 2> h', ['/r/b', '/r/d', '/r/f', '/r/g', '/r/h']),
    ('echo "a > b" \\> c \'> d\' # > e', []),
    ('[[ a > b ]] && (( 3 > 2 )) && echo $(( 4 > 3 ))', []),
    ('awk \'$1 > 3\' a && diff <(sort a) <(sort b) > c', ['/r/c']),
    ('git commit -m "$(cat <<\'EOF\'\nIt\'s a > b\nEOF\n)" && echo ok > c', ['/r/c']),
    ('cat <<EOF > a.md\n$(date) > x\nEOF\necho ok > b.md', ['/r/a.md', '/r/b.md']),
    ('cat <<-EOF > a.md\n\tx > y\n\tEOF\necho ok > b.md', ['/r/a.md', '/r/b.md']),
    ('cd /x && echo a > b; cd y; echo a > c; cd -; echo a > d', ['/x/b', '/x/y/c', '/x/d']),
    ('(cd /x && echo a > b); echo a > c', ['/x/b', '/r/c']),
    ('cd "$(mktemp -d)" && echo a > b', []),
    ('cd $NOT_SET/x && echo a > b; echo a > $NOT_SET/c; echo a > $CUT_DIR/d', ['/env/d']),
    ('W=/w; F=$W/a.js; echo a > "$F"; echo b > ${W}/b-$(date +%s).js', ['/w/a.js', '/w/b-*.js']),
    ('for f in a b; do sed -i "" s/x/y/ $f.js; done', ['/r/a.js', '/r/b.js']),
    ('git ls-files | while read f; do sed -i "" s/x/y/ "$f"; done', []),
    ('echo a > `pwd`/b; echo a > $(pwd)/c; echo a > ~/d', ['/r/c', home + '/d']),
    ('sed -i.bak -e s/a/b/ -e s/c/d/ x.js y.js', ['/r/x.js', '/r/y.js']),
    ('sed -Ei s/a/b/ x.js; sed -i -E s/a/b/ y.js; sed --in-place s/a/b/ z.js', ['/r/x.js', '/r/y.js', '/r/z.js']),
    ("sed -n '/-i/p' x.js; sed -e s/i/j/ x.js; sed s/a/b/ x.js -i", ['/r/x.js']),
    ("perl -pi -e s/a/b/ x.js; perl -i -pe s/a/b/ y.js; perl -MList::Util -ne 'print' z.js", ['/r/x.js', '/r/y.js']),
    ('grep -rl a src | xargs -n 1 sed -i "" s/a/b/', ['/r/file']),
    ('find src -name "*.js" -exec sed -i "" s/a/b/ {} \\;', ['/r/src/file']),
    ('echo a | sudo tee /etc/x -a y >/dev/null', ['/dev/null', '/etc/x', '/r/y']),
    ('git -C /x apply --3way a.patch; git apply --stat a.patch; patch -d /y -p1 < a; patch --dry-run < a',
     ['/x/file', '/y/file']),
    ("bash -c 'cd /x; echo a > b'; ssh pi 'echo a > b'; echo c > d", ['/x/b', '/r/d']),
    ("bash <<'EOF'\necho a > b\nEOF", ['/r/b']),
    ("cat > /tmp/e.py <<'EOF'\nopen('a.js', 'w')\nEOF\npython3 -I /tmp/e.py", ['/tmp/e.py', '/r/a.js']),
    ("timeout 60 python3 e.py a.js; python3 -m unittest > a.txt", ['/r/a.txt']),
]
PYTHON = [
    ("open('a', 'w'); open('b', mode='a'); open('c'); open('d', 'rb'); open('e', 'r+')", ['a', 'b', 'e']),
    ("from pathlib import Path\np = Path('x') / 'a'\np.write_text('1')\nPath('b').open('w')\nPath('c').read_text()",
     ['b', 'x/a']),
    ("import json\nD = 'x/'\nwith open(D + 'a.json', 'w') as f:\n    json.dump({}, f)", ['x/a.json']),
    ("for p in ['a', 'b']:\n    open(p, 'w')\nfor q, t in (('c', 1), ('d', 2)):\n    open(q, 'w')", ['a', 'b', 'c', 'd']),
    ("E = {'a': [1], 'b': [2]}\nfor p, pairs in E.items():\n    open(p, 'w')", ['a', 'b']),
    ("w = lambda p, s: open(p, 'w').write(s)\ndef e(path, *a):\n    w(path, '')\ne('a'); e(path='b')", ['a', 'b']),
    ("import glob, os\nfor f in sorted(glob.glob('x/*.js')):\n    open(f, 'w')\nopen(os.path.join('y', f'{f}.js'), 'w')",
     ['x/*.js', 'y/x/*.js.js']),
    ("import sys\nopen(sys.argv[1], 'w')\na, b = sys.argv[1:]\nopen(b, 'w')", ['one', 'two']),
    ("import os\nos.chdir('/x')\nopen('a', 'w')", ['/x/a']),
    ("import tempfile, subprocess\nopen(tempfile.mktemp(), 'w')\nfor f in subprocess.check_output(['git']):\n    open(f, 'w')",
     []),
    ("s = \"open('a', 'w')\"\nprint(s)", []),
    ("p = 'a'\nmatch p:\n    case 'a': open(p, 'w')\nopen('b', 'a')", ['a', 'b']),   # newer than macOS's Python
]
for cmd, want in WRITES:
    try:
        got = [p for _, p in bash_writes.writes(cmd, '/r')]
    except ValueError as e:
        got = e
    check('writes %s: %s' % (', '.join(want) or 'nothing', cmd.replace('\n', ' / ')[:90]), got == want, got)
for code, want in PYTHON:
    want = sorted(os.path.normpath(os.path.join('/r', p)) for p in want)
    got = sorted(p for _, p in bash_writes.writes("python3 - one two <<'EOF'\n%s\nEOF" % code, '/r'))
    check('Python writes %s: %s' % (', '.join(want) or 'nothing', code.replace('\n', ' / ')[:90]), got == want, got)
del os.environ['CUT_DIR']
reset()
run(edit('Edit', os.path.join(REPO_DIR, 'a.js')))
h.given, was = lambda data: {s: 1 for s in REPO_LEAD}, h.given
bash_writes.writes, reads = lambda *a: 1 / 0, bash_writes.writes
check('a session that has the skills: the command is not read again', h.bash_change('echo a > b', {'cwd': REPO_DIR}) == '')
h.given = was
check('an error in the reader stops only the reader, and is logged', h.bash_change('echo a > b', {'cwd': REPO_DIR}) == ''
      and 'skills error in bash_writes, ZeroDivisionError' in open(LOG).read())
bash_writes.writes = reads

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

# A skill that the session (or agent) has by another way is not given again: its record holds the whole text.
RECORD = os.path.join(tmp, 'projects', 'sess-1.jsonl')
AGENT_RECORD = os.path.join(tmp, 'projects', 'sess-1', 'subagents', 'agent-a5.jsonl')
os.makedirs(os.path.dirname(AGENT_RECORD))
FILES = {n: open(os.path.join(ROOT, 'Resources/skills', n, 'SKILL.md'), encoding='utf-8').read() for n in REPO_LEAD}
COMPACT = {'type': 'system', 'subtype': 'compact_boundary', 'content': 'Conversation compacted'}


def user(*content, **extra):
    return dict({'type': 'user', 'isSidechain': False, 'message': {'role': 'user', 'content': list(content)}}, **extra)


def result(text, **extra):
    return user(dict({'type': 'tool_result', 'tool_use_id': 't1', 'content': text}, **extra))


def by_skill(name, **extra):
    """What the Skill tool adds: its result, then the text of the skill without the front matter."""
    return [result('Launching skill: ' + name), user({'type': 'text', 'text': 'Base directory for this skill: /x/skills/%s\n\n%s'
            % (name, FILES[name].split('\n---\n', 1)[1].lstrip('\n'))}, isMeta=True, **extra)]


def by_read(name, lines=None):
    return [result('\n'.join('%6d\t%s' % (i + 1, l) for i, l in enumerate(FILES[name].splitlines()[:lines])))]


def after(lines, call=None, path=RECORD, **extra):
    """The skills that a git push gets when the session's record holds these lines."""
    reset()
    with open(path, 'w', encoding='utf-8') as f:
        f.write(''.join(json.dumps(l, ensure_ascii=False, separators=(',', ':')) + '\n' for l in lines))
    return loaded(run(call or bash('git push', transcript_path=RECORD, **extra)))


WORK, LEAD = REPO_LEAD
check('the Skill tool loaded it: not given again, and logged', after(by_skill(WORK)) == []
      and 'skills sess-1 has %s already, not given again' % WORK in open(LOG).read())
check('and it is marked: the next call does not need the record', loaded(run(bash('git push'))) == [])
check('a read of the whole SKILL.md counts, with line numbers and with cat',
      after(by_read(WORK)) == [] and after([result([{'type': 'text', 'text': 'a\n' + FILES[WORK]}])]) == [])
for what, lines in (('a read of a part', by_read(WORK, 25)), ('a load that failed', [result('Unknown skill: ' + WORK, is_error=True)]),
                    ('only the call', [{'type': 'assistant', 'message': {'content': [
                        {'type': 'tool_use', 'id': 't1', 'name': 'Skill', 'input': {'skill': WORK}}]}}]),
                    ('a text that Claude wrote itself', [{'type': 'assistant', 'message': {'content': [
                        {'type': 'text', 'text': FILES[WORK]}]}}]),
                    ('another skill', by_skill(LEAD)), ('an older text of the skill', json.loads(json.dumps(by_skill(WORK)).replace(
                        'Pull latest', 'Get the latest'))),
                    ('a load before the last compact', by_skill(WORK) + [COMPACT]),
                    ('the text in the summary of a compact', [COMPACT, user({'type': 'text', 'text': FILES[WORK]}, isCompactSummary=True)]),
                    ('the text in an agent of the session', by_skill(WORK, isSidechain=True)),
                    ('an empty record', []), ('a line that is no JSON object', [[1, FILES[WORK]]])):
    check('%s does not count: the skill is given' % what, after(lines) == [WORK])
check('a load after the last compact counts', after([COMPACT] + by_skill(WORK)) == [])
reset()
h.take_new({'session_id': 'sess-1'}, [WORK])
h.in_context, was = lambda *a: 1 / 0, h.in_context
with contextlib.redirect_stdout(io.StringIO()) as out:
    h.on_tool(dict(bash('git push', transcript_path=RECORD), hook_event_name='PreToolUse'))
check('a call whose skills are all marked does not open the record, which can be large', out.getvalue() == '')
h.in_context = was
edit_call = dict(edit('Edit', os.path.join(REPO_DIR, 'a.js')), transcript_path=RECORD)
check('it has one of the two skills of a call: only the other is given', after(by_skill(WORK), edit_call) == [LEAD])
check('it has both: the call goes through at once', after(by_skill(WORK) + by_skill(LEAD), edit_call) == [])
own = after(by_skill(WORK, isSidechain=True), path=AGENT_RECORD, agent_id='a5')
check('an agent has its own record', own == [] and loaded(run(bash('git push', transcript_path=RECORD, agent_id='a6'))) == [WORK], own)
open(AGENT_RECORD, 'w').close()
check('what the session loaded, its agent does not have', after(by_skill(WORK), agent_id='a5') == [WORK])
reset()
deny = run(bash('git push', transcript_path=RECORD))['permissionDecisionReason'] if after([]) == [WORK] and not reset() else ''
again = after([result('PreToolUse:Bash hook error: ' + deny, is_error=True)], {'hook_event_name': 'SessionStart', 'source': 'compact'})
check('the compact of an agent clears the marks of the session, which still has the text of the deny: not given again',
      deny and again == [] and loaded(run(bash('git push', transcript_path=RECORD))) == [], deny[:80])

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
    ('with --small first', bash('claude-builder --small "Button text" ~/src/press-app spec.md')),
    ('a small change whose spec says --live', bash('claude-builder ~/src/press-app "Say --live" --small "Button text"')),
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
            'claude-builder --done b1 --force', 'claude-builder --times 7', 'claude-builder --live "Button text"',
            'claude-builder --drop "Button text"', 'claude-builder "Button text" --live',
            'claude-send --small "Button text" b1 spec.md', 'claude-send --live "Button text" l1 "It is live"',
            'claude-builder --help', 'claude-builder', 'claude-builder | head -20',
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
                               'mcp__abc__create_draft'))
      and not any(m.match(t) for t in ('Read', 'Grep', 'WebFetch', 'mcp__abc__gmail_search')))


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
