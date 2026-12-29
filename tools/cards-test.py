#!/usr/bin/python3
"""Tests for the one live question card (cards.py), on copies: a test Kit folder and log (STTARK_KIT_DIR,
STTARK_KIT_LOG), a test ~/.claude (STTARK_CLAUDE_DIR) and a stand-in session, class Sim. Sim keeps a made-up record and
made-up events, and does what Claude Code did in live tests with a message, a "no answer" reply, an Escape and typed
words, in a copy of the server, in one of the Kit's own, or in none. No session, screen or server is touched, no model
is called and nothing is sent. It checks:
- which card is open: only one without a result in a copy that waits on the person now;
- news closes the card in place, in both kinds of copy, and three messages at once give one new card;
- the hook before a card waits while the Kit gives news, and stops a card that would show before the news was read;
- news in the session's own queue (an agent or a background command that ended, a message) closes the card once;
- an answer always arrives, once: in both kinds of copy, as the card closes, to an old card, and when its copy ends;
- after each way a copy ends (a crash, a handover, a restart) the old card leaves the screens and one new card shows,
  but not for a question that the person answered with "Not now", nor in an archived session;
- the old cards from before are closed once, only in sessions that the server runs, never the live one;
- typed words arrive word for word, and the Kit never presses Enter on a card.
Run from the repo root: /usr/bin/python3 tools/cards-test.py"""
import importlib.util, json, os, re, shutil, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, 'Resources', 'hooks')
T = os.path.realpath(tempfile.mkdtemp(prefix='kit-cards-'))
KIT, LOG, CLAUDE = os.path.join(T, 'kit'), os.path.join(T, 'log'), os.path.join(T, 'claude')
for d in (KIT, os.path.join(CLAUDE, 'sessions')):
    os.makedirs(d)
os.environ.update(STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_CLAUDE_DIR=CLAUDE, STTARK_EFFORT_DRY='1', STTARK_NOTIFY_DRY='1')
spec = importlib.util.spec_from_file_location('effort_hook', os.path.join(HOOKS, 'effort-hook.py'))
e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)
c = e.cards()
ME = e.Me()
c.CLOSES, c.TAKES, c.READY, c.COMES, c.STARTED = 0.6, 0.6, 0, 1.5, 0
c.LATE = 0  # no wait between two reads of the events: each look reads them
c.SLOW = 0
fails = 0


def check(what, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what + ('' if ok else '  -- %s' % (detail,)))
    fails += not ok


def log_lines(tag='card'):
    try:
        return [l[20:] for l in open(LOG).read().splitlines() if l[20:].startswith(tag)]
    except OSError:
        return []


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t)) + '.%03dZ' % (t % 1 * 1000)


FILM = {'question': 'Which film?', 'header': 'Film', 'options': [{'label': 'PET'}, {'label': 'PP'}, {'label': 'Not now'}]}
CORE = {'question': 'Which core?', 'header': 'Core', 'options': [{'label': '3 inch'}, {'label': '1 inch'}]}
SIMS = {}
PIDS = iter(range(700001, 799999))


class Sim(object):
    """One stand-in session. `kind`: the copy that runs it ('server', 'kit', 'other' or ''). Its "model" reads what waits,
    says one line for each piece of news, and asks again what is open when its card closed with no answer."""
    def __init__(self, kind, n):
        self.cse, self.cid = 'cse_01Test%04d' % n, '%08d-0000-4000-8000-000000000000' % n
        self.tp = os.path.join(CLAUDE, self.cid + '.jsonl')
        open(self.tp, 'w').close()
        self.events, self.queue, self.typed, self.posts, self.keys = [], [], '', [], []
        self.kind, self.pid, self.waits, self.card, self.busy, self.n = kind, next(PIDS), '', None, False, 0
        self.status, self.hook, self.told, self.threads = 'active', True, [], []
        SIMS[self.cse] = self
        with e.state() as s:
            s.setdefault('sessions', {})[self.cse] = {'title': 'Label job %d' % n, 'transcript': self.tp}
            s.setdefault('keep', {})['envs'] = ['env_mac']
        self.write_pid()

    def write_pid(self):
        p = os.path.join(CLAUDE, 'sessions', '%d.json' % self.pid)
        if self.kind:
            json.dump({'pid': self.pid, 'waitingFor': self.waits, 'status': 'waiting' if self.waits else 'idle',
                       'bridgeSessionId': 'session_' + self.cse[4:]}, open(p, 'w'))
        elif os.path.exists(p):
            os.remove(p)

    def line(self, typ, content, **more):
        with open(self.tp, 'a') as f:
            f.write(json.dumps(dict({'type': typ, 'timestamp': iso(time.time()), 'message': {'content': content}}, **more)) + '\n')

    def event(self, source, payload):
        self.events.insert(0, {'created_at': iso(time.time()), 'source': source, 'payload': payload})

    def ask(self, *questions):
        """The session calls AskUserQuestion: the hook runs first, as in Claude Code."""
        self.n += 1
        tool, rid = 'toolu_%s_%d' % (self.cid[:8], self.n), 'req_%s_%d' % (self.cid[:8], self.n)
        inp = {'questions': list(questions)}
        self.line('assistant', [{'type': 'tool_use', 'id': tool, 'name': 'AskUserQuestion', 'input': inp}])
        no = c.before(e, {'transcript_path': self.tp, 'tool_use_id': tool}) if self.hook else None
        if no:
            self.line('user', [{'type': 'tool_result', 'tool_use_id': tool, 'is_error': True, 'content': no}])
            return self.read(questions)
        self.card, self.waits = {'tool': tool, 'rid': rid, 'questions': questions}, 'input needed'
        self.event('worker', {'type': 'control_request', 'request_id': rid, 'request': {
            'subtype': 'can_use_tool', 'tool_name': 'AskUserQuestion', 'tool_use_id': tool, 'input': inp}})
        self.write_pid()

    def read(self, still=()):
        """A step of the turn: everything that waits goes in, then what is still open is asked."""
        got, self.queue = self.queue, []
        for text in got:
            self.line('attachment', None, attachment={'type': 'queued_command', 'prompt': text})
        if got:
            self.line('assistant', [{'type': 'text', 'text': 'News: %d' % len(got)}])
        if still:
            self.later(lambda: self.ask(*still))

    def later(self, work):
        """The session goes on in its own process: what it does next does not wait for the Kit."""
        t = threading.Thread(target=work)
        self.threads.append(t)
        t.start()

    def settle(self):
        while self.threads:
            self.threads.pop(0).join()
        return self

    def close(self, result, error=True, answers=None):
        """The card gets a result, in the record and on the screens."""
        card, self.card, self.waits = self.card, None, ''
        self.line('user', [{'type': 'tool_result', 'tool_use_id': card['tool'], 'is_error': error, 'content': result}],
                  **({'toolUseResult': {'answers': answers}} if answers else {}))
        self.event('worker', {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': card['tool']}]}})
        self.write_pid()
        return card

    def end_turn(self):
        self.line('assistant', [{'type': 'text', 'text': 'Done.'}], stop='')
        with open(self.tp, 'a') as f:
            f.write(json.dumps({'type': 'system', 'subtype': 'turn_duration', 'timestamp': iso(time.time())}) + '\n')

    def answer(self, rid, answers):
        """The person's answer, from the Claude app."""
        payload = {'type': 'control_response', 'response': {'request_id': rid, 'response': {
            'behavior': 'allow', 'updatedInput': {'answers': answers}}}}
        self.event('client', payload)
        self.gets(payload)

    def gets(self, p):
        """A copy that runs gets one event."""
        if not self.kind:
            return
        if p['type'] == 'user':
            self.queue.append(p['message']['content'])
        elif p['type'] == 'control_response' and self.card and p['response']['request_id'] == self.card['rid']:
            r = p['response']['response']
            if r['behavior'] == 'allow':
                self.close('The answers: ...', False, r['updatedInput']['answers'])
            else:
                self.read(self.close(r['message'])['questions'])

    def post(self, payloads):
        self.posts.append(payloads)
        for p in payloads:
            self.event('client', p)
        if self.kind == 'kit':
            raise AssertionError('a post to a session in the Kit\'s own copy starts the server\'s copy')
        if not self.kind and any(p['type'] == 'user' for p in payloads):
            self.start('server')
        for p in payloads:
            self.gets(p)
        if self.queue and not self.card:
            self.read()
        return 200, {}

    def stuff(self, text):
        self.keys.append(text)
        if text == '\x1b':
            if self.card:
                qs = self.close('The user doesn\'t want to proceed with this tool use.')['questions']
                if self.queue:  # Claude Code starts a turn with it at once
                    self.told += c.take_why(ME, self.cse)
                    self.line('user', self.queue.pop(0))
                    self.dequeued()
                    self.read(qs)
        elif text == '\r':
            words = re.sub('\x1b\\[20[01]~', '', self.typed)
            self.typed = ''
            if self.card:
                raise AssertionError('Enter went to a question card')
            if self.busy:
                self.queue.append(words)
                self.queued(words)
            else:
                self.line('user', words)
        else:
            self.typed += text
        return True

    def queued(self, text):
        with open(self.tp, 'a') as f:
            f.write(json.dumps({'type': 'queue-operation', 'operation': 'enqueue', 'timestamp': iso(time.time()), 'content': text}) + '\n')

    def dequeued(self):
        with open(self.tp, 'a') as f:
            f.write(json.dumps({'type': 'queue-operation', 'operation': 'dequeue', 'timestamp': iso(time.time())}) + '\n')

    def start(self, kind):
        """A new copy. The server's shows a card again that its last copy showed; else the record says it was cut."""
        was, self.kind, self.pid = self.kind, kind, next(PIDS)
        if self.card:
            self.close(c.RESUMED + ' before this call\'s result was recorded]')
            self.events.pop(0)  # the pages do not hear of it
        self.write_pid()

    def crash(self):
        self.kind_was = self.kind
        self.kind, waits = '', self.waits
        self.write_pid()
        self.waits = ''
        return waits

    def open_on_pages(self):
        return [r for r in c.requests(self.events) if not r['over']]

    def texts(self):
        return [t for t in re.findall(r'"(?:prompt|content)": "(\[Sttark Claude Kit\][^"]*)', open(self.tp).read())]

    def look(self, alone=None, **chat):
        chat = dict({'id': self.cse, 'status': self.status, 'environment_id': 'env_mac', 'last_event_at': str(len(self.events))}, **chat)
        c.look(ME, [chat], {self.cse: {'transcript': self.tp}} if alone is None and self.kind == 'kit' else alone or {})
        self.settle()


class Api(object):
    @staticmethod
    def events(cse, n=50, timeout=20):
        return SIMS[cse].events[:n]

    @staticmethod
    def post(cse, payloads):
        return SIMS[cse].post(payloads)

    @staticmethod
    def say(cse, text, after=()):
        code, d = SIMS[cse].post([{'type': 'user', 'message': {'role': 'user', 'content': text}}] + list(after))
        return code, 'mid', d


def by_screen(sid):
    return next(s for s in SIMS.values() if sid == '1.kit-' + s.cid[:8])


e.sse = lambda: Api
e.ps_rows = lambda: []
e.copies = lambda cse, cid='', rows=None: {SIMS[cse].pid: SIMS[cse].kind} if SIMS[cse].kind else {}
e.started = lambda pids: {p: time.time() - 900 for p in pids}
e.screen_ids = lambda name: ['1.' + name] if any(name == 'kit-' + s.cid[:8] and s.kind == 'kit' for s in SIMS.values()) else []
e.stood_down = lambda name: False
c.stuff = lambda sid, text: by_screen(sid).stuff(text)
c.runs = lambda pid: any(s.pid == pid and s.kind for s in SIMS.values())
num = iter(range(1, 999))
W = {'title': 'Label job', 'source': 'a message', 'session_url': '', 'cwd': ''}


def sim(kind, *questions):
    s = Sim(kind, next(num))
    s.line('user', 'Set up the press job.')
    if questions:
        s.ask(*questions)
    return s


def put(s, text):
    got = c.put_in(ME, s.cse, s.tp, text, dict(W))
    s.settle()
    return got


def news(n):
    return '[Sttark Claude Kit] A message from the session "Label press job", not from the person.\n\nPiece %d of the news.' % n


# --- which card is open ---------------------------------------------------------------------------------------------

s = sim('server', FILM)
check('a card in a copy that waits on the person is open', (c.open_card(ME, s.cse, s.tp) or {}).get('tool') == s.card['tool'])
s.waits = ''
s.write_pid()
check('a finished turn is not a card, also when the server calls the session "blocked"', c.open_card(ME, s.cse, s.tp) is None)
s = sim('kit', FILM)
s.crash()
check('a card of a copy that ended is not open', c.open_card(ME, s.cse, s.tp) is None)

# --- news closes the card in place ----------------------------------------------------------------------------------

s = sim('server', FILM, CORE)
first = s.card['rid']
got = put(s, news(1))
check('the server\'s copy: one request, the news first and then the reply that closes only the card',
      len(s.posts) == 1 and [p['type'] for p in s.posts[0]] == ['user', 'control_response'] and got['how'] == 'posted' and got['card']
      and s.posts[0][1]['response']['response'] == {'behavior': 'deny', 'message': c.NOTE, 'toolUseID': got and c.requests(s.events)[0]['tool']},
      s.posts)
check('the same copy goes on, the old card is gone from the pages, and one new card shows',
      s.kind == 'server' and [r['rid'] for r in s.open_on_pages()] == [s.card['rid']] != [first], s.open_on_pages())
check('the card that closed is kept, for an answer that still comes', [x['rid'] for x in c.memory(ME, s.cse)['closed']] == [first])
s = sim('server')
put(s, news(1))
check('with no card, the news goes in as a message, and nothing closes', [p['type'] for p in s.posts[0]] == ['user'])

for kind in ('server', 'kit'):
    s = sim(kind, FILM)
    s.busy = True  # a turn runs all the time: the news joins it
    done = []
    ts = [threading.Thread(target=lambda n=n: done.append(c.put_in(ME, s.cse, s.tp, news(n), dict(W)))) for n in (1, 2, 3)]
    if kind == 'kit':
        real, asks = s.stuff, []

        def stuff(text, s=s, real=real):  # the session goes on by itself after the Escape, and asks at its next step
            real(text)
            if text == '\r' and not asks:
                asks.append(threading.Timer(0.3, lambda: s.read([FILM])))
                asks[0].start()
            return True
        s.stuff = stuff
    [t.start() for t in ts]
    [t.join() for t in ts]
    if kind == 'kit':
        asks[0].join()
    s.settle()
    texts = open(s.tp).read()
    check('three messages at once with a card open (%s): each arrives once, and one new card shows' % kind,
          len(done) == 3 and all(texts.count('"prompt": "' + json.dumps(news(n))[1:40]) >= 1 for n in (1, 2, 3))
          and len(s.open_on_pages()) == 1 and s.card and s.open_on_pages()[0]['rid'] == s.card['rid'],
          (len(done), len(s.open_on_pages())))
    if kind == 'kit':
        check('the hook kept the cards in between from showing', len(c.requests(s.events)) == 2, len(c.requests(s.events)))

s = sim('kit', FILM)
first = s.card['rid']
got = put(s, news(1))
check('the Kit\'s own copy: Escape, then the words, then Enter, and no request through the API', got == {'how': 'typed', 'card': True}
      and s.keys[0] == '\x1b' and s.keys[-1] == '\r' and not s.posts, (got, s.keys[:1]))
check('the prompt says that the person did not close the card, and it is kept until the session answers it',
      c.NOTE_TYPED in open(s.tp).read().replace('\\"', '"') and [r['source'] for r in e.typed_list(s.cse)] == ['a message'], e.typed_list(s.cse))
s = sim('kit', FILM)
real = s.stuff
s.stuff = lambda text: (s.answer(s.card['rid'], {'Which film?': 'PET'}) if text == '\x1b' and s.card else None, real(text))[1]
put(s, news(1))
check('an answer at the moment of the Escape: the prompt says that the answer is in the result', c.JUST_ANSWERED in open(s.tp).read()
      and c.NOTE_TYPED not in open(s.tp).read() and not (c.memory(ME, s.cse).get('closed')))
s = sim('kit')
s.hook = False
real = s.stuff


def opens(text):  # a card of a session that has no hook yet opens under the words
    if '\x1b[200~' in text and not s.card:
        s.ask(FILM)
    return real(text)


s.stuff = opens
put(s, news(1))
check('a card that opens while the Kit types never gets the Enter', s.card and '\r' not in s.keys and
      any('did not press Enter' in l for l in log_lines()))
check('a copy that is not there takes nothing', put(sim(''), news(1)) is None)

# --- the hook before a card -----------------------------------------------------------------------------------------

s = sim('kit')
s.busy = True
put(s, news(1))
d = {'transcript_path': s.tp, 'tool_use_id': 'toolu_x'}
said = [c.before(e, d) for _ in range(3)]
check('a card does not show before news that the session did not read yet, and at most twice', said == [c.BEFORE, c.BEFORE, None], said)
s = sim('kit')
s.busy = True
put(s, news(1))
s.read()
check('when the session read the news, its card shows', c.before(e, {'transcript_path': s.tp, 'tool_use_id': 't'}) is None)
s = sim('kit')
order = []
with c.hold(e, s.cid):
    t = threading.Thread(target=lambda: (c.before(e, {'transcript_path': s.tp, 'tool_use_id': 't'}), order.append('card')))
    t.start()
    time.sleep(0.3)
    order.append('typed')
t.join()
check('a card waits while the Kit types', order == ['typed', 'card'], order)
s = sim('server')
t = threading.Timer(0.5, lambda: s.ask(FILM))
with c.hold(e, s.cid) as m:
    m['asks'] = {'at': time.time(), 'tool': 'toolu_soon'}
s.hook = False
t.start()
got = put(s, news(1))
check('news waits for a card that is about to show, and closes it', got['card'] is True, got)
check('the card of an agent is not checked', c.before(e, {'transcript_path': s.tp, 'agent_id': 'a1'}) is None)

# --- news in the session's own queue --------------------------------------------------------------------------------

s = sim('server', FILM)
s.event('worker', {'type': 'system', 'subtype': 'task_started', 'task_id': 'b1', 'is_backgrounded': True})
time.sleep(1.1)  # the server's times have whole seconds
s.look()
check('a card with nothing behind it stays', len(c.requests(s.events)) == 1 and not s.posts)
s.event('worker', {'type': 'system', 'subtype': 'task_notification', 'task_id': 'b1'})
s.queue.append('<task-notification> b1')
s.look()
n = len(c.requests(s.events))
time.sleep(1.1)
s.look()
s.look()
check('a background command that ends closes the card once, and one new card shows', n == 2 == len(c.requests(s.events))
      and len(s.open_on_pages()) == 1, (n, len(c.requests(s.events))))
s = sim('kit', FILM)
s.queue.append('<task-notification> b2')
s.queued('<task-notification> b2')
s.look()
check('in the Kit\'s own copy too: the queued news starts the turn, and hears that the Kit closed the card, with no words typed',
      s.told == [c.BEHIND] and '\r' not in s.keys and len(s.open_on_pages()) == 1 and len(c.requests(s.events)) == 2, (s.told, s.keys))
s.look()
check('the new card stays', len(c.requests(s.events)) == 2)

# --- answers --------------------------------------------------------------------------------------------------------

for kind in ('server', 'kit'):
    s = sim(kind, FILM)
    s.look()
    s.answer(s.card['rid'], {'Which film?': 'PET'})
    s.end_turn()
    n = len(s.posts) + len(s.keys)
    s.look()
    s.look()
    check('an answer to the live card (%s) arrives in the copy, and the Kit adds nothing' % kind,
          c.newest(ME, s.tp)['answers'] == {'Which film?': 'PET'} and len(s.posts) + len(s.keys) == n and not c.memory(ME, s.cse).get('open'))
    s = sim(kind, FILM)
    old = s.card['rid']
    s.look()
    put(s, news(1))
    if s.card:
        s.close('closed for the test')
    s.answer(old, {'Which film?': 'PP'})
    s.look()
    s.look()
    s.look()
    text = open(s.tp).read()
    check('an answer to the old card (%s) goes to the session once, as the person\'s own' % kind,
          text.count('“Which film?” Answer: PP'.encode('ascii', 'backslashreplace').decode()) + text.count('“Which film?” Answer: PP') == 1
          and 'do not ask these questions again' in text, text[-600:])

# --- each way that a copy ends --------------------------------------------------------------------------------------

s = sim('kit', FILM)
old = s.card['rid']
s.look()
s.crash()
s.look(alone={s.cse: {'transcript': s.tp}})
check('a crash of the Kit\'s own copy: the server goes on with the session, the old card leaves the pages and the session asks again',
      s.kind == 'server' and all(r['rid'] != old for r in s.open_on_pages()) and any('Which film?' in t for t in
      [p['message']['content'] for ps in s.posts for p in ps if p['type'] == 'user']), s.posts)
n = len(s.posts)
s.look()
s.look()
check('it asks once', len(s.posts) == n and any(l.startswith('card   again') for l in log_lines()), s.posts[n:])
s = sim('kit', FILM)
s.look()
s.crash()
s.look(alone={s.cse: {'transcript': s.tp, 'own': True}})
s.look(alone={}, environment_id='env_other')
check('a session that the server can\'t run waits for the Kit\'s next copy', not s.posts and c.memory(ME, s.cse).get('open'))
s.start('kit')
s.look()
check('and then asks again there, with nothing sent through the API', not s.posts and c.MARK + ' The copy of this session' in open(s.tp).read())
s = sim('kit', FILM)
c.copy_ends(ME, s.cse, s.tp, time.time() + 5)  # keep(), as the server took the session over
s.start('server')
s.look()
check('a handover: the session asks again in the server\'s copy', len([p for ps in s.posts for p in ps if p['type'] == 'user']) == 1
      and not s.open_on_pages(), s.open_on_pages())
s = sim('server', FILM)
s.look()
card = s.card
s.crash()
s.look()
check('a server copy that ended: the Kit sends nothing while none runs', not s.posts)
s.kind, s.pid, s.waits, s.card = 'server', next(PIDS), 'input needed', card  # the server's next copy shows the same card
s.write_pid()
s.look()
s.look()
check('its next copy shows the same card itself: nothing is asked twice', not s.posts and len(c.requests(s.events)) == 1)
s = sim('kit', FILM)
s.look()
s.crash()
s.event('client', {'type': 'control_response', 'response': {
    'request_id': s.card['rid'], 'response': {'behavior': 'allow', 'updatedInput': {'answers': {'Which film?': 'PET'}}}}})
s.look(alone={s.cse: {'transcript': s.tp}})
said = [p['message']['content'] for ps in s.posts for p in ps if p['type'] == 'user']
check('an answer as the copy ended goes to the session, and the question is not asked again', len(said) == 1 and 'Answer: PET' in said[0]
      and 'Ask what is still open again' not in said[0], said)
s = sim('kit', FILM)
s.answer(s.card['rid'], {'Which film?': 'PET'})
c.copy_ends(ME, s.cse, s.tp, time.time() + 5)
s.start('server')
s.look()
s.look()
said = [p['message']['content'] for ps in s.posts for p in ps if p['type'] == 'user']
check('an answer whose turn was cut by a handover goes in again, once', len(said) == 1 and 'Answer: PET' in said[0], said)
s = sim('kit', FILM)
s.look()
s.answer(s.card['rid'], {'Which film?': 'Not now'})
s.end_turn()
c.copy_ends(ME, s.cse, s.tp, time.time() + 5)
s.start('server')
s.look()
s.look()
check('"Not now" does not come back when the copy ends', not s.posts and not c.memory(ME, s.cse).get('open'), s.posts)
s = sim('kit', FILM)
s.look()
s.crash()
s.status = 'archived'
s.look(alone={})
check('an archived session is left alone, and its card is forgotten', not s.posts and not c.memory(ME, s.cse))

# --- the old cards from before --------------------------------------------------------------------------------------

SIMS.clear()
for f in os.listdir(os.path.join(CLAUDE, 'sessions')):
    os.remove(os.path.join(CLAUDE, 'sessions', f))
a, b, k = sim('server', FILM), sim('server'), sim('kit')
for x in (a, b, k):
    x.events += [{'created_at': iso(time.time() - 7200 - i), 'source': 'worker', 'payload': {
        'type': 'control_request', 'request_id': 'old_%s_%d' % (x.cid[:8], i), 'request': {
            'subtype': 'can_use_tool', 'tool_name': 'AskUserQuestion', 'tool_use_id': 'old_%d' % i, 'input': {'questions': [CORE]}}}} for i in (1, 2)]
with e.state() as st:
    st.pop('cards_cleaned', None)
chats = [{'id': x.cse, 'status': 'active', 'environment_id': 'env_mac', 'last_event_at': '1'} for x in (a, b, k)]
c.look(ME, chats, {})
n = [len(x.posts) for x in (a, b, k)]
check('the old cards close once: only in sessions that the server runs, and never the live card', n == [1, 1, 0]
      and [r['rid'] for r in a.open_on_pages()] == [a.card['rid']] and not b.open_on_pages() and len(k.open_on_pages()) == 2, n)
c.look(ME, chats, {})
check('no turn starts, and the next check sends nothing', [len(x.posts) for x in (a, b, k)] == n
      and all(p['type'] == 'control_response' for x in (a, b) for ps in x.posts for p in ps)
      and sum(l.startswith('card   clean') for l in log_lines()) == 1)
b.answer('old_%s_1' % b.cid[:8], {'Which core?': '1 inch'})
c.look(ME, [dict(x, last_event_at='2') for x in chats], {})
check('an answer to such a card still arrives', 'Answer: 1 inch' in json.dumps(b.posts, ensure_ascii=False), b.posts[1:])

# --- the prompts that led to a card ---------------------------------------------------------------------------------

s = sim('kit')
now = time.time()
e.typed_in(dict(W), s.cse, s.tp, 'Quote the 40 rolls.', now, '', '', [])
s.line('user', 'Quote the 40 rolls.')
rec = e.typed_list(s.cse)[0]
check('a prompt that the session works on waits for its answer', e.typed_state(s.tp, rec)[0] == 'waiting')
s.ask(FILM)
check('one whose turn asked the person on a card is done, so it never goes in again', e.typed_state(s.tp, rec)[0] == 'card')

# --- typing ---------------------------------------------------------------------------------------------------------

text = 'Quote for the “A-12” die → 40 rolls\n\n' + 'word ' * 300 + '\n\n\tif x:\n' + '标签' * 500 + '\r\nend \x1b[31m ok'
parts = c.keys(text)
back = re.sub('\x1b\\[20[01]~', '', ''.join(parts))
want = text.replace('\r\n', '\n').replace('\x1b', '')
check('typed words arrive word for word, with their empty lines', back == want, (len(back), len(want)))
check('no call has more bytes than screen takes, and no piece is long enough to count as pasted',
      max(len(p.encode()) for p in parts) <= c.WRITE and max(len(p) for p in re.findall('\x1b\\[200~(.*?)\x1b\\[201~', ''.join(parts), re.S)) <= c.PIECE)

shutil.rmtree(T, ignore_errors=True)
print('all passed' if not fails else '%d FAILED' % fails)
sys.exit(1 if fails else 0)
