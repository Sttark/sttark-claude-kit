#!/usr/bin/python3
"""Says what archived each session that the Kit stopped as archived on this Mac: a copy of it that ended, or a request
to Claude's sessions API (a person in the Claude app, or the app itself). It ONLY READS: it changes no session, no
setting and no file, and it starts and ends nothing.

It reads:
- the Kit's log: each "archived in the Claude app; stopped it" line, and the older "archived or deleted in ..." line;
- the events of each of those sessions from Claude's sessions API (GET), signed in as the Kit signs in on this Mac;
- the Claude app's logs (main*.log): when it stopped its sessions on quit, when it started, and the counts of its
  Remote Control restore after an update.
It prints times, counts and the last 6 characters of each session's id: no title, message, path or name.

How it tells: Claude Code that archives its session as it ends first writes a `worker_shutting_down` event (reason
host_exit), about 0.1 seconds before the archive event. An archive through the API has no such event before it.
A session whose events can't be read gets a line that says so, and the next one goes on.

Run: /usr/bin/python3 -B tools/archive-cause.py (-B: Python writes no cache of its own either)
Test variables: STTARK_KIT_LOG (the Kit's log), STTARK_APP_LOGS (the folder of the app's logs), STTARK_HOOKS (the
folder of the Kit's hooks), STTARK_SESSIONS_API (a stand-in for the API, as in set-session-effort.py)."""
import calendar, concurrent.futures, glob, importlib.util, json, os, re, sys, time

HOME = os.path.expanduser('~')
KIT_LOG = os.environ.get('STTARK_KIT_LOG') or HOME + '/Library/Logs/sttark-claude-kit.log'
APP_LOGS = os.environ.get('STTARK_APP_LOGS') or HOME + '/Library/Logs/Claude'
HOOKS = [os.environ.get('STTARK_HOOKS') or '', '/Applications/SttarkClaudeKit.app/Contents/Resources/hooks',
         HOME + '/Applications/SttarkClaudeKit.app/Contents/Resources/hooks']
PAGES = 100        # pages of 100 events read at most for one session
BEFORE = 3600      # seconds before a session's first stop that the read goes back to
AT_ONCE = 6        # sessions read at the same time
EXIT_MARK = 5      # seconds before the archive in which a copy that ended wrote its mark
NEAR = 900         # seconds from an archive to an app quit or start that is named next to it

STOP = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) keep   (cse_\w+) .*archived (?:or deleted )?in the Claude app; stopped it')
APP = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\S* \[\w+\] (?:\[CCD\] (?:Stopping (\d+) active session\(s\) on quit'
                 r'|Remote Control restore after update: (\{.*\}))|(Starting app))')


def local(text):
    return time.mktime(time.strptime(text, '%Y-%m-%d %H:%M:%S'))


def utc(text):
    """The Unix time of an event (2026-01-02T03:04:05.678Z)."""
    m = re.match(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?', text or '')
    return calendar.timegm(time.strptime(m[1], '%Y-%m-%dT%H:%M:%S')) + float(m[2] or 0) if m else 0


def clock(t):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))


def read_lines(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read().splitlines()
    except OSError:
        return []


def kit_stops():
    """[(when, session id)] of each stop in the Kit's log, oldest first."""
    return sorted({(local(m[1]), m[2]) for m in map(STOP.match, read_lines(KIT_LOG)) if m})


def app_lines():
    """[(when, 'quit' | 'start' | 'restore', words)] from the app's logs, oldest first. Of the restore line, only its
    counts and its outcome."""
    out = set()
    for path in glob.glob(os.path.join(glob.escape(APP_LOGS), 'main*.log')):
        for m in map(APP.match, read_lines(path)):
            if not m:
                continue
            if m[4]:
                out.add((local(m[1]), 'start', 'the app started'))
            elif m[2]:
                out.add((local(m[1]), 'quit', f'the app stopped {m[2]} session(s) on quit'))
            else:
                try:
                    d = json.loads(m[3])
                except ValueError:
                    d = {}
                say = ', '.join(f'{k} {v}' for k, v in d.items() if re.fullmatch(r'\w+', k) and (
                    isinstance(v, (bool, int)) or (k == 'outcome' and re.fullmatch(r'\w+', str(v)))))
                out.add((local(m[1]), 'restore', 'Remote Control restore after update: ' + (say or 'not readable')))
    return sorted(out)


def sessions_api():
    """The Kit's own module for the sessions API (set-session-effort.py), from the installed Kit."""
    for folder in HOOKS:
        path = os.path.join(folder, 'set-session-effort.py')
        if folder and os.path.exists(path):
            spec = importlib.util.spec_from_file_location('sessions', path)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m
    sys.exit('The installed Kit (SttarkClaudeKit.app) was not found in an Applications folder.')


def events(api, cse, since):
    """[(when, subtype, reason)] of a session's events, oldest first, back to `since`, and whether the read got that
    far. Raises when a page can't be read."""
    out, cursor = [], ''
    for _ in range(PAGES):
        code, d = api.call('GET', api.API + cse + '/events?limit=100' + (f'&cursor={cursor}' if cursor else ''))
        if not 200 <= code < 300:
            raise RuntimeError(f'HTTP {code}')
        page = d.get('data') if isinstance(d, dict) else None
        if not isinstance(page, list):
            raise RuntimeError('an answer with no list of events')
        for x in page:
            p = x.get('payload')
            try:
                p = p if isinstance(p, dict) else json.loads(p or '{}')
            except ValueError:
                p = {}
            q = p.get('request') if isinstance(p.get('request'), dict) else p
            out.append((utc(x.get('created_at')), q.get('subtype') or '', q.get('reason') or ''))
        cursor = d.get('next_cursor')
        if not cursor or (page and utc(page[-1].get('created_at')) < since):
            return sorted(out), True
    return sorted(out), False


def cause(rows, stop, whole):
    """(when it was archived or None, what archived it) for a stop at `stop`."""
    if not rows:
        return None, "CAN'T TELL: the session has no events to read"
    archives = [t for t, sub, why in rows if sub == 'end_session' and why == 'archived' and t <= stop + 2]
    if not archives:
        return None, "CAN'T TELL: no archive event before the stop" + ('' if whole else f' in its last {len(rows)} events')
    at = archives[-1]
    ended = [why for t, sub, why in rows if sub == 'worker_shutting_down' and at - EXIT_MARK < t <= at + 1]
    return at, (f'A COPY ENDED (worker_shutting_down, {ended[-1] if re.fullmatch(r"[A-Za-z_]+", ended[-1]) else "no reason"})' if ended
                else 'THROUGH THE API (no exit mark: a person in the Claude app, or the app itself)')


def near(at, app):
    """The app's quit and start nearest to the archive, in words; '' when none is within NEAR."""
    out = []
    for kind, word in (('quit', 'app quit'), ('start', 'app start')):
        times = [t for t, k, _ in app if k == kind and abs(t - at) <= NEAR]
        if times:
            t = min(times, key=lambda t: abs(t - at))
            out.append(f'{word} {abs(t - at):.0f} s ' + ('before' if t <= at else 'after') + ' the archive')
    return '; '.join(out)


def main():
    stops, app = kit_stops(), app_lines()
    print(f'{len(stops)} stop(s) as archived in the Kit\'s log; {len(app)} quit, start and restore line(s) in the '
          "app's logs. This only reads.")
    api = sessions_api() if stops else None
    first, read = {}, {}
    for at, cse in stops:
        first.setdefault(cse, at)

    def one(cse):  # one session that can't be read does not end the run
        try:
            return events(api, cse, first[cse] - BEFORE)
        except Exception as e:
            why = str(e) if isinstance(e, RuntimeError) else type(e).__name__
            return f"CAN'T TELL: its events can't be read ({why})"

    if first:
        print(f'reading the events of {len(first)} session(s); a long one can take a minute ...', file=sys.stderr)
        with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
            read = dict(zip(first, pool.map(one, first)))
    lines, count = [(t, '    ' + words) for t, _, words in app], {}
    for at, cse in stops:
        got = read[cse]
        when, words = (None, got) if isinstance(got, str) else cause(got[0], at, got[1])
        key = words.split(' (')[0].split(':')[0]
        count[key] = count.get(key, 0) + 1
        lines.append((at, f'STOP …{cse[-6:]}  {words}' + (
            f'; archived {clock(when)}, {at - when:.0f} s before the stop' if when else '')
            + (f'; {near(when, app)}' if when and near(when, app) else '')))
    if lines and stops:  # the app's lines from a day before the first stop
        lines = [x for x in lines if x[0] >= stops[0][0] - 86400]
    for t, words in sorted(lines):
        print(clock(t), words)
    print('In all: ' + (', '.join(f'{n} {k}' for k, n in sorted(count.items())) or 'no stops'))


if __name__ == '__main__':
    main()
