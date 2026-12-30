"""The stand-in session for the tests of the one live question card (cards.py): cards-test.py and cards-stay-test.py.
All on copies: a test Kit folder and log (STTARK_KIT_DIR, STTARK_KIT_LOG) and a test ~/.claude (STTARK_CLAUDE_DIR).
Class Sim keeps a made-up record and made-up events, and does what Claude Code did in live tests with a message, a "no
answer" reply, an Escape and typed words, in a copy of the server, in one of the Kit's own, or in none. No session, screen
or server is touched, no model is called and nothing is sent."""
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
c.GRACE = 0  # a card is at once old enough for news to close it, but in the part about GRACE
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


def finish():
    shutil.rmtree(T, ignore_errors=True)
    print('all passed' if not fails else '%d FAILED' % fails)
    sys.exit(1 if fails else 0)
