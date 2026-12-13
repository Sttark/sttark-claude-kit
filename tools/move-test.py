#!/usr/bin/python3
"""Checks move.py (claude-move) on made-up sessions and folders in a temporary folder. "The server" is a second
home folder on this machine (STTARK_MOVE_LOCAL), and STTARK_MOVE_DRY starts, stops, archives and renames nothing.
A git work tree moves to the server with its commits, its uncommitted changes and its new files, and comes back
fast-forward with the server's work; a plain folder moves as files; the conversation moves without its Remote
Control link; each side records what keep() needs; and a move back stops, with the server copy still running, when
the Mac has work of its own made after the move."""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'Resources', 'hooks', 'move.py')
tmp = tempfile.mkdtemp(prefix='kit-move-test-')
mac_kit, mac_claude, srv = (os.path.join(tmp, d) for d in ('kit', 'claude', 'srv'))
for d in (mac_kit, os.path.join(srv, 'kit'), os.path.join(srv, '.claude'), os.path.join(tmp, 'desktop')):
    os.makedirs(d, exist_ok=True)
ENV = dict(os.environ, STTARK_KIT_DIR=mac_kit, STTARK_KIT_LOG=os.path.join(tmp, 'kit.log'),
           STTARK_CLAUDE_DIR=mac_claude, STTARK_DESKTOP_SESSIONS=os.path.join(tmp, 'desktop'),
           STTARK_MOVE_LOCAL=srv, STTARK_MOVE_DRY='1', STTARK_MIGRATE_DRY='1',
           GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com', GIT_COMMITTER_NAME='t',
           GIT_COMMITTER_EMAIL='t@example.com')
ENV.pop('CLAUDE_CODE_SESSION_ID', None)
failed = 0


def check(what, ok):
    global failed
    print(('ok   ' if ok else 'FAIL ') + what)
    failed += not ok


def run(*args):
    p = subprocess.run([sys.executable, SCRIPT, *args], env=ENV, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def sh(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, env=ENV, capture_output=True, text=True, check=True).stdout.strip()


def enc(folder):
    return ''.join(c if c.isalnum() else '-' for c in folder)


def conversation(sid, cwd):
    d = os.path.join(mac_claude, 'projects', enc(cwd))
    os.makedirs(d, exist_ok=True)
    lines = [{'type': 'user', 'entrypoint': 'cli', 'cwd': cwd, 'sessionId': sid, 'message': {'role': 'user',
              'content': 'Fix the press 4 job'}},
             {'type': 'bridge-session', 'sessionId': sid, 'bridgeSessionId': 'cse_01oldlink'},
             {'type': 'custom-title', 'customTitle': 'Press 4 job', 'sessionId': sid}]
    with open(os.path.join(d, sid + '.jsonl'), 'w') as f:
        f.write(''.join(json.dumps(l, separators=(',', ':')) + '\n' for l in lines))


def state(kit):
    try:
        return json.load(open(os.path.join(kit, 'state.json')))
    except (OSError, ValueError):
        return {}


def alone(kit):
    return (state(kit).get('keep') or {}).get('alone') or {}


def moved():
    return json.load(open(os.path.join(mac_kit, 'move.json')))['moved']


root = os.path.join(srv, 'projects')
code, out = run('--setup', 'test-server', '--root', root)
check('--setup reaches "the server" and records its projects folder', code == 0 and root in out)

# a git work tree: one commit, an uncommitted change and a new file
G = '11111111-aaaa-4aaa-8aaa-000000000001'
repo = os.path.join(tmp, 'mac', 'press-job')
os.makedirs(repo)
sh(repo, 'git', 'init', '-q', '-b', 'main')
open(os.path.join(repo, 'job.txt'), 'w').write('one\n')
sh(repo, 'git', 'add', '.')
sh(repo, 'git', 'commit', '-qm', 'first')
open(os.path.join(repo, 'job.txt'), 'a').write('two (not committed)\n')
open(os.path.join(repo, 'notes.txt'), 'w').write('new file\n')
conversation(G, repo)

code, out = run(G, 'server')
dest = os.path.join(root, 'press-job')
check('a git session moves to the server', code == 0 and 'runs on the server now' in out)
check('the server folder has the commit', os.path.isdir(dest) and sh(dest, 'git', 'log', '--format=%s') == 'first')
check('the uncommitted change came too', open(os.path.join(dest, 'job.txt')).read() == 'one\ntwo (not committed)\n')
check('the new file came too', os.path.exists(os.path.join(dest, 'notes.txt')))
srv_t = os.path.join(srv, '.claude', 'projects', enc(dest), G + '.jsonl')
check('the conversation is in the server folder\'s project folder',
      os.path.exists(srv_t) and 'Fix the press 4 job' in open(srv_t).read())
check('without its old Remote Control link', os.path.exists(srv_t) and 'bridge-session' not in open(srv_t).read())
check('the server keeps it running (keep.alone, own)',
      any(v.get('transcript') == srv_t and v.get('own') for v in alone(os.path.join(srv, 'kit')).values()))
check('the Mac records where it went', moved().get(G, {}).get('where') == 'server' and
      moved()[G]['server'] == dest and moved()[G]['mac'] == os.path.realpath(repo))
check('the Mac keeps none of it', not any(G in json.dumps(v) for v in alone(mac_kit).values()))

# work on the server, then back to the Mac
sh(dest, 'git', 'add', '.')
sh(dest, 'git', 'commit', '-qm', 'server work')
open(os.path.join(dest, 'job.txt'), 'a').write('three (server, not committed)\n')
code, out = run(G, 'mac')
check('it moves back to the Mac', code == 0 and 'runs on this Mac again' in out)
check('the Mac branch fast-forwarded to the server commit', sh(repo, 'git', 'log', '-1', '--format=%s') == 'server work')
check('the server\'s uncommitted change came back',
      open(os.path.join(repo, 'job.txt')).read() == 'one\ntwo (not committed)\nthree (server, not committed)\n')
mac_t = os.path.join(mac_claude, 'projects', enc(os.path.realpath(repo)), G + '.jsonl')
check('the conversation is back on the Mac without a link',
      os.path.exists(mac_t) and 'bridge-session' not in open(mac_t).read())
check('the server keeps it no longer', not any(v.get('transcript') == srv_t for v in alone(os.path.join(srv, 'kit')).values()))
check('the Mac keeps it running now', any(v.get('transcript') == mac_t for v in alone(mac_kit).values()))
check('the Mac records it is back', moved()[G]['where'] == 'mac')
code, out = run(G, 'mac')
check('a second move back says it runs here already', code == 0 and 'already' in out)

# to the server again; then the Mac commits on its own, so the move back must stop before the server copy stops
sh(repo, 'git', 'add', '.')
sh(repo, 'git', 'commit', '-qm', 'mac work')
code, out = run(G, 'server')
check('it moves to the server a second time (fast-forward there)', code == 0 and
      sh(dest, 'git', 'log', '-1', '--format=%s') == 'mac work')
open(os.path.join(repo, 'job.txt'), 'a').write('mac after the move\n')
sh(repo, 'git', 'commit', '-qam', 'mac after the move')
code, out = run(G, 'mac')
check('a move back stops when the Mac has commits made after the move', code == 1 and 'still runs on the server' in out)
check('and the server copy still runs (keep.alone)',
      any(v.get('transcript') == srv_t for v in alone(os.path.join(srv, 'kit')).values()))

# a folder that is not a git work tree
P = '22222222-bbbb-4bbb-8bbb-000000000002'
plain = os.path.join(tmp, 'mac', 'drawings')
os.makedirs(os.path.join(plain, 'node_modules'))
open(os.path.join(plain, 'frame.step'), 'w').write('solid\n')
open(os.path.join(plain, 'node_modules', 'big.js'), 'w').write('x\n')
conversation(P, plain)
code, out = run(P, 'server')
pdest = os.path.join(root, 'drawings')
check('a plain folder moves as files', code == 0 and os.path.exists(os.path.join(pdest, 'frame.step')))
check('without node_modules', not os.path.exists(os.path.join(pdest, 'node_modules')))
open(os.path.join(pdest, 'frame.step'), 'w').write('solid, changed on the server\n')
os.utime(os.path.join(pdest, 'frame.step'), (2e9, 2e9))
code, out = run(P, 'mac')
check('and comes back with the server\'s change', code == 0 and
      open(os.path.join(plain, 'frame.step')).read() == 'solid, changed on the server\n')

code, out = run('99999999-0000-4000-8000-000000000009', 'server')
check('an unknown session: exit 2', code == 2)
code, out = run(G)
check('no place given: exit 2', code == 2)

print('all passed' if not failed else f'{failed} failed')
sys.exit(1 if failed else 0)
