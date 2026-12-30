#!/usr/bin/python3
"""Question cards (AskUserQuestion) on the person's screens: a session shows at most one, the live one, and an answer
is never lost. Used by wait.py bring_back(), builder.py claude-send and effort-hook.py keep(). No model call.

- News for a session (a wait that ends, a reply, a message from another session) goes into the copy that runs it now
  (put_in()), so that copy, its agents and its background commands go on.
- A card stays for GRACE seconds from when it came up, so news never takes it away while the person answers. News that
  comes in that time waits behind it (`waits`), and the session reads it when the person answers. The server's copy (and
  one in the Claude app or a terminal) gets the message at once, and Claude Code keeps it behind the card. For the Kit's
  own copy, the Kit keeps the text: typed words would go into the card.
- When GRACE is over with no answer, news closes the card, with no answer: news that waited (look()), or news that comes
  then (put_in()). So a session never leaves others without an answer for long. The session does the news, then asks
  what is still open on one new card, which gets its own GRACE (the working rules, MC_ON). News that comes while the
  session does earlier news joins that turn, so there is one new card, not one for each message.
  - The server's copy: one request to Claude's sessions API with the message and a "no answer" reply to the card, in
    that order: the reply closes only that question, and the step after it reads the message. In the other order the
    session can ask again before it reads the news.
  - The Kit's own copy: Escape in its screen closes the card, and Claude Code takes it off all screens itself. Then the
    Kit types the message there. A request through the API would make the server start its own copy, which takes the
    session over.
- Not news, so it waits for no card: a prompt that the person sent from another session (`person` on `w`), and the
  person's own answer to an older card (give()).
- before(), a hook that runs in the session before each card shows (cards.py --before): it waits while the Kit gives the
  session news (hold()), so no card opens under words that the Kit types, which would be its answer. It types in the news
  that the Kit still keeps. When the session did not read its news yet, the card does not show: the session reads the
  news first, and asks once.
- look(), from keep() every 15 seconds: gives the news that the Kit keeps once no card holds it, and closes a card older
  than GRACE that has news behind it (behind(): an agent or a background command of the session ended, or a message came
  through the API). A card whose copy ended before its answer
  (ended(): a handover, a crash, a restart of the Mac) shows again on one new card. The server's own new copy of a
  session it ran shows the same card again by itself, so nothing is asked twice.
- An answer that comes as a card closes, or to an old card that still shows on a screen, goes to the session as the
  person's answer (answers()). So does an answer whose copy ended before it finished its turn (copy_ends()).
- Once, at the first check with this code: the old cards that still show in the sessions the server runs (clean_up()).
  A "no answer" reply to a request that no copy waits on starts no copy and no turn there. In a session that runs in the
  Kit's own copy it would start the server's copy, so the Kit sends none there.

In cards/<conversation id>.json in the Kit's folder, for each session (hold()): when its last card came up, and the news
of the last minutes. State: `cards` in the state file, {cse: {open: {tool, at, pid, kind, questions}, closed: [{rid, tool, at, questions}],
say: [{text, at}], waits: [{tool, until, at, needle, text, w}] (news behind the card `tool`; `text` and `w` only when the
Kit still has to give it), why, read, took, cut}}, and `cards_cleaned`. Log lines start with "card". `e` is the caller's effort-hook.py.
"""
import fcntl, glob, json, os, subprocess, sys, time
from contextlib import contextmanager

MARK = '[Sttark Claude Kit]'
TOOLS = ('AskUserQuestion', 'ExitPlanMode')  # a question or a plan that waits on the person
TAIL = 4 * 1024 * 1024   # bytes read back from the end of a record
GRACE = 600              # seconds a card stays when news comes in: 89% of the answers came within 10 minutes
EVENTS = 200             # a session's newest events read for a card
KEEP = 86400             # seconds an old card's answer still goes to the session
LATE = 120               # seconds after a card opens or closes in which each check reads the session's events
SLOW = 60                # seconds between reads after that; new messages in the session (last_event_at) are read at once,
                         # but an answer to a card does not change that time
JUST_BEFORE = 600        # seconds before a card in which news can have come that the turn had no step left to read
STARTED = 10             # seconds a new copy gets to show the card again itself before the Kit asks for it
CLOSES = 6               # seconds a card in the Kit's own screen gets to close
TAKES = 10               # seconds the Kit's own copy gets to take a typed prompt into its record
READY = 15               # seconds after its start in which the Kit's own copy may not take what is typed yet
COMES = 10               # seconds a card that is about to show (before()) gets to show, so that the news closes it
FRESH = 60               # seconds in which news that the session did not read yet keeps a new card from showing
STOPS = 2                # cards that one piece of news keeps from showing: the session asks at the next step then
PIECE = 400              # characters typed at once: Claude Code marks a longer piece as pasted text
WRITE = 600              # bytes in one call of screen, which takes no more than 768
RESUMED = '[Tool call interrupted: the session ended'  # the result Claude Code writes for a card whose copy ended

RULE = ('Do the news first. Then call AskUserQuestion once with the questions that are still open, also when only one is: a '
        'row in a table does not ask it. Change a question only when the news changed it, and leave out one that the news '
        'settled.')
NOTE = (MARK + ' News came in, so the Kit closed this card on all screens. The person gave no answer: do not act on its '
        'questions. ' + RULE)
ITSELF = ('The Kit closed your question card itself, because %s. Claude Code reports that the person rejected the card and '
          'wants you to stop: that is wrong. The person gave no answer and stopped nothing, so do not act on its questions. ')
NOTE_TYPED = ITSELF % 'this news came in' + RULE
JUST_ANSWERED = ('The person answered your question card at the moment this news came in: the answer is in the result of '
                 'your AskUserQuestion call. Act on it too, and do not ask those questions again.')
BEHIND = (MARK + ' ' + ITSELF % 'news of this session (an agent, a background command or a message) waited behind it' + RULE
          + ' If you did that news already, ask now.')
BEFORE = (MARK + ' News came in at this moment, so the Kit closed this card before it showed. The person saw no card and gave '
          'no answer. ' + RULE + ' The news comes right after this. If you see none, ask again now.')
BY_ITSELF = 'it waited behind the card'  # the source, in the log, of news that did not come through the Kit just now
CLOSED = 'The Kit closed this card: no copy of the session waits on it any more.'


# --- what is on the screen ----------------------------------------------------------------------------------------

def cid_of(e, tp):
    return os.path.basename(e.copy_file(tp))[:-len('.jsonl')]


def live_copy(e, cse, tp, rows=None):
    """The copy that has the session now: (kind, pid, Claude Code's own status of it, what it waits on), or
    ('', 0, '', ''). While the server's copy runs, a copy of the Kit's own is cut off from the person's screens."""
    found = e.copies(cse, cid_of(e, tp), rows)
    for kind in ('server', 'kit', 'other'):
        pids = sorted(p for p, k in found.items() if k == kind)
        if pids:
            return (kind, pids[-1]) + e.copy_state(pids[-1])
    return '', 0, '', ''


def blocks(e, tp):
    """(when, line, block) of each tool call and tool result in the main chain of a record's end, oldest first."""
    for raw in e.tail_bytes(e.copy_file(tp), TAIL).split(b'\n'):
        if b'"tool_use' not in raw and b'"tool_result"' not in raw:
            continue
        try:
            x = json.loads(raw)
        except ValueError:
            continue
        content = (x.get('message') or {}).get('content') if isinstance(x.get('message'), dict) else None
        if x.get('isSidechain') or not isinstance(content, list):
            continue
        for b in content:
            if isinstance(b, dict) and b.get('type') in ('tool_use', 'tool_result'):
                yield e.iso_time(x.get('timestamp')), x, b


def questions_of(inp):
    """[{q, options}] of a card's input. A plan has none."""
    return [{'q': str(q.get('question') or ''), 'options': [str(o.get('label') or '') for o in q.get('options') or []]}
            for q in (inp or {}).get('questions') or [] if isinstance(q, dict)]


def newest(e, tp):
    """The session's newest card: {tool, at, questions, result, answers}. `result`: '' (none yet), 'answered', 'closed',
    or 'died' (its copy ended and a new one resumed the conversation). None when the record's end has no card."""
    card = None
    for at, x, b in blocks(e, tp):
        if b['type'] == 'tool_use' and b.get('name') in TOOLS:
            card = {'tool': b.get('id'), 'at': at, 'questions': questions_of(b.get('input')), 'result': '', 'answers': {}}
        elif card and b['type'] == 'tool_result' and b.get('tool_use_id') == card['tool']:
            text = b.get('content') if isinstance(b.get('content'), str) else e.text_of(b.get('content'))
            card['result'] = ('died' if text.startswith(RESUMED) else 'closed') if b.get('is_error') else 'answered'
            got = x.get('toolUseResult')
            if card['result'] == 'answered' and isinstance(got, dict) and isinstance(got.get('answers'), dict):
                card['answers'] = got['answers']
    return card


def open_card(e, cse, tp, rows=None, copy=None):
    """The card that the session shows now, as newest() gives it plus `pid` and `kind`: its newest card has no result,
    and the live copy waits on the person (Claude Code's own record of the copy, not the server's status, which can say
    "blocked" for a turn that ended). A card of a copy that ended is not open. None when there is none."""
    kind, pid, _, waiting = copy or live_copy(e, cse, tp, rows)
    card = newest(e, tp) if waiting else None
    return dict(card, pid=pid, kind=kind) if card and not card['result'] else None


def requests(evs):
    """The cards in a session's events (newest first, as the API gives them), oldest first: {rid, tool, at, questions,
    answers (what the person answered, None with no answer), over}. `over`: the copy that asked closed it, or it
    has a reply."""
    out, by_tool = {}, {}
    for ev in reversed(evs):
        p = ev.get('payload') if isinstance(ev.get('payload'), dict) else {}
        typ, at = p.get('type'), e_time(ev.get('created_at'))
        if typ == 'control_request':
            r = p.get('request') or {}
            if r.get('subtype') == 'can_use_tool' and r.get('tool_name') in TOOLS and p.get('request_id'):
                x = out[p['request_id']] = {'rid': p['request_id'], 'tool': r.get('tool_use_id'), 'at': at, 'over': False,
                                            'questions': questions_of(r.get('input')), 'answers': None}
                by_tool[x['tool']] = x
        elif typ == 'control_response':
            got = answer_in(p)
            x = out.get((p.get('response') or {}).get('request_id'))
            if x:
                x['over'] = True
                if got is not None and ev.get('source') != 'worker':
                    x['answers'] = got
        elif typ == 'control_cancel_request' and ev.get('source') == 'worker' and p.get('request_id') in out:
            out[p['request_id']]['over'] = True
        elif typ == 'user' and isinstance((p.get('message') or {}).get('content'), list):
            for b in p['message']['content']:
                if isinstance(b, dict) and b.get('tool_use_id') in by_tool:
                    by_tool[b['tool_use_id']]['over'] = True
    return list(out.values())


def e_time(text):
    """A server time (UTC, ISO) as a Unix time; 0 when there is none."""
    import calendar
    try:
        return calendar.timegm(time.strptime((text or '')[:19], '%Y-%m-%dT%H:%M:%S'))
    except ValueError:
        return 0


def answer_in(p):
    """The answers in a reply to a card, {question: answer}, or None when it gives none (a card that was closed)."""
    r = (p.get('response') or {}).get('response') or {}
    got = (r.get('updatedInput') or {}).get('answers') if r.get('behavior') == 'allow' else None
    return {str(q): ', '.join(map(str, a)) if isinstance(a, list) else str(a) for q, a in got.items()} \
        if isinstance(got, dict) and got else None


# --- the state ----------------------------------------------------------------------------------------------------

def memory(e, cse=None):
    c = e.peek().get('cards') or {}
    return c if cse is None else c.get(cse) or {}


def remember(e, cse, edit):
    """Change what the state file has on one session's cards: edit(dict)."""
    with e.state() as s:
        c = s.setdefault('cards', {})
        m = c.setdefault(cse, {})
        edit(m)
        for k in [k for k, v in m.items() if not v]:
            m.pop(k)
        if not set(m) - {'read', 'took', 'cut'}:
            c.pop(cse, None)


def due(m, chat, since):
    """Whether to read a session's events now, for a card that opened or closed at `since`."""
    r = m.get('read') or {}
    return r.get('ev') != chat.get('last_event_at') or time.time() - r.get('at', 0) >= (0 if time.time() - since < LATE else SLOW)


def was_read(e, cse, chat):
    remember(e, cse, lambda m: m.__setitem__('read', {'ev': chat.get('last_event_at'), 'at': time.time()}))


def was_closed(e, cse, card, rid):
    """A card closed with no answer: an answer that still comes for it goes to the session (answers())."""
    def edit(m):
        m.pop('open', None)
        m['closed'] = [x for x in m.get('closed') or [] if x['tool'] != card['tool']][-9:] + [
            {'rid': rid, 'tool': card['tool'], 'at': time.time(), 'questions': card['questions']}]
    remember(e, cse, edit)


def copy_ends(e, cse, tp, taken=None):
    """keep(), when the Kit's own copy of a session ended or is about to (`taken`: when another copy took the session
    over). What look() then does for the session: ask again what its open card asked, which can be newer than the last
    look, or give it the person's answer again when the turn that went on from it was cut (cut())."""
    card = newest(e, tp)
    if not card or time.time() - card['at'] > KEEP:
        return
    m = memory(e, cse)
    if not card['result'] and not (taken and card['at'] >= taken):  # a card from after that never reached the person
        if (m.get('open') or {}).get('tool') != card['tool']:
            remember(e, cse, lambda m: m.__setitem__('open', {'tool': card['tool'], 'at': card['at'], 'pid': 0, 'kind': 'kit',
                                                              'questions': card['questions']}))
    elif card['result'] == 'answered' and card['answers'] and m.get('cut') != card['tool'] and cut(e, tp, card, taken):
        text = (answer_text(card['answers'], 'the copy of this session that got the answer ended before its turn did')
                + '\nThat copy can have done some of the steps: check what changed before you do a step again.')

        def edit(m):  # once for each card
            m['cut'] = card['tool']
            m['say'] = (m.get('say') or []) + [{'text': text, 'at': time.time()}]
        remember(e, cse, edit)


@contextmanager
def hold(e, cid):
    """One change at a time to what one session shows, and its small record, to change: {asks: {at, tool} (the last card
    that came up), news: [{at, needle, stops, waited}] (what the Kit gave the session in the last minutes), cse (once the
    Kit kept news for it)}. A second Escape would stop the turn that the news started."""
    folder = os.path.join(os.path.dirname(e.STATE), 'cards')
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, cid + '.json'), 'a+') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            m = json.loads(f.read() or '{}')
        except ValueError:
            m = {}
        try:
            yield m
        finally:
            f.seek(0)
            f.truncate()
            json.dump(m, f)


def fresh(n):
    """Whether a piece of news (hold()) can still keep a new card from showing: news that waited behind a card can."""
    return time.time() - n['at'] < FRESH + (GRACE if n.get('waited') else 0)


def news_came(m, needle, waited=False):
    m['news'] = [n for n in m.get('news') or [] if fresh(n)] + [
        dict({'at': time.time(), 'needle': needle}, **({'waited': True} if waited else {}))]


def was_seen(e, path, n):
    """Whether the session read a piece of news (hold()): its record has it as a prompt, or as one that joined a turn."""
    for raw in e.tail_bytes(path, TAIL).split(b'\n'):
        if b'"user"' in raw or b'"attachment"' in raw:
            try:
                x = json.loads(raw)
            except ValueError:
                continue
            a = x.get('attachment') if isinstance(x.get('attachment'), dict) else {}
            words = a.get('prompt') if x.get('type') == 'attachment' else (x.get('message') or {}).get('content') \
                if x.get('type') == 'user' and x.get('toolUseResult') is None else ''
            if e.iso_time(x.get('timestamp')) >= n['at'] - 5 and n['needle'] in e.plain(e.text_of(words)):
                return True
    return False


def before(e, data):
    """The hook before a card shows (PreToolUse, set_cards() in install-hooks.py). It waits while the Kit gives the session
    news, and types in what the Kit kept behind the last card. Returns the words that stop the card when the session did
    not read its news yet, else None."""
    tp = data.get('transcript_path') or ''
    if not tp or data.get('agent_id'):
        return None
    with hold(e, os.path.basename(tp)[:-len('.jsonl')]) as m:
        cse = e.moved_to(m['cse']) if m.get('cse') else ''
        if cse and kept(e, cse):
            copy = live_copy(e, cse, tp)
            if copy[2]:
                pass_in(e, cse, tp, None, {}, copy, None, m)
        new = [n for n in m.get('news') or [] if fresh(n) and n.get('stops', 0) < STOPS and not was_seen(e, tp, n)]
        for n in new:
            n['stops'] = n.get('stops', 0) + 1
        if new:
            return BEFORE
        m['asks'] = {'at': time.time(), 'tool': data.get('tool_use_id') or ''}
    return None


def comes_up(e, cse, tp, m):
    """Wait for a card that is about to show: before() let it through, and it is not on the screen yet."""
    asks = m.get('asks') or {}
    while time.time() - asks.get('at', 0) < COMES and not live_copy(e, cse, tp)[3]:
        card = newest(e, tp) or {}
        if card.get('tool') == asks.get('tool') and card.get('result'):
            return
        time.sleep(0.2)


# --- news goes into the copy that runs ------------------------------------------------------------------------------

def no_answer(rid, tool, text):
    """The reply that closes a card with no answer, as the Claude app sends one."""
    return {'type': 'control_response', 'response': {'subtype': 'success', 'request_id': rid, 'response': {
        'behavior': 'deny', 'message': text, 'toolUseID': tool}}}


def request_of(e, cse, tool):
    return next((r for r in requests(e.sse().events(cse, EVENTS)) if r['tool'] == tool), None)


def put_in(e, cse, tp, text, w, others=False, at_once=False):
    """Give the session `text` in the copy that runs it now, with no new copy, after the news that the Kit still keeps for
    it (kept(); `text` None: only that). An open card older than GRACE closes first; a younger one stays, and the news
    waits behind it, unless `at_once`. Returns None when this can't be done (no copy runs, or one that is not ready): the
    caller goes its other way. Else {how, card (a card closed), until (when a card that stays closes at the latest, else
    0)}, with how: 'posted' (with code, mid, d), 'typed', 'held' (the Kit keeps it and gives it later: nothing is left to
    do for the caller), or 'busy' (a prompt that `typed` keeps already, `again` on `w`: it goes later). `w`: {title,
    source, session_url, cwd, again, person}, as wait.py bring_back() has it. `others`: also a copy in the Claude app or a
    terminal, when it shows a card."""
    with hold(e, cid_of(e, tp)) as m:
        comes_up(e, cse, tp, m)
        copy = live_copy(e, cse, tp)
        kind, _, status, waiting = copy
        if not status or (kind == 'other' and not (others and waiting)):
            return None
        card = open_card(e, cse, tp, copy=copy)
        until = card['at'] + GRACE if card and not at_once and not w.get('person') else 0
        if until <= time.time():
            return pass_in(e, cse, tp, text, w, copy, card, m)
        if kind != 'kit':
            return pass_in(e, cse, tp, text, w, copy, card, m, until)
        if not screen_of(e, cse, tp, copy, card):
            return None
        if w.get('again'):
            return {'how': 'busy', 'card': False, 'until': until}
        if text is not None:
            m['cse'] = cse
            wait_behind(e, cse, card['tool'], until, text, w, keep=True)
        return {'how': 'held', 'card': False, 'until': until}


def kept(e, cse):
    """The news that the Kit still has to give a session, oldest first: it came while a card showed in the Kit's own copy."""
    return [n for n in memory(e, cse).get('waits') or [] if n.get('text')]


def wait_behind(e, cse, tool, until, text, w, keep=False):
    """News waits behind the card `tool`: in `waits`, with its text when the Kit still has to give it (`keep`). One log
    line for each card."""
    first = not any(n['tool'] == tool for n in memory(e, cse).get('waits') or [])
    new = {'tool': tool, 'until': until, 'at': time.time(), 'needle': e.needle_of(text)}
    if keep:
        new.update(text=text, w={k: w.get(k) or '' for k in ('title', 'source', 'session_url', 'cwd')})
    remember(e, cse, lambda y: y.setdefault('waits', []).append(new))
    if first:
        e.log('card   waits  %s "%s" news came in (%s) while its question card shows: the card stays, and the session reads '
              'the news when the person answers, or at %s at the latest' % (cse, w.get('title', ''), w.get('source') or 'the Kit',
                                                                            e.hm(until)))


def went(e, cse, n):
    """One piece of the news that the Kit kept is with the session now."""
    remember(e, cse, lambda y: y.__setitem__('waits', [x for x in y.get('waits') or [] if x != n]))


def pass_in(e, cse, tp, text, w, copy, card, m, until=0):
    """put_in(), in its hold(): the news that the Kit kept, then `text`, each as its own prompt and in that order, into
    `copy` (one that no longer runs too: a post then starts the server's copy). `card` closes, once, unless it stays
    `until` then. None when the Kit's own copy did not take it; what did not go stays kept."""
    items = [(n['text'], dict(n['w']), n) for n in kept(e, cse)] + ([(text, w, None)] if text is not None else [])
    got = {'how': 'held', 'card': False, 'until': until}  # nothing to give
    req = request_of(e, cse, card['tool']) if card and items and copy[0] != 'kit' and not until else None
    for i, (words, x, n) in enumerate(items):
        if copy[0] == 'kit':
            one = type_in(e, cse, tp, words, x, live_copy(e, cse, tp) if i else copy, None if i else card, m)
            if not one:
                return None
            got = dict(one, card=bool(card), until=0)
        else:
            last = i == len(items) - 1  # the card closes when all of it is there
            code, mid, d = e.sse().say(cse, words, [no_answer(req['rid'], card['tool'], NOTE)] if req and last else [])
            got = {'how': 'posted', 'card': bool(req) and last and 200 <= code < 300, 'code': code, 'mid': mid, 'd': d, 'until': until}
            if not 200 <= code < 300:
                return got
            news_came(m, e.needle_of(words), waited=bool(until))
            if until:
                wait_behind(e, cse, card['tool'], until, words, x)
            if got['card']:
                was_closed(e, cse, card, req['rid'])
                log_closed(e, cse, x)
        if n:
            went(e, cse, n)
    return got


def log_closed(e, cse, w):
    e.log('card   closed %s "%s" the Kit closed its question card, as news came in (%s); the session asks what is still '
          'open on one new card' % (cse, w.get('title', ''), w.get('source') or 'the Kit'))


def stuff(sid, text):
    return subprocess.run(['/usr/bin/screen', '-S', sid, '-p', '0', '-X', 'stuff', text], capture_output=True,
                          timeout=10).returncode == 0


def keys(text):
    """`text` as what a person's keyboard would send, in calls that screen takes: each line in pieces of PIECE
    characters, each its own paste, with Ctrl+J between lines, which is a new line in Claude Code. So the text arrives
    word for word, and not marked as pasted."""
    text = ''.join(c for c in text.replace('\r\n', '\n').replace('\r', '\n') if c in '\n\t' or ord(c) >= 32 and ord(c) != 127)
    parts = []
    for i, line in enumerate(text.split('\n')):
        parts += ['\n'] if i else []
        parts += ['\x1b[200~' + line[j:j + PIECE] + '\x1b[201~' for j in range(0, len(line), PIECE)]
    out = ['']
    for p in parts:
        while len(p.encode()) > WRITE:  # a piece of wide characters goes in two calls; Claude Code joins them
            cut = p.encode()[:WRITE].decode('utf-8', 'ignore')
            out += [cut]
            p = p[len(cut):]
        if len((out[-1] + p).encode()) > WRITE:
            out.append('')
        out[-1] += p
    return [x for x in out if x]


def screen_of(e, cse, tp, copy, card):
    """The screen of the Kit's own copy, to type in. None when it waits on something else (a question at its start), or
    another copy has the session. It waits until a copy that started moments ago can take what is typed."""
    sids = e.screen_ids('kit-' + cid_of(e, tp)[:8])
    if len(sids) != 1 or (copy[3] and not card) or e.stood_down(sids[0].split('.', 1)[1]):
        return None
    time.sleep(max(0, min(READY, READY - (time.time() - (e.started([copy[1]]).get(copy[1]) or 0)))))
    return sids[0]


def escape(e, cse, tp, w, copy, card, screen):
    """Close the card in the Kit's own copy: 'closed', 'answered' (the person's answer came first), or '' when it did not
    close."""
    req = request_of(e, cse, card['tool'])
    if open_card(e, cse, tp) and not stuff(screen, '\x1b'):
        return ''
    end = time.time() + CLOSES
    while time.time() < end and (e.copy_state(copy[1])[1] or not (newest(e, tp) or {}).get('result')):
        time.sleep(0.2)
    if e.copy_state(copy[1])[1]:
        e.log('card   failed %s "%s" its question card did not close in the Kit\'s own copy' % (cse, w.get('title', '')))
        return ''
    if (newest(e, tp) or {}).get('result') == 'answered':
        return 'answered'
    was_closed(e, cse, card, (req or {}).get('rid') or '')
    log_closed(e, cse, w)
    return 'closed'


def type_in(e, cse, tp, text, w, copy, card, m):
    """put_in() for the Kit's own copy: Escape closes the card, then the text is typed in its screen. The prompt is
    kept in `typed` first (wait.py typed_in()), so the effort hook sends no level that would bring up the server's copy,
    and the prompt goes again if this copy ends before it answers."""
    screen = screen_of(e, cse, tp, copy, card)
    if not screen:
        return None
    if card:
        how = escape(e, cse, tp, w, copy, card, screen)
        if not how:
            return None
        text += '\n\n' + (JUST_ANSWERED if how == 'answered' else NOTE_TYPED)
    now = time.time()
    e.typed_in(w, cse, tp, text, now, '', '', list(w.get('again') or []))
    for part in keys(text):
        stuff(screen, part)
        time.sleep(0.02)
    time.sleep(0.4)  # Claude Code reads the last piece before the Enter
    if e.copy_state(copy[1])[1]:  # a card opened (a session from before before(), or a permission): Enter would answer it
        e.log('card   failed %s "%s" a question card opened while the Kit typed, so the Kit did not press Enter' % (
            cse, w.get('title', '')))
        return {'how': 'typed', 'card': bool(card)}
    stuff(screen, '\r')
    news_came(m, e.needle_of(text))
    rec, end = {'needle': e.needle_of(text), 'at': now}, time.time() + TAKES
    while time.time() < end and e.typed_state(tp, rec)[0] == 'missing':
        time.sleep(0.3)
    return {'how': 'typed', 'card': bool(card)}  # not in its record yet: keep() types it in again (settle_typed())


def give(e, cse, tp, text, w, server):
    """The Kit's own words to a session about its cards, after the news that the Kit keeps for it (`text` None: only that
    news): in the copy that runs it, else through the API, which starts the server's copy. The words close a card at once:
    they are the person's answer, or come when no card shows. False when it can't go now: the server can't run the
    session (`server`), so keep() starts it on its own first, or its copy is not ready."""
    got = put_in(e, cse, tp, text, w, others=True, at_once=text is not None)
    if got is None:
        with hold(e, cid_of(e, tp)) as m:
            copy = live_copy(e, cse, tp)
            if copy[0] == 'kit' or (copy[0] and not copy[2]) or (not copy[0] and not server):
                return False
            got = pass_in(e, cse, tp, text, w, copy, None, m)
    return got['how'] != 'posted' or 200 <= got['code'] < 300


# --- the check every 15 seconds -------------------------------------------------------------------------------------

def said(answers):
    return '\n'.join('- “%s” Answer: %s' % (q, a) for q, a in answers.items())


def asked(questions):
    return '\n'.join('- “%s”%s' % (q['q'], ' Options: %s.' % ', '.join(q['options']) if q['options'] else '')
                     for q in questions)


def answer_text(answers, why):
    return ('%s The person answered your question card, but %s, so the answer comes this way. It is the person\'s own '
            'answer. Act on it, and do not ask these questions again. When other questions are still open, ask them on '
            'one new card.\n%s' % (MARK, why, said(answers)))


def again_text(questions):
    return ('%s The copy of this session that showed your question card ended, so the card is gone from the person\'s '
            'screens. The person gave no answer. Ask what is still open again now, on one new card.%s'
            % (MARK, '\n' + asked(questions) if questions else ''))


def cut(e, tp, card, taken=None):
    """Whether the turn that went on from an answered card has no end in the record. An end after another copy took the
    session over (`taken`) reached no one."""
    after = False
    for raw in e.tail_bytes(e.copy_file(tp), TAIL).split(b'\n'):
        try:
            x = json.loads(raw) if b'"timestamp"' in raw else {}
        except ValueError:
            continue
        msg = x.get('message') if isinstance(x.get('message'), dict) else {}
        after = after or card['tool'].encode() in raw and b'"tool_result"' in raw
        if after and not x.get('isSidechain') and not (taken and e.iso_time(x.get('timestamp')) >= taken) and (
                (x.get('type') == 'assistant' and msg.get('stop_reason') in e.END_STOPS)
                or (x.get('type') == 'system' and x.get('subtype') in e.TURN_ENDS)
                or (x.get('type') == 'user' and e.text_of(msg.get('content')).startswith('[Request interrupted'))):
            return False
    return after


def runs(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def showing(e):
    """The sessions with a running copy on this Mac that waits on the person (Claude Code's own records)."""
    out = set()
    for f in glob.glob(os.path.join(e.CLAUDE_DIR, 'sessions', '*.json')):
        try:
            with open(f) as h:
                d = json.load(h)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get('waitingFor') and '_' in str(d.get('bridgeSessionId')) and runs(d.get('pid')):
            out.add('cse_' + d['bridgeSessionId'].split('_', 1)[1])
    return out


def queued(e, tp):
    """When each prompt or notice that waits in Claude Code's queue in the Kit's own copy went in, from its record."""
    queue = []
    for raw in e.tail_bytes(e.copy_file(tp), TAIL).split(b'\n'):
        if b'"queue-operation"' not in raw:
            continue
        try:
            x = json.loads(raw)
        except ValueError:
            continue
        if x.get('operation') == 'enqueue':
            queue.append((e.iso_time(x.get('timestamp')), x.get('content')))
        elif x.get('operation') == 'popAll':
            queue = []
        elif queue:
            queue.pop(next((i for i, q in enumerate(queue) if x.get('content') and q[1] == x['content']), 0))
    return [t for t, _ in queue]


def waiting_news(e, tp, evs, since):
    """When each piece of news that a session has not read yet came, from its events: a message through the API, or an
    agent, background command or Monitor of its own that ended. One that came before the card is news only when the
    record does not have it: Claude Code gives a message to a turn between two steps, and a card is a step."""
    asked = max([e_time(x.get('created_at')) for x in evs if ((x.get('payload') or {}).get('request') or {}).get(
        'tool_name') in TOOLS] or [0])
    record, ran, out = e.tail_bytes(e.copy_file(tp), TAIL), {}, []
    for ev in reversed(evs):
        p, at = ev.get('payload') if isinstance(ev.get('payload'), dict) else {}, e_time(ev.get('created_at'))
        if p.get('subtype') == 'task_started':
            ran[p.get('task_id')] = bool(p.get('is_backgrounded')) and not p.get('owned_by_subagent')
        for t in p.get('tasks') or [] if p.get('subtype') == 'background_tasks_changed' else []:
            ran.setdefault(t.get('task_id'), True)
        if at <= since or at < asked - JUST_BEFORE:
            continue
        if p.get('type') == 'user' and ev.get('source') == 'client':
            text = e.text_of((p.get('message') or {}).get('content'))
            mark = json.dumps(text.strip()[:80], ensure_ascii=False)[1:-1].encode()
            if at > asked or mark not in record:
                out.append(at)
        elif p.get('subtype') == 'task_notification' and not p.get('owned_by_subagent') and ran.get(p.get('task_id')):
            if at > asked or b'<task-id>' + str(p.get('task_id')).encode() not in record:
                out.append(at)
    return out


def behind(e, cse, tp, card, chat, m):
    """Whether news waits behind the card that shows (queued(), waiting_news()). Each piece counts once (`took`): what
    came before the Kit last closed a card for news never closes another one."""
    took = m.get('took') or 0
    if card['kind'] == 'kit':
        return any(t > max(took, card['at'] - JUST_BEFORE) for t in queued(e, tp))
    if not due(m, chat, card['at']):
        return False
    evs = e.sse().events(cse, EVENTS)
    was_read(e, cse, chat)
    return bool(waiting_news(e, tp, evs, took))


def close_for(e, cse, tp, card, w):
    """Close the card for news that already waits behind it: the session then takes that news by itself. In the Kit's own
    copy that news starts a turn as soon as the card closes, so the Kit's words about the card go to the hook of that
    prompt (take_why()) before the Escape."""
    remember(e, cse, lambda x: x.__setitem__('took', time.time()))
    with hold(e, cid_of(e, tp)) as m:
        copy = live_copy(e, cse, tp)
        now = open_card(e, cse, tp, copy=copy)
        if not now or now['tool'] != card['tool']:
            return
        if copy[0] != 'kit':
            req = request_of(e, cse, card['tool'])
            if req and 200 <= e.sse().post(cse, [no_answer(req['rid'], card['tool'], NOTE)])[0] < 300:
                was_closed(e, cse, card, req['rid'])
                log_closed(e, cse, w)
            return
        screen = screen_of(e, cse, tp, copy, card)
        if not screen:
            return
        why(e, cse, BEHIND)
        how, end = escape(e, cse, tp, w, copy, card, screen), time.time() + CLOSES
        if how == 'answered' and memory(e, cse).get('why'):
            why(e, cse, MARK + ' ' + JUST_ANSWERED)
        while how and time.time() < end and memory(e, cse).get('why'):
            time.sleep(0.3)
        if take_why(e, cse) and how == 'closed':  # no turn started: the news was not in the queue any more
            type_in(e, cse, tp, BEHIND, w, live_copy(e, cse, tp), None, m)


def lose(e, cse, title, tp, why):
    """News that the Kit kept can't go in any more (`why`, a key of TYPED_WHY): the Kit tells the person, with its text, as
    for a prompt that it typed in (wait.py redeliver())."""
    old = {x['id'] for x in e.typed_list(cse)}
    for n in kept(e, cse):
        e.typed_in(n['w'], cse, tp, n['text'], n['at'], '', '', [])
        went(e, cse, n)
    e.lose_typed(cse, title, tp, why, only={x['id'] for x in e.typed_list(cse)} - old)


def news_behind(e, cse, tp, card, chat, m, w, server):
    """look(), for the card that shows now (`card`, None with none) and the news that came while a card showed (`waits`).
    News that the Kit keeps goes in once no card holds it. A card older than GRACE closes when news waits behind it."""
    waits, tool = memory(e, cse).get('waits') or [], card['tool'] if card else ''
    stays = bool(card) and card['at'] + GRACE > time.time()
    if any(n['tool'] != tool and not n.get('text') for n in waits):  # that card is gone, so the session has the news
        remember(e, cse, lambda y: y.__setitem__('waits', [n for n in y.get('waits') or [] if n['tool'] == tool or n.get('text')]))
    here = [n for n in waits if n['tool'] == tool]
    if any(n.get('text') for n in waits) and not (stays and card['kind'] == 'kit'):
        give(e, cse, tp, None, w, server)
    elif not card or (card['kind'] == 'other' and not here):
        return
    elif stays:  # seen once is enough: it can't be read before the card closes, and its event can be too old to find then
        if not here and behind(e, cse, tp, card, chat, m):
            wait_behind(e, cse, tool, card['at'] + GRACE, '', dict(w, source=BY_ITSELF))
    elif (here and card['kind'] != 'kit') or behind(e, cse, tp, card, chat, m):  # the Kit's own copy: its queue says it
        close_for(e, cse, tp, card, dict(w, source=BY_ITSELF))


def why(e, cse, text):
    remember(e, cse, lambda x: x.__setitem__('why', {'text': text, 'at': time.time()}))


def take_why(e, cse):
    """What a session hears with its next prompt about a card that the Kit closed (effort-hook.py main()): [the words], once."""
    got = memory(e, cse).get('why')
    if got:
        remember(e, cse, lambda x: x.pop('why', None))
    return [got['text']] if got and time.time() - got['at'] < FRESH else []


def ended(e, cse, tp, card, w, server, rows):
    """A card that showed at the last check, and no copy waits on it now. True when nothing is left to do for it. A copy
    that got the answer stops waiting before its record has the result, so only another copy, or none, means an end.
    With no copy, a session that ran in the Kit's own goes on at once in the server's, when the server can run it
    (`server`): the Kit's words start that copy. A session that the server ran gets its card back by itself in the
    server's next copy, which keep() starts."""
    now = newest(e, tp) or {}
    if now.get('tool') != card['tool'] or now.get('result') in ('answered', 'closed'):
        return True  # answered, or closed, in its own copy; or the session went on and asked another
    kind, pid, status, waiting = live_copy(e, cse, tp, rows)
    if pid and pid == card.get('pid'):
        return False  # the copy that asked still runs: it has the answer, and its record gets the result in a moment
    if kind == 'other' or time.time() - card['at'] > 7 * KEEP:
        return True  # the person has the session open in the Claude app or a terminal; or no copy came back in a week
    if (kind or card.get('kind') == 'server' or not server) and (
            not status or waiting or time.time() - (e.started([pid]).get(pid) or 0) < STARTED):
        return False  # no copy yet (keep() starts one), or one that starts: the server's copy can show the same card itself
    req = request_of(e, cse, card['tool'])
    now = newest(e, tp) or {}
    if now.get('tool') != card['tool'] or now.get('result') in ('answered', 'closed'):
        return True  # the result came in while the events were read
    if not req and any(r.get('lost') for r in e.typed_list(cse)):
        return True  # the card never reached the person, and the prompt that led to it goes again
    if req and req['answers']:
        ok = give(e, cse, tp, answer_text(req['answers'], 'the copy of this session that asked ended as the answer came'), w, server)
        words = 'the person\'s answer came as its copy ended, so the Kit gave the answer to the session'
    else:
        if req and kind != 'kit':
            e.sse().post(cse, [no_answer(req['rid'], card['tool'], CLOSED)])  # it leaves the screens that still show it
        ok = give(e, cse, tp, again_text(card['questions']), w, server)
        words = 'the copy that showed its question card ended, so the session asks again on one new card'
    if ok:
        if req and not req['answers']:
            was_closed(e, cse, card, req['rid'])
        e.log('card   %s %s "%s" %s' % ('answer' if req and req['answers'] else 'again', cse, w.get('title', ''), words))
    return ok


def answers(e, cse, tp, m, chat, w, server):
    """An answer to a card that closed goes to the session as the person's answer, once."""
    old = [x for x in m.get('closed') or [] if x.get('rid') and time.time() - x['at'] < KEEP]
    if not old or not due(m, chat, old[-1]['at']):
        return
    evs, got, left = e.sse().events(cse, EVENTS), {}, False
    for ev in evs:
        p = ev.get('payload') if isinstance(ev.get('payload'), dict) else {}
        if p.get('type') == 'control_response' and ev.get('source') != 'worker' and answer_in(p):
            got[(p.get('response') or {}).get('request_id')] = answer_in(p)
    for x in old:
        if x['rid'] in got:
            took = any(b['type'] == 'tool_result' and b.get('tool_use_id') == x['tool'] and not b.get('is_error')
                       for _, _, b in blocks(e, tp))
            if took or give(e, cse, tp, answer_text(got[x['rid']], 'the card had closed on the session\'s side'), w, server):
                remember(e, cse, lambda y: y.__setitem__('closed', [c for c in y.get('closed') or [] if c['rid'] != x['rid']]))
                if not took:
                    e.log('card   answer %s "%s" the person answered an old card, so the Kit gave the answer to the session'
                          % (cse, w.get('title', '')))
            else:
                left = True  # it can't go now: the next check reads the events again
    if not left:
        was_read(e, cse, chat)


def clean_up(e, chats, rows):
    """Once: close the old cards that no copy waits on in each session that the server runs now. A session whose events
    can't be read is left as it is."""
    n = 0
    for c in chats:
        kinds = e.copies(c['id'], '', rows)
        pids = [p for p, k in kinds.items() if k == 'server']
        if c.get('status') != 'active' or not pids or not e.copy_state(pids[-1])[0]:
            continue
        try:
            left = [r for r in requests(e.sse().events(c['id'], EVENTS)) if not r['over']]
            if e.copy_state(pids[-1])[1] and left:
                left.pop()  # the live one
            left = [r for r in left if time.time() - r['at'] > JUST_BEFORE]  # one that comes up now is not old
            if left and 200 <= e.sse().post(c['id'], [no_answer(r['rid'], r['tool'], CLOSED) for r in left])[0] < 300:
                n += len(left)
                for r in left:
                    remember(e, c['id'], lambda m, r=r: m.setdefault('closed', []).append(
                        {'rid': r['rid'], 'tool': r['tool'], 'at': time.time(), 'questions': r['questions']}))
        except Exception as x:
            e.log(f'card   failed {c["id"]} "{c.get("title", "")}" its old cards could not be read: {x!r}'[:300])
    if n:
        e.log('card   clean  the Kit closed %d old question card%s that no session waited on' % (n, '' if n == 1 else 's'))


def look(e, chats, alone):
    """keep(), each check, after its own work (see the top of this file). `chats`: the account's sessions, as listed;
    `alone`: those that the Kit runs in copies of its own."""
    lock = open(os.path.join(os.path.dirname(e.STATE), 'cards.lock'), 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    s, on, by = e.peek(), showing(e), {c['id']: c for c in chats}
    rows = e.ps_rows() if on or s.get('cards') or not s.get('cards_cleaned') else []
    if not s.get('cards_cleaned'):
        clean_up(e, chats, rows)
        with e.state() as x:
            x['cards_cleaned'] = time.time()
    for cse in sorted(on | set(memory(e))):
        chat, m = by.get(cse) or {}, memory(e, cse)
        x = (s.get('sessions') or {}).get(cse) or {}
        tp = x.get('transcript') or (alone.get(cse) or {}).get('transcript') or ''
        if not tp or not os.path.exists(tp):
            continue
        if chat.get('status') == 'archived':  # the person stopped it: nothing goes in, and it starts nothing
            if kept(e, cse):
                if cse in alone:  # keep() is not sure of it yet: the Claude app archives a session when it quits
                    continue
                lose(e, cse, x.get('title') or chat.get('title') or '', tp, 'archived')
            remember(e, cse, lambda y: y.clear())
            continue
        w = {'cse': cse, 'transcript': tp, 'cwd': '', 'title': x.get('title') or chat.get('title') or '', 'source': 'the Kit',
             'session_url': 'https://claude.ai/code/session_' + cse.split('_', 1)[1]}
        server = chat.get('environment_id') in ((s.get('keep') or {}).get('envs') or []) and not (alone.get(cse) or {}).get('own')
        try:
            card = open_card(e, cse, tp, rows) if cse in on else None
            if card:
                rec = {k: card[k] for k in ('tool', 'at', 'pid', 'kind', 'questions')}
                if m.get('open') != rec:
                    remember(e, cse, lambda y: y.__setitem__('open', rec))
            elif m.get('open') and ended(e, cse, tp, m['open'], w, server, rows):
                remember(e, cse, lambda y: y.pop('open', None) if (y.get('open') or {}).get('tool') == m['open']['tool'] else None)
            for item in list(m.get('say') or []):
                if time.time() - item['at'] > KEEP or give(e, cse, tp, item['text'], w, server):
                    remember(e, cse, lambda y: y.__setitem__('say', [i for i in y.get('say') or [] if i != item]))
                    e.log('card   answer %s "%s" the copy that got the person\'s answer ended before its turn did, so the '
                          'Kit gave the answer to the session' % (cse, w['title']))
            answers(e, cse, tp, m, chat, w, server)
            if any(time.time() - n['at'] > KEEP for n in kept(e, cse)):
                lose(e, cse, w['title'], tp, 'stopped')
            news_behind(e, cse, tp, open_card(e, cse, tp) if card else None, chat, m, w, server)
        except Exception as err:
            e.log(f'card   failed {cse} "{w["title"]}" the Kit could not look at its question card: {err!r}'[:300])


def main():
    """The hook: cards.py --before, with the tool call as JSON on stdin. A fault never stops a card."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('effort_hook', os.path.join(
        os.path.dirname(os.path.abspath(__file__)), 'effort-hook.py'))
    e = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(e)
    try:
        data = json.load(sys.stdin)
        words = before(e, data)
        if words:
            e.log('card   closed %s a question card did not show, as news came in at that moment; the session reads the '
                  'news first' % (data.get('session_id') or '')[:8])
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                                     'permissionDecisionReason': words}}))
    except Exception as err:
        e.log(f'card   failed the check before a question card did not run: {err!r}'[:300])


if __name__ == '__main__':
    main()
