#!/usr/bin/python3
"""Tests that a question card stays for its first GRACE seconds when news comes in (cards.py), with a stand-in session on
copies (cards_sim.py). It checks:
- news in that time leaves the card open, in each kind of copy, and the caller and one log line say until when;
- the session reads that news after the answer, in order and once, also when it asks something else at once;
- with no answer the card closes once when the time ends, for all of the news, also when the news is no longer among the
  newest events; news after that time closes it at once, and so does a prompt that the person sent;
- claude-send, claude-builder --status and a wait say or keep that the news waits, and send it no other way;
- the news goes in, and the card is asked again, when the copy ends meanwhile; it follows the chat to a new link, and the
  person hears of it when the session was archived.
Run from the repo root: /usr/bin/python3 tools/cards-stay-test.py"""
import contextlib, importlib.util, io, json, os, time
from cards_sim import *

# --- a card stays for its first GRACE seconds -----------------------------------------------------------------------


def read_in(s, *words):
    """Where the session's record has each piece of news, as a prompt or one that joined a turn: -1 when it has not."""
    text = '\n'.join(l for l in open(s.tp).read().split('\n') if '"queue-operation"' not in l)
    return [text.find(json.dumps(w)[1:-1]) for w in words]


def cards_of(s):
    return len(c.requests(s.events))


def waits_lines(s):
    return [l for l in log_lines('card   waits') if s.cse in l]


for kind in ('server', 'kit'):
    c.GRACE = 60
    s = sim(kind, FILM)
    s.look()
    got = put(s, news(1))
    s.look()
    s.look()
    check('news inside the time (%s): the card stays, nothing is typed, and the caller hears until when' % kind,
          s.card and cards_of(s) == 1 and not s.keys and got['how'] == {'server': 'posted', 'kit': 'held'}[kind] and not got['card']
          and abs(got['until'] - time.time() - 60) < 5 and [len(p) for p in s.posts] == [1] * (kind == 'server') and read_in(s, news(1)) == [-1], got)
    put(s, news(2))
    check('one log line for the card (%s)' % kind, len(waits_lines(s)) == 1 and '(a message)' in waits_lines(s)[0]
          and 'at %s at the latest' % e.hm(got['until']) in waits_lines(s)[0], waits_lines(s))
    s.answer(s.card['rid'], {'Which film?': 'PET'})
    s.look()
    if kind == 'server':
        s.read()  # the step after the answer
    at = read_in(s, news(1), news(2))
    n = len(s.posts) + len(s.keys)
    s.look()
    check('after the answer the session reads both, in order, and once (%s)' % kind, 0 < at[0] < at[1] and not c.memory(ME, s.cse).get('waits')
          and '\x1b' not in s.keys and c.newest(ME, s.tp)['answers'] and len(s.posts) + len(s.keys) == n, (at, s.keys))

    s = sim(kind, FILM)
    s.look()
    put(s, news(1))
    put(s, news(2))
    s.answer(s.card['rid'], {'Which film?': 'PET'})
    s.busy = True
    s.later(lambda: s.ask(CORE))  # at once, before the Kit looks again
    s.settle()
    at = read_in(s, news(1), news(2))
    check('a session that asks something else at once reads the news first, then shows its card (%s)' % kind,
          0 < at[0] < at[1] and s.card and s.card['questions'][0] == CORE and cards_of(s) == 2, (at, cards_of(s)))

    c.GRACE = 1.5
    s = sim(kind, FILM)
    first = s.card['rid']
    s.look()
    put(s, news(1))
    put(s, news(2))
    s.look()
    early = s.card and s.card['rid'] == first
    c.EVENTS, real = 1, c.EVENTS  # so many events since then that the message is not in the newest ones
    c.request_of = lambda e_, cse, tool, f=c.request_of: (setattr(c, 'EVENTS', real), f(e_, cse, tool))[1]
    time.sleep(1.6)
    s.look()
    c.EVENTS = real
    at = read_in(s, news(1), news(2))
    closed = [l for l in log_lines('card   closed') if s.cse in l]
    check('with no answer the card closes when the time ends, once for both, in order (%s)' % kind, early and 0 < at[0] < at[1]
          and len(closed) == 1 and (s.keys.count('\x1b') == 1 if kind == 'kit' else len(s.posts) == 3), (early, at, closed, len(s.posts)))
    if kind == 'server':
        check('and one new card shows, which stays', cards_of(s) == 2 and s.card and s.card['rid'] != first)
        s.look()
        check('news of the old card never closes the new one', cards_of(s) == 2)
    s = sim(kind, FILM)
    time.sleep(1.6)
    got = put(s, news(1))
    check('news after the time closes the card at once (%s)' % kind, got['card'] and not got['until'] and not waits_lines(s), got)

    c.GRACE = 60
    s = sim(kind, FILM)
    s.look()
    got = c.put_in(ME, s.cse, s.tp, news(1), dict(W, person=True))
    check('a prompt that the person sent closes the card at once (%s)' % kind, got['card'], got)

c.GRACE = 60
s = sim('server', FILM)
s.event('worker', {'type': 'system', 'subtype': 'task_started', 'task_id': 'b1', 'is_backgrounded': True})
time.sleep(1.1)
s.event('worker', {'type': 'system', 'subtype': 'task_notification', 'task_id': 'b1'})
s.queue.append('<task-notification> b1')
s.look()
s.look()
check('an agent or a command that ends does not close it either, and is logged once', cards_of(s) == 1 and s.card and len(waits_lines(s)) == 1)
c.GRACE = 0
s.look()
check('it closes the card when the time ends', cards_of(s) == 2 and s.card)

c.GRACE = 60
s = sim('other', FILM)
s.look()
got = c.put_in(ME, s.cse, s.tp, news(1), dict(W), others=True)
s.look()
check('a card in the Claude app or a terminal stays too', got['how'] == 'posted' and got['until'] and cards_of(s) == 1 and s.card, got)
c.GRACE = 0
s.look()
check('and closes when the time ends', cards_of(s) == 2 and read_in(s, news(1))[0] > 0)

c.GRACE = 60
s = sim('kit', FILM)
s.look()
put(s, news(1))
put(s, news(2))
s.crash()
s.look(alone={s.cse: {'transcript': s.tp}})
said = [p['message']['content'] for ps in s.posts for p in ps if p['type'] == 'user']
check('the Kit\'s own copy ends while news waits: the news goes in first, in order, then the card is asked again',
      said[:2] == [news(1), news(2)] and len(said) == 3 and 'Which film?' in said[2] and not c.memory(ME, s.cse).get('waits'), said)
s = sim('kit', FILM)
s.look()
put(s, news(1))
s.crash()
s.look(alone={s.cse: {'transcript': s.tp, 'own': True}}, environment_id='env_other')
kept = len(c.kept(ME, s.cse))
s.start('kit')
s.look()
at = read_in(s, news(1), 'The copy of this session')
check('or it waits on disk for the Kit\'s next copy', kept == 1 and 0 < at[0] < at[1] and not s.posts, (kept, at))
s = sim('server', FILM)
s.look()
put(s, news(1))
card = s.card
s.crash()
s.look()
s.kind, s.pid, s.waits, s.card = 'server', next(PIDS), 'input needed', card
s.write_pid()
s.look()
stays = s.card and cards_of(s) == 1
c.GRACE = 0
s.look()
check('the server\'s copy ends while news waits: its next copy shows the card, which closes for the news when the time ends',
      stays and cards_of(s) == 2 and read_in(s, news(1))[0] > 0)

c.GRACE = 60
s = sim('kit', FILM)
s.look()
put(s, news(1))
e.typed_in(dict(W), s.cse, s.tp, 'Quote the 40 rolls.', time.time(), '', '', [])
lost = [r['id'] for r in e.typed_list(s.cse)]
got = c.put_in(ME, s.cse, s.tp, 'Quote the 40 rolls.', dict(W, again=lost))
check('a prompt that `typed` keeps already is not kept twice', got['how'] == 'busy' and len(c.kept(ME, s.cse)) == 1, got)
s.status = 'archived'
s.look()
check('archived, and keep() is not sure of it yet: the news stays', len(c.kept(ME, s.cse)) == 1)
s.look(alone={'x': 1})
rs = [r for r in e.typed_list(s.cse) if r['id'] not in lost]
check('an archived session: the person hears of the news that did not go in', not c.memory(ME, s.cse) and not s.keys
      and [(open(r['file']).read(), r['lost']['why']) for r in rs] == [(news(1), 'archived')], rs)
s = sim('kit', FILM)
s.look()
put(s, news(1))
with e.state() as st:
    e.rekey(st, s.cse, 'cse_01Moved', s.tp)
check('the news follows a chat to its new link', len(c.kept(ME, 'cse_01Moved')) == 1 and not c.memory(ME, s.cse))
with e.state() as st:
    st['cards'].pop('cse_01Moved')

# --- what the callers do with news that waits ------------------------------------------------------------------------


def load(name):
    sp = importlib.util.spec_from_file_location(name, os.path.join(HOOKS, name + '.py'))
    mod = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(mod)
    return mod


b, wt = load('builder'), load('wait')
b.e, b.api, b.held = ME, lambda: Api, lambda cse, mid, wait: ''
real_load = wt.load
wt.load = lambda name: b if name == 'builder' else real_load(name)
c.GRACE = 60
for kind in ('server', 'kit'):
    s = sim(kind, FILM)
    s.look()
    lead = {'cse': 'cse_01Lead', 'title': 'Press 2 job board', 'transcript': ''}
    b.session = lambda who: lead if who == '.' else {'cse': s.cse, 'sid': s.cid, 'title': 'Label job', 'transcript': s.tp}
    n = len(s.posts)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = b.send_main([s.cse, 'The core count is 40.'])
    out = out.getvalue()
    until = c.memory(ME, s.cse)['waits'][0]['until']
    check('claude-send (%s) says that the message waits, why, and until when, and sends it once' % kind, code == 0 and s.card
          and 'has a question card open for the person. It reads the message when the person answers, or at %s at the latest.' % e.hm(until) in out
          and len(s.posts) - n == (kind == 'server'), out)
    r = {'pids': [s.pid], 'waiting': 'input needed', 'status': 'waiting', 'typed': 0}
    unread = (time.time() - 90, b.sender_line(lead) + '\n\nThe core count is 40.\n', 'm1')
    got = b.message_waits(s.cse, {'holds': {}, 'messages': {}, 'unread': unread if kind == 'server' else None}, r, e.peek(), time.time(), lambda cse: [])
    check('claude-builder --status (%s) shows it once as waiting, with that reason' % kind, len(got) == 1 and got[0][1] ==
          'a message from "Press 2 job board" to it has no answer: ' + b.behind_card('it', until).rstrip('.'), got)
    got = b.message_waits(s.cse, {'holds': {}, 'messages': {}, 'unread': None}, dict(r, waiting=''), e.peek(), time.time(), lambda cse: [])
    check('and not once the card is gone (%s)' % kind, got == [], got)
    w = {'cse': s.cse, 'title': 'Label job', 'kind': 'time'}
    how = wt.in_place(ME, w, s.cse, s.tp, news(3))
    check('a wait that ends (%s): the Kit starts no copy, and knows when the session reads it at the latest' % kind,
          how == {'server': 'posted', 'kit': 'held'}[kind] and w['read_by'] == until and s.card and not s.keys, (how, w))
try:
    how = wt.in_place(ME, {'cse': s.cse, 'title': 'Label job', 'again': ['x1']}, s.cse, s.tp, news(4))
except RuntimeError as x:
    how = str(x)
check('a prompt that the Kit types in again waits its turn', how == 'busy' and len(c.kept(ME, s.cse)) == 2, how)

finish()
