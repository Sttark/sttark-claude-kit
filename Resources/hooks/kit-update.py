#!/usr/bin/python3
"""claude-kit-update: ask the running Kit app to look for a new release now and install it. A session that releases the Kit
uses it, so this Mac runs the new version about a minute after the release, not at the app's next hourly check.

This command only asks. The app (Sources/Update.swift) looks at GitHub, checks the signature, swaps itself and restarts, as
for Check for updates in its Settings. It waits while the person uses its menu, a dialog or its window.

A request is a file in update-requests/ in the Kit's folder, <id>.json: {"want": <build>}, or {} with no version. The app
reads the folder every 2 seconds and as it starts, so a restart loses nothing: the new copy gives the last answer. Its
answers are in <id>.answer: {state, version (that runs), new (that it installs), app (its path), words}.
  looking, busy (the person uses the app), installing: on the way
  running (the version that was asked for, or that was installed), none (nothing newer), unread (GitHub gave no release),
  failed (the install): the last answer. The app then takes the request away; this command takes away the answer.

With a version, this command also waits for the release, with gh: the person's own GitHub sign-in has 5,000 reads an
hour. The app reads with no sign-in, and all Macs of one office share 60 reads an hour, so it looks only when the release
is there. GitHub can give the app an answer up to 60 seconds old, so the app is asked again until it sees the release.

STTARK_KIT_DIR points it at a test folder, STTARK_GH at a stand-in for gh. STTARK_UPDATE_ANSWER (seconds until no answer
means that the app does not run) and STTARK_UPDATE_EVERY (seconds between reads) make the tests quick. Tested by
tools/update-test.sh.
"""
import argparse, calendar, filecmp, json, os, re, signal, subprocess, sys, time, uuid

KIT = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
REQUESTS = os.path.join(KIT, 'update-requests')
HOOKS = os.path.join(KIT, 'hooks')
GH = os.environ.get('STTARK_GH') or 'gh'
REPO = 'Sttark/sttark-claude-kit'
ANSWER = float(os.environ.get('STTARK_UPDATE_ANSWER') or 30)  # the app answers in 2 s; a restart takes about 10
EVERY = float(os.environ.get('STTARK_UPDATE_EVERY') or 5)
STUCK = 180          # a look or an install with no news for this long has stopped
LAST = ('running', 'none', 'unread', 'failed')

USAGE = """\
Asks the running Sttark Claude Kit app to look for a new release now and install it.

  claude-kit-update            look one time
  claude-kit-update 1.455      wait until GitHub has release 1.455 or a newer one, then install it

The version is 1 and the number of commits up to your merge: 1.$(git rev-list --count <merge commit>).
A release takes 3 to 5 minutes after the merge, and about 15 when main moved after the pull request's tests, as they
run again then. So run it in the background in Claude Code.
It prints one line and exits 0 when the new version runs, or when there is nothing new.
Else it exits 1 and says why."""


class Stop(Exception):
    """Why it ends with exit 1."""


def build(version):
    """455 of "1.455" or "v1.455"; 0 for anything else."""
    m = re.fullmatch(r'v?1\.(\d+)', version or '')
    return int(m.group(1)) if m else 0


def say(words):
    print(words, file=sys.stderr, flush=True)


def ask(want, end, before):
    """One request, until the app's last answer. `before` gets the version that ran when the app first answered."""
    rid = uuid.uuid4().hex
    path, reply = (os.path.join(REQUESTS, rid + x) for x in ('.json', '.answer'))
    os.makedirs(REQUESTS, exist_ok=True)
    a, since = None, time.monotonic()
    try:
        with open(path + '.new', 'w') as f:
            json.dump({'want': want} if want else {}, f)
        os.replace(path + '.new', path)
        while True:
            try:
                with open(reply) as f:
                    now = json.load(f)
            except (OSError, ValueError):
                now = a
            if now != a:
                a, since = now, time.monotonic()
                before.append(a['version'])
                if a['state'] == 'busy':
                    say('The person uses the Kit\'s menu or window. The app installs %s when they are done.' % a['new'])
            state = a and a['state']
            if state in LAST:
                return a
            quiet = time.monotonic() - since
            if not a and quiet > ANSWER:
                raise Stop('The Kit app did not answer in %d seconds, so it does not run on this Mac (or it hangs). '
                           'Open Sttark Claude Kit, then run this again.' % ANSWER)
            if state in ('looking', 'installing') and quiet > STUCK:
                raise Stop('The app started to install %s, and did not come back in %d minutes.' % (a['new'], STUCK // 60)
                           if state == 'installing' else 'The app got no answer from GitHub.')
            if time.monotonic() > end and state == 'busy':
                raise Stop('The person still uses the Kit\'s menu or window, so %s is not installed yet. The app installs '
                           'it by itself when they are done.' % a['new'])
            time.sleep(min(0.5, EVERY))
    finally:
        for p in (path + '.new', path, reply):
            try:
                os.remove(p)
            except OSError:
                pass


def gh(*args):
    """What gh prints. Raises Stop when there is no gh or no sign-in, OSError when GitHub did not answer."""
    try:
        r = subprocess.run([GH] + list(args), capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        raise Stop('To wait for a release this command needs gh, and it is not on this Mac.')
    except subprocess.TimeoutExpired:
        raise OSError('gh got no answer in 30 seconds')
    if r.returncode:
        err = (r.stderr.strip().splitlines() or ['gh failed'])[0]
        if 'gh auth login' in r.stderr:
            raise Stop('To wait for a release this command needs gh with a GitHub sign-in: %s' % err)
        raise OSError(err)
    return r.stdout


def latest():
    """(version, when it was published) of GitHub's latest release."""
    r = json.loads(gh('api', 'repos/%s/releases/latest' % REPO))
    return r['tag_name'].lstrip('v'), calendar.timegm(time.strptime(r['published_at'], '%Y-%m-%dT%H:%M:%SZ'))


def workflow(want, builds):
    """The release workflow for `want` or a newer version: ('none' | 'runs' | 'done' | 'failed', its link). A run has no
    version, only its commit: the version is the number of commits up to it. `builds` keeps these."""
    runs = json.loads(gh('run', 'list', '-R', REPO, '-w', 'release.yml', '-b', 'main', '-L', '10', '--json',
                         'status,conclusion,headSha,url'))
    found = 'none', ''
    for r in runs:   # the newest first
        sha = r['headSha']
        if sha not in builds:
            head = gh('api', '-i', 'repos/%s/commits?sha=%s&per_page=1' % (REPO, sha))
            m = re.search(r'[?&]page=(\d+)>; rel="last"', head)
            if not m:
                raise OSError('no number of commits for ' + sha)
            builds[sha] = int(m.group(1))
        if builds[sha] < want:
            break
        if r['status'] != 'completed':
            return 'runs', r['url']
        if r['conclusion'] == 'success':
            return 'done', r['url']
        if found[0] == 'none':
            found = 'failed', r['url']
    return found


def wait_for_release(want, end, minutes):
    """Returns when GitHub's latest release is `want` or newer: when it was published."""
    newest, run, link, err, builds, reads = '', 'none', '', '', {}, 0
    while True:
        try:
            newest, at = latest()
            if build(newest) >= want:
                return at
            if reads % 3 == 0 or err:   # the workflow only says why there is no release, so it is read less often
                (run, link), err = workflow(want, builds), ''
            reads += 1
            if run == 'failed':
                raise Stop('Release 1.%d did not come: its workflow failed. %s' % (want, link))
        except (OSError, ValueError, KeyError) as e:
            err = str(e)
        if time.monotonic() > end:
            raise Stop('Release 1.%d did not come in %g minutes. ' % (want, minutes) + (
                'GitHub did not answer: %s' % err if err else 'GitHub\'s latest release is %s. %s' % (newest, {
                    'runs': 'The release workflow still runs: ' + link,
                    'done': 'The release workflow is done, so look at the releases: ' + link,
                    'none': 'No release workflow ran for it. Only a change to the app\'s code makes a release.'}[run])))
        time.sleep(EVERY)


def old_hooks(app):
    """The files in the hooks folder that are not the ones of the app that runs."""
    src = os.path.join(app, 'Contents', 'Resources', 'hooks')
    names = [n for n in sorted(os.listdir(src)) if n.endswith(('.py', '.sh', '.js', '.pem'))]   # what Setup.install() copies
    _, differ, missing = filecmp.cmpfiles(src, HOOKS, names, shallow=False)
    return differ + missing


def ago(seconds):
    return '%d seconds' % seconds if seconds < 120 else '%d minutes' % (seconds // 60) if seconds < 7200 else '%d hours' % (seconds // 3600)


def update(want, minutes):
    """The one line to print when it worked."""
    end = time.monotonic() + minutes * 60
    before, released = [], None
    while True:
        a = ask(want, end, before)
        if a['state'] == 'failed':
            raise Stop('%s did not install: %s' % (a['new'], a['words']))
        if a['state'] == 'unread' and not want:
            raise Stop(a['words'])
        if build(a['version']) >= want and a['state'] != 'unread':
            break
        if released and time.monotonic() > end:
            raise Stop('GitHub has release 1.%d, but the app does not see it. It says: %s' % (want, a['words']))
        if released:   # the app got an older answer, or GitHub's limit for this address: it has few reads, so ask less often
            time.sleep(EVERY * (12 if a['state'] == 'unread' else 3))
        released = wait_for_release(want, end, minutes)
    bad = old_hooks(a['app'])
    if bad:
        raise Stop('%s runs, but these files in %s are not its own: %s' % (a['version'], HOOKS, ', '.join(bad)))
    if a['version'] == before[0]:
        return ('%s runs on this Mac already.' if want else 'Nothing new: %s is the newest version, and it runs on this Mac.') % a['version']
    return '%s runs on this Mac%s (before: %s).' % (
        a['version'], ', %s after its release' % ago(time.time() - released) if released else '', before[0])


def main():
    p = argparse.ArgumentParser(prog='claude-kit-update', description=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('version', nargs='?', help='such as 1.455')
    p.add_argument('--limit', type=float, default=15, metavar='<minutes>', help='stop after this time (default: 15)')
    args = p.parse_args()
    want = build(args.version)
    if args.version and not want:
        p.error('a version is 1.<number>, such as 1.455, not "%s"' % args.version)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # so a stopped command takes its request away
    try:
        print(update(want, args.limit))
    except Stop as e:
        print(e)
        return 1
    except KeyboardInterrupt:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
