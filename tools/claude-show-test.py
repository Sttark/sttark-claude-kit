#!/usr/bin/python3
"""Tests claude-show (Resources/hooks/show-file.py): a Markdown link to a file the Claude app can open, on copies only: temp
git repos and worktrees, a temp log, a temp HOME. No model calls, nothing real is read or written, no app is brought to
the front.
- a file inside the session's top folder: the link names it as it is, and nothing is copied;
- a file outside it (an agent's own worktree): a real copy in <top>/.claude-show/<name>, a link to the copy;
- the line /.claude-show/ is added once to the common info/exclude, and git status stays clean;
- a tracked file in .claude-show is never overwritten (a name with * in it is matched literally); a name clash gets a short
  suffix; the same file is copied once; a file that changed replaces its own earlier copy at the same name, never another file's;
- a folder, a missing file and a file over 20 MB are refused; --help says the copy is a snapshot;
- it works from a worktree and from a plain folder (no git), and from a folder below the top;
- the install links it, and the rule for files names it.
Run: /usr/bin/python3 tools/claude-show-test.py"""
import atexit, hashlib, json, os, re, shutil, subprocess, sys, tempfile, urllib.parse

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, 'Resources', 'hooks')
SHOW = os.path.join(HOOKS, 'show-file.py')
passed, failed = [], []


def check(name, ok, detail=''):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok or detail == '' else '\n        ' + str(detail)[:700]))


tmp = os.path.realpath(tempfile.mkdtemp(prefix='claude-show-test-'))
atexit.register(shutil.rmtree, tmp, True)
LOG = os.path.join(tmp, 'kit.log')
HOME = os.path.join(tmp, 'home')
os.makedirs(HOME)
ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE_CODE_', 'CLAUDECODE', 'CLAUDE_PID', 'STTARK_'))}
ENV.update(STTARK_KIT_DIR=os.path.join(tmp, 'kit'), STTARK_KIT_LOG=LOG, HOME=HOME, CLAUDE_PID='1')
G = dict(GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t')


def git(*a, cwd):
    return subprocess.run(['git', '-C', cwd] + list(a), check=True, capture_output=True, text=True, env=dict(os.environ, **G)).stdout


def write(path, text='hello\n'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)
    return path


def show(*args, cwd, env=None):
    r = subprocess.run([sys.executable, SHOW] + list(args), cwd=cwd, env=dict(ENV, **(env or {})), capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def target(line):
    """The path in the link of a line [name](path)."""
    m = re.match(r'^\[(.*)\]\((.*)\)$', line)
    return urllib.parse.unquote(m.group(2)) if m else None


def status(cwd):
    return git('status', '--porcelain', '-uall', cwd=cwd)


main = os.path.join(tmp, 'plant')
os.makedirs(main)
git('init', '-q', cwd=main)
write(os.path.join(main, 'README.md'), 'plant\n')
git('add', '-A', cwd=main)
git('commit', '-q', '-m', 'x', cwd=main)
wt_a = os.path.join(tmp, 'plant-wt', 'hole-all-locs')
wt_b = os.path.join(tmp, 'plant-wt', 'open-batch-2')
git('worktree', 'add', '-q', '-b', 'a', wt_a, cwd=main)
git('worktree', 'add', '-q', '-b', 'b', wt_b, cwd=main)
common = os.path.join(main, '.git')
exclude = os.path.join(common, 'info', 'exclude')

# ---- 1. a file inside the session's top folder: as it is ----
inner = write(os.path.join(wt_a, 'docs', 'ai', 'note.md'), 'inner\n')
rc, out, err = show('docs/ai/note.md', cwd=wt_a)
check('a file inside the top folder: the link names it as it is (full path), exit 0',
      rc == 0 and out == '[note.md](%s)' % inner and err == '', (rc, out, err))
check('a file inside: nothing is copied, no .claude-show, no exclude line',
      not os.path.exists(os.path.join(wt_a, '.claude-show')) and not (os.path.exists(exclude) and '.claude-show' in open(exclude).read()))
rc, out, err = show(inner, cwd=os.path.join(wt_a, 'docs'))
check('a file inside, run from a folder below the top: the same link', rc == 0 and out == '[note.md](%s)' % inner, (rc, out, err))

# ---- 2. a file outside, in another worktree: a real copy, a link to the copy ----
other = write(os.path.join(wt_b, 'docs', 'ai', 'open-batch-2.md'), 'from the other worktree\n')
rc, out, err = show(other, cwd=wt_a)
copy = os.path.join(wt_a, '.claude-show', 'open-batch-2.md')
check('a file in another worktree: the link names the copy in <top>/.claude-show/<name>',
      rc == 0 and out == '[open-batch-2.md](%s)' % copy and err == '', (rc, out, err))
check('the copy is a real file (not a link) with the same text', os.path.isfile(copy) and not os.path.islink(copy)
      and open(copy).read() == 'from the other worktree\n')
check('the file in the other worktree is untouched', open(other).read() == 'from the other worktree\n')
lines = open(exclude).read().splitlines()
check('/.claude-show/ is in the common info/exclude, once', lines.count('/.claude-show/') == 1, lines)
check('git status shows no .claude-show in the worktree and the main folder (only the test file made above)',
      status(wt_a) == '?? docs/ai/note.md\n' and status(main) == '', (status(wt_a), status(main)))

# the file changes: the snapshot is not changed by itself, the next run makes a new one
write(other, 'changed\n')
check('the copy is a snapshot: it did not follow the change', open(copy).read() == 'from the other worktree\n')
rc, out2, err = show(other, cwd=wt_a)
check('run again after a change: the same link and name, the copy has the new text, no second copy',
      rc == 0 and out2 == out and open(copy).read() == 'changed\n'
      and [n for n in os.listdir(os.path.join(wt_a, '.claude-show')) if not n.startswith('.')] == [os.path.basename(copy)],
      (rc, out2, err, os.listdir(os.path.join(wt_a, '.claude-show'))))
rc, out3, err = show(other, cwd=wt_a)
check('run again with no change: the same link, no new copy', rc == 0 and out3 == out2 and open(copy).read() == 'changed\n',
      (out3, os.listdir(os.path.join(wt_a, '.claude-show'))))
rc, out4, err = show(copy.replace(wt_a, wt_a + '/./docs/..'), cwd=wt_a)
check('a file that is already in .claude-show is inside: linked as it is', rc == 0 and target(out4) == copy, (rc, out4, err))
check('the exclude line is still once after more runs', open(exclude).read().splitlines().count('/.claude-show/') == 1)

# ---- 3. a name clash: another file with the same name ----
a1 = write(os.path.join(tmp, 'x', 'one', 'report.md'), 'one\n')
a2 = write(os.path.join(tmp, 'x', 'two', 'report.md'), 'two\n')
rc1, o1, _ = show(a1, cwd=wt_a)
rc2, o2, _ = show(a2, cwd=wt_a)
check('a name clash: the second file gets a short suffix before the extension, the first keeps its name',
      rc1 == 0 and rc2 == 0 and target(o1) == os.path.join(wt_a, '.claude-show', 'report.md')
      and re.match(r'^\[report-[0-9a-f]{6}\.md\]', o2) and open(target(o1)).read() == 'one\n' and open(target(o2)).read() == 'two\n', (o1, o2))
write(a1, 'one changed\n')
rc1b, o1b, _ = show(a1, cwd=wt_a)
check('the first file again after a change replaces its own copy at its own name and never touches the second file',
      rc1b == 0 and o1b == o1 and open(target(o2)).read() == 'two\n' and open(target(o1b)).read() == 'one changed\n', (o1b, o1, o2))
write(a2, 'two changed\n')
rc2b, o2b, _ = show(a2, cwd=wt_a)
check('the second file again after a change replaces its own suffixed copy; the first copy is not touched',
      rc2b == 0 and o2b == o2 and open(target(o2b)).read() == 'two changed\n' and open(target(o1b)).read() == 'one changed\n', (o2b, o2))

# ---- 4. a tracked file in .claude-show is never overwritten ----
main2 = os.path.join(tmp, 'tracker')
os.makedirs(main2)
git('init', '-q', cwd=main2)
write(os.path.join(main2, '.claude-show', 'plan.md'), 'the project own file\n')
git('add', '-A', cwd=main2)
git('commit', '-q', '-m', 'x', cwd=main2)
src = write(os.path.join(tmp, 'elsewhere', 'plan.md'), 'my plan\n')
rc, out, err = show(src, cwd=main2)
check('a tracked file of that name: kept as it is, the copy gets a suffix',
      rc == 0 and open(os.path.join(main2, '.claude-show', 'plan.md')).read() == 'the project own file\n'
      and re.match(r'^\[plan-[0-9a-f]{6}\.md\]', out) and open(target(out)).read() == 'my plan\n', (rc, out, err))
check('the tracked file shows no change in git', 'M ' not in status(main2) and ' M' not in status(main2), status(main2))
star = write(os.path.join(tmp, 'elsewhere', 'p*.md'), 'a star name\n')
rc, out, err = show(star, cwd=main2)
check('a name with * is not a pattern: it matches no tracked file, so the copy keeps its own name',
      rc == 0 and os.path.basename(target(out) or '') == 'p*.md' and open(target(out)).read() == 'a star name\n', (rc, out, err))
check('...and the tracked plan.md is still as it was', open(os.path.join(main2, '.claude-show', 'plan.md')).read() == 'the project own file\n')
rec = write(os.path.join(tmp, 'elsewhere', '.origins'), 'not a record\n')
rc, out, err = show(rec, cwd=main2)
check('a source file named .origins never takes the place of the record of the copies',
      rc == 0 and os.path.basename(target(out)) != '.origins' and open(target(out)).read() == 'not a record\n'
      and open(os.path.join(main2, '.claude-show', '.origins')).read().startswith('{'), (rc, out, err))

# ---- 4b. GIT_LITERAL_PATHSPECS in the environment: a tracked copy is still known as tracked ----
main3 = os.path.join(tmp, 'tracker2')
os.makedirs(main3)
git('init', '-q', cwd=main3)
write(os.path.join(main3, '.claude-show', 'plan.md'), 'the project own file\n')
git('add', '-A', cwd=main3)
git('commit', '-q', '-m', 'x', cwd=main3)
src3 = write(os.path.join(tmp, 'elsewhere3', 'plan.md'), 'my plan\n')
write(os.path.join(main3, '.claude-show', '.origins'), json.dumps({'plan.md': src3}))
rc, out, err = show(src3, cwd=main3, env=dict(GIT_LITERAL_PATHSPECS='1'))
check('GIT_LITERAL_PATHSPECS=1 and an .origins entry for a tracked copy: the tracked file stays, the copy gets a suffix',
      rc == 0 and open(os.path.join(main3, '.claude-show', 'plan.md')).read() == 'the project own file\n'
      and re.match(r'^\[plan-[0-9a-f]{6}\.md\]', out) and open(target(out)).read() == 'my plan\n', (rc, out, err))
for k in ('GIT_GLOB_PATHSPECS', 'GIT_NOGLOB_PATHSPECS', 'GIT_ICASE_PATHSPECS'):
    rc, out, err = show(src3, cwd=main3, env={k: '1'})
    check('%s=1: the tracked file stays as it is' % k,
          rc == 0 and open(os.path.join(main3, '.claude-show', 'plan.md')).read() == 'the project own file\n', (rc, out, err))

# ---- 4c. a suffixed name that .origins gives to another source is never overwritten ----
main4 = os.path.join(tmp, 'clasher')
os.makedirs(main4)
sa = write(os.path.join(tmp, 'ca', 'report.md'), 'A text\n')
sb = write(os.path.join(tmp, 'cb', 'report.md'), 'B text\n')
hash_a = hashlib.sha1(os.path.realpath(sa).encode()).hexdigest()[:6]
sy = write(os.path.join(tmp, 'cy', 'report-%s.md' % hash_a), 'Y text\n')
rc, ob, err = show(sb, cwd=main4)
rc2, oy, err2 = show(sy, cwd=main4)
rc3, oa, err3 = show(sa, cwd=main4)
check('a suffixed name held by another source: the copy of Y is not overwritten, A gets another name',
      rc == 0 and rc2 == 0 and rc3 == 0 and open(target(oy)).read() == 'Y text\n' and target(oa) not in (target(ob), target(oy))
      and open(target(oa)).read() == 'A text\n' and open(target(ob)).read() == 'B text\n', (ob, oy, oa, err3))
write(sa, 'A changed\n')
rc3b, oa2, err3 = show(sa, cwd=main4)
check('...A again after a change: replaces its own copy at that other name, Y and B untouched',
      rc3b == 0 and oa2 == oa and open(target(oa2)).read() == 'A changed\n' and open(target(oy)).read() == 'Y text\n'
      and open(target(ob)).read() == 'B text\n', (oa, oa2, err3))
rc4, oy2, _ = show(sy, cwd=main4)
check('...and Y again keeps its own name', rc4 == 0 and oy2 == oy and open(target(oy2)).read() == 'Y text\n', (oy, oy2))

# ---- 4d. letter case: Report.md and report.md are one name on a case-insensitive disk, and never two sources' copies ----
main5 = os.path.join(tmp, 'caser')
os.makedirs(main5)
su = write(os.path.join(tmp, 'cu', 'Report.md'), 'SAME\n')
sl = write(os.path.join(tmp, 'cl', 'report.md'), 'SAME\n')
rc, ou, err = show(su, cwd=main5)
rc2, ol, err2 = show(sl, cwd=main5)
write(su, 'U changed\n')
rc3, ou2, err3 = show(su, cwd=main5)
check('the same bytes under a name in another letter case: L does not take the copy of U, and U changing does not change L',
      rc == 0 and rc2 == 0 and rc3 == 0 and target(ol).casefold() != target(ou).casefold() and open(target(ol)).read() == 'SAME\n'
      and open(target(ou2)).read() == 'U changed\n', (ou, ol, ou2, err2, err3))
su7 = write(os.path.join(tmp, 'cu7', 'Report.md'), 'U\n')
sl7 = write(os.path.join(tmp, 'cl7', 'report.md'), 'L\n')
main6 = os.path.join(tmp, 'caser2')
os.makedirs(main6)
_, ou, _ = show(su7, cwd=main6)
_, ol, _ = show(sl7, cwd=main6)
write(su7, 'U2\n')
show(su7, cwd=main6)
write(sl7, 'L2\n')
rc, ol2, err = show(sl7, cwd=main6)
check('other bytes under a name in another letter case: two copies, each replaced by its own file',
      rc == 0 and ol2 == ol and open(target(ol2)).read() == 'L2\n' and open(target(ou)).read() == 'U2\n', (ou, ol, ol2, err))

# ---- 4e. GIT_DIR and the other GIT_ variables point git at another repo: the tracked file is still found ----
decoy = os.path.join(tmp, 'decoy')
os.makedirs(decoy)
git('init', '-q', cwd=decoy)
for n, var in enumerate(('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR')):
    mainx = os.path.join(tmp, 'tracker-g%d' % n)
    os.makedirs(mainx)
    git('init', '-q', cwd=mainx)
    write(os.path.join(mainx, '.claude-show', 'plan.md'), 'the project own file\n')
    git('add', '-A', cwd=mainx)
    git('commit', '-q', '-m', 'x', cwd=mainx)
    srcx = write(os.path.join(tmp, 'elsewhere-g%d' % n, 'plan.md'), 'my plan\n')
    write(os.path.join(mainx, '.claude-show', '.origins'), json.dumps({'plan.md': srcx}))
    value = {'GIT_DIR': os.path.join(decoy, '.git'), 'GIT_WORK_TREE': decoy, 'GIT_INDEX_FILE': os.path.join(decoy, '.git', 'index'),
             'GIT_COMMON_DIR': os.path.join(decoy, '.git')}[var]
    rc, out, err = show(srcx, cwd=mainx, env={var: value})
    check('%s set to another repo: the tracked file stays, the copy gets a suffix' % var,
          rc == 0 and open(os.path.join(mainx, '.claude-show', 'plan.md')).read() == 'the project own file\n'
          and re.match(r'^\[plan-[0-9a-f]{6}\.md\]', out) and open(target(out)).read() == 'my plan\n', (rc, out, err))

# ---- 4f. git finds the repo only through GIT_DIR and GIT_WORK_TREE (a bare repo, a work tree with no .git): the same repo for the link and for the tracked check ----
dot_home = os.path.join(tmp, 'dot-home')
dot_git = os.path.join(tmp, 'dot.git')
os.makedirs(os.path.join(dot_home, '.claude-show'))
GE = dict(GIT_DIR=dot_git, GIT_WORK_TREE=dot_home)
subprocess.run(['git', 'init', '-q', '--bare', dot_git], check=True, capture_output=True)
write(os.path.join(dot_home, '.claude-show', 'plan.md'), 'the project own file\n')
subprocess.run(['git', 'add', '.claude-show/plan.md'], cwd=dot_home, check=True, capture_output=True, env=dict(os.environ, **G, **GE))
subprocess.run(['git', 'commit', '-q', '-m', 'x'], cwd=dot_home, check=True, capture_output=True, env=dict(os.environ, **G, **GE))
src_dot = write(os.path.join(tmp, 'elsewhere-dot', 'plan.md'), 'my plan\n')
write(os.path.join(dot_home, '.claude-show', '.origins'), json.dumps({'plan.md': src_dot}))
rc, out, err = show(src_dot, cwd=dot_home, env=GE)
check('a bare repo found only through GIT_DIR and GIT_WORK_TREE: the tracked file stays, the copy gets a suffix',
      rc == 0 and open(os.path.join(dot_home, '.claude-show', 'plan.md')).read() == 'the project own file\n'
      and re.match(r'^\[plan-[0-9a-f]{6}\.md\]', out) and open(target(out)).read() == 'my plan\n', (rc, out, err))

# ---- 4g. a tracked file in another letter case is never written over ----
main7 = os.path.join(tmp, 'tracker-case')
os.makedirs(main7)
git('init', '-q', cwd=main7)
write(os.path.join(main7, '.claude-show', 'Plan.md'), 'the project own file\n')
git('add', '-A', cwd=main7)
git('commit', '-q', '-m', 'x', cwd=main7)
src7 = write(os.path.join(tmp, 'elsewhere-case', 'plan.md'), 'my plan\n')
write(os.path.join(main7, '.claude-show', '.origins'), json.dumps({'plan.md': src7}))
rc, out, err = show(src7, cwd=main7)
check('tracked Plan.md and a source plan.md: the tracked file stays, the copy gets another name',
      rc == 0 and open(os.path.join(main7, '.claude-show', 'Plan.md')).read() == 'the project own file\n'
      and os.path.basename(target(out)).casefold() != 'plan.md' and open(target(out)).read() == 'my plan\n', (rc, out, err))

# ---- 5. refused: a folder, a missing file, a file over 20 MB ----
rc, out, err = show(os.path.join(wt_b, 'docs'), cwd=wt_a)
check('a folder: refused with a message, exit 1, nothing on stdout', rc == 1 and out == '' and 'is a folder' in err, (rc, out, err))
rc, out, err = show(os.path.join(wt_b, 'no-such.md'), cwd=wt_a)
check('a missing file: refused with a message, exit 1', rc == 1 and out == '' and 'no such file' in err, (rc, out, err))
big = os.path.join(tmp, 'big.bin')
with open(big, 'wb') as f:
    f.truncate(21 * 1024 * 1024)
rc, out, err = show(big, cwd=wt_a)
check('a file over 20 MB: refused with a message, exit 1, no copy', rc == 1 and out == '' and 'over the 20 MB limit' in err
      and not os.path.exists(os.path.join(wt_a, '.claude-show', 'big.bin')), (rc, out, err))
rc, out, err = show(cwd=wt_a)
check('no path: a message, exit 1', rc == 1 and out == '' and err.startswith('claude-show:'), (rc, out, err))

# ---- 6. from the main checkout, and from a plain folder (no git) ----
rc, out, err = show(other, cwd=main)
check('from the main checkout: the copy is in its own top folder, git status clean',
      rc == 0 and target(out) == os.path.join(main, '.claude-show', 'open-batch-2.md') and status(main) == '', (rc, out, err, status(main)))
plain = os.path.join(tmp, 'plain', 'sub')
os.makedirs(plain)
rc, out, err = show(other, cwd=plain)
check('a plain folder: the copy is in the working folder, no git needed',
      rc == 0 and target(out) == os.path.join(plain, '.claude-show', 'open-batch-2.md') and open(target(out)).read() == 'changed\n', (rc, out, err))
inside_plain = write(os.path.join(plain, 'a b (1).md'), 'spaces\n')
rc, out, err = show(inside_plain, cwd=plain)
check('a plain folder, a file inside with spaces and brackets: linked as it is, the path is percent-encoded',
      rc == 0 and out == '[a b (1).md](%s)' % urllib.parse.quote(inside_plain, safe='/.') and target(out) == inside_plain, (rc, out, err))

# ---- 7. --help, install, the log ----
r = subprocess.run([sys.executable, SHOW, '--help'], capture_output=True, text=True, env=ENV)
check('--help says the copy is a snapshot', r.returncode == 0 and 'snapshot' in r.stdout and 'claude-show' in r.stdout, r.stdout[:300])
ih = open(os.path.join(HOOKS, 'install-hooks.py')).read()
check("install-hooks.py links claude-show to show-file.py", "'claude-show': SHOW" in ih and "'show-file.py'" in ih)
check('the log has the copies and the exclude line, in lines that start with `show`',
      'show copied ' in open(LOG).read() and 'show exclude line added' in open(LOG).read())

print('\n%d passed, %d failed' % (len(passed), len(failed)))
sys.exit(1 if failed else 0)
