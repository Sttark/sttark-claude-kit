#!/usr/bin/python3
"""Tests tools/archive-cause.py on made-up logs and a stand-in for the sessions API: both texts of the Kit's stop line,
what archived each session, an old session whose events can't be read (an error, none, no list), and the app's quit,
start and restore lines with no more than their times and counts. No real log, login or session is read.
Prints each case; exits 1 if any fails. Run: /usr/bin/python3 tools/archive-cause-test.py"""
import http.server, json, os, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix='archive-cause-test-')
APP = os.path.join(T, 'app')
os.makedirs(APP)
failed, asked = [], []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


DAY = time.mktime(time.strptime('2026-01-05 10:00:00', '%Y-%m-%d %H:%M:%S'))
at = lambda s: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(DAY + s))
iso = lambda s: time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(DAY + s)) + '.%03dZ' % round((s % 1) * 1000)


def ev(s, subtype, reason='', request=False):
    p = {'subtype': subtype, 'reason': reason}
    return {'created_at': iso(s), 'payload': {'type': 'control_request', 'request': p} if request else json.dumps(dict(p, type='system'))}


archive = lambda s: ev(s, 'end_session', 'archived', True)
EVENTS = {  # newest first, as the API gives them
    'cse_01TESTexitAA': [archive(-9.8), ev(-9.9, 'worker_shutting_down', 'host_exit'), ev(-60, 'init')],
    'cse_01TESTpersBB': [ev(400, 'init'), archive(600 - 8), ev(500, 'init')],
    'cse_01TESToldsCC': None,                 # HTTP 404
    'cse_01TESTnoneDD': [],                   # no events
    'cse_01TESTlistEE': 'no list',            # an answer with no list
    'cse_01TESTopenFF': [ev(900, 'init')],    # events, no archive
    'cse_01TESTpageGG': [archive(1500 - 5)] + [ev(1400 - i, 'init') for i in range(150)]
                        + [ev(1100, 'worker_shutting_down', 'host_exit')],  # an exit long before is not its cause
}


class Api(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path, _, query = self.path.partition('?')
        cse = path.split('/')[-2]
        asked.append((self.command, cse))
        rows, start = EVENTS.get(cse), int((query.split('cursor=') + ['0'])[1] if 'cursor=' in query else 0)
        code, d = (404, {'error': 'gone'}) if rows is None else (200, {'data': rows} if isinstance(rows, str) else {
            'data': rows[start:start + 100], 'next_cursor': str(start + 100) if len(rows) > start + 100 else None})
        raw = json.dumps(d).encode()
        self.send_response(code)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def __getattr__(self, name):
        if name.startswith('do_'):
            asked.append((name[3:], 'a change'))
        raise AttributeError(name)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Api)
threading.Thread(target=srv.serve_forever, daemon=True).start()

with open(os.path.join(T, 'kit.log'), 'w') as f:
    f.write('\n'.join([
        f'{at(0)} keep   cse_01TESTexitAA "Press job 12" archived or deleted in the Claude app; stopped it',
        f'{at(600)} keep   cse_01TESTpersBB "Roll count" archived in the Claude app; stopped it',
        f'{at(700)} keep   cse_01TESToldsCC "Old quote" archived or deleted in the Claude app; stopped it',
        f'{at(800)} keep   cse_01TESTnoneDD "Ink order" archived in the Claude app; stopped it',
        f'{at(850)} keep   cse_01TESTlistEE "Die list" archived in the Claude app; stopped it',
        f'{at(950)} keep   cse_01TESTopenFF "Core sizes" archived in the Claude app; stopped it',
        f'{at(1500)} keep   cse_01TESTpageGG "Label proof" archived in the Claude app; stopped it',
        f'{at(1600)} keep   cse_01TESTleftHH "Left so" archived in the Claude app while it was stopped; left it so',
        f'{at(1700)} keep   cse_01TESTkeptII "Kept" not in the list of sessions, so the Kit can\'t tell that it is archived',
    ]) + '\n')
with open(os.path.join(APP, 'main.log'), 'w') as f:
    f.write('\n'.join([
        f'{at(-11)} [info] [CCD] Stopping 9 active session(s) on quit',
        f'{at(-11)} [info] Stopping session local_secret-session-id',
        f'{at(-6)} [info] Starting app {{',
        f'{at(20)} [info] [CCD] Remote Control restore after update: {{"marked_count":9,"attempted_count":4,'
        '"stopped_by_limit":true,"outcome":"ran","note":"Secret title here"}',
        f'{at(30)} [info] Loaded 3 persisted sessions from /Users/sample/Secret folder',
    ]) + '\n')
with open(os.path.join(APP, 'main1.log'), 'w') as f:
    f.write(f'{at(1200)} [info] Starting app {{\n{at(-900000)} [info] Starting app {{\n')

env = dict(os.environ, STTARK_KIT_LOG=os.path.join(T, 'kit.log'), STTARK_APP_LOGS=APP, HOME=T,
           STTARK_HOOKS=os.path.join(HERE, '../Resources/hooks'), STTARK_SESSIONS_API='http://127.0.0.1:%d' % srv.server_port)
before = sorted(os.listdir(T))
with open(os.path.join(HERE, 'archive-cause.py')) as f:  # from stdin too, as the one-line command runs it
    r = subprocess.run([sys.executable, '-B', '-'], stdin=f, env=env, capture_output=True, text=True)
out = r.stdout
line = lambda tail: next((l for l in out.splitlines() if '…' + tail in l), '')
check('it ends well', r.returncode == 0, r.stderr[-600:])
check('it finds each stop, with the old and the new text, and no other line', out.startswith('7 stop(s)') and not line('eftHH') and not line('eptII'), out)
check('the old text: a copy that ended', 'A COPY ENDED (worker_shutting_down, host_exit)' in line('exitAA') and '10 s before the stop' in line('exitAA'), line('exitAA'))
check('with the app quit and start next to it', 'app quit 1 s before the archive; app start 4 s after the archive' in line('exitAA'), line('exitAA'))
check('the new text: through the API', 'THROUGH THE API' in line('persBB'), line('persBB'))
check('an error is said, and the run goes on', "CAN'T TELL: its events can't be read (HTTP 404)" in line('oldsCC'), line('oldsCC'))
check('no events is said', "CAN'T TELL: the session has no events to read" in line('noneDD'), line('noneDD'))
check('an answer with no list is said', "can't be read (an answer with no list of events)" in line('listEE'), line('listEE'))
check('events with no archive is said', "CAN'T TELL: no archive event before the stop" in line('openFF'), line('openFF'))
check('more than one page is read, and an exit long before is not the cause', 'THROUGH THE API' in line('pageGG')
      and len([1 for _, c in asked if c.endswith('pageGG')]) == 2, (line('pageGG'), asked))
check('the quit, start and restore lines, with counts', 'stopped 9 session(s) on quit' in out and out.count('the app started') == 2
      and 'marked_count 9, attempted_count 4, stopped_by_limit True, outcome ran' in out, out)
check('no title, path, name or whole id', not any(x in out + r.stderr for x in (
    'Press job', 'Roll count', 'Secret', 'secret', '/Users/', 'cse_')), out + r.stderr)
check('the sum', 'In all: 1 A COPY ENDED, 4 CAN\'T TELL, 2 THROUGH THE API' in out, out[-200:])
check('only GET requests, and it writes no file', all(m == 'GET' for m, _ in asked) and sorted(os.listdir(T)) == before, (asked, os.listdir(T)))
srv.shutdown()
print('\nall passed' if not failed else f'\n{len(failed)} failed')
sys.exit(1 if failed else 0)
