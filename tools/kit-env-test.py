#!/usr/bin/python3
"""Tests that no Kit `claude` call gets ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN (Resources/hooks/kit_env.py), on copies:
a temp Kit folder, log and HOME, and a stub `claude` that writes down the environment it gets. No model call is made.
- the helper: both variables out, with any value (an empty one too); the base URL and every other variable stay; the
  prefixes it is asked to drop go; the environment it is given, and os.environ, are not changed;
- every caller: the child of each call gets no key and no token, and still gets the base URL: the reply check
  (working-rules-hook.py), the effort judge (effort-hook.py), the name call (name-hook.py), the same-work call
  (same-work.py), the reply watch's check and Workrouter read (watch.py, wait.py), the check-in note (checkin.py),
  the usage scan's kind call (usage-scan.py), the try of a new model (session-model.py) and the app rules refresh
  (app-rules-hook.py);
- the long-running starts: the chat start_screen() runs through a login shell (`/bin/zsh -lc`) unsets both variables right
  before `claude`, also when a fake profile in a temp HOME exports them; the command is run for real with a stub `claude`;
- a guard: a hook that starts `claude -p` must use kit_env, so a caller added later cannot forget it;
- the helper ships: build.sh copies Resources whole, and a hook finds kit_env.py next to itself when a link starts it.
Run from the repo root: /usr/bin/python3 tools/kit-env-test.py"""
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, 'Resources', 'hooks')
tmp = os.path.realpath(tempfile.mkdtemp(prefix='kit-env-test-'))
KIT, LOG, HOME = os.path.join(tmp, 'kit'), os.path.join(tmp, 'kit.log'), os.path.join(tmp, 'home')
os.makedirs(KIT)
os.makedirs(os.path.join(HOME, 'Library', 'Logs'))
fails = 0


def check(what, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what + ('' if ok or detail == '' else '\n        ' + str(detail)[-500:]))
    fails += not ok


for k in list(os.environ):
    if k.startswith(('CLAUDE_CODE_', 'CLAUDECODE', 'CLAUDE_PID', 'CLAUDE_EFFORT', 'STTARK_')) or k in ('STE_JUDGE', 'EFFORT_JUDGE'):
        del os.environ[k]
USAGE = os.path.join(tmp, 'usage.json')
json.dump({'extra_usage': {'is_enabled': False}, 'limits': []}, open(USAGE, 'w'))   # stands in for the usage read
SEEN = os.path.join(tmp, 'stub-sees.txt')
STUB = os.path.join(tmp, 'stub-claude')
with open(STUB, 'w') as f:   # writes down the variables it got, one run on each line; answers with a plain word
    f.write('#!/bin/sh\ncat > /dev/null\nenv | grep -E "^(ANTHROPIC_|CLAUDE_CODE_SESSION)" | sort | tr "\\n" " " >> "$STUB_SEEN"\n'
            'echo >> "$STUB_SEEN"\necho OK\n')
os.chmod(STUB, 0o755)
KEY, TOKEN, BASE = 'sk-ant-test-not-a-real-key', 'test-not-a-real-token', 'http://localhost:9'
os.environ.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_LIMIT_TEST=USAGE, STUB_SEEN=SEEN,
                  ANTHROPIC_API_KEY=KEY, ANTHROPIC_AUTH_TOKEN=TOKEN, ANTHROPIC_BASE_URL=BASE)
sys.path.insert(0, HOOKS)


def load(fname):
    spec = importlib.util.spec_from_file_location(fname.replace('-', '_').replace('.py', ''), os.path.join(HOOKS, fname))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def seen():
    try:
        return open(SEEN).read().splitlines()
    except OSError:
        return []


def fresh():
    try:
        os.remove(SEEN)
    except OSError:
        pass


def clean(what, run):
    """run() makes the call; the stub must have run, with no key and no token, and with the base URL."""
    fresh()
    try:
        run()
    except Exception:   # an answer the caller cannot use is fine: only what the child saw matters here
        pass
    s = seen()
    check('%s: the child gets no API key and no auth token' % what,
          len(s) >= 1 and all('ANTHROPIC_API_KEY' not in l and 'ANTHROPIC_AUTH_TOKEN' not in l for l in s), s)
    check('%s: the base URL still goes through' % what, len(s) >= 1 and all('ANTHROPIC_BASE_URL=' + BASE in l for l in s), s)


# the helper
import kit_env
env = {'ANTHROPIC_API_KEY': 'k', 'ANTHROPIC_AUTH_TOKEN': 't', 'ANTHROPIC_BASE_URL': 'http://x', 'PATH': '/bin',
       'CLAUDE_CODE_SESSION_ID': 's', 'CLAUDECODE': '1', 'CLAUDE_PID': '5', 'CLAUDE_EFFORT': 'low', 'ANTHROPIC_MODEL': 'm'}
before = dict(env)
c = kit_env.clean_env(env)
check('clean_env: the key and the token are out', 'ANTHROPIC_API_KEY' not in c and 'ANTHROPIC_AUTH_TOKEN' not in c, c)
check('clean_env: every other variable stays, the base URL too',
      all(c.get(k) == v for k, v in env.items() if k not in kit_env.NO_KEYS), c)
check('clean_env: the environment it is given is not changed', env == before)
c = kit_env.clean_env({'ANTHROPIC_API_KEY': '', 'ANTHROPIC_AUTH_TOKEN': '', 'PATH': '/bin'})
check('clean_env: an empty key and an empty token are out too', c == {'PATH': '/bin'}, c)
c = kit_env.clean_env(env, kit_env.SESSION_PREFIXES)
check('clean_env: the session prefixes go with the key and the token, and nothing more',
      sorted(c) == ['ANTHROPIC_BASE_URL', 'ANTHROPIC_MODEL', 'PATH'], sorted(c))
c = kit_env.clean_env()
check('clean_env: with no argument it copies os.environ without the key and the token, and os.environ keeps them',
      'ANTHROPIC_API_KEY' not in c and c.get('ANTHROPIC_BASE_URL') == BASE and os.environ['ANTHROPIC_API_KEY'] == KEY
      and os.environ['ANTHROPIC_AUTH_TOKEN'] == TOKEN)
c['NEW'] = '1'
check('clean_env: a copy, so a change to it does not reach os.environ', 'NEW' not in os.environ)
check('NO_KEYS lists exactly the key and the token', set(kit_env.NO_KEYS) == {'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN'})

# the reply check (working-rules-hook.py: ask() is also what whats-new.py ste and ste-hook.py call)
w = load('working-rules-hook.py')
w.CLAUDE = STUB
clean('working-rules-hook.py ask()', lambda: w.ask('The press job is on the schedule. The due day is shown in red.'))

# the effort judge (effort-hook.py), and the name call, which uses its CLAUDE (name-hook.py)
e = load('effort-hook.py')
e.CLAUDE = STUB
clean('effort-hook.py judge()', lambda: e.judge('Reply with low or high.'))
n = load('name-hook.py')
n.effort.CLAUDE = STUB
clean('name-hook.py ask_model()', lambda: n.ask_model('Name the session.', 'The press job needs a new die.'))

# the same-work call (same-work.py)
s = load('same-work.py')
s.STUB = ''
s.e.CLAUDE = STUB
clean('same-work.py ask_model()', lambda: s.ask_model('Which open session already does this work?'))

# the reply watch's check (watch.py) and the Workrouter read (wait.py haiku_calls, which watch.py uses too)
wt = load('watch.py')
wt.STUB = ''
clean('watch.py ask()', lambda: wt.ask("Is the new message about this session's work?", STUB))
wa = load('wait.py')
wa.CLAUDE = STUB
clean('wait.py haiku_calls()', lambda: wa.haiku_calls('Read the thread.', ['mcp__x__read'], 20))

# the check-in note (checkin.py)
ci = load('checkin.py')
ci.STUB, ci.NO_MODEL, ci.CLAUDE = '', False, STUB
clean('checkin.py summary()', lambda: ci.summary('The press job ran 3 tests.', 'Press job'))

# the usage scan's kind call (usage-scan.py)
us = load('usage-scan.py')
us.CLAUDE = STUB
clean('usage-scan.py ask_kind()', lambda: us.ask_kind({'title': 'Press job'}, []))

# the one try of a new model (session-model.py)
sm = load('session-model.py')
clean('session-model.py ask()', lambda: sm.ask(STUB, 'claude-opus-9'))

# the app rules refresh (app-rules-hook.py)
ar = load('app-rules-hook.py')
ar.CLAUDE = STUB
ar.DIR = os.path.join(tmp, 'app-rules')
ar.TRIED = os.path.join(ar.DIR, 'refresh.tried')
ar.LOG = LOG
clean('app-rules-hook.py refresh()', ar.refresh)

# a session's own variables still go too, where a caller dropped them before
os.environ['CLAUDE_CODE_SESSION_ID'] = 'abc'
clean('working-rules-hook.py ask() with a session variable set', lambda: w.ask('The press job is on the schedule. Open it.'))
check('...and the stub saw no CLAUDE_CODE_SESSION_ID', all('CLAUDE_CODE_SESSION' not in l for l in seen()), seen())
del os.environ['CLAUDE_CODE_SESSION_ID']

# the long-running start: start_screen() goes through a login shell, which reads ~/.zshenv and ~/.zprofile, so a key
# exported there must be unset right before claude. A fake profile in the temp HOME exports both keys; the stub
# `claude` writes down what it gets. The screen itself is not started: subprocess.run is a stand-in that runs the
# same zsh -lc command with the same env, but without screen.
for prof in ('.zshenv', '.zprofile', '.zlogin'):
    with open(os.path.join(HOME, prof), 'w') as f:
        f.write('export ANTHROPIC_API_KEY=profile-key ANTHROPIC_AUTH_TOKEN=profile-token ANTHROPIC_BASE_URL=%s\n' % BASE)
CHAT_SEEN = os.path.join(tmp, 'chat-sees.txt')
CHAT = os.path.join(tmp, 'chat-claude')
with open(CHAT, 'w') as f:
    f.write('#!/bin/sh\nenv | grep -E "^ANTHROPIC_" | sort | tr "\\n" " " > "%s"\n' % CHAT_SEEN)
os.chmod(CHAT, 0o755)
os.environ['STTARK_CHAT_CLAUDE'] = CHAT
os.environ['STTARK_CLAUDE_JSON'] = os.path.join(tmp, 'claude.json')
ef = load('effort-hook.py')
ef.quit_screen = lambda name: None
real_run, calls = ef.subprocess.run, []


def fake_screen(argv, **kw):
    if argv[0] != '/usr/bin/screen':
        return real_run(argv, **kw)
    calls.append(argv)
    shell = argv[argv.index('/bin/zsh'):]
    return real_run(shell, **dict(kw, env=dict(kw['env'], PATH='/usr/bin:/bin:/usr/sbin:/sbin')))


ef.subprocess.run = fake_screen
try:
    ef.start_screen('zzzzzzzz-0000', HOME)
finally:
    ef.subprocess.run = real_run
cmd = calls[0][-1] if calls else ''
check('start_screen() still uses a login shell (/bin/zsh -lc) for PATH and the rest', calls and calls[0][-3:-1] == ['/bin/zsh', '-lc'], calls)
unset = 'unset ' + ' '.join(kit_env.NO_KEYS)
check('start_screen(): the command unsets both variables right before exec claude',
      (unset + ' && exec ') in cmd and cmd.index(unset) < cmd.index('exec '), cmd)
got = open(CHAT_SEEN).read() if os.path.exists(CHAT_SEEN) else None
check('start_screen(): claude gets no key and no token from a profile that exports them, and the base URL stays',
      got is not None and 'ANTHROPIC_API_KEY' not in got and 'ANTHROPIC_AUTH_TOKEN' not in got and 'ANTHROPIC_BASE_URL=' + BASE in got, got)

# a guard: a hook that starts `claude -p` must use kit_env (the call's env=), so a new caller cannot forget it
callers = []
for fname in sorted(os.listdir(HOOKS)):
    if not fname.endswith('.py'):
        continue
    src = open(os.path.join(HOOKS, fname)).read()
    if re.search(r"\[[^\]\n]*(CLAUDE|claude)[^\]\n]*'-p'", src) or re.search(r"\[\s*(\w+\.)?CLAUDE,\s*'-p'", src):
        callers.append(fname)
        check('%s starts `claude -p` and uses kit_env.clean_env' % fname,
              'import kit_env' in src and 'kit_env.clean_env(' in src)
check('the guard found every caller this test runs',
      set(callers) == {'working-rules-hook.py', 'effort-hook.py', 'name-hook.py', 'same-work.py', 'watch.py', 'wait.py',
                       'checkin.py', 'usage-scan.py', 'app-rules-hook.py', 'session-model.py'}, callers)

# the helper ships, and a hook finds it when a link starts it (claude-wait is a link to wait.py)
build = open(os.path.join(ROOT, 'build.sh')).read()
check('build.sh copies Resources whole into the app, so kit_env.py goes with the hooks',
      'cp -R Resources/* $APP/Contents/Resources/' in build)
app = os.path.join(tmp, 'app', 'hooks')
shutil.copytree(HOOKS, app, ignore=shutil.ignore_patterns('__pycache__'))
os.makedirs(os.path.join(HOME, '.local', 'bin'))
link = os.path.join(HOME, '.local', 'bin', 'claude-wait')
os.symlink(os.path.join(app, 'wait.py'), link)
run_env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
r = subprocess.run(['/usr/bin/python3', link, '--help'], capture_output=True, text=True, cwd=tmp, env=run_env)
check('claude-wait, a link to wait.py, starts and finds kit_env.py in the app folder',
      r.returncode == 0 and 'claude-wait' in r.stdout, r.stderr)
os.remove(os.path.join(app, 'kit_env.py'))
r = subprocess.run(['/usr/bin/python3', link, '--help'], capture_output=True, text=True, cwd=tmp, env=run_env)
check('without kit_env.py a hook stops with an error and never runs a call with a key',
      r.returncode != 0 and 'kit_env' in r.stderr, r.stderr)

shutil.rmtree(tmp, ignore_errors=True)
print('\n%s' % ('FAILED: %d' % fails if fails else 'all passed'))
sys.exit(1 if fails else 0)
