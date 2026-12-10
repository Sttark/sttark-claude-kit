#!/usr/bin/python3
"""Tests the secret scan, a git pre-push hook (Resources/hooks/git-pre-push.py), and how install-hooks.py sets it up.
Copies only: a temp HOME (so git's global config is a temp file), a temp Kit folder and log, a temp repo and a local
bare remote. The fake key is built at run time, so this file holds none. build.sh runs it.
Run: /usr/bin/python3 tools/git-pre-push-test.py
"""
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL = os.path.join(ROOT, 'Resources/hooks/install-hooks.py')
T = tempfile.mkdtemp(prefix='pre-push-test-')
HOME, KIT, REPO, BARE = (os.path.join(T, x) for x in ('home', 'kit', 'repo', 'bare.git'))
OURS = os.path.join(KIT, 'git-hooks')
SETTINGS = os.path.join(HOME, '.claude/settings.json')
os.makedirs(os.path.dirname(SETTINGS))
env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
env.update(HOME=HOME, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=os.path.join(T, 'log'), XDG_CONFIG_HOME=os.path.join(T, 'xdg'),
           GIT_CONFIG_NOSYSTEM='1')
failed = []


def check(name, ok):
    print(('ok    ' if ok else 'FAIL  ') + name)
    if not ok:
        failed.append(name)


def run(*args, cwd=T):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=60)


def git(*args, cwd=REPO):
    return run('git', *args, cwd=cwd)


def hooks_path():
    return git('config', '--global', '--get', 'core.hooksPath', cwd=T).stdout.strip()


def install(*args):
    return run('/usr/bin/python3', INSTALL, *args)


def commit(name, text, amend=False):
    with open(os.path.join(REPO, name), 'w') as f:
        f.write(text)
    git('add', name)
    return git('commit', '-q', '-m', 'change ' + name, *(['--amend'] if amend else []))


def push(*args):
    return git('push', '-q', 'origin', *(args or ('main',)))


def remote_head(branch='main'):
    return git('rev-parse', '--verify', '-q', branch, cwd=BARE).stdout.strip()


def head():
    return git('rev-parse', 'HEAD').stdout.strip()


# --- install-hooks.py: hooksPath set, the old Claude hook entries out ---
old = {'command': '"%s/hooks/secret-scan.py"' % KIT, 'type': 'command', 'timeout': 10}
with open(SETTINGS, 'w') as f:
    json.dump({'hooks': {'PreToolUse': [{'matcher': '^(Bash|mcp__.*)$', 'hooks': [old]}],
                         'UserPromptSubmit': [{'hooks': [old]}]}}, f)
r = install()
check('install sets the global hooksPath to the Kit\'s git-hooks folder (%s)' % r.stdout.strip(), hooks_path() == OURS)
check('pre-push and the forwarders are in it',
      os.path.realpath(os.path.join(OURS, 'pre-push')).endswith('git-pre-push.py')
      and os.path.realpath(os.path.join(OURS, 'pre-commit')).endswith('git-forward.sh'))
check('the old secret scan entries are out of settings.json', 'secret-scan' not in open(SETTINGS).read())
check('--status says secret_scan', json.loads(install('--status').stdout).get('secret_scan') is True)

# --- pushes to a bare remote ---
git('init', '-q', '--bare', BARE, cwd=T)
git('init', '-q', '-b', 'main', REPO, cwd=T)
for k, v in (('user.name', 'Test'), ('user.email', 'test@sttark.com'), ('commit.gpgsign', 'false')):
    git('config', k, v)
git('remote', 'add', 'origin', BARE)

commit('README.md', 'Press schedule notes\n')
r = push()
check('a clean first push passes', r.returncode == 0 and remote_head() == head())

fake = 'sk-ant-' + 'api03-' + 'Zx9' * 12
sent = head()
commit('config.js', 'const tone = 1;\nconst k = "%s";\n' % fake)
r = push()
check('a push with a fake key is stopped', r.returncode != 0 and remote_head() == sent)
check('the message gives commit, file, line and kind, value masked', 'config.js:2: Anthropic API key (sk-a***)' in r.stderr
      and head()[:7] in r.stderr and fake not in r.stderr and 'secret-scan: allow' in r.stderr)
check('the log names the file, never the value', 'config.js:2' in open(env['STTARK_KIT_LOG']).read()
      and fake not in open(env['STTARK_KIT_LOG']).read())

commit('config.js', 'const tone = 1;\nconst k = "%s";  // secret-scan: allow\n' % fake, amend=True)
r = push()
check('the allow marker passes', r.returncode == 0 and remote_head() == head())

commit('.env.default', '# secret-scan: allow\nMODE=test\n')
r = push()
check('a flagged file name with the marker in it passes', r.returncode == 0 and remote_head() == head())
commit('.env.default', '# secret-scan: allow\nMODE=live\n')
r = push()
check('a later change to it passes, the marker from the earlier push', r.returncode == 0 and remote_head() == head())
sent = head()
commit('.env.default', '# secret-scan: allow\nMODE=live\nK=%s\n' % fake)
r = push()
check('the marker on another line does not let a key on an added line pass', r.returncode != 0
      and '.env.default:3: Anthropic API key' in r.stderr and remote_head() == sent)
git('reset', '-q', '--hard', sent)
commit('.env.default', 'MODE=live\n')
r = push()
check('a change that takes the marker out is stopped by the name', r.returncode != 0
      and '.env.default: file name' in r.stderr and remote_head() == sent)
git('reset', '-q', '--hard', sent)

git('checkout', '-q', '-b', 'supplier-quote')
commit('.env', 'MODE=test\n')
r = push('supplier-quote')
check('a new branch with a .env file is stopped by its name', r.returncode != 0 and '.env: file name' in r.stderr
      and not remote_head('supplier-quote'))
git('checkout', '-q', 'main')

# --- the repo's own hooks still run ---
own = os.path.join(REPO, '.git/hooks/pre-push')
with open(own, 'w') as f:
    f.write('#!/bin/sh\necho "$@" > "$0.args"\ncat > "$0.in"\nexit "$(cat "$0.code")"\n')
os.chmod(own, 0o755)
with open(own + '.code', 'w') as f:
    f.write('3')
sent = head()
commit('notes.txt', 'clean\n')
r = push()
check('a failing repo pre-push hook stops a clean push', r.returncode != 0 and remote_head() == sent)
check('it got the same arguments and input', open(own + '.args').read().split() == ['origin', BARE]
      and open(own + '.in').read().startswith('refs/heads/main %s refs/heads/main %s' % (head(), sent)))
with open(own + '.code', 'w') as f:
    f.write('0')
r = push()
check('a passing repo pre-push hook lets it go', r.returncode == 0 and remote_head() == head())

pre_commit = os.path.join(REPO, '.git/hooks/pre-commit')
with open(pre_commit, 'w') as f:
    f.write('#!/bin/sh\nexit 1\n')
os.chmod(pre_commit, 0o755)
before = head()
commit('notes.txt', 'more\n')
check('the repo\'s other hooks still run (a failing pre-commit stops the commit)', head() == before)

# --- install-hooks.py leaves another hooksPath, and --remove unsets only ours ---
git('config', '--global', 'core.hooksPath', '/tmp/other-hooks', cwd=T)
r = install()
check('another global hooksPath is left, with one line', hooks_path() == '/tmp/other-hooks' and 'not the Kit' in r.stdout)
install('--remove')
check('--remove leaves another hooksPath', hooks_path() == '/tmp/other-hooks')
git('config', '--global', 'core.hooksPath', OURS, cwd=T)
install('--remove')
check('--remove unsets ours', hooks_path() == '')

shutil.rmtree(T, ignore_errors=True)
print('%d failed' % len(failed) if failed else 'all passed')
sys.exit(1 if failed else 0)
