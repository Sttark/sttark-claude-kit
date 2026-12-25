#!/usr/bin/python3
"""Tests what the Kit does when a copy of a session it starts comes up on a new link, on copies: a temp Kit folder and
log, a temp project folder with made-up conversations, and stand-ins for the process list, the Claude app's list of
sessions, the API, the screens and the copy's start. No model or API is called and no real screen is touched.

The case: a session that this Mac's server ran was archived. Its hooks gave the server's file,
<conversation>/remote-control/<conversation>.jsonl, so that is the transcript the Kit recorded. `claude --resume`
reads and writes <conversation>.jsonl, so a pointer to the old link must go there (copy_file(), point_at()). When
Claude Code makes a new link anyway, keep() follows the copy to it (adopt()) and does not stop it for the old link's
status; a copy whose own link is archived still stops. claude-wait --unarchive takes the new link as back.
Also the namer: a session that names another session by its id never takes that session's title.
Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/new-link-test.py"""
import importlib.util, io, json, os, sys, tempfile, time, contextlib

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(HERE, '../Resources/hooks'))
T = tempfile.mkdtemp(prefix='new-link-test-')
KIT, LOG, CLAUDE = os.path.join(T, 'kit'), os.path.join(T, 'log'), os.path.join(T, 'claude')
PROJ = os.path.join(CLAUDE, 'projects', '-Users-sample-src')
os.makedirs(KIT)
os.makedirs(PROJ)
CJ = os.path.join(T, 'claude.json')
with open(CJ, 'w') as f:
    json.dump({'oauthAccount': {'accountUuid': 'acct-sample', 'organizationUuid': 'org-sample'}}, f)
LIST = os.path.join(T, 'sessions.json')
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_CLAUDE_DIR=CLAUDE, STTARK_CLAUDE_JSON=CJ,
                  STTARK_ARCHIVED_TEST=LIST, STTARK_BACK_STEP='0.01')


def load(name, as_name):
    spec = importlib.util.spec_from_file_location(as_name, os.path.join(HOOKS, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


eh = load('effort-hook', 'eh')
failed = []


def check(name, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else f'  -- {detail}'))
    if not ok:
        failed.append(name)


def log_lines():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


def conversation(cid, server=True):
    """A made-up conversation as a server-run session leaves it: the top file, and the server's remote-control/ copy
    of it. (the remote-control/ path its hooks gave, the top path)."""
    top = os.path.join(PROJ, cid + '.jsonl')
    rc = os.path.join(PROJ, cid, 'remote-control', cid + '.jsonl')
    os.makedirs(os.path.dirname(rc), exist_ok=True)
    for p in (top, rc) if server else (top,):
        with open(p, 'w') as f:
            f.write(json.dumps({'type': 'user', 'cwd': '/Users/sample/src', 'sessionId': cid,
                                'message': {'content': 'Check the plate order for press 3.'}}) + '\n')
    return rc, top


def claude_links(path, link):
    """Claude Code records the link it runs on, as compact JSON."""
    with open(path, 'a') as f:
        f.write(json.dumps({'type': 'bridge-session', 'sessionId': 'x', 'bridgeSessionId': link, 'lastSequenceNum': 0},
                           separators=(',', ':')) + '\n')


def text(path):
    try:
        return open(path).read()
    except OSError:
        return ''


# --- which file, which link ----------------------------------------------------------------------------------------
CID = 'a1b2c3d4-0000-4000-8000-000000000001'
RC, TOP = conversation(CID)
check('copy_file(): a remote-control/ path gives the file claude --resume reads', eh.copy_file(RC) == TOP, eh.copy_file(RC))
check('copy_file(): the top file is itself', eh.copy_file(TOP) == TOP)
LONE = os.path.join(PROJ, 'f0f0f0f0-0000-4000-8000-000000000009', 'remote-control', 'f0f0f0f0-0000-4000-8000-000000000009.jsonl')
os.makedirs(os.path.dirname(LONE))
open(LONE, 'w').close()
check('copy_file(): with no top file, the recorded path', eh.copy_file(LONE) == LONE)

OLD, NEW = 'cse_01SAMPLEoldLinkPress3job', 'cse_01SAMPLEnewLinkPress3job'
eh.point_at(RC, OLD, 505)
check('point_at() on a remote-control/ path writes into the top file', OLD in text(TOP) and OLD not in text(RC),
      (text(TOP)[-300:], text(RC)[-300:]))
check('its line is the Kit\'s (KIT_POINTER)', text(TOP).splitlines()[-1].encode().startswith(eh.KIT_POINTER)
      and eh.bridge_lines(TOP) == [(OLD, True)], eh.bridge_lines(TOP))
check('links() counts only Claude Code\'s lines', eh.links(RC) == [], eh.links(RC))
check('copy_link(): the pointer is last, so the copy has not connected yet', eh.copy_link(RC) == (TOP, ''), eh.copy_link(RC))
claude_links(TOP, NEW)
check('copy_link(): Claude Code\'s new link after the pointer', eh.copy_link(RC) == (TOP, NEW), eh.copy_link(RC))
check('links() reads the top file for a remote-control/ path', eh.links(RC) == [NEW], eh.links(RC))
check('new_link() sees it past the links before', eh.new_link(RC, wait=1, after=0) == NEW)
claude_links(TOP, 'session_01SAMPLEnewLinkPress3job')
check('a session_ id reads as cse_', eh.copy_link(RC)[1] == NEW, eh.copy_link(RC))

# --- keep(): the copy runs on a new link ---------------------------------------------------------------------------
ENV = 'env_01SAMPLEserver'
chats = []
ended, renamed, routines, starts = [], [], [], []
up_now = set()
eh.all_chats = lambda pages=5: (chats, False)
eh.chat_status = lambda sid: next((c.get('status') for c in chats if c['id'] == sid), '')
eh.api = lambda *a, **k: (_ for _ in ()).throw(AssertionError('the test called the Claude API'))
eh.chat_events = lambda sid, pages=5: []
eh.send = lambda sid, level: (200, 'ok', 'rid')
eh.archived = lambda *a, **k: None
eh.app_process = lambda: None  # no Claude app runs: keep() reads what archived a session only when one does (quit-archive-test.py)
eh.stood_down = lambda name: False
eh.quit_screen = lambda name: None
eh.start_alone = lambda transcript, model='': starts.append(transcript)
eh.end_kit_copy = lambda cse, a, name: ended.append(cse) or None
eh.move_routines = lambda old, new: routines.append((old, new)) or 1
eh.processes = lambda: ('/Users/x/.local/share/claude/stable/claude rc --permission-mode bypassPermissions\n'
                        + ''.join(f'/Users/x/.local/bin/claude --resume {c} --remote-control\n' for c in sorted(up_now)))


class SSE:
    @staticmethod
    def rename(sid, title):
        renamed.append((sid, title))

    @staticmethod
    def session(sid):
        return next((c for c in chats if c['id'] == sid), {})


eh.sse = lambda: SSE


def start_state(alone, **more):
    s = {'sessions': {}, 'keep': {'envs': [ENV], 'woke': {}, 'alone': alone}}
    s.update(more)
    with open(eh.STATE, 'w') as f:
        json.dump(s, f)
    del ended[:], renamed[:], routines[:], starts[:]
    return len(log_lines())


TITLE = 'Press 3 job'
up_now.add(CID)
chats[:] = [{'id': OLD, 'title': TITLE, 'status': 'archived'}, {'id': NEW, 'title': TITLE, 'status': 'active'}]
typed_file = os.path.join(T, 'typed-1.txt')
with open(typed_file, 'w') as f:
    f.write('Count the plates for the press 3 job.')
with open(eh.ARCHIVED, 'w') as f:
    json.dump({'at': 0, 'items': [{'cse': OLD, 'title': TITLE, 'transcript': RC, 'url': 'https://claude.ai/code/a'},
                                  {'cse': 'cse_01SAMPLEotherArchived1', 'title': 'Roll stock count', 'transcript': TOP,
                                   'url': 'https://claude.ai/code/b'}]}, f)
n = start_state({OLD: {'transcript': RC, 'title': TITLE, 'at': time.time() - 300}},
                sessions={OLD: {'title': TITLE, 'level': 'high', 'manual': True, 'transcript': RC,
                                'url': 'https://claude.ai/code/old', 'app': {'archived': True}}},
                typed={OLD: [{'id': 'p1', 'file': typed_file, 'needle': 'Count the plates for the press 3 job.',
                              'at': time.time() - 30, 'first_at': time.time() - 30, 'tries': 1, 'source': 'a wait',
                              'title': TITLE, 'transcript': RC}]},
                waits={'w1': {'cse': OLD, 'transcript': RC, 'title': TITLE, 'stage': 'waiting',
                              'session_url': 'https://claude.ai/code/session_01SAMPLEoldLinkPress3job'}},
                limit_modes={OLD: {'cse': OLD, 'mode': 'hold', 'at': 50}},
                alerts={OLD: {'on': True}},
                builders={'cse_01SAMPLEbuilderRollCnt': {'lead': OLD, 'title': TITLE + ' · Roll count'}})
eh.keep()
s = eh.peek()
alone = s['keep']['alone']
check('keep(): the old link is archived, but the copy runs on a new link: it is not stopped', ended == [], ended)
check('keep(): keep.alone follows the copy to the new link, with the file it writes',
      list(alone) == [NEW] and alone[NEW]['transcript'] == TOP and alone[NEW]['title'] == TITLE, alone)
check('the log line', len([l for l in log_lines()[n:] if f'move   {OLD} "{TITLE}" came back on a new link {NEW}' in l]) == 1,
      log_lines()[n:])
check('no "archived in the Claude app; stopped it" line', not [l for l in log_lines()[n:] if 'archived in the Claude app' in l],
      log_lines()[n:])
x = s['sessions'].get(NEW) or {}
check('the session record moves: its settings, the new transcript, not the old link\'s own keys',
      OLD not in s['sessions'] and x.get('manual') is True and x.get('level') == 'high' and x.get('transcript') == TOP
      and 'url' not in x and 'app' not in x, s['sessions'])
check('the prompt the Kit typed in moves, with the new transcript',
      list(s.get('typed') or {}) == [NEW] and s['typed'][NEW][0]['transcript'] == TOP, s.get('typed'))
check('an open wait moves', s['waits']['w1']['cse'] == NEW and s['waits']['w1']['transcript'] == TOP
      and s['waits']['w1']['session_url'].endswith(NEW.split('_', 1)[1]), s['waits'])
check('its usage setting and alerts move', s['limit_modes'] == {NEW: {'cse': NEW, 'mode': 'hold', 'at': 50}}
      and s['alerts'] == {NEW: {'on': True}}, (s['limit_modes'], s['alerts']))
check('a builder of it has the new lead', s['builders']['cse_01SAMPLEbuilderRollCnt']['lead'] == NEW, s['builders'])
check('the move is recorded for the reply watch, the check-ins and bring_back()',
      (s.get('moved') or {}).get(OLD, {}).get('to') == NEW and eh.moved_to(OLD) == NEW, s.get('moved'))
check('its Routines follow, and the old entry is renamed "(old link)"',
      routines == [(OLD, NEW)] and renamed == [(OLD, TITLE + ' (old link)')], (routines, renamed))
items = json.load(open(eh.ARCHIVED))['items']
check('the old link leaves the Archived page', [i['cse'] for i in items] == ['cse_01SAMPLEotherArchived1'], items)
n = len(log_lines())
eh.adopt(OLD, NEW, TITLE, RC, 'again')
check('adopt() again for the same move: no second rename, Routine move or log line',
      routines == [(OLD, NEW)] and len(renamed) == 1 and not log_lines()[n:], (routines, renamed, log_lines()[n:]))
eh.keep()
check('the next check: the copy on its new link runs on, nothing stopped', ended == [] and list(eh.peek()['keep']['alone']) == [NEW],
      (ended, eh.peek()['keep']['alone']))

# a copy whose own link is archived is still stopped
CID2 = 'b2c3d4e5-0000-4000-8000-000000000002'
RC2, TOP2 = conversation(CID2)
L2 = 'cse_01SAMPLEdieCutterSvc01'
eh.point_at(RC2, L2, 7)
claude_links(TOP2, L2)  # Claude Code reattached the same link, and the person archived it again
up_now.add(CID2)
chats[:] = [{'id': L2, 'title': 'Die cutter service', 'status': 'archived'}]
n = start_state({L2: {'transcript': RC2, 'title': 'Die cutter service', 'at': time.time() - 300}})
eh.keep()
check('a copy whose own link is archived is stopped', ended == [L2] and L2 not in eh.peek()['keep']['alone'], ended)
check('with the usual line', len([l for l in log_lines()[n:] if f'keep   {L2} "Die cutter service" archived in the Claude app; stopped it' in l]) == 1,
      log_lines()[n:])

CID3 = 'c3d4e5f6-0000-4000-8000-000000000003'
RC3, TOP3 = conversation(CID3)
L3, L3NEW = 'cse_01SAMPLElaminatorQuote', 'cse_01SAMPLElaminatorQuot2'
eh.point_at(RC3, L3, 7)
claude_links(TOP3, L3NEW)  # a new link, archived too: the link the copy runs on now is archived
up_now.add(CID3)
chats[:] = [{'id': L3, 'title': 'Laminator quote', 'status': 'archived'}, {'id': L3NEW, 'title': 'Laminator quote', 'status': 'archived'}]
start_state({L3: {'transcript': RC3, 'title': 'Laminator quote', 'at': time.time() - 300}})
eh.keep()
check('a copy on a new link that is archived too is stopped, and not moved', ended == [L3] and routines == [], (ended, routines))

CID4 = 'd4e5f6a7-0000-4000-8000-000000000004'
RC4, TOP4 = conversation(CID4)
L4 = 'cse_01SAMPLEsupplierQuote1'
claude_links(TOP4, 'cse_01SAMPLEsupplierOldOne')
eh.point_at(RC4, L4, 7)  # the Kit pointed it again, and the copy has not connected since
up_now.add(CID4)
chats[:] = [{'id': L4, 'title': 'Supplier quote', 'status': 'archived'}]
start_state({L4: {'transcript': RC4, 'title': 'Supplier quote', 'at': time.time() - 300}})
eh.keep()
check('a copy that has not connected since the Kit pointed it: an older link in the file is not its link',
      ended == [L4] and routines == [], (ended, routines))

# a start in the last LINK_LOOK seconds: the new link is followed at once, while the old one is not archived
CID5 = 'e5f6a7b8-0000-4000-8000-000000000005'
RC5, TOP5 = conversation(CID5)
L5, L5NEW = 'cse_01SAMPLEwebCenteringJb', 'cse_01SAMPLEwebCenteringJ2'
eh.point_at(RC5, L5, 3)
claude_links(TOP5, L5NEW)
up_now.add(CID5)
chats[:] = [{'id': L5, 'title': 'Web centering', 'status': 'active'}, {'id': L5NEW, 'title': 'Web centering', 'status': 'active'}]
start_state({L5: {'transcript': RC5, 'title': 'Web centering', 'at': time.time() - 20}})
eh.keep()
check('just started on a new link: the chat follows it in the next check', list(eh.peek()['keep']['alone']) == [L5NEW]
      and ended == [], eh.peek()['keep']['alone'])

# --- claude-wait --unarchive: back on a new link -------------------------------------------------------------------
wm = load('wait', 'wm')
real_load = wm.load
builder_calls = []


class Builder:
    @staticmethod
    def unarchived(cse, by):
        builder_calls.append(cse)


wm.load = lambda name: eh if name == 'effort-hook' else Builder if name == 'builder' else real_load(name)
eh.app_list = lambda *a, **k: None
CID6 = 'f6a7b8c9-0000-4000-8000-000000000006'
RC6, TOP6 = conversation(CID6)
L6, L6NEW = 'cse_01SAMPLEinkjetHeadTest', 'cse_01SAMPLEinkjetHeadTes2'


def fake_bring_back(w, prompt=None):
    eh.point_at(w['transcript'], w['cse'], 0)
    claude_links(TOP6, L6NEW)  # Claude Code could not reattach the archived link, and made a new one
    with eh.state() as s:
        s.setdefault('keep', {}).setdefault('alone', {})[w['cse']] = {'transcript': eh.copy_file(w['transcript']),
                                                                       'title': w['title'], 'at': time.time()}
    return True


wm.bring_back = fake_bring_back
with open(LIST, 'w') as f:
    json.dump({'sessions': [{'id': L6, 'title': 'Inkjet head test', 'status': 'archived'},
                            {'id': L6NEW, 'title': 'Inkjet head test', 'status': 'active'}]}, f)
with open(eh.ARCHIVED, 'w') as f:
    json.dump({'at': 0, 'items': [{'cse': L6, 'title': 'Inkjet head test', 'transcript': RC6, 'folder': '/Users/sample/src',
                                   'url': 'https://claude.ai/code/c'}]}, f)
n = start_state({})
out = io.StringIO()
with contextlib.redirect_stdout(out):
    code = wm.unarchive(L6)
check('--unarchive: back on a new link is back (exit 0)', code == 0 and 'on a new link' in out.getvalue(), (code, out.getvalue()))
check('--unarchive: the log says it came back on a new link',
      len([l for l in log_lines()[n:] if f'wait   {L6} "Inkjet head test" brought back from the archive (window) on a new link {L6NEW}' in l]) == 1,
      log_lines()[n:])
check('--unarchive: the chat follows it (keep.alone, moved)', list(eh.peek()['keep']['alone']) == [L6NEW]
      and eh.moved_to(L6) == L6NEW, eh.peek())
check('--unarchive: no "was not back" line', not [l for l in log_lines()[n:] if 'was not back' in l], log_lines()[n:])

# --- the reply watch and the check-ins follow a move ---------------------------------------------------------------
wt = load('watch', 'wt')
W = {'sessions': {OLD: {'keys': [{'k': 'email', 'v': 'quotes@sample.com'}], 'told': ['m1'], 'pending': [{'id': 'm2'}]},
                  NEW: {'keys': [], 'told': ['m3'], 'pending': []}}}
wt.follow_moves(W, {'moved': {OLD: {'to': NEW, 'at': time.time()}}})
check('watch: the old link\'s entry joins the new one, with what it was told', list(W['sessions']) == [NEW]
      and W['sessions'][NEW]['told'] == ['m1', 'm3'] and W['sessions'][NEW]['pending'] == [{'id': 'm2'}]
      and W['sessions'][NEW]['keys'] == [{'k': 'email', 'v': 'quotes@sample.com'}], W)

# --- the namer -----------------------------------------------------------------------------------------------------
nh = load('name-hook', 'nh')
ME = 'cse_01SAMPLEaskerSession01'
st = {'sessions': {OLD: {'title': TITLE, 'transcript': TOP}, ME: {'title': ''}},
      'app_list': {'sessions': [{'id': 'cse_01SAMPLEorderPageWork12', 'title': 'Order Page'}]}, 'handles': [TITLE, 'Order Page']}
check('named_others(): a session_ id names that session', nh.named_others(ME, 'x', 'what is going on with session_01SAMPLEoldLinkPress3job', st) == {TITLE.lower()})
check('named_others(): a link names it', nh.named_others(ME, 'x', 'see https://claude.ai/code/cshk_01SAMPLEorderPageWork12x9Yz', st) == {'order page'})  # secret-scan: allow (a made-up sample link)
check('named_others(): its conversation id names it', nh.named_others(ME, 'x', 'kit-a1b2c3d4 stopped', st) == {TITLE.lower()})
check('named_others(): its own id does not', nh.named_others(OLD, 'x', 'cse_01SAMPLEoldLinkPress3job', st) == set())
check('named_others(): a prompt with no id names none', nh.named_others(ME, 'x', 'check the press 3 job plates', st) == set())
with open(eh.STATE, 'w') as f:
    json.dump(st, f)
asked, applied = [], []
nh.ask_model = lambda system, ask: asked.append(ask) or TITLE
nh.apply = lambda sid, name, work=None: applied.append(name)
convo = os.path.join(T, 'asker.jsonl')
open(convo, 'w').close()
n = len(log_lines())
nh.name_it({'prompt': 'Why did session_01SAMPLEoldLinkPress3job stop, and how do we fix it?', 'session_id': 'asker-1',
            'transcript_path': convo}, ME)
check('name_it(): the other session\'s title is not offered as a handle, and the ask says it is not this one\'s name',
      asked and f'existing handles: Order Page\n' in asked[0] and f'never its name: {TITLE.lower()}' in asked[0], asked)
check('name_it(): an answer that is the other session\'s title names nothing', applied == []
      and len([l for l in log_lines()[n:] if 'is the name of a session it names by id' in l]) == 1, (applied, log_lines()[n:]))
nh.ask_model = lambda system, ask: 'Claude Kit'
nh.name_it({'prompt': 'Why did session_01SAMPLEoldLinkPress3job stop, and how do we fix it?', 'session_id': 'asker-1',
            'transcript_path': convo}, ME)
check('name_it(): another name is set', applied == ['Claude Kit'], applied)
del applied[:]
nh.rename({'prompt': 'And what about session_01SAMPLEoldLinkPress3job now?', 'session_id': 'asker-1',
           'transcript_path': convo}, ME, TITLE)
check('rename(): a name this hook chose that is the title of a session it names by id gets a new name, not KEEP',
      applied == ['Claude Kit'], applied)

print('\n%d failed' % len(failed) if failed else '\nall passed')
sys.exit(1 if failed else 0)
