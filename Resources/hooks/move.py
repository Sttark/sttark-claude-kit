#!/usr/bin/python3
"""Move a Claude Code session between this Mac and the Kit's Linux server in one step, with its whole conversation
and its folder, and back again.

A session that runs on the server keeps working while the Mac sleeps or is away, and still shows in the Claude app
and on the phone through Remote Control. A move does every step a person would otherwise do by hand:

  to the server   copy the folder (a git work tree as its commits, uncommitted changes and new files; any other
                  folder as files), copy the conversation without its Remote Control link, start it there with the
                  Kit (folder marked trusted, Remote Control on, kept running after a restart), close the Mac copy,
                  and archive the Mac copy's link, so the Claude app shows one session, the one on the server.
  back to the Mac the same steps the other way: the server's copy stops and its link is archived, the folder's
                  changes come back (fast-forward only: a Mac branch that moved stops the move), and the Mac starts
                  the conversation with a new link.

  claude-move <session> server [--folder <path>]  run it on the server from now on. --folder: the folder to copy,
                                                  when the session ran in a big folder that holds many projects
  claude-move <session> mac                       bring a session that runs on the server back to this Mac
  claude-move --setup <user@host> [--root <dir>]  once: the server, and the folder on it that projects go in
                                                  (default: projects in the server user's home folder)
  claude-move --list                              the sessions this Mac moved, and where each runs now

<session> is the conversation id, a unique start of it (6 characters or more), or its name. A session in a reply
moves when the reply ends; a session can move itself (run in it, the command moves it when this reply ends).

On the server (the Mac runs these over ssh): move.py --receive <job>, move.py --release <id> --folder <dir> [--wait],
move.py --settle <dir> <fingerprint> (drop the uncommitted work that went back to the Mac).

Exit codes: 0 moved (or moves when its reply ends), 1 failed (it still runs where it ran), 2 no such session,
3 not set up.

Test variables: STTARK_MOVE_LOCAL=<folder> runs "the server" on this machine with that folder as its home (no ssh),
STTARK_MOVE_DRY=1 starts, stops, archives and renames nothing (the new link is made up), and the other hooks'
STTARK_KIT_DIR, STTARK_KIT_LOG and STTARK_CLAUDE_DIR. tools/move-test.py uses them.
"""
import glob, hashlib, importlib.util, json, os, re, shlex, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))  # claude-move is a link to this file


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


migrate = _load('migrate', 'migrate.py')  # live(), close(), wait_link(), register(), rename(), find(), links()
effort = migrate.effort
KIT = migrate.KIT
CONF = os.path.join(KIT, 'move.json')
CLAUDE_DIR = migrate.CLAUDE_DIR
DRY = bool(os.environ.get('STTARK_MOVE_DRY'))
LOCAL = os.environ.get('STTARK_MOVE_LOCAL') or ''  # tests: "the server" is this machine, with this home folder
SKIP = ['node_modules', '.venv', 'venv', '__pycache__', '.DS_Store', '.pytest_cache', '.mypy_cache']
MAX_KB = 2 * 1024 * 1024  # a folder that is not a git work tree copies only up to 2 GB
WAIT = 6 * 3600  # a move that waits for a reply to end gives up after this


def log(line):
    effort.log('move   ' + line)


# MARK: settings

def conf():
    try:
        return json.load(open(CONF))
    except (OSError, ValueError):
        return {}


def save(c):
    tmp = CONF + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(c, f, indent=1)
    os.replace(tmp, CONF)


def project_dir(folder):
    """Claude Code's folder for a working folder's conversations: every character other than a letter or digit
    becomes '-'."""
    return re.sub(r'[^A-Za-z0-9]', '-', folder)


# MARK: the other machine

def remote(cmd, timeout=900):
    """Run a shell command on the server: (exit code, output). In tests, on this machine with LOCAL as home."""
    if LOCAL:
        env = dict(os.environ, HOME=LOCAL, STTARK_KIT_DIR=os.path.join(LOCAL, 'kit'),
                   STTARK_CLAUDE_DIR=os.path.join(LOCAL, '.claude'))
        r = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, timeout=timeout, env=env)
    else:
        r = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', conf()['server'], cmd],
                           capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return r.returncode, (r.stdout + r.stderr).strip()


def remote_move(args, timeout=900):
    """This script on the server; its answer is the JSON on its last line."""
    script = shlex.quote(os.path.join(HERE, 'move.py')) if LOCAL else \
        '"$HOME/.local/share/sttark-claude-kit/hooks/move.py"'
    code, out = remote(f'python3 {script} ' + ' '.join(shlex.quote(a) for a in args), timeout)
    last = out.strip().splitlines()[-1] if out.strip() else ''
    try:
        return code, json.loads(last)
    except ValueError:
        return code, {'error': out[-600:] or f'exit {code}'}


def send(paths, dest):
    """Copy local files into a folder on the server."""
    if LOCAL:
        os.makedirs(dest, exist_ok=True)
        for p in paths:
            shutil.copy(p, dest)
        return True
    remote(f'mkdir -p {shlex.quote(dest)}')
    return subprocess.run(['scp', '-q', '-o', 'BatchMode=yes', *paths, f'{conf()["server"]}:{dest}/'],
                          stdin=subprocess.DEVNULL).returncode == 0


def fetch(paths, dest):
    """Copy files on the server into a local folder."""
    os.makedirs(dest, exist_ok=True)
    if LOCAL:
        for p in paths:
            shutil.copy(p, dest)
        return True
    return subprocess.run(['scp', '-q', '-o', 'BatchMode=yes', *[f'{conf()["server"]}:{p}' for p in paths],
                           dest + '/'], stdin=subprocess.DEVNULL).returncode == 0


def rsync(src, dst):
    """Copy a folder that is not a git work tree; a newer file on the receiving side stays."""
    ssh = [] if LOCAL else ['-e', 'ssh -o BatchMode=yes']
    excl = [a for s in SKIP for a in ('--exclude', s)]
    return subprocess.run(['rsync', '-a', '--update', *ssh, *excl, src, dst], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)


def rhost(path):
    return path if LOCAL else f'{conf()["server"]}:{path}'


# MARK: a git work tree as files to send

def git(folder, *args):
    r = subprocess.run(['git', '-C', folder, *args], capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def is_repo(folder):
    top = git(folder, 'rev-parse', '--show-toplevel')[1]
    return bool(top) and os.path.realpath(top) == os.path.realpath(folder)


def fingerprint(folder):
    """The uncommitted changes and new files of a work tree, as (patch, new files, hash of both)."""
    patch = subprocess.run(['git', '-C', folder, 'diff', 'HEAD', '--binary'], capture_output=True).stdout
    new = [n.decode() for n in subprocess.run(['git', '-C', folder, 'ls-files', '-o', '--exclude-standard', '-z'],
                                              capture_output=True).stdout.split(b'\0') if n]
    return patch, new, hashlib.sha256(patch + '\0'.join(sorted(new)).encode()).hexdigest()


def pack(folder, out):
    """A git work tree as files in `out`: the branch's commits (a bundle, so commits that were never pushed come
    too), the uncommitted changes (a binary patch) and the new files git does not ignore (a tar)."""
    _, branch, _ = git(folder, 'rev-parse', '--abbrev-ref', 'HEAD')
    _, head, _ = git(folder, 'rev-parse', 'HEAD')
    _, url, _ = git(folder, 'remote', 'get-url', 'origin')
    code, _, err = git(folder, 'bundle', 'create', os.path.join(out, 'commits.bundle'), 'HEAD',
                       *([branch] if branch != 'HEAD' else []))
    if code:
        raise RuntimeError(f'git bundle failed: {err[:200]}')
    patch, new, digest = fingerprint(folder)
    open(os.path.join(out, 'changes.patch'), 'wb').write(patch)
    subprocess.run(['tar', '-czf', os.path.join(out, 'new-files.tgz'), '-C', folder, '--', *new] if new else
                   ['tar', '-czf', os.path.join(out, 'new-files.tgz'), '-T', '/dev/null'], check=True)
    return {'branch': branch, 'head': head, 'url': url, 'changes': digest}


def unpack(folder, files, g, may_clone=True):
    """Bring a packed work tree into `folder`: clone it from its remote (else start an empty repo) when it is not
    there, take the commits (fast-forward only), then the changes and the new files. '' or what stopped it."""
    bundle, patch, new = (os.path.join(files, n) for n in ('commits.bundle', 'changes.patch', 'new-files.tgz'))
    if not os.path.isdir(os.path.join(folder, '.git')):
        if os.path.exists(folder) and os.listdir(folder):
            return f'{folder} is there and is not a git work tree'
        os.makedirs(os.path.dirname(folder), exist_ok=True)
        if not (may_clone and g.get('url') and
                git(os.path.dirname(folder), 'clone', '-q', '--no-checkout', g['url'], folder)[0] == 0):
            os.makedirs(folder, exist_ok=True)
            git(folder, 'init', '-q')
            if g.get('url'):
                git(folder, 'remote', 'add', 'origin', g['url'])
    has_head = git(folder, 'rev-parse', '-q', '--verify', 'HEAD')[0] == 0
    if has_head and git(folder, 'status', '--porcelain')[1]:
        return f'{folder} has uncommitted changes'
    code, _, err = git(folder, 'fetch', '-q', bundle, '+HEAD:refs/kit-move/head')
    if code:
        return f'the commits did not come over: {err[:200]}'
    head, branch = g['head'], g['branch']
    if branch != 'HEAD':
        mine = git(folder, 'rev-parse', '-q', '--verify', f'refs/heads/{branch}')[1]
        if mine and git(folder, 'merge-base', '--is-ancestor', mine, head)[0] != 0:
            return f'branch {branch} in {folder} has commits that the other copy does not have; merge them first'
        if has_head and git(folder, 'rev-parse', '--abbrev-ref', 'HEAD')[1] == branch:
            code, _, err = git(folder, 'merge', '-q', '--ff-only', head)
        else:
            code, _, err = git(folder, 'checkout', '-q', '-B', branch, head)
    else:
        code, _, err = git(folder, 'checkout', '-q', '--detach', head)
    git(folder, 'update-ref', '-d', 'refs/kit-move/head')
    if code:
        return f'git could not check out {head[:8]}: {err[:200]}'
    if os.path.getsize(patch):
        code, _, err = git(folder, 'apply', '--binary', patch)
        if code:
            return f'the uncommitted changes did not apply: {err[:200]}'
    subprocess.run(['tar', '-xzf', new, '-C', folder], check=True)
    return ''


def drop_changes(folder, g):
    """At a move back: the Mac still has the uncommitted changes and new files that went to the server with the
    session. They come back from the server (with what the server did since), so the Mac's copy of them goes first,
    but only when it is exactly what went (the same fingerprint); else the move stops."""
    if not git(folder, 'status', '--porcelain')[1]:
        return ''
    _, new, digest = fingerprint(folder)
    if digest != g.get('changes'):
        return f'{folder} has uncommitted changes made after the session moved to the server'
    git(folder, 'checkout', '-q', '--', '.')
    for n in new:
        p = os.path.join(folder, n)
        if os.path.isfile(p):
            os.remove(p)
    return ''


# MARK: the conversation

def clean_transcript(src, dst):
    """Copy a conversation without its Remote Control link lines: the copy that starts from it gets a new link, so
    the Claude app shows it as its own session, not as the copy it came from."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(src, 'rb') as f, open(dst + '.tmp', 'wb') as g:
        for line in f:
            if b'"type":"bridge-session"' not in line:
                g.write(line)
    os.replace(dst + '.tmp', dst)
    side, dside = src[:-len('.jsonl')], dst[:-len('.jsonl')]
    if os.path.isdir(side) and side != dside:
        shutil.copytree(side, dside, dirs_exist_ok=True)
    title = os.path.join(dside, 'custom-title.json')
    try:
        t = json.load(open(title))
        if t.pop('onServer', None) is not None:  # the old link's title record
            json.dump(t, open(title, 'w'))
    except (OSError, ValueError):
        pass


def pack_transcript(path, out):
    """The conversation and its side folder (agents, title) as one tar."""
    base = os.path.basename(path)[:-len('.jsonl')]
    names = [base + '.jsonl'] + ([base] if os.path.isdir(path[:-len('.jsonl')]) else [])
    subprocess.run(['tar', '-czf', os.path.join(out, 'conversation.tgz'), '-C', os.path.dirname(path), *names],
                   check=True)


def unpack_transcript(files, sid, folder):
    """Put the conversation where Claude Code looks for the folder's conversations, without its old link."""
    tmp = tempfile.mkdtemp(dir=files)
    subprocess.run(['tar', '-xzf', os.path.join(files, 'conversation.tgz'), '-C', tmp], check=True)
    dst = os.path.join(CLAUDE_DIR, 'projects', project_dir(folder), sid + '.jsonl')
    clean_transcript(os.path.join(tmp, sid + '.jsonl'), dst)
    shutil.rmtree(tmp, ignore_errors=True)
    return dst


def old_link(transcript):
    ids = [i for i in migrate.links(transcript) if i]
    return ids[-1] if ids else ''


def archive(link, why):
    """Archive a copy's old link, so the Claude app no longer lists it next to the copy that took over."""
    if DRY or not link:
        return
    try:
        status, _ = effort.sse().archive(link)
        log(f'{link[4:12]} archived ({why}): {status}')
    except Exception as e:
        log(f'{link[4:12]} could not be archived ({why}): {e!r}'[:300])


def start_here(sid, folder, transcript, title, model, first_words):
    """Start the conversation on this machine as every Kit start on its own does (start_screen(): folder trusted,
    Remote Control on), wait for its new link, and keep it running after a restart. The link, or ''."""
    first = os.path.join(KIT, f'move-{sid[:8]}.txt')
    open(first, 'w').write(first_words)
    x = {'id': sid, 'transcript': transcript, 'title': title, 'model': model, 'cwd': folder}
    if DRY:
        new = 'cse_dry' + sid.replace('-', '')[:20]
    else:
        name = effort.start_screen(sid, folder, model, first=first)
        new = migrate.wait_link(x, name, 0)
        if not new:
            effort.quit_screen(name)
            return ''
        migrate.rename(new, title)
    migrate.register(x, new)
    return new


def stop_here(sid, transcript):
    """Stop this machine's copy: its kit screen, any other process that runs it, and the Kit's keep of it."""
    if not DRY:
        effort.quit_screen('kit-' + sid[:8])
        r = migrate.live().get(sid)
        if r and not migrate.close(r['pid']):
            return False
    with effort.state() as s:
        alone = (s.get('keep') or {}).get('alone') or {}
        for link in [k for k, v in alone.items() if v.get('transcript') == transcript]:
            alone.pop(link, None)
    return True


def wait_idle(sid, wait=WAIT):
    """Until the session's reply ends (or it is not running). False when it is still in a reply after `wait`."""
    t0 = time.time()
    while time.time() - t0 < wait:
        r = migrate.live().get(sid)
        if not r or r['status'] == 'idle':
            time.sleep(2)
            r = migrate.live().get(sid)
            if not r or r['status'] == 'idle':
                return True
        time.sleep(2)
    return False


def first_words(where, folder, before):
    return (f'[Sttark Claude Kit] claude-move moved this session to {where}. The conversation is the same. Its folder '
            f'is now {folder}' + (f' (it was {before}; read old paths as this folder)' if before != folder else '') +
            '. The Kit keeps it running, with Remote Control on. Reply in one line that you are ready, and do no other '
            'work until you are asked.')


# MARK: on the server

def receive(job_file):
    """Server side of a move to the server: the folder, the conversation, the start."""
    job = json.load(open(job_file))
    files, folder, sid = os.path.dirname(job_file), job['folder'], job['id']
    if job.get('git'):
        why = unpack(folder, files, job['git'])
        if why:
            return {'error': why}
    elif not os.path.isdir(folder):
        return {'error': f'{folder} did not come over'}
    transcript = unpack_transcript(files, sid, folder)
    new = start_here(sid, folder, transcript, job['title'], job.get('model') or '',
                     first_words('the Linux server', folder, job.get('before') or folder))
    if not new:
        return {'error': 'it started, but got no Remote Control link in 90 seconds; its screen is kit-' + sid[:8]}
    shutil.rmtree(files, ignore_errors=True)
    log(f'{sid[:8]} "{job["title"]}" came from the Mac to {folder} as {new}')
    return {'link': new, 'folder': folder}


def release(sid, folder, wait):
    """Server side of a move back: stop the copy here, archive its link, pack the folder and the conversation."""
    paths = glob.glob(os.path.join(CLAUDE_DIR, 'projects', '*', sid + '.jsonl'))
    if not paths:
        return {'error': f'no conversation {sid} on the server'}
    transcript = max(paths, key=os.path.getmtime)
    r = migrate.live().get(sid)
    if r and r['status'] != 'idle':
        if not wait:
            return {'busy': True}
        if not wait_idle(sid):
            return {'error': 'it was still in a reply after 6 hours'}
    if not os.path.isdir(folder):
        return {'error': f'no folder {folder} on the server'}
    link = old_link(transcript)
    if not stop_here(sid, transcript):
        return {'error': 'the server copy did not stop'}
    archive(link, 'moved to the Mac')
    out = tempfile.mkdtemp(prefix='kit-move-')
    job = {'folder': folder, 'files': out}
    if is_repo(folder):
        job['git'] = pack(folder, out)
    pack_transcript(transcript, out)
    log(f'{sid[:8]} left the server for the Mac (from {folder})')
    return job


# MARK: on the Mac

def to_server(x, folder):
    c = conf()
    src = os.path.realpath(folder or effort.repo_root(x['cwd']))
    if not os.path.isdir(src):
        return 1, f'The folder {src} is not there. Name the folder to copy with --folder.'
    if src == os.path.realpath(os.path.expanduser('~')):
        return 1, 'The session ran in your home folder. Name the folder to copy with --folder.'
    root = c.get('root') or remote('echo "$HOME/projects"')[1].splitlines()[-1]
    dest = root.rstrip('/') + '/' + os.path.basename(src)
    out = tempfile.mkdtemp(prefix='kit-move-')
    job = {'id': x['id'], 'title': x['title'], 'model': x.get('model') or '', 'folder': dest, 'before': x['cwd']}
    try:
        if is_repo(src):
            job['git'] = pack(src, out)
        else:
            kb = int(subprocess.run(['du', '-sk', src], capture_output=True, text=True).stdout.split()[0])
            if kb > MAX_KB:
                return 1, f'{src} holds {kb // 1024} MB, too much to copy. Name the project folder with --folder.'
            remote(f'mkdir -p {shlex.quote(dest)}')
            r = rsync(src.rstrip('/') + '/', rhost(dest) + '/')
            if r.returncode:
                return 1, f'The folder did not copy: {r.stderr.strip()[:300]}'
        pack_transcript(x['transcript'], out)
        json.dump(job, open(os.path.join(out, 'job.json'), 'w'))
        files = remote('mktemp -d /tmp/kit-move-XXXXXX')[1].splitlines()[-1]
        if not send(glob.glob(os.path.join(out, '*')), files):
            return 1, 'The files did not copy to the server (ssh). It still runs on the Mac.'
        _, res = remote_move(['--receive', files + '/job.json'])
        if not res.get('link'):
            return 1, f'The server did not start it: {res.get("error")}. It still runs on the Mac.'
        link = old_link(x['transcript'])
        stop_here(x['id'], x['transcript'])
        archive(link, 'moved to the server')
        c.setdefault('moved', {})[x['id']] = {'where': 'server', 'title': x['title'], 'mac': src, 'server': dest,
                                              'link': res['link'], 'git': job.get('git'), 'at': time.time(),
                                              'model': x.get('model') or ''}
        save(c)
        log(f'{x["id"][:8]} "{x["title"]}" moved to the server: {dest} as {res["link"]}')
        return 0, (f'"{x["title"]}" runs on the server now, in {dest}. It shows in the Claude app and on your phone, '
                   f'and keeps working when this Mac sleeps.')
    finally:
        shutil.rmtree(out, ignore_errors=True)


def to_mac(sid, m, wait=False):
    c = conf()
    title = m.get('title') or sid[:8]
    folder = m.get('mac') or ''
    if not folder:
        return 1, f'This Mac has no record of the folder "{title}" came from.'
    g = m.get('git') or {}
    if g:  # what can stop the move is checked before the server copy stops, so a stopped move leaves it running
        if not is_repo(folder):
            return 1, f'{folder} is not a git work tree now. It still runs on the server.'
        if git(folder, 'rev-parse', 'HEAD')[1] != g.get('head') and \
                git(folder, 'merge-base', '--is-ancestor', 'HEAD', g.get('head', ''))[0] != 0:
            return 1, (f'{folder} has commits made after the session moved to the server. Push or merge them, then '
                       f'move it again. It still runs on the server.')
        if git(folder, 'status', '--porcelain')[1] and fingerprint(folder)[2] != g.get('changes'):
            return 1, (f'{folder} has uncommitted changes made after the session moved to the server. Commit or '
                       f'remove them, then move it again. It still runs on the server.')
    _, job = remote_move(['--release', sid, '--folder', m.get('server') or ''] + (['--wait'] if wait else []),
                         timeout=WAIT + 600)
    if job.get('busy'):
        return 5, ''
    if job.get('error'):
        return 1, f'The server did not let it go: {job["error"]}.'
    tmp = tempfile.mkdtemp(prefix='kit-move-')
    try:
        names = ['conversation.tgz'] + (['commits.bundle', 'changes.patch', 'new-files.tgz'] if job.get('git') else [])
        if not fetch([job['files'] + '/' + n for n in names], tmp):
            return 1, f'The files did not copy from the server (ssh). They wait in {job["files"]} on the server.'
        if job.get('git'):
            why = drop_changes(folder, g) or unpack(folder, tmp, job['git'], may_clone=False)
            if why:
                return 1, f'The folder did not come back: {why}. The files wait in {job["files"]} on the server.'
        else:
            r = rsync(rhost(job['folder'].rstrip('/')) + '/', folder.rstrip('/') + '/')
            if r.returncode:
                return 1, f'The folder did not copy back: {r.stderr.strip()[:300]}'
        transcript = unpack_transcript(tmp, sid, folder)
        new = start_here(sid, folder, transcript, title, m.get('model') or '',
                         first_words('this Mac', folder, m.get('server') or folder))
        if not new:
            return 1, f'It did not get a Remote Control link on the Mac. Its screen is kit-{sid[:8]}.'
        remote(f'rm -rf {shlex.quote(job["files"])}')
        if job.get('git'):  # the server's uncommitted work is on the Mac now: the next move there starts clean
            remote_move(['--settle', job['folder'], job['git']['changes']])
        m.update(where='mac', link=new, at=time.time())
        c.setdefault('moved', {})[sid] = m
        save(c)
        log(f'{sid[:8]} "{title}" moved back to the Mac: {folder} as {new}')
        return 0, f'"{title}" runs on this Mac again, in {folder}, with its whole conversation.'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def later(args):
    """Run this move again in the background, once the session's reply ends."""
    if not DRY:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), *args, '--later'], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd=KIT)


def find_moved(key):
    for sid, m in (conf().get('moved') or {}).items():
        if sid == key or (len(key) >= 6 and sid.startswith(key)) or (m.get('title') or '').lower() == key.lower():
            return sid, m
    return None, None


def main():
    args = sys.argv[1:]
    if not args or args[0] in ('-h', '--help'):
        print(__doc__.strip())
        return 0
    if args[0] == '--receive':
        print(json.dumps(receive(args[1])))
        return 0
    if args[0] == '--release':
        print(json.dumps(release(args[1], args[args.index('--folder') + 1], '--wait' in args)))
        return 0
    if args[0] == '--settle':
        print(json.dumps({'error': drop_changes(args[1], {'changes': args[2]})}))
        return 0
    if args[0] == '--setup' and len(args) > 1:
        c = conf()
        c['server'] = args[1]
        if '--root' in args:
            c['root'] = args[args.index('--root') + 1]
        save(c)
        _, out = remote('echo ok')
        ok = out.endswith('ok')
        print(f'Moves go to {c["server"]}' + (f', into {c["root"]}' if c.get('root') else '') +
              ('.' if ok else f', but ssh to it failed: {out[-200:]}'))
        return 0 if ok else 1
    if args[0] == '--list':
        for sid, m in (conf().get('moved') or {}).items():
            print(f'{sid}  {m.get("title")}  (on the {m.get("where")}: {m.get(m.get("where"), "")})')
        return 0
    if not conf().get('server') and not LOCAL:
        print('No server set up. Run once: claude-move --setup <user@host> [--root <folder for projects>]')
        return 3
    folder = args[args.index('--folder') + 1] if '--folder' in args else ''
    keys = [a for a in args if not a.startswith('--') and a not in ('server', 'mac', folder)]
    where = 'mac' if 'mac' in args else 'server' if 'server' in args else ''
    if not keys or not where:
        print('Usage: claude-move <session> server|mac. See claude-move --help.')
        return 2
    if where == 'server':
        x = migrate.find(keys[0])
        if not x:
            print(f'No session "{keys[0]}" on this Mac.')
            return 2
        if '--later' not in args and (os.environ.get('CLAUDE_CODE_SESSION_ID') == x['id'] or x.get('busy')):
            later(args)
            print(f'"{x["title"]}" moves to the server when this reply ends.')
            return 0
        if '--later' in args and not wait_idle(x['id']):
            log(f'{x["id"][:8]} still in a reply after 6 hours; not moved')
            return 1
        code, words = to_server(x, folder)
        print(words)
        return code
    sid, m = find_moved(keys[0])
    if not sid:
        print(f'This Mac moved no session "{keys[0]}" to the server. See claude-move --list.')
        return 2
    if m.get('where') == 'mac':
        print(f'"{m.get("title")}" runs on this Mac already.')
        return 0
    code, words = to_mac(sid, m, wait='--later' in args)
    if code == 5:
        later(args)
        print(f'"{m.get("title")}" is in a reply on the server. It moves to this Mac when the reply ends.')
        return 0
    print(words)
    return code


if __name__ == '__main__':
    sys.exit(main())
