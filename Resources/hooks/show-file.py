#!/usr/bin/python3
"""claude-show: a Markdown link to a file that the Claude app can open. The Claude desktop app opens a file from a link, in
its side panel or as a file card, only when the file is inside the session's folders. A file that a session (or an agent in
its own worktree) wrote in another folder gives "Can't read this file ... It may be outside the session's folders". This
command makes such a file open.

The session's top folder is the top folder of the git repo or worktree that holds the working folder, found without git
(open-items.py find_git); the working folder itself when it is in no repo.

  claude-show <path>   a file inside the top folder: prints a Markdown link to it, as it is.
                       Any other file: copies it to <top folder>/.claude-show/<name> (a real copy, not a symbolic link, with
                       the same name) and prints a link to the copy, [name](<full path of the copy>).

The copy is a snapshot of the file at that time. Run the command again after the file changes, and give the new link. On a
name clash (another file with the name there) the copy gets a short suffix, -<6 hex digits>, before the extension; the same
bytes in the same name are not copied again, and a file this command copied is never changed by a file with another path.
A file the repo tracks is never overwritten. In a git repo the line /.claude-show/ is added once to info/exclude of the common
git folder, so git does not list the copies. A folder, a file that is not a regular file and a file over MAX_MB megabytes are
refused with a message (exit 1). Prints nothing else on stdout. No model calls. Python 3.9, no third-party imports.

STTARK_KIT_LOG points the log (lines that start with `show`) at a test log.
"""
import argparse, hashlib, importlib.util, os, shutil, subprocess, sys, time, urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')

# ---- The rules. Change them here. ----
DIR = '.claude-show'
EXCLUDE_LINE = '/.claude-show/'
MAX_MB = 20
TRACKED_WAIT = 2   # seconds git may take to say whether it tracks a file; no answer means not tracked


class Fail(Exception):
    pass


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'show ' + line + '\n')
    except OSError:
        pass


def open_items():
    """open-items.py, for the repo lookup that claude-open uses too (find_git, ask_git)."""
    spec = importlib.util.spec_from_file_location('open_items', os.path.join(HERE, 'open-items.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def top_of(cwd):
    """(top folder, common git folder or '') of the session's working folder."""
    oi = open_items()
    cwd = os.path.realpath(cwd)
    try:
        found = oi.find_git(cwd) or oi.ask_git(cwd, 'claude-show')
    except oi.Fail as e:
        raise Fail(str(e))
    return found if found else (cwd, '')


def inside(top, path):
    return path == top or path.startswith(top.rstrip('/') + '/')


def tracked(top, rel):
    """True when the repo tracks `rel` (a path from `top`). False when the answer is no or is not known."""
    try:
        r = subprocess.run(['git', '-C', top, 'ls-files', '--', rel], capture_output=True, text=True, errors='replace',
                           timeout=TRACKED_WAIT, env=dict(os.environ, LC_ALL='C'))
        return r.returncode == 0 and bool(r.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_exclude(common):
    """The line /.claude-show/ in info/exclude of the common git folder, once."""
    path = os.path.join(common, 'info', 'exclude')
    try:
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                text = f.read()
        except FileNotFoundError:
            text = ''
        if any(l.strip() in (EXCLUDE_LINE, DIR, '/' + DIR, DIR + '/') for l in text.splitlines()):
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a', encoding='utf-8') as f:
            f.write(('' if not text or text.endswith('\n') else '\n') + EXCLUDE_LINE + '\n')
        log('exclude line added: %s' % path)
    except OSError as e:
        log('error exclude line: %s' % e)


def same_bytes(a, b):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, 'rb') as x, open(b, 'rb') as y:
            while True:
                p, q = x.read(1 << 20), y.read(1 << 20)
                if p != q:
                    return False
                if not p:
                    return True
    except OSError:
        return False


def state_of(top, folder, candidate, src):
    """What a name in <top>/.claude-show allows: 'same' (the file is there with the same bytes), 'free' (nothing there),
    'mine' (a real file git does not track, with other bytes) or 'taken' (git tracks it, or it is a link or a folder)."""
    p = os.path.join(folder, candidate)
    if tracked(top, os.path.join(DIR, candidate)):
        return 'taken'
    if not os.path.lexists(p):
        return 'free'
    if os.path.islink(p) or not os.path.isfile(p):
        return 'taken'
    return 'same' if same_bytes(src, p) else 'mine'


def copy_of(top, src):
    """The path of the copy of `src` in <top>/.claude-show, made when it is not there yet. The name of the file; on a clash
    (the name holds another file, or git tracks it) the name with a suffix from the file's own path, so the same file
    always gets the same name: it is copied again there when it changed, and never over another file."""
    folder = os.path.join(top, DIR)
    if os.path.islink(folder) or (os.path.lexists(folder) and not os.path.isdir(folder)):
        raise Fail('%s is in the way: it is not a folder. Move it, then run the command again.' % folder)
    name = os.path.basename(src)
    base, ext = os.path.splitext(name)
    suffixed = '%s-%s%s' % (base, hashlib.sha1(src.encode('utf-8', 'replace')).hexdigest()[:6], ext)
    chosen = None
    st = state_of(top, folder, name, src)
    if st in ('same', 'free'):
        chosen = name
    else:
        st = state_of(top, folder, suffixed, src)
        if st == 'taken':
            raise Fail('%s is in the way: git tracks it, or it is not a file. Move it, then run the command again.'
                       % os.path.join(folder, suffixed))
        chosen = suffixed
    p = os.path.join(folder, chosen)
    if st == 'same':
        return p   # the same bytes are there already
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, '.%s.tmp%d' % (chosen, os.getpid()))
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, p)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)
    log('copied %s to %s' % (src, p))
    return p


def link(label, path):
    safe = label.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')
    return '[%s](%s)' % (safe, urllib.parse.quote(path, safe='/.'))


def show(path, cwd):
    """The Markdown link line for `path`, a file this session can give to the person."""
    given = os.path.abspath(os.path.join(cwd, os.path.expanduser(path)))
    if not os.path.lexists(given):
        raise Fail('no such file: %s' % path)
    src = os.path.realpath(given)
    if os.path.isdir(src):
        raise Fail('%s is a folder. Give one file, or make a file from what the person needs (a summary, a zip).' % path)
    if not os.path.isfile(src):
        raise Fail('%s is not a regular file, so it cannot be shown.' % path)
    size = os.path.getsize(src)
    if size > MAX_MB * 1024 * 1024:
        raise Fail('%s is %.1f MB, over the %d MB limit. Give a smaller file.' % (path, size / 1048576.0, MAX_MB))
    top, common = top_of(cwd)
    if inside(top, src):   # in the session's folders: the app opens it as it is
        shown = given if inside(top, given) else src
        return link(os.path.basename(shown), shown)
    copy = copy_of(top, src)
    if common:
        ensure_exclude(common)
    return link(os.path.basename(copy), copy)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Fail(message)


def parser():
    return Parser(prog='claude-show', description=(
        'Print a Markdown link to a file that the Claude app can open. A file inside the session\'s top folder (the git '
        'top folder or worktree, else the working folder) gets a link to it as it is. Any other file, such as one an '
        'agent wrote in its own worktree, is copied to <top folder>/.claude-show/<name> and the link names the copy. '
        'The copy is a snapshot: it does not follow later changes of the file, so run the command again after a '
        'change. A name clash gets a short suffix. A file that git tracks is never overwritten, and git does not '
        'list the copies. A folder, and a file over %d MB, are refused.' % MAX_MB))


def cli(argv):
    p = parser()
    p.add_argument('path', help='the file to show')
    try:
        a = p.parse_args(argv)
        print(show(a.path, os.getcwd()))
        return 0
    except Fail as e:
        print('claude-show: %s' % e, file=sys.stderr)
        return 1
    except SystemExit as e:   # --help
        return e.code if isinstance(e.code, int) else 0
    except OSError as e:
        print('claude-show: %s' % e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(cli(sys.argv[1:]))
