#!/usr/bin/env python3
"""Did a pull request already pass these tests on this git tree? action.yml says how a workflow uses it, and why the
answer can be trusted. It always exits 0: when it is not sure, `tested` is false and the tests run."""
import hashlib, json, os, subprocess

ENV = os.environ
REPO = ENV['GITHUB_REPOSITORY']


def out(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=60).stdout


def api(path):
    return json.loads(out('gh', 'api', 'repos/%s/%s' % (REPO, path)))


def look(mark, workflow, sha):
    """(True or False, why) for a push of `sha`."""
    pr = next((p for p in api('commits/%s/pulls' % sha) if p['merged_at'] and p['merge_commit_sha'] == sha), None)
    if not pr:
        return False, 'This push merged no pull request.'
    head = pr['head']['sha']
    runs = api('actions/workflows/%s/runs?event=pull_request&status=success&head_sha=%s&per_page=10' % (workflow, head))
    runs = [r for r in runs['workflow_runs'] if r['conclusion'] == 'success' and r['event'] == 'pull_request'
            and r['head_sha'] == head and r['path'].split('@')[0] == '.github/workflows/' + workflow]
    if not runs:
        return False, 'Pull request #%d has no run of %s that passed on its last commit.' % (pr['number'], workflow)
    for r in runs:
        for job in api('actions/runs/%d/jobs?per_page=100' % r['id'])['jobs']:
            if any(s['name'] == mark and s['conclusion'] == 'success' for s in job.get('steps') or []):
                return True, 'Pull request #%d passed these tests on the same code: %s' % (pr['number'], r['html_url'])
    return False, 'Pull request #%d passed its tests, but not these tests on this code: main moved, or it ran fewer tests.' % pr['number']


def main():
    workflow = ENV.get('WORKFLOW') or ENV['GITHUB_WORKFLOW_REF'].split('@')[0].rsplit('/', 1)[1]
    tree = out('git', 'log', '-1', '--format=%T').strip()
    mark = 'Tests %s on tree %s' % (hashlib.sha256(ENV['TESTS'].encode()).hexdigest()[:12], tree)
    tested, why = False, 'Only a push can use the tests of a pull request.'
    if ENV['GITHUB_EVENT_NAME'] == 'push':
        try:
            tested, why = look(mark, workflow, ENV['GITHUB_SHA'])
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as e:
            why = 'The runs of the pull request cannot be read: %s' % ' '.join((getattr(e, 'stderr', '') or str(e)).split())
        print(why)
        with open(ENV['GITHUB_STEP_SUMMARY'], 'a') as f:
            f.write('%s %s\n' % ('Not tested again.' if tested else 'The tests run.', why))
    with open(ENV['GITHUB_OUTPUT'], 'a') as f:
        f.write('mark=%s\ntested=%s\nwhy=%s\n' % (mark, str(tested).lower(), why))


if __name__ == '__main__':
    main()
