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

The copy is a snapshot of the file at that time. Run the command again after the file changes: the copy at the same name is
replaced by the new text, so there is one copy for each file, and the link is the same. The folder keeps a small record of
which path each copy came from (.origins, a JSON file); a copy is replaced only by the file it came from. On a name clash
(another file already has the name there) the copy gets a short suffix, -<6 hex digits>, before the extension, and is replaced
the same way; the same bytes in the same name are not copied again, and a copy is never changed by a file with another path. When the
suffixed name is also another file's (or git's), a longer hash or a counter makes the name; when no name is free it fails with
"no free name". Names are compared without regard to letter case, as a Mac disk does.
A file the repo tracks is never overwritten. In a git repo the line /.claude-show/ is added once to info/exclude of the common
git folder, so git does not list the copies. A folder, a file that is not a regular file and a file over MAX_MB megabytes are
refused with a message (exit 1). Prints nothing else on stdout. No model calls. Python 3.9, no third-party imports.

STTARK_KIT_LOG points the log (lines that start with `show`) at a test log.
"""
import argparse, hashlib, importlib.util, json, os, shutil, subprocess, sys, time, urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')

# ---- The rules. Change them here. ----
DIR = '.claude-show'
EXCLUDE_LINE = '/.claude-show/'
MAX_MB = 20
ORIGINS = '.origins'   # in DIR: which source path each copy came from, so a changed file replaces only its own copy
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
    """(top folder, common git folder or '', git folder or '') of the session's working folder. The repo is the one that
    open-items.py finds for the link: the nearest folder above with a .git (found without git, so the GIT_ variables of
    the environment do not count), else what git says, with the environment as it is (GIT_DIR and GIT_WORK_TREE count). The
    third item is the git folder only in the second case ('' in the first: the .git of the top folder is the repo). The
    tracked check (tracked()) asks that same repo, so the link and the check always agree."""
    oi = open_items()
    cwd = os.path.realpath(cwd)
    try:
        found = oi.find_git(cwd)
        if found:
            return found[0], found[1], ''
        found = oi.ask_git(cwd, 'claude-show')
        if not found:
            return cwd, '', ''
        return found[0], found[1], git_dir_asked(cwd, oi)
    except oi.Fail as e:
        raise Fail(str(e))


def git_dir_asked(cwd, oi):
    """The absolute git folder that git gives for `cwd`, with the same environment ask_git used."""
    try:
        r = subprocess.run(['git', '-C', cwd, 'rev-parse', '--absolute-git-dir'], capture_output=True, text=True, errors='replace',
                           timeout=10, env=dict(os.environ, LC_ALL='C'))
    except (OSError, subprocess.SubprocessError) as e:
        raise oi.Fail('git could not tell the git folder of %s (%s). Nothing was changed.' % (cwd, e))
    out = r.stdout.strip()
    if r.returncode != 0 or not out:
        raise oi.Fail('git could not tell the git folder of %s. Nothing was changed.' % cwd)
    return os.path.realpath(out)


def inside(top, path):
    return path == top or path.startswith(top.rstrip('/') + '/')


def tracked(top, rel, gitdir=''):
    """True when the repo tracks `rel` (a path from `top`) in any letter case. False when the answer is no or is not known.
    The repo is the one top_of found: `gitdir` when top_of got it from git (--git-dir and --work-tree say so), else the .git
    of `top`."""
    try:
        # ':(literal,icase)' so a name with * ? [ in it is a name, never a pattern, and Plan.md and plan.md are one name.
        # Every GIT_ variable is taken out of the
        # environment: GIT_LITERAL_PATHSPECS=1 makes git read the ':(literal)' prefix as part of the name, and GIT_DIR,
        # GIT_WORK_TREE and the like make it ask another repo.
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        env['LC_ALL'] = 'C'
        where = ['--git-dir=' + gitdir, '--work-tree=' + top] if gitdir else ['-C', top]
        r = subprocess.run(['git'] + where + ['ls-files', '--', ':(literal,icase)' + rel], capture_output=True, text=True,
                           errors='replace', timeout=TRACKED_WAIT, env=env, cwd=top)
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


def read_origins(folder):
    """{copy name: source path} from <folder>/.origins. Empty when it is missing or not readable."""
    try:
        with open(os.path.join(folder, ORIGINS), encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def origin_of(origins, name):
    """The source recorded for a copy name, in any letter case (a case-insensitive disk has one file for Report.md and
    report.md), or None. The same spelling counts first."""
    if name in origins:
        return origins[name]
    key = name.casefold()
    for k, v in origins.items():
        if k.casefold() == key:
            return v
    return None


def write_origin(folder, name, src):
    d = read_origins(folder)
    if d.get(name) == src and sum(1 for k in d if k.casefold() == name.casefold()) == 1:
        return
    d = {k: v for k, v in d.items() if k.casefold() != name.casefold()}   # one record for a name, whatever its letter case
    d[name] = src
    tmp = os.path.join(folder, '.%s.tmp%d' % (ORIGINS, os.getpid()))
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f)
        os.replace(tmp, os.path.join(folder, ORIGINS))
    except OSError as e:
        log('error origins record: %s' % e)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)


def state_of(top, folder, candidate, src, origins, gitdir=''):
    """What a name in <top>/.claude-show allows: 'same' (the file is there with the same bytes), 'free' (nothing there),
    'own' (a real file git does not track, with other bytes, that this file's earlier run made: replace it), 'mine' (a file
    that the record gives to another file, or that has other bytes and no record: leave it) or 'taken' (git tracks it, or it is a link or a folder)."""
    p = os.path.join(folder, candidate)
    if candidate.casefold() == ORIGINS or tracked(top, os.path.join(DIR, candidate), gitdir):
        return 'taken'   # the record's own name is never a copy
    if not os.path.lexists(p):
        return 'free'
    if os.path.islink(p) or not os.path.isfile(p):
        return 'taken'
    recorded = origin_of(origins, candidate)
    if recorded not in (None, src):
        return 'mine'   # the record gives this name to another file (in any letter case), even when the bytes match today
    if same_bytes(src, p):
        return 'same'
    return 'own' if recorded == src else 'mine'


def copy_of(top, src, gitdir=''):
    """The path of the copy of `src` in <top>/.claude-show, made when it is not there yet. The name of the file; on a clash
    (the name holds another file, or git tracks it) the name with a suffix from the file's own path, so the same file
    always gets the same name. When the file changed, its own earlier copy at that name is replaced (the record in .origins
    says whose it is); a copy of another file, and a file git tracks, are never changed."""
    folder = os.path.join(top, DIR)
    if os.path.islink(folder) or (os.path.lexists(folder) and not os.path.isdir(folder)):
        raise Fail('%s is in the way: it is not a folder. Move it, then run the command again.' % folder)
    name = os.path.basename(src)
    base, ext = os.path.splitext(name)
    digest = hashlib.sha1(src.encode('utf-8', 'replace')).hexdigest()
    origins = read_origins(folder)
    chosen = None
    st = state_of(top, folder, name, src, origins, gitdir)
    if st in ('same', 'free', 'own'):
        chosen = name
    else:
        # the short suffix first; when that name is another file's or git's, a longer hash, then a counter
        candidates = ['%s-%s%s' % (base, digest[:n], ext) for n in (6, 12, 24, 40)]
        candidates += ['%s-%s-%d%s' % (base, digest[:6], i, ext) for i in range(2, 100)]
        for candidate in candidates:
            st = state_of(top, folder, candidate, src, origins, gitdir)
            if st in ('same', 'free', 'own'):
                chosen = candidate
                break
        if chosen is None:
            raise Fail('no free name for %s in %s: git tracks the names, or other files have them. Move them, then run the command again.'
                       % (name, folder))
    p = os.path.join(folder, chosen)
    if st == 'same':
        if origin_of(origins, chosen) is None:
            write_origin(folder, chosen, src)
        return p   # the same bytes are there already
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, '.%s.tmp%d' % (chosen, os.getpid()))
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, p)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)
    write_origin(folder, chosen, src)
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
    top, common, gitdir = top_of(cwd)
    if inside(top, src):   # in the session's folders: the app opens it as it is
        shown = given if inside(top, given) else src
        return link(os.path.basename(shown), shown)
    copy = copy_of(top, src, gitdir)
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
        'change: it replaces its own earlier copy. A name clash gets a short suffix (a longer hash or a counter when that name is also taken; with no free name it fails with "no free name"). A file that git tracks is never overwritten, and git does not '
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
