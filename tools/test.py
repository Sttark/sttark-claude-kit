#!/usr/bin/python3
"""Runs the Kit's tests at the same time, as many as this computer can take. Prints one line for each, then the full
output of each that failed. Exits 1 when one fails.

  python3 tools/test.py                 every test in TESTS
  python3 tools/test.py --changed       only those that your change reaches (against origin/main, and what is not
                                        committed yet); when it is not sure, it runs more
  python3 tools/test.py wait-test keep-test      only those

  --list          says what would run, and runs nothing
  --jobs N        how many at the same time (default: two thirds of this Mac's cores, as your sessions work here too)
  --shard 1/2     one part of the tests; the parts take about the same time (GitHub runs each on its own runner)
  --base <ref>    what --changed compares with (default: origin/main)

Each test runs with its own TMPDIR and home folder, and with no STTARK_, CLAUDE or ANTHROPIC variable of the shell, so
two tests, two runs of this, and your own sessions never meet. The Swift tests share one build of Sources. A test that
fails by chance has a fault: correct the cause, there is no second try here.

A new test file in tools/ must be in TESTS or in BY_HAND: this stops when it finds one that is in neither.
.github/workflows/kit-tests.yml runs this on each pull request, and for a release whose code no pull request tested."""
import argparse, ast, fnmatch, os, re, shutil, signal, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CI = bool(os.environ.get('CI'))
LIMIT = 600  # seconds; a test that runs longer fails


class Test(object):
    """`secs`: about how long it takes on a GitHub runner, for the order (the longest first) and the parts.
    `args`: what it gets on its command line. `reads`: what it needs that no line of its code names."""
    def __init__(self, secs, args=(), reads=()):
        self.secs, self.args, self.reads = secs, list(args), list(reads)


TESTS = {
    'actions-test.swift': Test(12),
    'agent-effort-test.py': Test(10),
    'agent-finished-test.py': Test(6),
    'agent-stopped-test.py': Test(9),
    'agents-test.swift': Test(4),
    'alerts-test.py': Test(11),
    'archive-cause-test.py': Test(8),
    'archived-test.py': Test(17),
    'browser-guard-test.py': Test(58),
    'builder-test.py': Test(60),
    'cards-stay-test.py': Test(25),
    'cards-test.py': Test(20),
    'checkin-test.py': Test(26),
    'checkin-timer-test.py': Test(33),
    'claude-window-front-test.py': Test(235),
    'claude-window-go-test.py': Test(11),
    'claude-window-keep-test.py': Test(65),
    'claude-window-person-test.py': Test(200),
    'defaults-test.swift': Test(15),
    'desktop-default-test.py': Test(4),
    'effort-range-test.py': Test(38),
    'empty-session-test.py': Test(3),
    'effort-range-test.swift': Test(3),
    'events-test.swift': Test(13),
    'git-pre-push-test.py': Test(17),
    'hand-pick-test.py': Test(5),
    'handover-test.py': Test(80),
    'inbox-blocks-test.swift': Test(4),
    'keep-test.py': Test(11),
    'kit-env-test.py': Test(15),
    'lead-settings-test.py': Test(36),
    'lead-settings-test.swift': Test(5),
    'level-model-test.py': Test(8),
    'limit-429-test.py': Test(1),
    'limit-backoff-test.py': Test(6),
    'limit-menu-test.swift': Test(5),
    'limit-mode-test.py': Test(137),
    'limit-reload-test.py': Test(8),
    'mail-test.py': Test(25),
    'manager-check-test.py': Test(15),
    'migrate-test.py': Test(14),
    'name-hook-test.py': Test(2),
    'new-link-test.py': Test(2),
    'notify-test.py': Test(8),
    'one-copy-test.py': Test(12),
    'order-test.swift': Test(10),
    'phone-test.swift': Test(80, reads=['phone/schema/', 'phone/src/', 'phone/scripts/', 'phone/public/', 'phone/server.mjs',
                                        'phone/package', 'phone/astro.config.mjs', 'phone/tsconfig.json']),
    'queued-effort-test.py': Test(3),
    'quit-archive-test.py': Test(94),
    'rc-startup-test.sh': Test(9),
    'rules-behavior-test.py': Test(2, args=['--self-test']),
    'same-work-test.py': Test(8),
    'search-test.swift': Test(4),
    'server-auto-test.swift': Test(4),
    'server-health-test.swift': Test(134),
    'session-model-test.py': Test(20),
    'skill-trigger-test.py': Test(72),
    'sync-test.swift': Test(11),
    'tested-test.py': Test(3),
    'trust-test.py': Test(25),
    'update-test.sh': Test(35),
    'usage-blocks-test.swift': Test(4),
    'usage-scan-test.py': Test(16),
    'usage-words-test.swift': Test(3),
    'wait-email-test.py': Test(5),
    'wait-test.py': Test(42),
    'watch-test.py': Test(17),
    'work-test.py': Test(18),
    'working-rules-test.py': Test(7),
}

# Never run here: each needs a real Claude login, a person's Mac, or money. Run one by hand when you change its part.
BY_HAND = {
    'claude-window-test.sh': "works in the person's own Chrome, in windows named Claude test",
    'limit-claude-test.sh': 'a real `claude -p` run, with your Claude login',
    'limit-mode-claude-test.py': 'real `claude -p` runs, with your Claude login; they spend a little usage',
    'model-test': 'asks real models, with your Claude login; it costs money',
}


# ---------- which tests ----------

def forgotten():
    """What is wrong with the two lists: a test file in neither, and a name with no file."""
    out = []
    for n in sorted(os.listdir(os.path.join(ROOT, 'tools'))):
        if n == 'test.py' or not re.search(r'(^|[-_])tests?([-_.]|$)', n) or n in TESTS or n in BY_HAND:
            continue
        if os.path.isdir(os.path.join(ROOT, 'tools', n)) and any(t.rsplit('.', 1)[0] == n for t in TESTS):
            continue  # a test's own files
        out.append('tools/%s is in no list: add it to TESTS or to BY_HAND in tools/test.py' % n)
    for n in list(TESTS) + list(BY_HAND):
        if not os.path.exists(os.path.join(ROOT, 'tools', n)):
            out.append('tools/%s is not there: take it out of tools/test.py' % n)
    return out


def git(*a):
    return subprocess.run(['git', '-C', ROOT] + list(a), capture_output=True, text=True)


def changed_files(base):
    """Every file that differs from where this branch left `base`, committed or not, and new files."""
    r = git('merge-base', base, 'HEAD')
    if r.returncode:
        sys.exit('No common commit with %s (git fetch origin?): %s' % (base, r.stderr.strip()))
    names = git('diff', '--name-only', '--no-renames', r.stdout.strip()).stdout.splitlines()
    return sorted(set(names + git('ls-files', '--others', '--exclude-standard').stdout.splitlines()))


# The runner itself and the workflows that run it: a change there runs every test.
RUNNER = ['tools/test.py', '.github/workflows/kit-tests.yml', '.github/workflows/release.yml',
          '.github/actions/tested/action.yml', '.github/actions/tested/tested.py']
# A change in only these reaches no test, unless a test names the file.
NO_TEST = ['*.md', 'docs/*', 'pages/*', 'whats-new/*', 'phone/*', '.github/*', '.gitignore', 'tools/*']
LISTS = re.compile(r'(listdir|scandir|walk|glob|contentsOfDirectory)\b.*\b(HOOKS|SKILLS|SKILLS_SRC|Resources|src\.path|hooks)\b')


def code(path):
    """(the code of a file with no comments, its strings); a Python file's docstrings are comments too."""
    with open(os.path.join(ROOT, path), encoding='utf-8', errors='replace') as f:
        text = f.read()
    if path.endswith('.py'):
        tree = ast.parse(text)
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
        strings += [a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names]
        return text, strings
    text = re.sub(r'(?m)(^|\s)(//|#(?!")).*$', '', text)
    return text, [text] + re.findall(r'"([^"\n]*)"', text)


class Reach(object):
    """Which files each test reaches: the files its code names, and what those name, to the end."""
    def __init__(self):
        files = git('ls-files', '--cached', '--others', '--exclude-standard').stdout.splitlines()
        self.files = [f for f in files if os.path.isfile(os.path.join(ROOT, f))]
        self.parts = [f for f in self.files if f.startswith(('Resources/hooks/', 'tools/')) and f != 'tools/test.py']
        self.seen = {}

    def under(self, *folders):
        return {f for f in self.files if f.startswith(tuple(folders))}

    def names(self, path):
        """The files that one file names."""
        if path not in self.seen:
            self.seen[path] = set()
            if path.endswith(('.py', '.swift', '.sh', '.js')):
                text, strings = code(path)
                words = set(strings)
                whole = '\n'.join(strings)
                for f in self.parts:
                    base = os.path.basename(f)
                    stem = base.rsplit('.', 1)[0]
                    if stem in words or re.search(r'(?<![\w-])' + re.escape(base) + r'(?![\w-])', whole):
                        self.seen[path].add(f)
                self.seen[path] |= {f for f in self.files if '/' in f and f in whole}
                if path.endswith('install-hooks.py') or LISTS.search(text):
                    self.seen[path] |= self.under('Resources/')
                if 'Resources/skills' in whole:
                    self.seen[path] |= self.under('Resources/skills/')
        return self.seen[path]

    def of(self, test):
        todo, out = ['tools/' + test], self.under('tools/%s/' % test.rsplit('.', 1)[0], *TESTS[test].reads)
        if test.endswith('.swift'):
            # not the hooks that Sources names: the app looks for them in the Kit folder, which is the test's own,
            # so one is there only when the test's code puts it there
            out |= self.under('Sources/')
        while todo:
            f = todo.pop()
            out.add(f)
            todo += [n for n in self.names(f) if n not in out]
        return out


def reached(files):
    """The tests that a change in `files` reaches, and why it is all of them when it is."""
    if set(files) & set(RUNNER):
        return list(TESTS), '%s runs them all' % sorted(set(files) & set(RUNNER))[0]
    r = Reach()
    of = {t: r.of(t) for t in TESTS}
    known = set().union(*of.values())
    for f in files:
        gone = f.startswith(('tools/', 'phone/')) and not os.path.exists(os.path.join(ROOT, f))
        if f not in known and (gone or not any(fnmatch.fnmatch(f, p) for p in NO_TEST)):
            return list(TESTS), '%s: no test names it, so it can be any' % f
    return [t for t in TESTS if of[t] & set(files)], ''


def pick(names):
    out = []
    for n in names:
        n = os.path.basename(n)
        hit = [t for t in TESTS if n in (t, t.rsplit('.', 1)[0])]
        if not hit:
            why = next((w for t, w in BY_HAND.items() if n in (t, t.rsplit('.', 1)[0])), '')
            sys.exit('%s runs only by hand: %s' % (n, why) if why else 'No test named %s (see --list)' % n)
        out += [t for t in hit if t not in out]
    return out


def part(tests, shard):
    """One of n parts: each test, the longest first, goes to the part with the least to do."""
    i, n = (int(x) for x in shard.split('/'))
    parts = [[0, []] for _ in range(n)]
    for t in sorted(tests, key=lambda t: (-TESTS[t].secs, t)):
        p = min(parts, key=lambda p: p[0])
        p[0] += TESTS[t].secs
        p[1].append(t)
    return parts[i - 1][1]


# ---------- the run ----------

class Run(object):
    def __init__(self, tests, jobs):
        self.todo = sorted(tests, key=lambda t: (-TESTS[t].secs, t))
        self.jobs, self.lock = jobs, threading.Condition()
        self.running, self.failed, self.procs = 0, [], set()
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='kt-', dir='/tmp'))

    def env(self, t):
        """The test's own folders, and nothing of the session or shell that runs this."""
        d = os.path.join(self.tmp, t.rsplit('.', 1)[0] + ('-s' if t.endswith('.swift') else ''))
        env = {k: v for k, v in os.environ.items() if not k.startswith(('STTARK_', 'CLAUDE', 'ANTHROPIC_', 'KIT_'))}
        for k, sub in (('TMPDIR', 't'), ('HOME', 'h')):
            os.makedirs(os.path.join(d, sub), 0o700)
            env[k] = os.path.join(d, sub)
        env['CFFIXED_USER_HOME'] = env['HOME']
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        return d, env

    def call(self, args, out, env=None, limit=LIMIT):
        """Runs a command to its end, with its output in a file. Its exit code; what it left running is ended."""
        with open(out, 'ab') as f:
            p = subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)
            self.procs.add(p.pid)
            try:
                code = p.wait(limit)
            except subprocess.TimeoutExpired:
                code = -1
                self.end([p.pid])
                f.write(b'\nFAIL  stopped: it ran longer than %d seconds\n' % limit)
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            p.wait()
            self.procs.discard(p.pid)
            return code

    def end(self, groups, secs=15):
        """Ends tests that run: SIGTERM first, so that one that gave launchd a job takes it back, then SIGKILL."""
        until = time.time() + secs
        for sig in (signal.SIGTERM, 0, signal.SIGKILL):
            for p in list(groups):
                try:
                    os.killpg(p, sig)
                    while not sig and time.time() < until:
                        time.sleep(0.1)
                        os.killpg(p, 0)
                except OSError:  # it ended
                    groups.remove(p)

    def end_left(self, d):
        """Ends what a test left running outside its own group, such as a screen: a command that names its folder."""
        ps = subprocess.run(['ps', '-axww', '-o', 'pid=,command='], capture_output=True, encoding='utf-8', errors='replace').stdout
        for line in ps.splitlines():
            pid, _, command = line.strip().partition(' ')
            if d + '/' in command:
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except OSError:
                    pass

    def build(self):
        """Sources, one time, as a library the Swift tests link."""
        src = [os.path.join('Sources', f) for f in sorted(os.listdir(os.path.join(ROOT, 'Sources')))
               if f.endswith('.swift') and f != 'main.swift']
        out = os.path.join(self.tmp, 'build.out')
        t0 = time.time()
        ok = self.call(['swiftc', '-parse-as-library', '-swift-version', '5', '-enable-testing', '-suppress-warnings', '-module-name', 'Kit',
                        '-emit-module', '-emit-library', '-static', '-j', str(os.cpu_count()), '-o', os.path.join(self.tmp, 'libKit.a')]
                       + src, out) == 0
        self.say('Sources', ok, time.time() - t0, out)
        return ok

    def say(self, name, ok, secs, out):
        with self.lock:
            print('%s  %-28s %4d s' % ('ok  ' if ok else 'FAIL', name, round(secs)), flush=True)
            if not ok:
                self.failed.append((name, out))

    def one(self, t):
        path, t0 = os.path.join('tools', t), time.time()
        d, env = self.env(t)
        out, ok = os.path.join(d, 'out'), True
        if t.endswith('.swift'):
            exe = os.path.join(d, t.rsplit('.', 1)[0])
            ok = self.call(['swiftc', '-parse-as-library', '-suppress-warnings', '-Xfrontend', '-testable-import-module', '-Xfrontend', 'Kit',
                            '-I', self.tmp, '-L', self.tmp, '-lKit', '-o', exe, path], out) == 0
            args = [exe]
        else:
            args = ['/usr/bin/python3' if t.endswith('.py') else '/bin/zsh', path]
        ok = ok and self.call(args + TESTS[t].args, out, env) == 0
        self.end_left(d)
        self.say(t, ok, time.time() - t0, out)
        with self.lock:
            self.running -= 1
            self.lock.notify_all()

    def go(self):
        try:
            # the build goes first, with every core: the longest test waits for it
            if any(t.endswith('.swift') for t in self.todo) and not self.build():
                self.todo = [t for t in self.todo if not t.endswith('.swift')]  # none of them can run
            with self.lock:
                while self.todo:
                    if self.running >= self.jobs:
                        self.lock.wait()
                        continue
                    self.running += 1
                    threading.Thread(target=self.one, args=(self.todo.pop(0),), daemon=True).start()
                while self.running:
                    self.lock.wait()
            for name, out in sorted(self.failed):
                with open(out, encoding='utf-8', errors='replace') as f:
                    text = f.read().rstrip()
                print('\n%s %s %s\n%s' % ('=' * 10, name, '=' * 10, text), flush=True)
                if CI:  # on the pull request's check
                    lines = [l for l in text.splitlines() if 'FAIL' in l or 'error:' in l] or text.splitlines()[-3:]
                    print('::error title=%s::%s' % (name, '%0A'.join(l.replace('%', '%25') for l in lines[:10])), flush=True)
            return not self.failed
        finally:
            self.end(list(self.procs))
            self.end_left(self.tmp)
            shutil.rmtree(self.tmp, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('names', nargs='*')
    p.add_argument('--changed', action='store_true')
    p.add_argument('--base', default='origin/main')
    p.add_argument('--list', action='store_true')
    p.add_argument('--jobs', type=int, default=0)
    p.add_argument('--shard', default='1/1')
    a = p.parse_args()
    wrong = forgotten()
    if wrong:
        sys.exit('\n'.join(wrong))
    tests, why = list(TESTS), ''
    if a.names:
        tests = pick(a.names)
    elif a.changed:
        tests, why = reached(changed_files(a.base))
    tests = part(tests, a.shard)
    if a.list:
        for t in sorted(tests):
            print(t)
        for t, w in sorted(BY_HAND.items()) if not a.names and not a.changed else []:
            print('%s  (only by hand: %s)' % (t, w))
        return
    if not tests:
        print('The change reaches no test.')
        return
    jobs = a.jobs or (os.cpu_count() * 2 if CI else max(2, os.cpu_count() * 2 // 3))
    if not CI:
        os.nice(10)  # the other sessions on this Mac come first
    print('%d tests, %d at the same time%s' % (len(tests), jobs, ' (%s)' % why if why else ''), flush=True)
    t0 = time.time()
    r = Run(tests, jobs)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    ok = r.go()
    print('\n%s in %d s' % ('All %d tests passed' % len(tests) if ok else 'Failed: ' + ', '.join(sorted(n for n, _ in r.failed)),
                            time.time() - t0))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
