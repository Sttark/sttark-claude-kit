#!/usr/bin/python3
"""Tests for the one live question card (cards.py), with a stand-in session on copies (cards_sim.py). A card is at once
old enough for news to close it here; cards-stay-test.py has the first 10 minutes. It checks:
- which card is open: only one without a result in a copy that waits on the person now;
- news closes an older card in place, in both kinds of copy, and three messages at once give one new card;
- the hook before a card waits while the Kit gives news, and stops a card that would show before the news was read;
- news in the session's own queue (an agent or a background command that ended, a message) closes the card once;
- an answer always arrives, once, also when the copy has it but its record does not: in both kinds of copy, as the card closes, to an old card, and when its copy ends;
- after each way a copy ends (a crash, a handover, a restart) the old card leaves the screens and one new card shows,
  but not for a question that the person answered with "Not now", nor in an archived session;
- the old cards from before are closed once, only in sessions that the server runs, never the live one;
- typed words arrive word for word, and the Kit never presses Enter on a card.
Run from the repo root: /usr/bin/python3 tools/cards-test.py"""
import json, os, re, threading, time
from cards_sim import *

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
check('the Kit\'s own copy: Escape, then the words, then Enter, and no request through the API', got == {'how': 'typed', 'card': True, 'until': 0}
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

# --- an answer goes to the session one time -------------------------------------------------------------------------

for kind in ('server', 'kit'):
    s = sim(kind, FILM)
    s.look()
    card, n = s.card, len(s.posts) + len(s.keys)
    s.card, s.waits = None, ''  # the copy has the answer and works on it (a hook runs), and its record has no result yet
    s.event('client', {'type': 'control_response', 'response': {
        'request_id': card['rid'], 'response': {'behavior': 'allow', 'updatedInput': {'answers': {'Which film?': 'PET'}}}}})
    s.write_pid()
    s.look()
    early = len(s.posts) + len(s.keys) - n
    s.line('user', [{'type': 'tool_result', 'tool_use_id': card['tool'], 'content': 'The answers: ...'}],
           toolUseResult={'answers': {'Which film?': 'PET'}})
    s.look()
    check('an answer that the copy did not write in its record yet (%s): the Kit does not give it again' % kind,
          not early and len(s.posts) + len(s.keys) == n and not c.memory(ME, s.cse).get('open'), (early, s.posts))
s = sim('server', FILM)
s.look()
card = s.card
s.pid, s.card, s.waits = next(PIDS), None, ''  # its next copy showed the card, and got the answer before the Kit looked
s.write_pid()
real = c.request_of


def answered_now(e_, cse, tool):  # the result comes in while the Kit reads the session's events
    s.answer(card['rid'], {'Which film?': 'PET'})
    s.line('user', [{'type': 'tool_result', 'tool_use_id': card['tool'], 'content': 'The answers: ...'}],
           toolUseResult={'answers': {'Which film?': 'PET'}})
    return real(e_, cse, tool)


c.request_of = answered_now
s.look()
c.request_of = real
check('nor when the result comes in while the Kit looks', not s.posts and not c.memory(ME, s.cse).get('open'), s.posts)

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

finish()
