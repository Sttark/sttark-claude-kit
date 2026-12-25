#!/usr/bin/python3
"""Tests the Archived page's list (effort-hook.py --archived) and claude-wait --unarchive on copies: a temporary
Kit folder and log, a temporary ~/.claude with made-up conversations, a stand-in for Claude's list of sessions
(STTARK_ARCHIVED_TEST) and STTARK_WAIT_DRY, so nothing is read from Claude, started or unarchived.
Checks which archived sessions are listed (their conversation on this Mac, found from the Kit's record or a
bridge-session line; no Kit wait; no scheduled run; a conversation that moved shows once), the order, the folder,
what it was doing, the link, that the rev stays the same when nothing changed, and each --unarchive result.
Then the whole list from a stand-in for Claude's API: a session older than keep()'s short read stays; a short, failed or
cut read takes none off; one that was deleted, or unarchived long after its last event, leaves; when keep() starts a
whole read; and an account with 3,000 archived sessions.
Run from the repo root: /usr/bin/python3 tools/archived-test.py"""
import fcntl, json, os, subprocess, sys, tempfile, time, urllib.error

ROOT = os.getcwd()
HOOK = os.path.join(ROOT, 'Resources/hooks/effort-hook.py')
WAIT = os.path.join(ROOT, 'Resources/hooks/wait.py')
tmp = tempfile.mkdtemp(prefix='kit-archived-')
kit, claude = os.path.join(tmp, 'kit'), os.path.join(tmp, 'claude')
proj = os.path.join(claude, 'projects', '-Users-test-src')
os.makedirs(kit)
os.makedirs(proj)
LIST = os.path.join(tmp, 'sessions.json')
ENV = dict(os.environ, STTARK_KIT_DIR=kit, STTARK_KIT_LOG=os.path.join(tmp, 'kit.log'), STTARK_CLAUDE_DIR=claude,
           STTARK_ARCHIVED_TEST=LIST, STTARK_WAIT_DRY='1')
fails = []


def check(what, ok):
    print(('ok    ' if ok else 'FAIL  ') + what)
    if not ok:
        fails.append(what)


def conv(name, cwd, links=()):
    p = os.path.join(proj, name + '.jsonl')
    with open(p, 'w') as f:
        f.write(json.dumps({'type': 'user', 'cwd': cwd, 'sessionId': name, 'message': {'content': 'hello'}}) + '\n')
        for i, link in enumerate(links):  # Claude Code's own lines are compact; the Kit's have spaces
            line = {'type': 'bridge-session', 'sessionId': name, 'bridgeSessionId': link, 'lastSequenceNum': 0}
            f.write((json.dumps(line, separators=(',', ':')) if i % 2 == 0 else json.dumps(line)) + '\n')
    return p


def chat(cse, status, minutes_ago, title, doing='', **kv):
    t = time.strftime('%Y-%m-%dT%H:%M:%S.000000Z', time.gmtime(time.time() - minutes_ago * 60))
    c = {'id': cse, 'status': status, 'title': title, 'last_event_at': t, 'updated_at': t, 'created_at': t,
         'environment_kind': 'bridge', 'tags': [], 'external_metadata': {'post_turn_summary': {'recent_action': doing}}}
    c.update(kv)
    return c


def run(script, *a):
    r = subprocess.run(['/usr/bin/python3', script] + list(a), capture_output=True, text=True, env=ENV)
    return r.returncode, (r.stdout + r.stderr).strip()


def listing():
    with open(os.path.join(kit, 'archived.json')) as f:
        return json.load(f)


a = conv('aaaa1111', '/Users/test/src/order-page')
conv('cccc3333', '/Users/test/src/labels', links=['cse_C'])
conv('mmmm5555', '/Users/test/src/moved', links=['cse_M', 'cse_N'])
w = conv('wwww7777', '/Users/test/src/supplier')
state = {
    'sessions': {'cse_A': {'title': 'Order page', 'transcript': a},
                 'cse_B': {'title': 'Gone file', 'transcript': os.path.join(proj, 'nothere.jsonl')}},
    'waits': {'w1': {'id': 'w1', 'cse': 'cse_W', 'transcript': w, 'title': 'Supplier reply', 'kind': 'at', 'at': time.time() + 3600}},
}
json.dump(state, open(os.path.join(kit, 'state.json'), 'w'))
json.dump({'sessions': [
    chat('cse_A', 'archived', 30, 'Order page', doing='Opened the pull request for the login fix.'),
    chat('cse_B', 'archived', 20, 'Gone file'),
    chat('cse_C', 'archived', 10, 'Label sizes', doing='Waits for the new label stock.'),
    chat('cse_W', 'archived', 5, 'Supplier reply'),
    chat('cse_S', 'archived', 4, 'Nightly report', trigger_id='trig_1'),
    chat('cse_R', 'archived', 3, 'Routine run', tags=['routine:daily']),
    chat('cse_M', 'archived', 40, 'Old link'),
    chat('cse_N', 'active', 1, 'New link'),
    chat('cse_O', 'active', 2, 'Open one'),
    chat('cse_X', 'archived', 50, 'Cloud one', environment_kind='anthropic_cloud'),
]}, open(LIST, 'w'))

code, out = run(HOOK, '--archived')
check('--archived runs: ' + out, code == 0)
got = listing()
ids = [x['cse'] for x in got['items']]
check('lists only archived sessions with their conversation here, no wait, no scheduled run, no moved link: %s' % ids,
      ids == ['cse_C', 'cse_A'])
item = {x['cse']: x for x in got['items']}
check('found from the Kit\'s record, with its folder', item['cse_A']['transcript'] == a and item['cse_A']['folder'] == '/Users/test/src/order-page')
check('found from a bridge-session line', item['cse_C']['transcript'].endswith('cccc3333.jsonl') and item['cse_C']['folder'] == '/Users/test/src/labels')
check('what it was doing', item['cse_A']['doing'] == 'Opened the pull request for the login fix.')
check('its link and time', item['cse_A']['url'] == 'https://claude.ai/code/session_A' and item['cse_A']['archived_at'] > 0)
check('the file has at, rev and items', set(got) == {'at', 'rev', 'items'} and len(got['rev']) == 16)
rev, at = got['rev'], got['at']
run(HOOK, '--archived')
check('nothing changed: the same rev, and no new write within a minute', listing()['rev'] == rev and listing()['at'] == at)

code, out = run(WAIT, '--unarchive', 'cse_O')
check('--unarchive of a session that is not archived: gone (%d) %s' % (code, out), code == 3 and out == 'It is not archived now. It is in your list.')
code, out = run(WAIT, '--unarchive', 'cse_B', '--by', 'phone')
check('--unarchive of one with no conversation here: not here (%d) %s' % (code, out),
      code == 2 and out == 'Its conversation is not on this Mac, so this Mac cannot bring it back.')
code, out = run(WAIT, '--unarchive', 'cse_A')
check('--unarchive of a listed one, dry: would bring it back (%d) %s' % (code, out), code == 0 and 'would bring cse_A back' in out)
os.remove(item['cse_C']['transcript'])
code, out = run(WAIT, '--unarchive', 'cse_C')
check('its conversation was deleted since the list: not here, and it leaves the list (%d)' % code,
      code == 2 and [x['cse'] for x in listing()['items']] == ['cse_A'] and listing()['rev'] != rev)
before = listing()
before['items'][0]['doing'] = 'Something else now.'
before['items'][0]['transcript'] = '/elsewhere/a.jsonl'
import importlib.util
spec = importlib.util.spec_from_file_location('e', HOOK)
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)
check('the rev is the phone\'s view: what it was doing and the paths do not change it, the folder\'s name does',
      e.archived_rev(before['items']) == listing()['rev']
      and e.archived_rev([dict(before['items'][0], folder='/Users/test/src/other')]) != listing()['rev'])
code, out = run(WAIT, '--unarchive', 'cse_Z')
check('a session whose status can\'t be read is not started (%d)' % code, code == 1 and 'did not answer' in out)
code, out = run(WAIT, '--unarchive', 'nonsense')
check('a bad id is refused', code == 4 and 'Usage' in out)
log = open(os.path.join(tmp, 'kit.log')).read()
check('each refusal is logged as a wait line', log.count('wait   cse_') == 4 and '(phone)' in log and 'not archived now' in log)

code, out = run(WAIT, '--unarchive', 'cse_W')
check('--unarchive of an archived one that waits, not in the list: its wait gives the conversation (%d) %s' % (code, out),
      code == 0 and 'would bring cse_W back from ' + w in out)
check('its wait stays open', 'w1' in json.load(open(os.path.join(kit, 'state.json')))['waits'])

state['sessions']['cse_W'] = {'title': 'Supplier reply', 'transcript': w}  # its hooks recorded it too
json.dump(dict(state, waits={}), open(os.path.join(kit, 'state.json'), 'w'))
run(HOOK, '--archived')
check('a wait that ends: the session shows in the list again', 'cse_W' in [x['cse'] for x in listing()['items']])

# ---- every archived session, not only the newest pages: the account's list as Claude's API gives it, 100 a page ----
os.environ.update({k: ENV[k] for k in ('STTARK_KIT_DIR', 'STTARK_KIT_LOG', 'STTARK_CLAUDE_DIR')})
for f in os.listdir(kit):
    os.remove(os.path.join(kit, f))
spec.loader.exec_module(e)  # again: this one reads and writes the test folders
KNOWN = os.path.join(kit, 'archived-known.json')
one = conv('old00000', '/Users/test/src/press')
account, broken, asked, urls, starts = [], {}, [], [], []
OLD = ['cse_01TESTold%04d' % i for i in range(700)]  # the newest first


def api(method, url, body=None, beta=None):
    """Pages of 100 of `account`, newest first. `broken`: {page number: its body}."""
    urls.append(url)
    n = int(url.split('cursor=')[1]) if 'cursor=' in url else 0
    if n in broken:
        if isinstance(broken[n], Exception):
            raise broken[n]
        return broken[n]
    return {'data': account[n * 100:n * 100 + 100], **({'next_cursor': str(n + 1)} if len(account) > n * 100 + 100 else {})}


class Sse:
    """A read of one session: in the account, or 404; `down`: no answer."""
    down = False

    def session(self, cse):
        asked.append(cse)
        if Sse.down:
            raise OSError('timed out')
        c = next((c for c in hidden + account if c['id'] == cse), None)
        if not c:
            raise urllib.error.HTTPError('u', 404, 'Not Found', {}, None)
        return c


hidden = []  # sessions the account has, but its list does not show
e.api, e.sse, e.deep_later = api, Sse, lambda: starts.append(1)


def ids_now():
    return [x['cse'] for x in listing()['items']]


def short():
    """What keep() does each 15 seconds with its read of 5 pages. Gives the sessions missing from it."""
    del urls[:], asked[:], starts[:]
    return e.archived(*e.all_chats())


def whole():
    """effort-hook.py --archived."""
    del urls[:], asked[:]
    return e.archived_now()


def store(**kv):
    with open(KNOWN) as f:
        d = json.load(f)
    if kv:
        d.update(kv)
        with open(KNOWN, 'w') as f:
            json.dump(d, f)
    return d


def write_state(**kv):
    with open(os.path.join(kit, 'state.json'), 'w') as f:
        json.dump(dict({'sessions': {c: {'transcript': one} for c in OLD}}, **kv), f)


write_state()
account[:] = [chat(c, 'archived', 60 * (i + 1), 'Press job %d' % i) for i, c in enumerate(OLD)]
short()
check('the first read of keep(): its 5 pages, and it starts a whole read at once', ids_now() == OLD[:500] and len(urls) == 5 and starts == [1])
short()
check('the next one starts no second whole read', starts == [] and len(urls) == 5)
check('the whole read: every page, and every session is in the list, the oldest last', whole() == 0 and len(urls) == 7 and ids_now() == OLD and asked == [])
rev, wrote = listing()['rev'], os.stat(KNOWN).st_mtime_ns
missing = short()
check('a short read after it: the older ones stay, none is missing, and nothing is written again',
      ids_now() == OLD and missing == [] and listing()['rev'] == rev and os.stat(KNOWN).st_mtime_ns == wrote and starts == [] and asked == [])

for what, page, body in (('an error in place of page 6', 5, {'error': {'type': 'overloaded_error'}}), ('no answer for page 3', 2, OSError('timed out'))):
    broken[page] = body
    check('a whole read that fails (%s): the list stays as it was' % what, whole() == 1 and ids_now() == OLD and store()['chats'].keys() == set(OLD))
    broken.clear()
pages, e.DEEP_PAGES = e.DEEP_PAGES, 2
check('a whole read that stops at its last page: none leaves the list', whole() == 0 and len(urls) == 2 and ids_now() == OLD and asked == [])
e.DEEP_PAGES = pages
broken[5] = {'data': []}  # the pages end early, and nothing says so
hidden[:] = account
check('a whole read that is not whole, and does not say so: each session has a read of its own, and none leaves the list',
      whole() == 0 and ids_now() == OLD and len(asked) == 200)
Sse.down = True
check('the same with no answer to those reads: none leaves the list, and it stops at the first', whole() == 0 and ids_now() == OLD and len(asked) == 1)
Sse.down = False
broken.clear()
hidden[:] = []

del account[650]  # deleted, past the short read
short()
check('an old session that was deleted: the short read does not tell', ids_now() == OLD and starts == [])
check('the whole read takes it off the list, after a read of its own', whole() == 0 and asked == [OLD[650]] and ids_now() == OLD[:650] + OLD[651:])
del account[3]  # deleted, in the short read's pages
store(tried=time.time() - 30)
check('a new one that was deleted is missing from the short read; a whole read ran 30 seconds ago: not yet', short() == [OLD[3]] and starts == [] and OLD[3] in ids_now())
store(tried=time.time() - e.DEEP_SOON)
short()
check('a minute after the last one: a whole read starts for it', starts == [1])
store(tried=time.time() - e.DEEP_SOON)
short()
check('only one for the same session', starts == [])
whole()
check('and it leaves the list', OLD[3] not in ids_now() and len(ids_now()) == 698)

last = account[-1]
account[-1] = dict(last, status='active')  # unarchived, and its last event is still its old one
short()
check('an old session that was brought back: the short read does not show it', OLD[699] in ids_now())
write_state(app_list={'at': time.time(), 'sessions': [{'id': OLD[699]}]})
short()
check('the Claude app lists it: it leaves the list at once', OLD[699] not in ids_now() and len(ids_now()) == 697)
write_state(app_list={'at': store()['deep'] - 60, 'sessions': [{'id': OLD[699]}]})
short()
check('an app list from before the whole read does not count', OLD[699] in ids_now())
write_state()
check('the whole read shows it active: it leaves for good', whole() == 0 and asked == [] and OLD[699] not in ids_now() and OLD[699] not in store()['chats'])
account[-1] = last
whole()
check('archived again: it is back in the list', ids_now()[-1] == OLD[699])

e.leave_archived(OLD[600])
check('Unarchive takes an old one off the list at once, and a short read does not bring it back',
      OLD[600] not in ids_now() and (short() or OLD[600] not in ids_now()) and OLD[600] not in store()['chats'])
whole()
with open(os.path.join(kit, 'archived.lock'), 'w') as f:
    fcntl.flock(f, fcntl.LOCK_EX)
    before, t = listing(), time.time()
    check('another writer is at work: keep() does not wait for it', short() == [] and time.time() - t < 1 and listing() == before)

write_state(waits={'w1': {'id': 'w1', 'cse': OLD[640], 'transcript': one, 'stage': ''}})
short()
check('an old one with an open wait leaves the list, and is back when the wait ends', OLD[640] not in ids_now() and (write_state() or short() or OLD[640] in ids_now()))
account.insert(0, dict(chat('cse_01TESTnightly', 'archived', 1, 'Nightly report'), trigger_id='trig_1'))
whole()
check('a scheduled run stays out of the list', 'cse_01TESTnightly' in store()['chats'] and 'cse_01TESTnightly' not in ids_now())
moved = conv('moved000', '/Users/test/src/moved', links=[OLD[680], 'cse_01TESTnewlink'])
os.utime(moved, (time.time() + 5,) * 2)
account[-20] = dict(account[-20], id='cse_01TESTnewlink')
os.remove(KNOWN), os.remove(os.path.join(kit, 'archived-links.json'))
write_state(sessions={c: {'transcript': one} for c in OLD if c != OLD[680]})
whole()
check('a conversation that moved to another old link shows once, under that one', 'cse_01TESTnewlink' in ids_now() and OLD[680] not in ids_now())

copy = os.path.join(proj, 'press000', 'remote-control', 'press000.jsonl')  # what the server's copy of a session writes, a folder down
os.makedirs(os.path.dirname(copy))
os.replace(conv('press000', '/Users/test/src/press', links=[OLD[10]]), copy)
write_state(sessions={c: {'transcript': copy if c == OLD[10] else one} for c in OLD if c != OLD[680]})
whole()
LINKS = os.path.join(kit, 'archived-links.json')
with open(LINKS) as f:
    links = json.load(f)
with open(LINKS, 'w') as f:
    json.dump(dict(links, scanned=0), f)
greps, run_ = [], e.subprocess.run
e.subprocess.run = lambda a, **k: greps.append(a) or run_(a, **k)
account.append(chat('cse_01TESTelsewhere', 'archived', 60 * 800, 'On another Mac'))  # so it looks for a conversation again
whole()
e.subprocess.run = run_
with open(LINKS) as f:
    links = json.load(f)
check('a new look for conversations reads no file again that did not change, also not the copy a folder down',
      greps == [] and links['scanned'] > time.time() - 60 and copy in links['files'] and OLD[10] in ids_now())
os.remove(copy)
with open(LINKS, 'w') as f:
    json.dump(dict(links, scanned=0), f)
whole()
with open(LINKS) as f:
    check('a conversation that was deleted leaves the list and the saved facts', OLD[10] not in ids_now() and copy not in json.load(f)['files'])
account.pop()

many = ['cse_01TESTmany%04d' % i for i in range(3000)]
account[:] = [chat(c, 'archived', 60 * (i + 1), 'Label roll %d' % i, doing='Counted the rolls on the shelf and wrote the list of what to order. ' * 4) for i, c in enumerate(many)]
os.remove(KNOWN)
write_state(sessions={c: {'transcript': one} for c in many})
whole()
check('3,000 archived sessions: all of them are in the list', ids_now() == many and len(urls) == 30)
t = time.process_time()
short()
took = time.process_time() - t
check('and the short check with them takes %d ms of work' % (took * 1000), took < 1 and ids_now() == many)

print('ok' if not fails else '%d failed' % len(fails))
sys.exit(1 if fails else 0)
