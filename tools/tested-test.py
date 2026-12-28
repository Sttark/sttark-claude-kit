#!/usr/bin/python3
"""Tests .github/actions/tested, which lets a push to main go without the tests that its pull request passed. A temp git
repo and a stand-in for gh, so nothing is read from GitHub: the pull requests, the runs and their steps are files.
Run: /usr/bin/python3 tools/tested-test.py
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, '.github/actions/tested/tested.py')
T = tempfile.mkdtemp(prefix='tested-test-')
REPO, BIN, GH = (os.path.join(T, x) for x in ('repo', 'bin', 'gh'))
for d in (REPO, BIN, GH):
    os.makedirs(d)
ENV = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'GITHUB_'))}
ENV.update(PATH=BIN + ':' + ENV['PATH'], GH_FILES=GH, GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1',
           GIT_AUTHOR_NAME='A', GIT_AUTHOR_EMAIL='a@example.com', GIT_COMMITTER_NAME='A', GIT_COMMITTER_EMAIL='a@example.com')
failed = []

with open(os.path.join(BIN, 'gh'), 'w') as f:
    f.write('''#!/usr/bin/python3
import json, os, sys
with open(os.path.join(os.environ['GH_FILES'], 'answers.json')) as f:
    answers = json.load(f)
path = sys.argv[2]
for part, answer in answers.items():
    if part in path:
        print(json.dumps(answer))
        sys.exit(0)
sys.stderr.write('gh: API rate limit exceeded (HTTP 403)\\n')
sys.exit(1)
''')
os.chmod(os.path.join(BIN, 'gh'), 0o755)


def check(name, ok, more=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else '  ' + str(more)))
    if not ok:
        failed.append(name)


def git(*args):
    return subprocess.run(('git',) + args, cwd=REPO, env=ENV, capture_output=True, text=True, check=True).stdout.strip()


def commit(text):
    with open(os.path.join(REPO, 'file'), 'w') as f:
        f.write(text)
    git('add', '.')
    git('commit', '-q', '-m', text)
    return git('rev-parse', 'HEAD')


def run(event, sha, **more):
    """What the action gives: its outputs, and `summary`."""
    files = {k: os.path.join(T, k) for k in ('GITHUB_OUTPUT', 'GITHUB_STEP_SUMMARY')}
    for p in files.values():
        open(p, 'w').close()
    env = dict(ENV, GITHUB_REPOSITORY='Sttark/example', GITHUB_EVENT_NAME=event, GITHUB_SHA=sha, WORKFLOW='', TESTS='all',
               GITHUB_WORKFLOW_REF='Sttark/example/.github/workflows/checks.yml@refs/heads/main', **files)
    env.update(more)
    r = subprocess.run(['/usr/bin/python3', SCRIPT], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
    with open(files['GITHUB_OUTPUT']) as f:
        got = dict(l.rstrip('\n').split('=', 1) for l in f)
    with open(files['GITHUB_STEP_SUMMARY']) as f:
        got['summary'] = f.read()
    got['code'] = r.returncode
    return got


def github(sha, head='b' * 40, mark='', pulls=None, step='success', jobs=None, **run_):
    """What GitHub says: one merged pull request, one run on its last commit, one job with the mark."""
    r = dict({'id': 7, 'event': 'pull_request', 'conclusion': 'success', 'head_sha': head, 'html_url': 'https://example.com/7',
              'path': '.github/workflows/checks.yml'}, **run_)
    answers = {
        '/pulls': [{'number': 12, 'merged_at': '2027-01-04T10:00:00Z', 'merge_commit_sha': sha, 'head': {'sha': head}}]
        if pulls is None else pulls,
        '/runs?': {'workflow_runs': [r] if run_.get('id', 1) else []},
        '/jobs?': {'jobs': jobs if jobs is not None else [
            {'name': 'Part 1', 'steps': None},
            {'name': 'Which tests', 'steps': [{'name': 'Set up job', 'conclusion': 'success'}, {'name': mark, 'conclusion': step}]}]}}
    with open(os.path.join(GH, 'answers.json'), 'w') as f:
        json.dump(answers, f)


try:
    git('init', '-q', '-b', 'main')
    first = commit('one')
    sha = commit('two')
    tree = git('rev-parse', 'HEAD^{tree}')

    a = run('pull_request', sha)
    mark = a['mark']
    check('a pull request gets a mark with its tree', re.fullmatch(r'Tests [0-9a-f]{12} on tree ' + tree, mark), a)
    check('a pull request always runs its tests', a['tested'] == 'false' and a['code'] == 0, a)

    github(sha, mark=mark)
    a = run('push', sha)
    check('a push with the tree that the pull request tested: no second run', a['tested'] == 'true', a)
    check('it says which pull request and run', '#12' in a['why'] and 'https://example.com/7' in a['summary'], a)
    a = run('push', sha, WORKFLOW='checks.yml')
    check('the same with the workflow given by name', a['tested'] == 'true', a)

    def runs(name, sha=sha, event='push', **env):
        a = run(event, sha, **env)
        check(name + ': the tests run', a['tested'] == 'false' and a['code'] == 0 and a['why'], a)
        return a

    github(sha, mark=mark.replace(tree, git('rev-parse', first + '^{tree}')))
    runs('main moved, so the tree is another one')
    github(sha, mark=mark)
    runs('the pull request ran other tests', TESTS='phone-test')
    runs('another workflow than the one that passed', WORKFLOW='release.yml')
    runs('a run by hand', event='workflow_dispatch')
    runs('a run at a set time', event='schedule')
    github(sha, mark=mark, step='skipped')
    runs('the step with the mark did not run')
    github(sha, mark=mark, pulls=[])
    runs('a push with no pull request')
    github(sha, mark=mark, pulls=[{'number': 13, 'merged_at': None, 'merge_commit_sha': sha, 'head': {'sha': 'c' * 40}}])
    runs('a pull request that is not merged')
    github(first, mark=mark)
    runs('the pull request merged as another commit')
    for name, wrong in (('the run failed', {'conclusion': 'failure'}), ('the run is not of a pull request', {'event': 'push'}),
                        ('the run is of another commit', {'head_sha': 'd' * 40}), ('no run', {'id': 0}),
                        ('the run is of another workflow', {'path': '.github/workflows/other.yml'})):
        github(sha, mark=mark, **wrong)
        runs(name)
    github(sha, mark=mark, jobs=[])
    runs('the run has no jobs to read')
    with open(os.path.join(GH, 'answers.json'), 'w') as f:
        f.write('{}')
    a = runs('GitHub does not answer')
    check('it says that GitHub did not answer', 'rate limit' in a['why'] and '\n' not in a['why'], a)
finally:
    shutil.rmtree(T, ignore_errors=True)
print('\n%s' % ('Failed: %d' % len(failed) if failed else 'All passed'))
sys.exit(1 if failed else 0)
