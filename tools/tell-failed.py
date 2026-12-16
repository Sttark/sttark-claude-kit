#!/usr/bin/env python3
"""Mails each person whose change made a release fail: the authors of the commits on main since the last release run
that passed. release.yml runs it when a test, the build or the publish fails, as no pull request shows that failure.

The mail goes the way claude-notify's does (email() in Resources/hooks/notify.py): sealed, through notify.yml, only to
@sttark.com addresses. It names what failed, the commits and the run.

  python3 tools/tell-failed.py <run id>            says what it would send, with no address
  python3 tools/tell-failed.py <run id> --send     sends it"""
import importlib.util, json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.environ.get('GITHUB_REPOSITORY', 'Sttark/sttark-claude-kit')


def out(*args):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=True).stdout


def api(path):
    return json.loads(out('gh', 'api', 'repos/%s/%s' % (REPO, path)))


def failed(run):
    """What failed, a line each: the tests by name, else the job and its step."""
    lines = []
    for job in api('actions/runs/%s/jobs?per_page=100' % run)['jobs']:
        if job['conclusion'] not in ('failure', 'timed_out') or job['name'].endswith('/ Kit tests'):  # that one sums up the others
            continue
        notes = api('check-runs/%s/annotations' % job['id'])
        tests = sorted({n['title'] for n in notes if n.get('title') and n['annotation_level'] == 'failure'})
        step = next((s['name'] for s in job['steps'] if s['conclusion'] in ('failure', 'timed_out')), '')
        lines += ['The test %s' % t for t in tests] or ['%s%s' % (job['name'], ': ' + step if step else '')]
    return lines


def commits(run):
    """The commits since the last release run that passed, as (short id, address, subject); no merges, as a merge has
    the work of others in it, unless there is nothing else."""
    sha = api('actions/runs/%s' % run)['head_sha']
    good = [r['head_sha'] for r in api('actions/workflows/release.yml/runs?branch=main&status=success&per_page=5')['workflow_runs']]
    since = next((g for g in good if g != sha and subprocess.run(['git', '-C', ROOT, 'merge-base', '--is-ancestor', g, sha],
                                                                 capture_output=True).returncode == 0), '')
    span = ['%s..%s' % (since, sha)] if since else ['-1', sha]
    for no_merges in (['--no-merges'], []):
        rows = [l.split('\t', 2) for l in out('git', 'log', '--format=%h%x09%ae%x09%s', *no_merges, *span).splitlines()]
        if rows:
            return rows
    return [l.split('\t', 2) for l in out('git', 'log', '-1', '--format=%h%x09%ae%x09%s', sha).splitlines()]


def main():
    run, send = sys.argv[1], '--send' in sys.argv
    what, rows = failed(run), commits(run)
    people = sorted({a.lower() for _, a, _ in rows if a.lower().endswith('@sttark.com')})
    body = ('Sttark Claude Kit made no release from main, so no Mac gets these changes yet.\n\nWhat failed:\n%s\n\n'
            'The changes since the last release that passed:\n%s\n\nCorrect it with a new pull request. The next release '
            'has all of the changes.' % ('\n'.join('- ' + w for w in what or ['The run']), '\n'.join('- %s %s' % (h, s) for h, _, s in rows)))
    m = {'title': '', 'subject': 'Sttark Claude Kit: the release failed', 'body': body,
         'link': 'https://github.com/%s/actions/runs/%s' % (REPO, run)}
    print(m['subject'] + '\n\n' + body + '\n\n' + m['link'])
    if not people:
        print('::warning::No commit has a @sttark.com address, so nobody gets a mail about this failure')
        return
    if not send:
        print('\nWould mail %d person(s)' % len(people))
        return
    spec = importlib.util.spec_from_file_location('notify', os.path.join(ROOT, 'Resources/hooks/notify.py'))
    notify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(notify)
    bad = [why for ok, why in (notify.email(m, {'email': p}) for p in people) if not ok]
    for why in bad:
        print('::error::' + why)
    print('\nMailed %d person(s)' % (len(people) - len(bad)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
