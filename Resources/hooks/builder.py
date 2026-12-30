#!/usr/bin/python3
"""claude-builder and claude-send: a lead session starts its builder, and two sessions on this Mac talk. Installed and
kept up to date by the Sttark Claude Kit app (install-hooks.py links both commands in ~/.local/bin to this file).

claude-builder makes the builder a session on this Mac's Remote Control server, like every other session on it,
through the sessions API with the Claude app's own request shapes (set-session-effort.py create()), in the server's
environment: the one in keep.envs (keep() learns them) whose server runs now. Its title is "<lead title> · <work>",
the lead's title cut to LEAD_CHARS so the work shows on a phone, else "<project> · <work>", where <work> is --work,
SAME_WORK when that is the lead's title (work_in()). With no --work, the work is NEW_WORK until the name hook names it
from the first prompt (name-hook.py). No title is one that another open builder of the same lead has (unique()). A
builder in the same repo is no reason to refuse. When the lead's title changes, by the name hook or by the person in
the Claude app, its open builders take the new start before their work (follow()). A builder's title in that form
set by hand, by its lead or the person, counts as the Kit's (adopt(); realign() once for the records from before).
Then it posts the first prompt (say()): a line that says to work in the repo folder (the server starts each session
in its own folder, so the builder cds there first and reads the repo's CLAUDE.md and AGENTS.md, which do not load by
themselves), then that it is the builder and who its lead is, then the spec. It waits START_WAIT seconds for the server's Claude Code
for it (a child with --sdk-url .../sessions/<cse>), checks that Claude Code did not hold the prompt
(peer_message_hold). It is in `builders` in the state file (kind 'server') from before that first prompt, so the
builder has its lead's usage limit setting and effort levels from its first step (follows() prints them). When no server
runs, the API refuses, the prompt is held or no Claude Code starts, it says why and exits 1, and archives a session
it made, so the lead does the work itself. After a start by the lead itself (by_lead()), the output ends with
MORE_PARTS: can another part of the plan start now? The Kit's effort changes, agent effort, the check-in timer,
same-work and keep() treat the builder as any server session.

claude-builder --done ends a builder whose work is done: one of the two archives the Kit makes (DESIGN-DECISIONS.md:
only the person archives a session, but for these). Only a builder the Kit started, and only when it is idle
(busy(); --force skips that). When the only work is its turn (TURN_RUNS: it sent its last report and has not ended
that turn yet), its record gets `done_pending` {at, by: 'lead'} and the minute check archives it when the turn ends
(pending_done()); new work before then (an agent, a background command, a claude-wait, a new turn, a message to it)
drops `done_pending`. At the archive it gets `done_at` in `builders`, loses its open waits and what the Kit still had to
type into it, and is archived through the API (archive()). A builder from before builders ran on the server (a Kit
copy in keep.alone) also leaves keep.alone
under keep.lock, so keep() never starts it again, and its copy is ended first. claude-send refuses a builder that
is done, and drops the `done_pending` of one that is not. When a lead forgets, the Kit's minute check (effort-hook.py
check_builders(), minute()) does the same for a builder idle AUTO_DONE with nothing left and nothing from its lead
(idle_done()), and its lead hears it once. A builder the person brings back from the Archived page is its lead's
builder again, and the Kit never archives it by itself (unarchived()).

claude-builder --status [<builder>] gives a builder's real state (status()), of each builder of this lead when left
out, so a lead never gives status from memory or the Kit's log: in a turn or idle and since when, and the agents,
background commands and Monitors at work (reading(): Claude Code's own records on this Mac, copy_work()); the last 3
things it said and its last report to its lead (its events, and the lead's own record); the messages to or from it
that wait, and why (message_waits()); its open pull requests (gh); and that it looks done, after LOOKS_DONE idle
with none of those left. The same lines, shorter, go in front of each
prompt of a lead (`builder.py --prompt-hook`, a UserPromptSubmit hook that install-hooks.py adds): only in a session
that leads a builder that is not done, read again after STATUS_FRESH seconds (builder-status.json in the Kit's
folder) and at once when the prompt is that builder's message, each request at most HOOK_TIME seconds. A message that
waits longer than WAIT_LONG goes first, with the reason. A lead whose only open builder is at work (at_work()) and
started ONLY_AFTER or more ago gets ONLY_ONE once for that builder (`only_told` in its record): the Kit can't see the
plan, so it asks whether another part can start now.

claude-send posts a message to another session through the API (say()), as the Claude app does: a session in a
turn gets it in that turn, an idle one starts a turn. Its first line says which session sent it, so the receiver
knows it is a peer session, not the person. When the session's question card came up less than 10 minutes ago, the card
stays and the message waits behind it (cards.py put_in()): the caller hears until when at the latest. Then it reads
the session's events for SEND_WAIT seconds: when Claude Code holds the message (peer_message_hold, with its cause), it
tells the caller and the person in one line, and keeps it in `held` in the state file for the sender's status.

A small change (words, a look, a control, one value, one clear fault) must be live in under 30 minutes from the
person's prompt. --small on claude-send or claude-builder records it in `small` in the state file, after the message
went out: its lead, its builder, and the time of the person's last typed prompt in the lead's conversation
(prompt_at()), and puts one line in the message (small_head()): start it now, on the branch small/<name>, and the exact
--live command. The same name from the same lead moves it to another builder and keeps that time (small_plan()).
claude-send --live, or the lead's claude-builder --live, puts it in small-changes.json, for claude-builder --times;
--drop takes it out. The lead's status has a line for each open one, with its pull request (small_read()); a late one,
SMALL_PR old with no pull request or SMALL_LIVE old and not live, goes before everything else, with the reason that the
Kit sees and what to do (small_why()). The minute check sends an idle lead one message about each of the two
(small_check()), not with the working rules off. Its builder is not done while it is open. The times stay on this Mac.

Logged with lines starting "builder". STTARK_KIT_DIR, STTARK_KIT_LOG and STTARK_CLAUDE_DIR point it at copies,
STTARK_SESSIONS_API at a stand-in for the sessions API (set-session-effort.py), STTARK_GH at a stand-in for gh, and
STTARK_BUILDER_WAIT sets the seconds it waits for the builder's Claude Code, and STTARK_LOAD stands in for the Mac's
load. tools/builder-test.py uses them.
"""
import fcntl, functools, glob, hashlib, http.client, importlib.util, json, math, os, re, shlex, socket, statistics, \
    subprocess, sys, time, unicodedata, uuid
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)

HERE = os.path.dirname(os.path.realpath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


e = load('effort-hook')
KIT = os.path.dirname(e.STATE)
START_WAIT = int(os.environ.get('STTARK_BUILDER_WAIT') or 150)  # seconds to wait for the builder's Claude Code
SEND_WAIT = 15  # seconds claude-send reads the target's events for a hold
POLL = 2  # seconds between reads while it waits
LEAD_CHARS = e.LEAD_CHARS  # the lead's title in a builder's title is cut to this, so the work name shows on a phone
WORK_CHARS = 40  # the work name in a builder's title is cut to this
NEW_WORK = 'new build'  # the work in the title of a builder started with no --work, until the name hook names it
SAME_WORK = 'Builder'  # the work in a builder's title when its work name is its lead's title (work_in())
WAS_KEEP = 5  # a builder's earlier titles from the Kit, kept in `was` (follow(); effort-hook.py kit_titles())
MARK = '[Sttark Claude Kit]'
HELD_KEEP = 86400  # seconds a message that claude-send saw held stays in `held` in the state file
STATUS_FILE = os.path.join(KIT, 'builder-status.json')  # the lead's prompt hook's cache: each builder's status, by cse
STATUS_FRESH = 30  # seconds the prompt hook gives a builder's status again before it reads it again
PULLS_FRESH = 120  # seconds the prompt hook uses a builder's list of open pull requests again
STATUS_EVENTS = 100  # the builder's newest events that its status reads
HOOK_TIME = 1.5  # seconds for each request the prompt hook makes (the sessions API, gh): the prompt waits on it
STATUS_TIME = 10  # seconds for each request claude-builder --status makes
WAIT_LONG = 300  # a message to or from a builder that waits longer than this goes first in its status
UNREAD_AFTER = 60  # seconds after which a message to a builder with nothing from it after it counts as waiting
DROPPED_SHOW = 7200  # seconds a message that Claude Code held and did not deliver stays in the status
LOOKS_DONE = 1800  # seconds idle with nothing left after which a builder's status says it looks done
AUTO_DONE = 4 * 3600  # seconds idle with nothing left, and nothing from its lead, after which the Kit archives it
TURN_RUNS = 'its turn runs'  # busy() when Claude Code's own record shows the builder in a turn
ONLY_AFTER = 45 * 60  # seconds after its start when a lead's only open builder, still at work, gets ONLY_ONE once
ONLY_ONE = '- Only this builder runs. Can another part start now, or does a part wait for you?'
MORE_PARTS = ('Can another part start now? Start a builder for each part that waits for nothing and shares no files '
              'with a part that runs.')
AUTO_EVERY = 600  # seconds between the minute check's full reads of one builder that may be done (idle_done())
DELIVERED = re.compile(r'releas|deliver|accept|allow|resum|sent', re.I)  # a hold's end state that let the message in
# gh by its path: the app runs the minute check with a PATH that has no Homebrew. STTARK_GH: tests, a stand-in
GH = os.environ.get('STTARK_GH') or load('notify').gh()
RULES_OFF = os.path.join(KIT, 'working-rules.off')  # the working rules switch is off (install-hooks.py)
SMALL_FILE = os.path.join(KIT, 'small-changes.json')  # the small changes that are live, for claude-builder --times
SMALL_PR = 20 * 60  # seconds after the person's prompt when a small change with no pull request is late
SMALL_LIVE = 30 * 60  # seconds after the person's prompt when a small change that is not live is late
SMALL_NEW = 10 * 60  # seconds after its builder got it in which nothing says to start a new builder for a late one
SMALL_NAME = 60  # a small change's name is cut to this
SMALL_KEEP = 180 * 86400  # seconds a small change that is live stays in SMALL_FILE
SMALL_OPEN = 7 * 86400  # seconds after the prompt when an open small change is dropped: nobody waits for it now
SMALL_TRIES = 3  # how many times the minute check tries to send its lead one message about a late small change
SMALL_FIELDS = 'number,url,state,createdAt,mergedAt,headRefName'  # what gh gives of a small change's pull request
PEER_LINE = 'Another Claude session sent a message:\n'  # what Claude Code puts before a claude-send in a conversation

BUILDER_USAGE = """usage: claude-builder <folder> <spec-file-or-text> [--work W] [--title T] [--lead <session>] [--model M]
       claude-builder --list [<folder>]
       claude-builder --done <builder> [--force]
       claude-builder --status [<builder>]
       claude-builder <folder> <spec-file-or-text> --small "<name>"
       claude-builder --live "<name>" | --drop "<name>" | --times [<days>]

Starts a builder: a new session on this Mac's Remote Control server, which works in <folder>, with the spec
in its first prompt (Sttark Claude Kit). The first prompt tells it that it is the builder and that its lead is
<session>, and to report with claude-send. Prints the new session's id, title and link when its Claude Code
runs.
  <spec-file-or-text>  a file with the spec, or the spec as text
  --work W             what the builder builds, in 2 to 4 words ("Roll count"): its title is
                       "<lead title> · W", or "<project> · W" when the lead has no title. When left out,
                       "Name sessions automatically" names the work from the spec and keeps "<lead title> · "
  --title T            the session's whole title, in place of the one above
  --lead <session>     the lead; this session when left out (same forms as claude-send)
  --model M            the builder's model: opus, sonnet or another line for its newest one, a name ("Opus 5.5") or
                       an id. When left out, the builder starts on this Mac's model for new sessions: Settings >
                       Model for new sessions in the Kit, the newest Opus unless the person changed it
Start one builder for each part that can run alone, all in the same turn. Larger parts that change the same
files share one; a small change can get its own. Another builder in the same repository is no reason to wait.
--list prints the builders the Kit started that are not archived, with the work, the lead and the model of each, only
those of the folder's repository when a folder is given, so a lead knows of the other work in it.
--done archives a builder the Kit started, when its work is done. <builder> takes the forms of claude-send.
Run it in the same turn as the builder's last report: when only its turn still runs, the Kit archives it when
that turn ends (new work before then, or a message to it, cancels that). It refuses while the builder has
other work (agents or background commands, a prompt the Kit typed in and not yet answered, an open
claude-wait, a question to the person, a small change not reported live); --force skips that check and archives it now.
--status prints the builder's real state, from its conversation and the Kit: its model, in a turn or idle and since
when, its agents, background commands and Monitors, the last 3 things it said, its last report to its lead,
the messages that wait and why, and its open pull requests. Without <builder>: each builder of this session.
Use it for status, never the Kit's log or a queue.
--small says that the spec is a small change that the person waits for (words, a look, a control, one value, one
clear fault). It must be live in less than 30 minutes from the person's prompt, so the Kit times it, shows it in
this session's status, and tells this session when it is late. When a builder is late, use the same name again for a
new builder: the time goes on, and the Kit tells the first builder to stop. The builder ends it with claude-send --live.
This session can end it with --live "<name>", or take it out of the list and the times with --drop "<name>", also when
it is live.
--times prints how long the small changes of the last 30 days (or <days>) took, for each repository."""

SEND_USAGE = """usage: claude-send <session> <text-or-file>
       claude-send --small "<name>" <builder> <spec-file-or-text>
       claude-send --live "<name>" <lead> <text-or-file>

Sends a message to another Claude Code session as a new prompt, through Claude (Sttark Claude Kit). Its first
line names this session, so the receiver knows the message is from a session, not from the person. A session
in a turn gets it in that turn; an idle one starts a turn. One that shows the person a question card reads it when
the person answers, or 10 minutes after the card came up at the latest. Exits 1 when it cannot go, or when Claude Code
holds it, with the reason.
  <session>       a session id, a cse_ or session_ id, a unique start of one (6 or more characters), or a
                  session's full name
  <text-or-file>  a file with the message, or the message as text
  --small "<name>"  the message gives the builder a small change that the person waits for. The Kit times it from
                  the person's prompt and tells this session when it is late. The same name again, with another
                  builder, moves it there: the time goes on, and the Kit tells the first builder to stop
  --live "<name>"  the message reports that small change live, and the Kit ends its time. claude-builder --live
                  "<name>" ends it with no message"""


class Bad(Exception):
    pass


def log(line):
    e.log('builder ' + line)


def one_line(s, n=80):
    s = re.sub(r'\s+', ' ', s or '').strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def text_arg(x):
    """The text of an argument that is a file's path, or the argument itself."""
    p = os.path.expanduser(x)
    if os.path.isfile(p):
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read()
    return x


def api():
    """The sessions API (set-session-effort.py)."""
    return e.sse()


# --- sessions ------------------------------------------------------------------------------------------------------

def session(who):
    """{sid, cse, title, transcript} of the session `who` names ('.' or '' for this one), in the forms that
    claude-limit-mode takes (limit-hook.py resolve()). Raises Bad."""
    lh = load('limit-hook')
    s = e.peek()
    try:
        sid, cse = lh.resolve(who or '.', s)
    except lh.Bad as x:
        raise Bad(str(x))
    x = (s.get('sessions') or {}).get(cse) or {} if cse else {}
    if cse and not x.get('title'):  # a builder made moments ago: its record has the title too
        for b in (s.get('builders') or {}).values():
            if b.get('cse') == cse:
                x = dict(x, title=b.get('title'))
    return {'sid': sid or '', 'cse': cse or '', 'title': (x.get('title') or '').strip(),
            'transcript': x.get('transcript') or ''}


def url_of(cse):
    return 'https://claude.ai/code/session_' + cse.split('_', 1)[-1]


def name_of(x):
    return '"%s" (%s)' % (x['title'], x['cse']) if x['title'] else x['cse'] or x['sid']


def hold_of(cse, mid):
    """Claude Code's newest peer_message_hold event for message `mid` in session `cse` (its payload), or None."""
    for ev in api().events(cse, 50):
        p = ev.get('payload') or {}
        if p.get('type') == 'system' and p.get('subtype') == 'peer_message_hold' and p.get('message_uuid') == mid:
            return p
    return None


def held(cse, mid, wait):
    """Read the session's events for up to `wait` seconds: the cause when Claude Code holds message `mid`, else ''.
    Raises when the events can't be read."""
    end = time.time() + wait
    while True:
        h = hold_of(cse, mid)
        if h and h.get('state') == 'held':
            return h.get('cause') or 'no cause given'
        if time.time() >= end:
            return ''
        time.sleep(POLL)


def behind_card(who, until):
    """Why a message waits behind the question card of session `who` (cards.py)."""
    return '%s has a question card open for the person. It reads the message when the person answers, or at %s at the latest.' % (
        who, e.hm(until))


# --- claude-send ---------------------------------------------------------------------------------------------------

def sender_line(me):
    """The first line of a message: which session sent it, and how to answer."""
    if me and me.get('cse'):
        return ('%s A message from the session %s, not from the person. Answer with claude-send %s "<message>".'
                % (MARK, name_of(me), me['cse']))
    return '%s A message from a command on this Mac, not from a session or the person.' % MARK


def into_copy(t, words):
    """Give the message to the copy that runs session `t` now, when a question card shows in it (cards.py put_in(): the
    message waits behind a card of the last 10 minutes, and closes an older one) or when it is a copy of the Kit's own (a
    message through the API would make the server start another copy, which takes the session over). What put_in() gives,
    or None: then the message goes through the API as it is."""
    tp = t.get('transcript') or ''
    if not tp or not os.path.exists(tp):
        return None
    c = e.cards()
    kind, _, _, waiting = c.live_copy(e, t['cse'], tp)
    if not waiting and kind != 'kit':
        return None
    try:
        return c.put_in(e, t['cse'], tp, words, {'title': t['title'], 'source': 'a message', 'session_url': url_of(t['cse'])},
                       others=True)
    except Exception as x:
        log(f'send   {t["cse"]} "{t["title"]}" could not take the message in its running copy: {x!r}'[:300])
        return None


def send(who, text, me=None, wait=None, small=None):
    """Post `text` to session `who` as a new prompt, with the sender's line first: ('sent' | 'held', Claude Code's
    cause of a hold or '', the session, with `read_by` when the message waits behind its question card: when it reads the
    message at the latest). `small`: the name of a small change that the message gives to a builder: its
    head goes after the sender's line, and it is recorded when the message went out. Raises Bad when it can't go."""
    if not text.strip():
        raise Bad('the message is empty')
    t = session(who)
    if not t['cse']:
        raise Bad('%s has no Remote Control link, so Claude cannot take a message for it' % name_of(t))
    if me is None:
        try:
            me = session('.')
        except Bad:
            me = {}
    if me.get('cse') and me['cse'] == t['cse']:
        raise Bad('that is this session')
    rec = record_of(t)[1]
    if rec.get('done_at'):
        raise Bad('%s is a builder whose work is done: %s archived it. Start a new builder with claude-builder'
                  % (name_of(t), 'the Kit' if rec.get('kit_done') else 'its lead'))
    sender = me.get('title') or me.get('cse') or 'a command'
    plan = small_plan(small, me, t['cse'], rec) if small is not None else None
    words = sender_line(me) + ('\n' + small_head(plan) if plan else '') + '\n\n' + text.strip() + '\n'
    try:
        got = into_copy(t, words)
        code, mid, d = api().say(t['cse'], words) if not got else (
            got['code'], got['mid'], got['d']) if got['how'] == 'posted' else (200, '', {})
    except Exception as x:
        log(f'send   {t["cse"]} "{t["title"]}" could not get a message from {sender}: {x!r}'[:300])
        raise Bad('Claude could not be reached: %s' % one_line(str(x), 160))
    if not 200 <= code < 300:
        why = 'Claude refused the message (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160))
        log(f'send   {t["cse"]} "{t["title"]}" could not get a message from {sender}: {why}')
        raise Bad(why)
    if got and got.get('until'):
        t = dict(t, read_by=got['until'])
    if plan:  # also when Claude Code holds it: the person still waits
        small_save(plan, t['cse'], mid)
    if rec.get('done_pending'):  # a message is new work: its lead's next --done decides again
        drop_pending(t['cse'], 'it got a message from %s' % sender)
    cause = unsure = ''
    try:
        cause = held(t['cse'], mid, SEND_WAIT if wait is None else wait) if mid else ''
    except Exception as x:
        unsure = f'; its events could not be read: {x!r}'[:200]
    if not cause:
        log(f'send   {t["cse"]} "{t["title"]}" got a message from {sender}{unsure}'
            + (f'; it waits behind its question card, until {e.hm(t["read_by"])} at the latest' if t.get('read_by') else ''))
        if plan:
            small_stop(plan['id'], me)
        return 'sent', '', t
    line = 'Claude Code holds the message from %s to %s, so it does not get it now. Claude Code\'s reason: %s.' % (
        sender, name_of(t), cause)
    now = time.time()
    with e.state() as s:  # claude-builder --status and the lead's prompt hook name it while it waits
        h = s.setdefault('held', {})
        for k in [k for k, x in h.items() if now - (x or {}).get('at', 0) > HELD_KEEP]:
            h.pop(k)
        h[mid] = {'to': t['cse'], 'to_title': t['title'], 'from': me.get('cse') or '', 'from_title': me.get('title') or '',
                  'cause': cause, 'at': now}
    try:
        e.tell('A message waits: %s' % (t['title'] or t['cse']), line, t['title'] or t['cse'], t['cse'])
        told = 'the Kit told you'
    except Exception as x:
        told = f'the Kit could not tell you: {x!r}'[:160]
    log(f'held   {t["cse"]} "{t["title"]}" Claude Code holds a message from {sender} ({cause}); {told}')
    return 'held', cause, t


def send_opts(args):
    """The options of claude-send, anywhere in its arguments: (the name after --small or None, the name after --live or
    None, the other arguments). Only a separate argument counts, never words inside the message. A name left out at
    the end is ''."""
    args = [y for x in args for y in (('--live', x[len('--live='):]) if x.startswith('--live=') else (x,))]
    out = []
    for name in ('--small', '--live'):
        v = None
        if name in args:
            i = args.index(name)
            v = args[i + 1] if i + 1 < len(args) else ''
            del args[i:i + 2]
        out.append(v)
    return out[0], out[1], args


def send_main(args):
    if not args or args[0] in ('-h', '--help', 'help'):
        print(SEND_USAGE)
        return 0 if args else 2
    small, live, args = send_opts(args)
    try:
        me = session('.')
    except Bad:
        me = {}
    mine = small_of(me.get('cse'))
    if live is not None and len(args) == 1:  # the name or the lead was left out
        x = small_match(live, mine)
        live, args = (live, [x['lead']] + args) if x else ('', [live] + args)
    if len(args) < 2:
        print(SEND_USAGE, file=sys.stderr)
        return 2
    text = text_arg(' '.join(args[1:]))
    try:
        res, cause, t = send(args[0], text, me, small=small)
    except Bad as x:
        print('claude-send: %s' % x, file=sys.stderr)
        return 1
    if res == 'held':
        print('claude-send: Claude Code holds the message to %s, so it does not get it now. Claude Code\'s reason: %s. '
              'The Kit told the person.' % (name_of(t), cause), file=sys.stderr)
    elif t.get('read_by'):
        print('Sent, and it waits: %s' % behind_card(name_of(t), t['read_by']))
    else:
        print('Sent: the message went to %s as a new prompt.' % name_of(t))
    if live is not None:
        print(live_said(live, mine, me.get('cse'), text))
    elif small is not None:
        print(small_said(me.get('cse'), t['cse'], small))
    else:
        left = [x for x in mine if x['builder'] == me.get('cse') and x['lead'] == t['cse']]
        if left:
            print('Not live yet: %s. When %s is live, run: %s' % (
                small_names(left), 'it' if len(left) == 1 else 'one of them', small_command(left[0])))
    return 1 if res == 'held' else 0


# --- claude-builder ------------------------------------------------------------------------------------------------

def repo_of(folder):
    """The repository a folder is in (same-work.py repo(): a worktree counts as its main checkout), else ''."""
    try:
        return load('same-work').repo(folder) or ''
    except Exception:
        return ''


def project_of(folder):
    r = repo_of(folder)
    return os.path.basename(r.rstrip('/')) if r else os.path.basename(folder.rstrip('/')) or 'Project'


def title_start(lead, folder):
    """The start of a builder's title: "<lead title> · " (the lead's title cut to LEAD_CHARS, effort-hook.py
    lead_start()), else "<project> · "."""
    return e.lead_start((lead or {}).get('title')) or '%s · ' % project_of(folder)


def work_in(work, lead_title):
    """The work in a builder's title: SAME_WORK when the work name is the lead's title (whole, or as cut in the
    start), so a title is never "<lead title> · <lead title>"."""
    same = {one_line(t, 200).casefold() for t in (lead_title, one_line(lead_title, LEAD_CHARS)) if t}
    return SAME_WORK if one_line(work, 200).casefold() in same else work


def default_title(lead, folder, work=''):
    """"<lead title> · <work>", else "<project> · <work>" (work_in()); NEW_WORK when no work is given."""
    return title_start(lead, folder) + (work_in(one_line(work, WORK_CHARS), (lead or {}).get('title')) or NEW_WORK)


def taken(lead, me='', s=None):
    """The titles of the open builders of the lead `lead` ('' for none), but the builder `me`."""
    s = s if s is not None else e.peek()
    sessions = s.get('sessions') or {}
    out = set()
    for b in (s.get('builders') or {}).values():
        c = b.get('cse')
        x = sessions.get(c) or {}
        if (not c or c == me or b.get('done_at') or (b.get('lead') or '') != (lead or '')
                or (x.get('app') or {}).get('archived')):
            continue
        out.add(x.get('title') or b.get('title') or '')
    return out


def unique(title, taken):
    """`title`, or with " 2", " 3" … after it when another open builder of the same lead has it (taken())."""
    taken = {x.casefold() for x in taken}
    t, n = title, 2
    while t.casefold() in taken:
        t, n = '%s %d' % (title, n), n + 1
    return t


def follow(lead, title, why):
    """The lead `lead` (a cse id) has the new title `title` (`why`, for the log: the name hook, or the person in the
    Claude app). Each of its open builders takes "<new lead title> · <its work>" (work_in()), unique among the lead's
    open builders, oldest first: in its record (title, lead_title, start, work; the old title goes in `was`), its
    session and auto_names, and in the Claude app (the sessions API). A title on the server in the Kit's form, "<the
    lead's title, now or before> · <work>" (effort-hook.py builder_form()), counts as the Kit's, also when the lead or
    the person set it by hand: the record takes it first (adopt()). Left alone, but for lead_title: a builder with a
    whole title from --title (no start), and one with another title on the server, as after the person's rename (none
    that the Kit gave it, effort-hook.py kit_titles(), and not in the Kit's form). Each is a line in the log, with whose
    name it is (own_name()). Returns [(cse, old title, new title)]."""
    title = one_line(title, 200)
    if not lead or not title:
        return []
    start, now, out, kept, took = title_start({'title': title}, ''), time.time(), [], [], []
    with e.state() as s:
        sessions = s.setdefault('sessions', {})
        auto = s.setdefault('auto_names', {})
        mine = sorted((b for b in (s.get('builders') or {}).values()
                       if b.get('cse') and (b.get('lead') or '') == lead and not b.get('done_at')
                       and not ((sessions.get(b['cse']) or {}).get('app') or {}).get('archived')),
                      key=lambda b: b.get('at', 0))
        if all(b.get('lead_title') == title for b in mine):
            return []  # its builders have this title already
        go, taken_ = [], set()
        for b in mine:
            x = sessions.get(b['cse']) or {}
            server = x.get('server_title') or ''
            form = e.builder_form(s, b['cse'], server, (title,)) if server not in e.kit_titles(s, b['cse']) else None
            if form:
                took.append((b['cse'], adopt(s, b, form), server))
            b['lead_title'] = title
            if b.get('start') and not (server and server not in e.kit_titles(s, b['cse'])):
                go.append(b)
            else:
                kept.append((b['cse'], server or x.get('title') or b.get('title') or '',
                             'its whole title is from --title' if not b.get('start') else 'the person named it'
                             if e.own_name(s, b['cse']) else 'its title is not from the Kit'))
                taken_.add(kept[-1][1])
        for b in go:
            old, was = b.get('title') or '', b['start']
            work = old[len(was):] if old.startswith(was) else b.get('work') or NEW_WORK
            new = unique(start + work_in(work, title), taken_)
            taken_.add(new)
            b['start'] = start
            if new == old:
                continue
            if b.get('work'):  # '' until the name hook names the work of a builder with no --work
                b['work'] = new[len(start):]
            b['was'] = ([t for t in b.get('was') or [] if t != old] + [old])[-WAS_KEEP:]
            b['title'] = new
            sessions.setdefault(b['cse'], {}).update(title=new, title_at=now)
            if auto.get(b['cse']) == old:
                auto[b['cse']] = new
            out.append((b['cse'], old, new))
    for cse, old, server in took:
        log(f'follow {cse} takes "{server}" as its title from the Kit, not "{old}": it has the Kit\'s form, set by '
            f'hand')
    for cse, t, whose in kept:
        log(f'follow {cse} keeps "{t}": {whose}; its lead {lead} is now "{title}" ({why})')
    for cse, old, new in out:
        try:
            api().rename(cse, new)
            log(f'follow {cse} "{old}" -> "{new}": its lead {lead} is now "{title}" ({why})')
        except Exception as x:
            log(f'follow {cse} "{old}" -> "{new}": its lead {lead} is now "{title}" ({why}); the Claude app could not '
                f'be told: {one_line(repr(x), 160)}')
    return out


def adopt(s, b, form):
    """Under the state lock: builder `b` has a title on the server in the Kit's form (`form`, effort-hook.py
    builder_form(): (lead title, start, work)) that is not the one in its record, as its lead or the person set it by
    hand. Its record takes it as the Kit's: title, start, work and lead_title, and its old title goes in `was`, since
    Claude Code on this Mac may still have it. Returns the old title."""
    lead_title, start, work = form
    old = b.get('title') or ''
    if old and old != start + work:
        b['was'] = ([t for t in b.get('was') or [] if t != old] + [old])[-WAS_KEEP:]
    b.update(title=start + work, start=start, work=work, lead_title=lead_title)
    return old


def realign():
    """Once (`builders_realigned` in the state file): each open builder whose title on the server has the Kit's form
    (effort-hook.py builder_form()) but is not the title in its record, as a lead renamed its builders by hand before
    builders followed their lead, takes that title in its record (adopt()), so it follows its lead from now on. Its
    title on the server comes from the sessions API, else from the Kit's last read. When a read fails, it goes again
    at the next minute check. Returns [(cse, old title, new title)]."""
    s = e.peek()
    if s.get('builders_realigned'):
        return []
    read, failed, out = {}, False, []
    for b in (s.get('builders') or {}).values():
        if b.get('cse') and not b.get('done_at'):
            try:
                read[b['cse']] = (api().session(b['cse']).get('title') or '').strip()
            except Exception:
                failed = True
    with e.state() as s:
        for b in (s.get('builders') or {}).values():
            if not b.get('cse') or b.get('done_at'):
                continue
            x = s['sessions'].setdefault(b['cse'], {})
            server = read.get(b['cse']) or x.get('server_title') or ''
            form = e.builder_form(s, b['cse'], server) if server not in e.kit_titles(s, b['cse']) else None
            if form:
                out.append((b['cse'], adopt(s, b, form), server))
                x.update(title=server, server_title=server)
        if not failed:
            s['builders_realigned'] = time.time()
    for cse, old, new in out:
        log(f'follow {cse} takes "{new}" as its title from the Kit, not "{old}": it has the Kit\'s form, set by hand '
            f'before builders followed their lead')
    return out


def where_line(folder, start):
    """The first line of a builder's first prompt: where it works. The server starts it in its own folder."""
    return ('%s Work in %s. This session starts in %s, so run cd %s first, and read the CLAUDE.md and AGENTS.md '
            'there: they do not load by themselves here.' % (MARK, folder, start or 'the server\'s folder',
                                                              shlex.quote(folder)))


def first_prompt(lead, spec, small=''):
    head = '%s You are the builder. Load the sttark-lead-and-builder skill. ' % MARK
    if lead and lead.get('cse'):
        head += 'Your lead is the session %s; report to it with claude-send %s "<message>".' % (name_of(lead), lead['cse'])
    else:
        head += 'You have no lead session; report to the person.'
    return head + ('\n' + small if small else '') + '\n\n' + spec.strip() + '\n'


SERVER = re.compile(r'(^|\s)claude (rc|remote-control)(\s|$)')


def server_pid(rows=None):
    """The pid of this Mac's Remote Control server (`claude rc`), or 0."""
    for pid, _, command in rows if rows is not None else e.ps_rows():
        if e.is_claude(command) and SERVER.search(' '.join(['claude'] + command.split()[1:])):
            return pid
    return 0


def server_folder(pid):
    """The folder the server runs in, where it starts each session (lsof), or ''."""
    try:
        out = subprocess.run(['/usr/sbin/lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], capture_output=True,
                             text=True, timeout=10).stdout
    except Exception:
        return ''
    return next((l[1:] for l in out.splitlines() if l.startswith('n/')), '')


def server():
    """(environment id, the server's folder) of this Mac's Remote Control server: of the envs keep() learned
    (keep.envs), the one whose server runs a session now, else the one with the newest session. Raises Bad."""
    pid = server_pid()
    if not pid:
        raise Bad('no Remote Control server runs on this Mac')
    envs = list((e.peek().get('keep') or {}).get('envs') or [])
    if not envs:
        raise Bad('the Kit has not learned this Mac\'s server yet: it does at its next check, in a minute')
    env = envs[0]
    if len(envs) > 1:
        running = e.server_chats(e.processes()) or {}
        try:
            chats = [c for c in e.open_chats() if c.get('environment_id') in envs
                     and c.get('environment_kind') == 'bridge']
        except Exception as x:
            raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
        chats.sort(key=lambda c: (c['id'] in running, c.get('last_event_at') or ''), reverse=True)
        env = chats[0].get('environment_id') if chats else env
    return env, server_folder(pid)


def child(cse, rows=None):
    """The pids of the server's Claude Code for session `cse` (--sdk-url .../sessions/<cse>)."""
    return sorted(p for p, kind in e.copies(cse, '', rows).items() if kind == 'server')


@functools.lru_cache(None)
def session_model():
    return load('session-model')


def model_of(b, tp):
    """The name of the model that a builder runs on ("Opus 5.5"): that of its newest answer in its record, else the one
    it was started with (--model), else ''."""
    found = re.findall(rb'"model": ?"(claude-[^"]+)"', e.tail_bytes(tp, 1024 * 1024)) if tp else []
    mid = found[-1].decode('utf-8', 'replace') if found else b.get('model') or ''
    return session_model().label(mid) if mid else ''


def record_of(t, s=None):
    """(key, record) of the builder that session `t` (session()) is, or ('', {}) when the Kit did not start it. A
    builder on the server is kept under its cse id; one from before, a Kit copy, under its conversation's id."""
    for k, b in ((s if s is not None else e.peek()).get('builders') or {}).items():
        if (t.get('cse') and b.get('cse') == t['cse']) or (t.get('sid') and k == t['sid']):
            return k, b
    return '', {}


def on_server(b):
    return b.get('kind') == 'server'


def runs(key, b, rows=None):
    """Whether a Claude Code process runs the builder now: the server's child, or an old builder's Kit copy."""
    cid = '' if on_server(b) else key
    return bool(e.copies(b.get('cse') or '', cid, rows)) or bool(cid and e.screen_ids('kit-' + cid[:8]))


def builders(folder=''):
    """The builders the Kit started, not archived and not done, newest first: [(key, record, what runs)]. With
    `folder`, only those in its repository (or in the folder itself when it is in none)."""
    s = e.peek()
    sessions = s.get('sessions') or {}
    want = (repo_of(folder) or os.path.realpath(folder)) if folder else ''
    rows = e.ps_rows()
    out = []
    for k, b in (s.get('builders') or {}).items():
        if b.get('done_at') or not b.get('cse'):  # its lead archived it (--done), or an old one that never connected
            continue
        x = sessions.get(b['cse']) or {}
        if (x.get('app') or {}).get('archived'):
            continue
        if want and (b.get('repo') or b.get('folder')) != want:
            continue
        on = runs(k, b, rows)
        if on_server(b):
            what = 'runs' if on else 'on the server, no Claude Code now'
        else:
            kept = b['cse'] in ((s.get('keep') or {}).get('alone') or {})
            what = 'runs' if on else 'stopped, the Kit starts it again' if kept else 'stopped'
        out.append((k, dict(b, title=x.get('title') or b.get('title') or ''), what))
    return sorted(out, key=lambda r: -r[1].get('at', 0))


def list_main(args):
    folder = os.path.realpath(os.path.expanduser(args[0])) if args else ''
    found = builders(folder)
    if not found:
        print('No builder' + (' for %s' % folder if folder else '') + '. Start one with claude-builder.')
        return 0
    sessions = e.peek().get('sessions') or {}
    for k, b, on in found:
        work = b.get('work') or ''  # --work, or the name hook's name for it
        lead = b.get('lead') or ''
        lt = (sessions.get(lead) or {}).get('title') or b.get('lead_title') or ''
        model = model_of(b, transcript_of(b, sessions.get(b['cse']) or {}, []))
        print('%s  %s  %s  %s\n    work %s, lead %s, folder %s, model %s, started %s' % (
            b['cse'], b['title'], on, url_of(b['cse']), '"%s"' % work if work else 'not named yet',
            ('"%s" (%s)' % (lt, lead) if lt else lead) or 'none', b.get('folder') or '', model or 'not known yet',
            time.strftime('%a %-d %b %-I:%M %p', time.localtime(b.get('at', 0)))))
    return 0


def reading(key, b, tp, rows=None):
    """What the Kit reads of a builder on this Mac now, with no request: {'pids': the Claude Code processes that run
    it (copies()), 'status': Claude Code's own status of the copy (~/.claude/sessions/<pid>.json: 'idle', 'busy', ...;
    '' with no record), 'since': when that status began (its statusUpdatedAt), 'waiting': what it waits on from the
    person, 'work': its agents, background commands and Monitors (copy_work(); None when they can't be read), 'typed':
    the time of a prompt the Kit typed into it with no answer (when a wait brought it back), 'waits': its open
    claude-waits}."""
    cse = b.get('cse') or ''
    cid = '' if on_server(b) else key
    rows = rows if rows is not None else e.ps_rows()
    out = {'pids': sorted(e.copies(cse, cid, rows)), 'status': '', 'since': 0, 'waiting': '', 'work': None,
           'typed': 0, 'waits': []}
    for pid in out['pids']:
        r = e.copy_record(pid)
        status, waiting = str(r.get('status') or ''), str(r.get('waitingFor') or '')
        if status or waiting:
            out.update(status=status, waiting=waiting, since=(r.get('statusUpdatedAt') or 0) / 1000.0)
        if waiting or (status and status != 'idle'):
            break
    try:
        out['work'] = e.copy_work(tp, cse, None, rows)[0] if tp else None
    except Exception as x:
        log(f'error  {cse} could not read what runs in it: {x!r}'[:300])
    s = e.peek()
    for r in e.typed_list(cse, s) if cse else []:
        if not r.get('lost') and (not tp or e.typed_state(tp, r)[0] != 'answered'):
            out['typed'] = r.get('at', 0)
            break
    out['waits'] = [x for x in (s.get('waits') or {}).values() if cse and x.get('cse') == cse and x.get('stage') != 'back']
    return out


def busy(key, b, tp, rows=None):
    """Why the builder is not idle, in words, or []: its turn runs (TURN_RUNS) or it waits on the person, its agents,
    background commands or Monitors run, a prompt the Kit typed into it has no answer, or it has an open claude-wait
    (reading(), busy_of())."""
    return busy_of(reading(key, b, tp, rows))


def busy_of(r):
    """busy() of a reading() already made."""
    out = []
    if r['waiting']:
        out.append('it waits on the person (%s)' % r['waiting'])
    elif r['status'] and r['status'] != 'idle':
        out.append(TURN_RUNS)
    if e.work_ids(r['work']):
        out.append(e.work_words(r['work']))
    if r['typed']:
        out.append('it has not answered the prompt the Kit typed in at %s' % e.hm(r['typed']))
    if r['waits']:
        out.append('it has %d open claude-wait%s' % (len(r['waits']), '' if len(r['waits']) == 1 else 's'))
    return out


def archive(cse):
    """Archive the session through the API: (True, '') when it is archived (409: it was already), else (False or
    None when Claude could not be reached, why)."""
    try:
        code, d = api().archive(cse)
    except Exception as x:
        return None, one_line(repr(x), 160)
    if 200 <= code < 300 or code == 409:
        return True, ''
    return False, 'HTTP %d: %s' % (code, one_line(str(d.get('error') or d), 160))


def done(who, force=False, kit='', pending=False):
    """--done: archive a builder whose work is done. Returns (title, cse, archived: True, False, None when Claude
    could not be reached, or 'pending', why). Raises Bad. When the only work is its turn (TURN_RUNS), as when the lead
    runs it in the same turn as the builder's last report, it is not archived now: its record gets `done_pending`
    {at, by: 'lead'}, and the minute check archives it when the turn ends (pending_done()); 'pending'. `kit`: why the
    Kit does it itself (idle_done()), not the lead: then the record gets `kit_done` too, for the lead's next status.
    `pending`: the minute check ends a lead's --done that waited for the turn's end. With `kit` or `pending`, an
    archive that fails leaves it open, to go again."""
    t = session(who)
    key, b = record_of(t)
    if not key:
        raise Bad('%s is not a builder that claude-builder started' % name_of(t))
    cse = b.get('cse') or t.get('cse') or ''
    title = t.get('title') or b.get('title') or ''
    try:
        me = session('.')
    except Bad:
        me = {}
    if (me.get('cse') and me['cse'] == cse) or (me.get('sid') and me['sid'] == key):
        raise Bad('that is this session: its lead archives a builder')
    if b.get('done_at'):
        raise Bad('"%s" is done already: %s archived it' % (title, 'the Kit' if b.get('kit_done') else 'its lead'))
    rows = e.ps_rows()
    tp = transcript_of(b, t, sorted(e.copies(cse, '' if on_server(b) else key, rows)))
    left = [x for x in small_all() if x['builder'] == cse]
    why = busy(key, b, tp, rows) + (['no --live report for its small change %s' % small_names(left)] if left else [])
    now = time.time()
    if why == [TURN_RUNS] and not force and not kit and not pending:
        with e.state() as s:
            rec = (s.get('builders') or {}).get(key)
            if rec is None or rec.get('done_at'):
                raise Bad('"%s" is done already' % title)
            rec['done_pending'] = {'at': now, 'by': 'lead'}
        cache = read_cache()  # the lead's next prompt reads its status again, with the pending archive
        if cse in cache:
            cache[cse] = {'prs': cache[cse].get('prs'), 'prs_at': cache[cse].get('prs_at', 0)}
            write_cache(cache)
        log(f'pend   {cse or key[:8]} "{title}" its lead ended it while its turn runs: the Kit archives it when the '
            f'turn ends')
        return title, cse, 'pending', ''
    if why and not force:
        raise Bad('"%s" still works: %s. Wait until it reports, or give --force' % (title, '; '.join(why)))
    with open(os.path.join(KIT, 'keep.lock'), 'w') as lock:  # keep() writes `keep` whole when it's done; wait for it
        fcntl.flock(lock, fcntl.LOCK_EX)
        with e.state() as s:
            # keep() never starts it again: an old builder, or one on the server that runs in a Kit copy now (after
            # claude-wait, or two wakes that brought nothing)
            alone = ((s.get('keep') or {}).get('alone') or {}).pop(cse, None) or {}
            s.setdefault('builders', {}).setdefault(key, b)['done_at'] = now
            asked = s['builders'][key].pop('done_pending', None)
            if kit:
                s['builders'][key]['kit_done'] = {'at': now, 'why': kit}
            waits = [k for k, x in (s.get('waits') or {}).items() if cse and x.get('cse') == cse]
            for k in waits:  # an open wait would bring it back
                s['waits'].pop(k)
    if cse:
        e.typed_edit(cse, lambda rs: [])  # nothing for it to answer: no "the session was archived" notice
        sw = load('same-work')
        with sw.record() as d:  # a message queued for it before would bring it back
            for k in [k for k, q in d['queue'].items() if (q.get('target') or {}).get('cse') == cse]:
                d['queue'].pop(k)
    # A Kit copy ends first (SIGKILL, which never archives), then the archive: an old builder's, or a server builder's
    # copy in a kit- screen (its conversation's id); the server ends its own child at the archive
    ctp = alone.get('transcript') or tp
    cid = key if not on_server(b) else os.path.basename(ctp)[:-len('.jsonl')] if ctp.endswith('.jsonl') else ''
    ended = []
    if cid:
        ended = e.end_copy(sorted(p for p, kind in e.copies(cse, cid, rows).items() if kind in ('kit', 'other')), rows)
        e.quit_screen('kit-' + cid[:8])
    archived, err = archive(cse) if cse else (False, 'it has no Remote Control link')
    again = bool(kit or pending) and not archived
    if again:  # the Kit's own archive, or a lead's that waited for the turn's end: open again, to go at a later check
        with e.state() as s:
            for k in ('done_at', 'kit_done'):
                s['builders'][key].pop(k, None)
            if pending and asked:
                s['builders'][key]['done_pending'] = asked
    log(f'done   {cse or key[:8]} "{title}" ' + (f'the Kit ended it: {kit}' if kit else 'its lead ended it')
        + (' at %s, when its turn ended' % e.hm(asked['at']) if pending and asked else '')
        + (f' with --force ({"; ".join(why)})' if why else '')
        + (f'; ended its Kit copy ({len(ended)} process{"es" if len(ended) != 1 else ""})' if ended else '')
        + ('; archived through the API' if archived else f'; not archived: {err}')
        + ('; it tries again at a later check' if again else '')
        + (f'; dropped {len(waits)} open wait(s)' if waits else ''))
    return title, cse, archived, err


def done_main(args):
    args = list(args)
    force = '--force' in args
    args = [a for a in args if a != '--force']
    if len(args) != 1:
        print(BUILDER_USAGE, file=sys.stderr)
        return 2
    try:
        title, cse, archived, err = done(args[0], force)
    except Bad as x:
        print('claude-builder: %s' % x, file=sys.stderr)
        return 1
    if archived == 'pending':
        print('"%s" ends its turn now; the Kit archives it when the turn ends.' % title)
        return 0
    if archived:
        print('Archived: "%s" (%s). The Kit does not start it again.' % (title, cse))
        return 0
    print('claude-builder: "%s" (%s) is done, and the Kit does not start it again, but Claude did not archive it: %s.'
          % (title, cse, err), file=sys.stderr)
    return 1


# --- claude-builder --status, and the lead's prompt hook ----------------------------------------------------------

def ago(t, now):
    """'under 1 min', '12 min', '2 h 5 min'."""
    m = int(max(0, now - t) // 60)
    if m < 1:
        return 'under 1 min'
    if m < 60:
        return '%d min' % m
    return '%d h %d min' % (m // 60, m % 60) if m % 60 else '%d h' % (m // 60)


def when(t, now):
    return '%s (%s ago)' % (e.hm(t), ago(t, now))


def at_of(ev):
    """An event's time as a Unix time: the API's created_at (ISO, UTC), or a number as it is."""
    v = ev.get('created_at')
    if isinstance(v, (int, float)):
        return float(v)
    return float(e.iso_time(v)) if isinstance(v, str) else 0.0


def blocks(p):
    """The content blocks of a user or assistant event's message; plain text is one text block."""
    c = (p.get('message') or {}).get('content')
    if isinstance(c, str):
        return [{'type': 'text', 'text': c}]
    return [x for x in c if isinstance(x, dict)] if isinstance(c, list) else []


def text_of(bl):
    return '\n'.join(x.get('text') or '' for x in bl if x.get('type') == 'text').strip()


def is_message(p):
    """A user event that is a message (a prompt, a claude-send), not a tool's result."""
    bl = blocks(p)
    return bool(text_of(bl)) and not any(x.get('type') == 'tool_result' for x in bl)


def to_names(to, x):
    """Whether `to`, a claude-send target, names session x ({cse, title}), in the forms claude-send takes."""
    to = to.strip()
    c = 'cse_' + to[len('session_'):] if to.startswith('session_') else to
    return bool(to and x.get('cse')) and (c == x['cse'] or (len(c) >= 6 and x['cse'].startswith(c))
                                          or to.lower() == (x.get('title') or '').strip().lower())


SEND_CALL = re.compile(r'(?:^|[\s;&|(])claude-send\s+')


def sent_by(command, to=None):
    """The message of a claude-send in a Bash command, when it goes to session `to` ({cse, title}; any session when
    None), else None: the text, a heredoc's text, or the text of the file it names."""
    m = SEND_CALL.search(command or '')
    if not m:
        return None
    rest = command[m.end():]
    try:
        words = shlex.split(rest)
    except ValueError:
        words = rest.split()
    n = next((i for i, w in enumerate(words) if w in ('&&', '||', ';', '|', '&') or re.match(r'\d?>', w)), len(words))
    _, live, words = send_opts(words[:n])
    if live is not None and len(words) == 1:  # the name or the lead was left out (send_main())
        words = [live if to is None or to_names(live, to) else to['cse']] + words
    if len(words) < 2 or (to is not None and not to_names(words[0], to)):
        return None
    text = ' '.join(words[1:]).strip()
    h = re.search(r'<<-?\s*[\'"]?(\w+)[\'"]?[^\n]*\n(.*?)\n\s*\1\b', text, re.S)
    if h:
        return h.group(2).strip()
    f = re.fullmatch(r'\$\(cat\s+([^)\s]+)\)', text)
    p = os.path.expanduser(f.group(1) if f else text)
    if p and '\n' not in p and os.path.isfile(p):
        try:
            return text_arg(p)[:2000].strip()
        except OSError:
            pass
    return text


def facts(evs, lead=None):
    """What a session's events (newest first, events()) tell, with no model: 'said', the last 3 texts it wrote,
    [(time, text)] newest first; 'report', (time, text) of its newest claude-send (a Bash call) to `lead` ({cse,
    title}; to any session when None); 'ended', when its newest turn ended (a result event); 'began', when the turn
    after that end began (its first message); 'unread', (time, text, uuid) of the oldest message to it with nothing
    from it after; 'holds', {message uuid: [time of its first hold, its newest state, cause]} from peer_message_hold;
    'messages', {uuid: (time, text)} of the messages to it."""
    f = {'said': [], 'report': None, 'ended': 0, 'began': 0, 'unread': None, 'holds': {}, 'messages': {}}
    answered = False
    for ev in evs:
        p = ev.get('payload') or {}
        t, kind = at_of(ev), p.get('type')
        if kind == 'assistant':
            answered = True
            for x in reversed(blocks(p)):
                if x.get('type') == 'text' and (x.get('text') or '').strip() and len(f['said']) < 3:
                    f['said'].append((t, x['text'].strip()))
                elif x.get('type') == 'tool_use' and x.get('name') == 'Bash' and not f['report']:
                    m = sent_by(str((x.get('input') or {}).get('command') or ''), lead)
                    if m:
                        f['report'] = (t, m)
        elif kind == 'result':
            answered = True
            f['ended'] = f['ended'] or t
        elif kind == 'user' and is_message(p):
            text = text_of(blocks(p))
            f['messages'][p.get('uuid') or ''] = (t, text)
            if not f['ended']:
                f['began'] = t
            if not answered and not text.startswith('<'):  # not Claude Code's own note, such as a task's end
                f['unread'] = (t, text, p.get('uuid') or '')
        elif kind == 'system' and p.get('subtype') == 'peer_message_hold' and p.get('message_uuid'):
            h = f['holds'].setdefault(p['message_uuid'], [t, p.get('state') or '', p.get('cause') or ''])
            if p.get('state') == 'held':
                h[0] = t
    return f


def report_in(tp, cse):
    """(time, text) of the newest message from session `cse` in a conversation's record (a claude-send it got: its
    first line names the sender), or None."""
    needle = ('(%s), not from the person' % cse).encode()
    for line in reversed(e.tail_bytes(tp, 4 * 1024 * 1024).split(b'\n') if tp and cse else []):
        if needle not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        text = text_of(blocks(d)) if d.get('type') == 'user' else ''
        text = text[len(PEER_LINE):] if text.startswith(PEER_LINE) else text
        if text.startswith(MARK + ' A message from the session') and needle.decode() in text.split('\n', 1)[0]:
            return e.iso_time(d.get('timestamp')) or 0, (text.split('\n', 1) + [''])[1].strip()
    return None


def sender_of(text):
    """Who sent a message, from its first line: '"<title>"', 'a session', or 'the person or the app'."""
    m = re.match(re.escape(MARK) + r' A message from the session "([^"]*)"', text or '')
    return '"%s"' % m.group(1) if m else 'a session' if (text or '').startswith(MARK + ' A message from') \
        else 'the person or the app'


def message_waits(cse, f, r, s, now, events_of):
    """The messages to or from builder `cse` that wait, [(since, words)], oldest first: one to it that Claude Code holds
    or held and did not deliver (peer_message_hold in its events, `f`), one that waits behind its question card (`waits` in the state file,
    cards.py), one it has not read UNREAD_AFTER on (and why),
    one from it that claude-send saw held (`held` in the state file) and that its target's events (`events_of(cse)`,
    None when they can't be read) still show held, and a prompt the Kit typed into it with no answer."""
    out, seen = [], set()

    def hold(t0, state, cause, words):
        if state == 'held':
            out.append((t0, '%s: Claude Code holds it (%s)' % (words, cause or 'no cause given')))
        elif not DELIVERED.search(state) and now - t0 < DROPPED_SHOW:
            out.append((t0, '%s did not arrive: its hold ended as "%s" (%s)' % (words, state, cause or 'no cause given')))
    for mid, (t0, state, cause) in f['holds'].items():
        seen.add(mid)
        hold(t0, state, cause, 'a message from %s to it' % sender_of(f['messages'].get(mid, (0, ''))[1]))
    u = f['unread']
    for n in ((s.get('cards') or {}).get(cse) or {}).get('waits') or [] if r['waiting'] else []:
        if n['needle']:  # not an agent or a command of its own
            out.append((n['at'], 'a message from %s to it has no answer: %s' % (
                sender_of(n['needle']), behind_card('it', n['until']).rstrip('.'))))
            if u and e.needle_of(u[1]) == n['needle']:
                u = None
    if u and u[2] not in seen and now - u[0] > UNREAD_AFTER:
        why = ('no Claude Code runs it now' if not r['pids'] else 'it waits on the person (%s)' % r['waiting']
               if r['waiting'] else 'its turn runs a step and has not read it yet' if r['status'] not in ('', 'idle')
               else 'Claude Code started no turn for it')
        out.append((u[0], 'a message from %s to it has no answer: %s' % (sender_of(u[1]), why)))
    for mid, x in sorted((s.get('held') or {}).items(), key=lambda kv: (kv[1] or {}).get('at', 0)):
        if mid in seen or (x or {}).get('from') != cse or now - x.get('at', 0) > HELD_KEEP:
            continue
        evs = events_of(x.get('to') or '')
        words = 'its message to "%s"' % (x.get('to_title') or x.get('to'))
        if evs is None:
            out.append((x['at'], '%s: Claude Code held it (%s); its state could not be read now' % (words, x.get('cause'))))
            continue
        h = facts(evs)['holds'].get(mid)
        if h:
            hold(h[0], h[1], h[2], words)
    if r['typed']:
        out.append((r['typed'], 'the prompt the Kit typed into it has no answer'))
    return sorted(out)


def gh_json(args, folder, timeout):
    """What gh prints as JSON, run in `folder`; None when it fails or takes longer than `timeout` seconds."""
    try:
        r = subprocess.run([GH] + args, cwd=folder or None, capture_output=True, text=True, timeout=timeout)
        return json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def named_in(prs, tp):
    """Those of the pull requests `prs` that the conversation `tp` names (a /pull/<n> link, or the branch after -b, -c
    or origin)."""
    data = e.tail_bytes(tp, 16 * 1024 * 1024)
    nums = {int(n) for n in re.findall(rb'/pull/(\d+)', data)}

    def its(p):
        br = (p.get('headRefName') or '').encode()
        return p.get('number') in nums or bool(br and re.search(
            rb'(?:-[bcB]|origin)\s+' + re.escape(br) + rb'(?![\w/.-])', data))
    return [p for p in prs if isinstance(p, dict) and its(p)]


def pulls(b, tp, timeout):
    """Its open pull requests, [(number, title)]: those of this Mac's GitHub user in its repository (gh pr list in its
    folder) that its conversation names (named_in()); all of them when its conversation can't be read. None when gh
    fails or takes longer than `timeout` seconds."""
    prs = gh_json(['pr', 'list', '--state', 'open', '--author', '@me', '--limit', '30', '--json',
                   'number,title,headRefName'], b.get('folder') or b.get('repo'), timeout)
    if not isinstance(prs, list):
        return None
    if tp and os.path.isfile(tp):
        prs = named_in(prs, tp)
    return [(p.get('number'), p.get('title') or '') for p in prs if isinstance(p, dict)]


def transcript_of(b, x, pids):
    """The builder's conversation record on this Mac: from the Kit's state, else the one Claude Code's own record of
    the copy that runs it names (~/.claude/projects/*/<sessionId>.jsonl); '' when there is none."""
    tp = b.get('transcript') or x.get('transcript') or ''
    if tp or not pids:
        return tp
    sid = str(e.copy_record(pids[0]).get('sessionId') or '')
    found = glob.glob(os.path.join(e.CLAUDE_DIR, 'projects', '*', sid + '.jsonl')) if sid else []
    return found[0] if found else ''


def in_turn(r, f):
    """Whether the builder's turn runs: Claude Code's own record of its copy (reading()), else its events (`f`)."""
    return bool(r['pids'] and (r['status'] not in ('', 'idle') or (not r['status'] and f['began'])))


def at_work(r, f):
    """Whether the builder works now: its turn runs, or an agent, background command or Monitor runs in it. Not while
    it waits on the person."""
    return not r['waiting'] and (in_turn(r, f) or bool(r['pids'] and e.work_ids(r['work'])))


def turn_words(r, f, now):
    """In a turn or idle, and since when: Claude Code's own record of its copy (reading()), with the times from its
    events (`f`), else from that record."""
    if not r['pids']:
        return 'No Claude Code runs it now; the server starts it at its next message.' + (
            ' Its last turn ended at %s.' % when(f['ended'], now) if f['ended'] else '')
    if r['waiting']:
        return 'It waits on the person (%s)%s.' % (r['waiting'], ' since %s' % when(r['since'], now) if r['since'] else '')
    busy_ = in_turn(r, f)
    since = (f['began'] or r['since']) if busy_ else (f['ended'] or r['since'])
    return ('In a turn' if busy_ else 'Idle') + (' since %s' % when(since, now) if since else '') + '.'


def idle_since(r, f):
    """When the builder's last turn ended, while it is idle now (no turn, no question to the person, no message after
    its last turn), else 0: from its events (`f`, facts()), else Claude Code's own record of its copy (reading())."""
    if r['waiting'] or f['began'] or (r['pids'] and r['status'] not in ('', 'idle')):
        return 0
    return f['ended'] or (r['since'] if r['pids'] else 0)


def left_in(r, waits, prs, small=()):
    """What keeps an idle builder from done, in words, [] when nothing does: an agent, background command or Monitor
    at work, an open claude-wait, a message that waits (message_waits()), an open pull request, one of those that
    could not be read, or an open small change (`small`)."""
    out = []
    if r['work'] is None:
        out.append('what runs in it could not be read')
    elif e.work_ids(r['work']):
        out.append(e.work_words(r['work']))
    if r['waits']:
        out.append('an open claude-wait')
    if waits:
        out.append('a message that waits')
    if prs is None:
        out.append('its pull requests could not be read')
    elif prs:
        out.append('an open pull request')
    if small:
        out.append('an open small change')
    return out


def lead_sent(cse, lead, f, s):
    """When the lead `lead` last sent builder `cse` a message, as far as its events (`f`, facts()) and the state file's
    `held` show; 0 for none. A message Claude Code held, with no sender known, counts too."""
    needle = '(%s), not from the person' % lead
    times = [t for t, text in f['messages'].values() if lead and needle in text.split('\n', 1)[0]]
    times += [h[0] for mid, h in f['holds'].items() if mid not in f['messages']]
    times += [x.get('at', 0) for x in (s.get('held') or {}).values() if x.get('to') == cse and x.get('from') == lead]
    return max(times, default=0)


def work_line(work, now, cut):
    """Its agents, background commands and Monitors at work, with their names and ages (copy_work())."""
    if work is None:
        return 'What runs in it could not be read.'
    parts = []
    for key, one in (('agents', 'agent'), ('commands', 'background command'), ('monitors', 'Monitor')):
        items = work.get(key) or []
        if items:
            names = ', '.join('"%s"%s' % (one_line(w.get('what') or w.get('id') or '', cut).replace('"', "'"),
                                          ' (%s)' % ago(w['start'], now) if w.get('start') else '') for w in items[:4])
            parts.append('%d %s%s: %s%s' % (len(items), one, '' if len(items) == 1 else 's', names,
                                            ', ...' if len(items) > 4 else ''))
    return ('At work: %s.' % '; '.join(parts)) if parts else 'No agent, background command or Monitor runs in it.'


def status(key, b, full=True, timeout=STATUS_TIME, prs=False, lead_tp='', now=None):
    """The builder's real state: {'lines': its status, the first line names it; 'prs': its open pull requests, or None
    when gh failed; 'waits': [(since, words)] of its messages that wait; 'idle': since when it is idle (idle_since(),
    0 when it is not or its events could not be read); 'works': it is at work (at_work()); 'left': what keeps it from
    done (left_in()); 'lead_sent': when its lead last sent it a message (lead_sent()); for small_why(): 'now', its turn
    and what is at work in words, 'held', {message uuid: cause} of those to it that Claude Code holds, and 'unread',
    [[since, why]] of one it did not read}. The first line names its model too (model_of()). The other lines: the messages that
    waited longer than WAIT_LONG first, with the reason; in a turn or idle, and since when, and the agents, background
    commands and Monitors at work; the last 3 things it said, with times; its last report to its lead; the other
    messages that wait; its open pull requests; and, when it is idle LOOKS_DONE or more with nothing left, that it looks
    done, unless the person brought it back from the archive (`unarchived_at`). From its events (one request), Claude Code's records on this Mac
    (reading()), the state file, its lead's record (`lead_tp`, else the Kit's), and gh at the same time (`prs`, a list already read,
    skips it); each request takes at most `timeout` seconds. `full`: whole lines for the command; else short ones for
    the prompt hook."""
    now = now or time.time()
    s = e.peek()
    cse = b.get('cse') or ''
    x = (s.get('sessions') or {}).get(cse) or {}
    title = x.get('title') or b.get('title') or ''
    rows = e.ps_rows()
    tp = transcript_of(b, x, [] if b.get('done_at') else sorted(e.copies(cse, '' if on_server(b) else key, rows)))
    model = model_of(b, tp)
    lines = ['Builder "%s" (%s), in %s%s:' % (title, cse, os.path.basename((b.get('repo') or b.get('folder') or '').rstrip('/')),
                                              ', on ' + model if model else '')]
    if b.get('done_at'):
        kit = b.get('kit_done') or {}
        return {'lines': lines + ['- Done: %s at %s%s.' % ('the Kit archived it' if kit else 'its lead archived it',
                                                            when(b['done_at'], now), ': ' + kit['why'] if kit else '')],
                'prs': [], 'waits': [], 'idle': 0, 'works': False, 'left': [], 'lead_sent': 0, 'now': '', 'held': {},
                'unread': []}
    lead = {'cse': b.get('lead') or '', 'title': b.get('lead_title') or ''} if b.get('lead') else None
    pool = ThreadPoolExecutor(3)
    asked = pool.submit(api().events, cse, STATUS_EVENTS, timeout) if cse else None
    pr_job = pool.submit(pulls, b, tp, timeout) if prs is False else None
    r = reading(key, b, tp, rows)
    try:
        evs, err = (asked.result() if asked else []), ''
    except Exception as y:
        evs, err = [], one_line(str(y) or type(y).__name__, 120)
    f = facts(evs, lead)
    other = {}

    def events_of(c):
        if c not in other:
            try:
                other[c] = api().events(c, 50, timeout) if c else None
            except Exception:
                other[c] = None
        return other[c]
    waits = message_waits(cse, f, r, s, now, events_of)
    got = report_in(lead_tp or ((s.get('sessions') or {}).get(b.get('lead') or '') or {}).get('transcript') or '', cse)
    report = max([y for y in (f['report'], got) if y], key=lambda y: y[0], default=None)
    prs = pr_job.result() if pr_job else prs
    pool.shutdown(wait=False)
    cut = 400 if full else 110
    for t0, words in waits:
        if now - t0 > WAIT_LONG:
            lines.append('- A message waits %s, more than %d min: %s; since %s.' % (
                ago(t0, now), WAIT_LONG // 60, words, e.hm(t0)))
    open_waits = len(r['waits'])
    lines.append('- %s %s%s' % (turn_words(r, f, now), work_line(r['work'], now, 200 if full else 50),
                                ' It has %d open claude-wait%s.' % (open_waits, '' if open_waits == 1 else 's')
                                if open_waits else ''))
    if b.get('done_pending'):
        lines.append('- Archives when its turn ends: its lead ran claude-builder --done at %s.'
                     % e.hm(b['done_pending'].get('at') or now))
    if err:
        lines.append('- Its conversation could not be read now (%s), so what it said and its messages are not here.' % err)
    elif f['said'] and full:
        lines.append('- What it said last, newest last:')
        lines += ['    %s: %s' % (e.hm(t), one_line(text, cut)) for t, text in reversed(f['said'])]
    elif f['said']:
        lines.append('- It said: ' + '; '.join('%s "%s"' % (e.hm(t), one_line(text, cut).replace('"', "'"))
                                               for t, text in reversed(f['said'])))
    if report:
        lines.append('- Its last report to its lead, %s: %s' % (when(report[0], now) if report[0] else 'time not known',
                                                                 one_line(report[1], 600 if full else 200)))
    elif not err:
        lines.append('- No report to its lead in its newest events.')
    for t0, words in waits:
        if now - t0 <= WAIT_LONG:
            lines.append('- A message waits, since %s: %s.' % (when(t0, now), words))
    if prs is not None:
        lines.append('- Open pull requests: ' + (', '.join('#%s "%s"' % (n, one_line(t, 60 if not full else 120))
                                                           for n, t in prs[:6]) or 'none') + '.')
    small = [x for x in small_all(s) if x['builder'] == cse]
    idle, left, sent = 0 if err else idle_since(r, f), left_in(r, waits, prs, small), lead_sent(cse, b.get('lead'), f, s)
    if idle and now - idle >= LOOKS_DONE and not left and not b.get('unarchived_at') and not b.get('done_pending'):
        lines.append('- Looks done: run claude-builder --done %s, unless you have more work for it now. If it stays so '
                     'and you send it nothing, the Kit archives it at %s.' % (cse, e.hm(max(idle, sent) + AUTO_DONE)))
    return {'lines': lines, 'prs': prs, 'waits': waits, 'idle': idle, 'works': at_work(r, f), 'left': left,
            'lead_sent': sent, 'now': '%s %s' % (turn_words(r, f, now), work_line(r['work'], now, 50)),
            'held': {mid: h[2] or 'no cause given' for mid, h in f['holds'].items() if h[1] == 'held'},
            'unread': [[t0, words.split(' has no answer: ', 1)[1]] for t0, words in waits
                       if ' to it has no answer: ' in words]}


def statuses(found, full, timeout, cache=None, lead_tp='', fresh=()):
    """status() of each builder in `found` [(key, record)] at the same time, in their order. `cache` ({cse: {at,
    lines, prs, prs_at}}, the prompt hook's): a status read less than STATUS_FRESH ago is given again, unless its cse
    is in `fresh`, and a list of pull requests less than PULLS_FRESH old is used again; each new status goes in it."""
    now = time.time()
    cache = cache if cache is not None else {}

    def one(kb):
        key, b = kb
        c = cache.get(b.get('cse') or '') or {}
        if c.get('lines') and now - c.get('at', 0) < STATUS_FRESH and b.get('cse') not in fresh:
            return c
        prs = c.get('prs') if c.get('prs') is not None and now - c.get('prs_at', 0) < PULLS_FRESH else False
        got = status(key, b, full, timeout, prs, lead_tp, now)
        entry = dict(got, at=now, prs_at=now if prs is False and got['prs'] is not None else c.get('prs_at', 0))
        cache[b.get('cse') or ''] = entry
        return entry
    with ThreadPoolExecutor(max(1, min(4, len(found)))) as pool:
        return list(pool.map(one, found))


def read_cache():
    try:
        with open(STATUS_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_cache(d):
    try:
        e.write_json(STATUS_FILE, d)
    except OSError:
        pass


def status_main(args):
    try:
        if args:
            t = session(args[0])
            key, b = record_of(t)
            if not key:
                raise Bad('%s is not a builder that claude-builder started' % name_of(t))
            found, xs = [(key, b)], [x for x in small_all() if x['builder'] == b.get('cse')]
        else:
            try:
                me = session('.')
            except Bad:
                me = {}
            found = [(k, b) for k, b, _ in builders() if not me.get('cse') or b.get('lead') == me['cse']]
            xs = [x for x in small_all() if not me.get('cse') or x['lead'] == me['cse']]
            if not found and not xs:
                print('No builder of this session' if me.get('cse') else 'No builder', end='')
                print('. claude-builder --list shows every builder.')
                return 0
    except Bad as x:
        print('claude-builder: %s' % x, file=sys.stderr)
        return 1
    cache = read_cache()
    got, late, open_ = small_and_statuses(xs, found, True, STATUS_TIME, cache, fresh={b.get('cse') for _, b in found})
    print('\n\n'.join(['\n'.join(x) for x in (late, open_) if x] + ['\n'.join(g['lines']) for g in got]))
    for c in list(cache):  # the hook's own short lines go there: the command's long ones are not for a prompt
        if c in {b.get('cse') for _, b in found}:
            cache[c] = {'prs': cache[c].get('prs'), 'prs_at': cache[c].get('prs_at', 0)}
    write_cache(cache)
    return 0


HOOK_HEAD = ('%s Your builders now, as the Kit read them from each builder\'s conversation and from Claude Code on '
             'this Mac. Give status from this, never from memory, the Kit\'s log or a queue. claude-builder --status '
             '<builder> gives more.' % MARK)


def me_of(data, s):
    """The cse of the session a hook runs in: from the state file's record of its conversation, else
    effort-hook.py session_id()."""
    tp, sid = data.get('transcript_path') or '', data.get('session_id') or ''
    for c, x in (s.get('sessions') or {}).items():
        t = (x.get('transcript') or '') if isinstance(x, dict) else ''
        if t and (t == tp or (sid and os.path.basename(t) == sid + '.jsonl')):
            return c
    return e.session_id(tp) or ''


def only_one(found, got, me):
    """[ONLY_ONE] once for a lead's only open builder, when it is at work, its lead has not ended it (`done_pending`)
    and it started ONLY_AFTER or more ago; else []. `only_told` in its record keeps that the lead `me` was told."""
    if len(found) != 1:
        return []
    (k, b), g = found[0], got[0]
    if (not g.get('works') or b.get('done_pending') or b.get('only_told')
            or time.time() - b.get('at', 0) < ONLY_AFTER):
        return []
    with e.state() as s:
        rec = (s.get('builders') or {}).get(k)
        if not rec or rec.get('only_told'):
            return []
        rec['only_told'] = time.time()
    log(f'status {b.get("cse")} "{b.get("title") or ""}" its lead {me} was told: only this builder runs')
    return [ONLY_ONE]


def prompt_hook(data):
    """The lead's prompt hook: the status of each builder that this session leads and that is not done, for the
    prompt's context; '' in any other session, with no request and no ps. A status is read again after
    STATUS_FRESH seconds, and at once for a builder whose message this prompt is. A builder that the Kit archived
    itself (idle_done()) is a line once, at the lead's next prompt, and so is ONLY_ONE (only_one()). The small changes
    of this lead that are not live yet are in it too, also with no open builder: a late one goes first."""
    s = e.peek()
    bs = s.get('builders') or {}
    archived = {k: b for k, b in bs.items() if b.get('lead') and b.get('done_at')
                and (b.get('kit_done') or {}).get('at') and not b['kit_done'].get('told')}
    leads = {b.get('lead') for b in bs.values() if b.get('lead') and not b.get('done_at')}
    leads |= {b['lead'] for b in archived.values()} | {x['lead'] for x in small_all(s)}
    me = me_of(data, s) if leads else ''
    if not me or me not in leads:
        return ''
    found = [(k, b) for k, b, _ in builders() if b.get('lead') == me]
    archived = {k: b for k, b in archived.items() if b['lead'] == me}
    notes = ['The Kit archived builder "%s" (%s) at %s: %s. Tell the person in one line.' % (
        (s.get('sessions') or {}).get(b.get('cse') or '', {}).get('title') or b.get('title') or '', b.get('cse') or k,
        e.hm(b['kit_done']['at']), b['kit_done'].get('why') or 'its work was done') for k, b in archived.items()]
    if archived:
        with e.state() as st:
            for k in archived:
                ((st.get('builders') or {}).get(k) or {}).get('kit_done', {})['told'] = time.time()
        for k, b in archived.items():
            log(f'status {b.get("cse") or k} "{b.get("title") or ""}" its lead {me} was told: the Kit archived it')
    xs = [x for x in small_all(s) if x['lead'] == me]
    if not found and not xs:
        return '\n'.join([HOOK_HEAD] + notes) if notes else ''
    first = (data.get('prompt') or '').lstrip()
    first = (first[len(PEER_LINE):] if first.startswith(PEER_LINE) else first).split('\n', 1)[0]
    fresh = {b.get('cse') for _, b in found if first.startswith(MARK + ' A message from the session')
             and '(%s)' % b.get('cse') in first}
    cache = read_cache()
    got, late, open_ = small_and_statuses(xs, found, False, HOOK_TIME, cache, data.get('transcript_path') or '', fresh)
    told = cache.setdefault('told', [])
    for (_, b), g in zip(found, got):
        for t0, words in g.get('waits') or []:
            k = '%s %d %s' % (b.get('cse'), t0, words[:60])
            if time.time() - t0 > WAIT_LONG and k not in told:
                told.append(k)
                log(f'status {b.get("cse")} "{b.get("title") or ""}" its lead {me} was told: a message waits '
                    f'{ago(t0, time.time())}: {words}'[:400])
    cache['told'] = told[-50:]
    write_cache(cache)
    head = [HOOK_HEAD] if found or notes else [SMALL_HEAD] if open_ else []
    return '\n'.join(late + head + notes + open_ + ['\n'.join(g['lines']) for g in got] + only_one(found, got, me))


def hook_main():
    """UserPromptSubmit: never stops a prompt."""
    try:
        data = json.load(sys.stdin)
        text = prompt_hook(data) if isinstance(data, dict) else ''
    except Exception as x:
        log(f'error  status for a lead\'s prompt: {x!r}'[:300])
        text = ''
    if text:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}}))
    return 0


# --- small changes: the time from the person's prompt to live -----------------------------------------------------
#
# `small` in the state file: {id: {name, slug, branch, was, lead, builder, repo, folder, asked, sent, mid, pr, url,
# guess, pr_at, merged_at, checks, read, read_ok, told, last, stop, stopped}}, the open ones only. SMALL_FILE has those
# that are live.

def small_all(s=None):
    """The open small changes, oldest prompt first, each with its `id`."""
    m = (s if s is not None else e.peek()).get('small') or {}
    return sorted((dict(x, id=k) for k, x in m.items()), key=lambda x: x['asked'])


def small_of(cse, s=None):
    """The open small changes that session `cse` leads or builds."""
    return [x for x in small_all(s) if cse and cse in (x['lead'], x['builder'])]


def small_name(name):
    """A small change's name on one line, with nothing that ends or changes a "..." word in a command. Raises Bad."""
    name = one_line(re.sub(r'["“”`$\\]', '', name or ''), SMALL_NAME)
    if not name:
        raise Bad('--small needs a name: --small "<2 to 4 words>"')
    return name


def slug_of(name):
    """The name in a branch: "Button text" is button-text. A name with no Latin letter or digit gets a hash."""
    t = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return (re.sub(r'[^a-z0-9]+', '-', t).strip('-')[:40].strip('-')
            or 'change-' + hashlib.sha1(name.encode()).hexdigest()[:4])


def small_key(name):
    """A name as two of them are compared: no case, no spaces, no quotes."""
    return re.sub(r'[\s"\'“”‘’`$\\]+', '', (name or '').casefold())


def small_same(name, xs):
    """Those of the small changes `xs` that have the name `name`, as words or as its branch has it."""
    k = small_key(name)
    k = k[len('small/'):] if k.startswith('small/') else k
    return [x for x in xs if k and (k in (small_key(x['name']), x['slug'], x['branch'][len('small/'):])
                                    or slug_of(name) == x['slug'])]


def small_match(name, xs):
    """The one small change in `xs` that `name` names: its name (small_same()), else a start of it that only one has,
    else a longer text that starts with only one name. None when none or more than one fits."""
    k = small_key(name)
    found = small_same(name, xs)
    found = found or [x for x in xs if k and (small_key(x['name']).startswith(k) or x['slug'].startswith(k))]
    found = found or [x for x in xs if k.startswith(small_key(x['name']))]
    return found[0] if len(found) == 1 else None


def small_names(xs):
    return ', '.join('"%s"' % x['name'] for x in xs)


def small_command(x):
    """The exact command with which the builder reports it live."""
    return 'claude-send --live "%s" %s "<what is live, with the link>"' % (x['name'], x['lead'])


def prompt_at(tp):
    """The time of the person's last typed prompt in the conversation `tp`, or 0."""
    for size in (4 * 1024 * 1024, 64 * 1024 * 1024):  # a long turn can put the prompt far from the end
        for line in reversed(e.tail_bytes(tp, size).split(b'\n') if tp else []):
            if b'"tool_use_id"' in line or not (b'"user"' in line or b'"queued_command"' in line):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and e.person_said(d) is not None and e.iso_time(d.get('timestamp')):
                return e.iso_time(d['timestamp'])
        if not tp or not os.path.isfile(tp) or os.path.getsize(tp) <= size:
            break
    return 0


def small_plan(name, lead, builder, rec):
    """What the Kit records of the small change `name` that session `lead` (session()) gives to the builder `builder`
    ('' before it started; `rec`: its record), before the message goes out. The same name from the same lead, while it
    is open, is the same change: it keeps the time of the person's prompt. With another builder it gets another
    branch, as the first one may have made the branch, and so does a name that was used before. None with no lead
    session: nobody can see its status."""
    name = small_name(name)
    if not (lead or {}).get('cse'):
        log(f'small  "{name}" is not timed: no lead session')
        return None
    s, now = e.peek(), time.time()
    xs = small_all(s)
    old = next(iter(small_same(name, [x for x in xs if x['lead'] == lead['cse']])), None)
    out = {'id': old['id'] if old else uuid.uuid4().hex[:8], 'name': old['name'] if old else name,
           'slug': old['slug'] if old else slug_of(name), 'lead': lead['cse'], 'repo': rec.get('repo') or '',
           'folder': rec.get('folder') or rec.get('repo') or '', 'moved': bool(old and old['builder'] != builder)}
    if old and not out['moved']:
        out['branch'] = old['branch']
    else:
        used = {x.get('branch') for x in xs + small_closed()} | {b for x in xs for b in x.get('was') or []}
        out['branch'], n = 'small/' + out['slug'], 2
        while out['branch'] in used:
            out['branch'], n = 'small/%s-%d' % (out['slug'], n), n + 1
    if old:
        out['asked'] = old['asked']
        return out
    tp = lead.get('transcript') or ''
    if not tp and lead.get('sid'):
        tp = next(iter(glob.glob(os.path.join(e.CLAUDE_DIR, 'projects', '*', lead['sid'] + '.jsonl'))), '')
    out['asked'] = prompt_at(tp)
    if not out['asked']:
        out['asked'] = now
        log(f'small  "{name}": no prompt of the person found in the conversation of {lead["cse"]}, so its time starts now')
    return out


def small_head(x):
    """The Kit's line in the message that gives a small change to its builder."""
    return ('%s This is a small change, and the person waits for it: "%s". Start it now, before other work. When other '
            'work runs, give it to an agent in its own worktree from main. Ship it as its own pull request, on the '
            'branch %s. Its time runs until you report it: when it is live, always run exactly this command, with your '
            'own words between the last quotes: %s' % (MARK, x['name'], x['branch'], small_command(x)))


def small_save(plan, builder, mid, sent=0):
    """Record the small change `plan` (small_plan()) with its builder, after message `mid` went out."""
    x = {k: v for k, v in plan.items() if k not in ('id', 'moved')}
    now = time.time()
    with e.state() as s:
        m = s.setdefault('small', {})
        small_old(m, now)
        old = m.get(plan['id']) or {}
        if old.get('builder') == builder:  # the same builder again: `sent` stays the time of its first message
            old.update(mid=mid, last=now)
        else:
            keep = {k: old[k] for k in ('told',) if k in old}
            if old:
                keep['was'] = (old.get('was') or []) + [old['branch']]
                keep['stop'] = [c for c in (old.get('stop') or []) + [old['builder']] if c != builder]
            m[plan['id']] = dict(x, builder=builder, sent=sent or now, last=sent or now, mid=mid, **keep)
    log(f'small  "{x["name"]}" {"moved" if plan["moved"] else "went"} to {builder}, lead {x["lead"]}, branch '
        f'{x["branch"]}; the person asked at {e.hm(x["asked"])}')


def small_stop(sid, lead):
    """Tell each builder that had the small change `sid` before (`stop` in its record) to stop work on it, as a message
    from its lead `lead` (session()). Only when the new builder has it: with a held message nobody would work on it. One
    that could not be told stays in `stop` for the next message with that name. `stopped` is the result, in words."""
    s = e.peek()
    x = next((y for y in small_all(s) if y['id'] == sid), {})
    left, said = [], []
    for cse in x.get('stop') or []:
        if gone(cse, s):
            continue
        try:
            res, cause, t = send(cse, 'Stop work on the small change "%s": another builder has it now. Close your pull '
                                 'request for it (branch %s) if one is open, and do not merge it or report it live. If it '
                                 'is merged already, tell me at once. Go on with your other work.'
                                 % (x['name'], ', '.join(x.get('was') or [])), lead)
            why = 'Claude Code holds the message (%s)' % cause if res == 'held' else ''
        except Bad as y:
            t, why = {'cse': cse, 'title': record_of({'cse': cse}, s)[1].get('title')}, str(y)
        if why:
            left.append(cse)
        said.append('%s had it before, and %s.' % (name_of(t), 'could not be told to stop: %s. Tell it with claude-send'
                                                   % why if why else 'was told to stop'))
    with e.state() as s:
        rec = (s.get('small') or {}).get(sid)
        if rec:
            rec.update(stop=left, stopped=' '.join(said))


def small_old(m, now):
    """Under the state lock: drop the open small changes in `m` that are older than SMALL_OPEN."""
    for k in [k for k, x in m.items() if now - x.get('asked', 0) > SMALL_OPEN]:
        log(f'small  "{m.pop(k).get("name")}" dropped: open for more than {SMALL_OPEN // 86400} days')


def small_said(lead, builder, name):
    """The line of claude-send and claude-builder after a small change went to its builder."""
    x = next(iter(small_same(small_name(name), [y for y in small_of(lead) if y['builder'] == builder])), None)
    if not x:
        return 'Not timed as a small change: no lead session.'
    return 'Small change "%s": its time runs from the person\'s prompt at %s, on the branch %s.' % (
        x['name'], when(x['asked'], time.time()), x['branch']) + ('\n' + x['stopped'] if x.get('stopped') else '')


# its pull request

def pr_facts(p):
    """What a small change's record keeps of its pull request `p` (gh's JSON). One closed with no merge is none."""
    if p.get('state') == 'CLOSED':
        return {'pr': 0, 'url': '', 'pr_at': 0, 'merged_at': 0, 'checks': ''}
    out = {'pr': p.get('number') or 0, 'url': p.get('url') or '', 'pr_at': e.iso_time(p.get('createdAt')),
           'merged_at': e.iso_time(p.get('mergedAt'))}
    if 'statusCheckRollup' in p:
        out['checks'] = load('wait').pr_checks(p['statusCheckRollup'])[0]
    return out


def small_read(x, tp, alone, timeout, link=''):
    """The pull request of small change `x`, from gh in its builder's folder: pr_facts(), {} when it has none, None when
    gh failed. One already found is only read again. Else the one on its branch; else `link`, which the --live report
    gives; else, when it is its builder's only open small change (`alone`), the one pull request made after the builder
    got it that the builder's conversation `tp` names. That last one is a guess, so its branch is looked at again
    each time. Requests go at the same time, each at most `timeout` seconds."""
    folder = x.get('folder')
    if not folder or not os.path.isdir(folder):
        return None
    view = lambda n: gh_json(['pr', 'view', str(n), '--json', SMALL_FIELDS + ',statusCheckRollup'], folder, timeout)
    if x.get('pr') and not x.get('guess'):
        p = view(x['pr'])
        return pr_facts(p) if isinstance(p, dict) else None

    def its(ps, since):
        ps = [p for p in ps if isinstance(p, dict) and p.get('state') != 'CLOSED'
              and e.iso_time(p.get('createdAt')) >= since]
        return sorted(ps, key=lambda p: p['createdAt'], reverse=True)
    with ThreadPoolExecutor(3) as pool:
        on_branch = pool.submit(gh_json, ['pr', 'list', '--state', 'all', '--head', x['branch'], '--json',
                                          SMALL_FIELDS + ',statusCheckRollup'], folder, timeout)
        linked = pool.submit(view, link) if link else None
        known = pool.submit(view, x['pr']) if x.get('pr') else None
        listed = pool.submit(gh_json, ['pr', 'list', '--state', 'all', '--author', '@me', '--limit', '30', '--json',
                                       SMALL_FIELDS], folder, timeout) if alone and tp and not known else None
        found = on_branch.result()
        linked, known, listed = [y.result() if y else None for y in (linked, known, listed)]
    for p in its(found or [], x['asked']) + its([linked], x['asked']):
        return dict(pr_facts(p), guess=False)
    if known:
        return pr_facts(known)
    mine = its(named_in(listed or [], tp), x['sent'] - 5)
    if len(mine) == 1:
        return dict(pr_facts(mine[0]), guess=True)
    return {} if isinstance(found, list) else None


def small_refresh(xs, timeout, s=None, fresh=PULLS_FRESH):
    """The small changes `xs` with their pull requests read again (small_read()), all at the same time, and kept in the
    state file. Not one that is merged, or that was read less than `fresh` seconds ago."""
    s, now = s if s is not None else e.peek(), time.time()
    old = [x for x in xs if not x.get('merged_at') and now - x.get('read', 0) >= fresh]
    if not old:
        return xs
    every, sessions = small_all(s), s.get('sessions') or {}
    with ThreadPoolExecutor(max(1, min(4, len(old)))) as pool:
        got = list(pool.map(lambda x: small_read(
            x, (sessions.get(x['builder']) or {}).get('transcript') or '',
            sum(y['builder'] == x['builder'] for y in every) == 1, timeout), old))
    new = {x['id']: dict(f or {}, read=now, read_ok=f is not None) for x, f in zip(old, got)}
    with e.state() as st:
        for x in old:
            rec = (st.get('small') or {}).get(x['id'])
            if rec and rec.get('builder') == x['builder']:
                rec.update(new[x['id']])
    return [dict(x, **new.get(x['id'], {})) for x in xs]


# its status in front of the lead's prompts, and the message to the lead when it is late

def small_late(x, now):
    """'30' when it is not live SMALL_LIVE after the person's prompt, '20' when the Kit knows no pull request of it
    SMALL_PR after it, else ''."""
    age = now - x['asked']
    return '30' if age >= SMALL_LIVE else '20' if age >= SMALL_PR and not x.get('pr') else ''


def small_words(x, s, now, with_pr=True):
    """A small change in words: its name, its age, its builder and its pull request."""
    b = record_of({'cse': x['builder']}, s)[1]
    title = ((s.get('sessions') or {}).get(x['builder']) or {}).get('title') or b.get('title') or x['builder']
    pr = ('pull request #%s, %s' % (x['pr'], 'merged' if x.get('merged_at') else {
        'failure': 'checks failed', 'pending': 'checks run', 'success': 'checks pass'}.get(x.get('checks'), 'no checks yet'))
        if x.get('pr') else 'no pull request' if x.get('read_ok') else 'pull request not known: GitHub gave no answer'
    ) if with_pr else ''
    return '"%s" %s since the prompt, builder "%s"' % (x['name'], ago(x['asked'], now), title) + (', ' + pr if pr else '')


def overloaded():
    """The Mac's load in words when it is more than 2 for each processor, else ''. STTARK_LOAD stands in for it."""
    load_, cpus = float(os.environ.get('STTARK_LOAD') or os.getloadavg()[0]), os.cpu_count() or 1
    return 'load %d on %d processors' % (load_, cpus) if load_ > 2 * cpus else ''


def gone(cse, s):
    """Whether builder `cse` is done or archived."""
    b = record_of({'cse': cse}, s)[1]
    return bool(b.get('done_at') or (((s.get('sessions') or {}).get(cse) or {}).get('app') or {}).get('archived'))


def small_new(x, s, now):
    """Whether its builder got the small change `x` less than SMALL_NEW ago and still can do it: a new builder now would
    make two on one change."""
    return now - x['sent'] < SMALL_NEW and not gone(x['builder'], s)


def small_why(x, g, s, now):
    """(the reason that the Kit can see for a late small change, what its lead does now). `g`: its builder's status()."""
    new = 'start a new builder for it from main: claude-builder %s <spec> --small "%s"' % (
        shlex.quote(x.get('folder') or '<folder>'), x['name'])
    just = small_new(x, s, now)
    or_new = '' if just else ', or ' + new
    held_, unread = (g.get('held') or {}).get(x.get('mid')), g.get('unread') or []
    if x.get('merged_at'):
        return ('it is merged, and its builder did not report it live',
                'check that it is live, then run claude-builder --live "%s"' % x['name'])
    if gone(x['builder'], s):
        return 'its builder is archived', new
    if held_:
        return ('the builder did not get the message, because Claude Code holds it (%s)' % held_,
                'tell the person that the message waits' if just else new)
    if x.get('pr') and x.get('checks') == 'failure':
        return 'its checks failed', 'send its builder the repair' + or_new
    if x.get('pr') and x.get('checks') == 'pending':
        return 'its checks still run', 'find what holds the checks and repair that' + or_new
    if overloaded():
        return ('this Mac is overloaded (%s)' % overloaded(),
                'stop work on this Mac that can wait' + ('' if just else ', then ' + new))
    if just:
        return ('it was sent to this builder %s ago, late because the lead sent it %s after the prompt' % (
            ago(x['sent'], now), ago(x['asked'], x['sent'])), 'let this builder do it, and start no other builder for it')
    if unread and x.get('last', x['sent']) >= unread[0][0] - 5:
        return 'the builder did not read the message: %s' % unread[0][1], new
    if g.get('works'):
        return 'its builder is at work, maybe on another part: %s' % g['now'].rstrip('.'), new
    return 'the Kit sees no reason', 'ask its builder what blocks it and repair that, or ' + new


def small_late_text(x, step, g, s, now):
    """The Kit's text to the lead about a late small change, in front of its prompts and as a message: one line."""
    why, do = small_why(x, g, s, now)
    return '%s Small change late, %s: %s. Reason: %s. Do this now: %s.' % (
        MARK, 'not live' if step == '30' else 'no pull request yet', small_words(x, s, now, step == '30'), why, do)


SMALL_HEAD = '%s The small changes of this session that are not live yet:' % MARK


def small_lines(xs, got, s, now=None):
    """(the texts of the late ones of the small changes `xs`, a line for each other one). `got`: {builder cse: its
    status()}."""
    now, late, open_ = now or time.time(), [], []
    for x in xs:
        step = small_late(x, now)
        if step == '30' or (step and x.get('read_ok')):  # with no answer from GitHub, it can have a pull request
            late.append(small_late_text(x, step, got.get(x['builder']) or {}, s, now))
        else:
            open_.append('- Small change open: %s.' % small_words(x, s, now))
    return late, open_


def small_and_statuses(xs, found, full, timeout, cache=None, lead_tp='', fresh=()):
    """statuses() of the builders `found`, and small_lines() of the small changes `xs`, all read at the same time:
    (statuses, late, open). A builder of a late one that is not in `found` is read too, for the reason."""
    s, now = e.peek(), time.time()
    have = {b.get('cse') for _, b in found}
    more = {}
    for x in xs:
        k, b = record_of({'cse': x['builder']}, s)
        if k and x['builder'] not in have and now - x['asked'] >= SMALL_PR and not gone(x['builder'], s):
            more[x['builder']] = (k, b)
    every = found + list(more.values())
    with ThreadPoolExecutor(1) as pool:
        read = pool.submit(small_refresh, xs, timeout, s) if xs else None
        got = statuses(every, full, timeout, cache, lead_tp, fresh) if every else []
        xs = read.result() if read else []
    late, open_ = small_lines(xs, {b.get('cse'): g for (_, b), g in zip(every, got)}, s)
    return got[:len(found)], late, open_


# the end of one

def small_end(x, live=0, link=''):
    """Take small change `x` out of the open ones: live at `live` (then it goes in SMALL_FILE with its pull request), or
    dropped when `live` is 0. Returns whether it was open."""
    s = e.peek()
    if live and not x.get('merged_at'):
        x = dict(x, **(small_read(x, ((s.get('sessions') or {}).get(x['builder']) or {}).get('transcript') or '',
                                  sum(y['builder'] == x['builder'] for y in small_all(s)) == 1, STATUS_TIME, link) or {}))
    with e.state() as s:
        if not (s.get('small') or {}).pop(x['id'], None):
            return False
        if live:
            rec = {k: x.get(k) for k in ('name', 'branch', 'repo', 'lead', 'builder', 'asked', 'sent', 'pr', 'url',
                                         'pr_at', 'merged_at')}
            e.write_json(SMALL_FILE, [y for y in small_closed() if live - y['live'] < SMALL_KEEP] + [dict(rec, live=live)])
    log(f'small  "{x["name"]}" ' + (f'is live, {ago(x["asked"], live)} after the person\'s prompt'
                                    + (f', pull request #{x["pr"]}' if x.get('pr') else ', no pull request found')
                                    if live else 'dropped'))
    return True


def small_closed():
    """The small changes that are live, oldest first (SMALL_FILE)."""
    try:
        with open(SMALL_FILE) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [x for x in d if isinstance(x, dict) and x.get('live') and x.get('asked')] if isinstance(d, list) else []


def link_in(text):
    """The first pull request that a text names, as gh takes it: a link, or the number of "#41" or "pull request 41"."""
    m = re.search(r'https://github\.com/[\w.-]+/[\w.-]+/pull/\d+', text or '')
    n = re.search(r'(?:#|\b(?:pull request|PR)\s+#?)(\d+)\b', text or '', re.I)
    return m.group(0) if m else n.group(1) if n else ''


def live_said(name, mine, me, text):
    """End the small change that a `claude-send --live` names, of those that this session `me` builds or leads (`mine`),
    and say which. When the name fits none and it builds only one, that one ends."""
    now, x, note = time.time(), small_match(name, mine), ''
    own = [y for y in mine if y['builder'] == me]
    if not x and len(own) == 1:
        x = own[0]
        note = ' It is your only open small change%s.' % (', and none has the name "%s"' % name if name else '')
    if x:
        small_end(x, now, link_in(text))
        return 'Live: "%s", %s after the person\'s prompt.%s' % (x['name'], ago(x['asked'], now), note)
    if mine:
        return ('No small change ended: %s. Open: %s. Run, with the right name: claude-builder --live "%s"' % (
            'none has the name "%s"' % name if name else 'the command has no name', small_names(mine), mine[0]['name']))
    return 'No small change ended: this session has none open.'


def end_main(how, args):
    """claude-builder --live and --drop."""
    try:
        me = session('.')
    except Bad:
        me = {}
    mine = small_of(me['cse']) if me.get('cse') else small_all()
    x = (small_match(args[0], mine) or small_match(' '.join(args), mine)) if args else None
    if how == '--drop' and args and not small_same(args[0], mine):  # a live one: only with its full name
        y = next(iter(small_same(args[0], [dict(y, slug=slug_of(y['name'])) for y in reversed(small_closed())
                                           if not me.get('cse') or me['cse'] in (y.get('lead'), y.get('builder'))])), None)
        if y:
            with e.state():
                e.write_json(SMALL_FILE, [z for z in small_closed() if (z['name'], z['live']) != (y['name'], y['live'])])
            log(f'small  "{y["name"]}" dropped: it was live, and is in no times now')
            print('Dropped: "%s". It was live, and it is in no times now.' % y['name'])
            return 0
    if not x:
        print('claude-builder: %s' % ('no open small change has the name "%s". Open: %s. Run: claude-builder %s "%s"' % (
            ' '.join(args), small_names(mine), how, mine[0]['name']) if mine else 'no small change is open'), file=sys.stderr)
        return 1
    now = time.time()
    small_end(x, now if how == '--live' else 0, link_in(' '.join(args[1:])))
    print('Live: "%s", %s after the person\'s prompt.' % (x['name'], ago(x['asked'], now)) if how == '--live'
          else 'Dropped: "%s". It is in no times.' % x['name'])
    return 0


def pair(values):
    """"8 / 19": the middle value and the slowest of ten (the 90th percentile, nearest rank), in minutes; "-" with none."""
    v = sorted(max(0, x) / 60.0 for x in values)
    return '%d / %d' % (round(statistics.median(v)), round(v[math.ceil(0.9 * len(v)) - 1])) if v else '-'


def times_main(args):
    """claude-builder --times [days]."""
    days = int(args[0]) if args and re.fullmatch(r'\d{1,4}', args[0]) else 30
    if args and (len(args) > 1 or str(days) != args[0]):
        print(BUILDER_USAGE, file=sys.stderr)
        return 2
    now, open_ = time.time(), small_all()
    closed = [x for x in small_closed() if now - x['live'] < days * 86400]
    if not closed and not open_:
        print('No small change in the last %d days. claude-send --small "<name>" <builder> <spec> times one.' % days)
        return 0

    def line(name, done_, open__):
        with_pr = [x for x in done_ if x.get('pr_at')]
        late = sum(x['live'] - x['asked'] >= SMALL_LIVE for x in done_) + sum(now - x['asked'] >= SMALL_LIVE for x in open__)
        return '%s: %d live. Prompt to pull request %s, pull request to live %s, prompt to live %s. %d open, %d late.' % (
            name, len(done_), pair([x['pr_at'] - x['asked'] for x in with_pr]),
            pair([x['live'] - x['pr_at'] for x in with_pr]), pair([x['live'] - x['asked'] for x in done_]), len(open__), late)
    print('Small changes of the last %d days, in minutes: the middle value / the slowest of ten. Late: not live %d minutes '
          'after the prompt.' % (days, SMALL_LIVE // 60))
    for repo in sorted({x.get('repo') or '' for x in closed + open_}):
        print(line(os.path.basename(repo.rstrip('/')) or 'No repository', *[
            [x for x in xs if (x.get('repo') or '') == repo] for xs in (closed, open_)]))
    print(line('All', closed, open_))
    return 0


# the minute check

def small_due(s, now):
    """[(small change, '20' or '30')] for each late one whose lead did not get the Kit's message about that yet. Not one
    that its builder just got (small_new()): that message waits until the lead can act on it. From the state file only."""
    out = []
    for x in small_all(s):
        step = small_late(x, now)
        t = (x.get('told') or {}).get(step) or {}
        lead = (s.get('sessions') or {}).get(x['lead']) or {}
        if (step and not t.get('sent') and t.get('tries', 0) < SMALL_TRIES and not small_new(x, s, now)
                and not (lead.get('app') or {}).get('archived')):
            out.append((x, step))
    return out


def small_check(now=None):
    """The minute check of the small changes: its lead gets one message when one has no pull request SMALL_PR after the
    person's prompt, and one when it is not live after SMALL_LIVE (only that one when both are due), since an idle lead
    sees no status. Nothing with the working rules off. No request before one is late, none for one that its lead knows
    of. `told` in its record has each send before it goes out, so none goes twice; one that could not go goes again
    at the next check, SMALL_TRIES times at most. Returns [(name, '20' or '30')] of those sent."""
    s, now, out = e.peek(), now or time.time(), []
    if not s.get('small') or os.path.exists(RULES_OFF):
        return out
    if any(now - x['asked'] > SMALL_OPEN for x in small_all(s)):
        with e.state() as st:
            small_old(st.get('small') or {}, now)
        s = e.peek()
    due = small_due(s, now)
    if not due:
        return out
    xs = {x['id']: x for x in small_refresh([x for x, _ in due], STATUS_TIME, s, 0)}
    for x, step in due:
        x = xs[x['id']]
        if step == '20' and (x.get('pr') or not x.get('read_ok')):  # it has one, or GitHub gave no answer: not known
            continue
        k, b = record_of({'cse': x['builder']}, s)
        g = status(k, b, False, STATUS_TIME, None, '', now) if k and not gone(x['builder'], s) else {}
        text = small_late_text(x, step, g, s, now) + ' This message is from the Kit, not from the person.'
        with e.state() as st:
            rec = (st.get('small') or {}).get(x['id'])
            t = ((rec or {}).get('told') or {}).get(step) or {}
            if not rec or rec['builder'] != x['builder'] or t.get('sent'):  # it ended or moved meanwhile
                continue
            tries = t.get('tries', 0) + 1
            rec.setdefault('told', {})[step] = {'at': now, 'tries': tries, 'sent': True}
        try:
            code, _, d = api().say(x['lead'], text)
            err = '' if 200 <= code < 300 else 'HTTP %d: %s' % (code, one_line(str(d.get('error') or d), 120))
        except (socket.timeout, http.client.HTTPException, ConnectionError) as y:  # it may have arrived: never twice
            err = ''
            log(f'small  "{x["name"]}": no answer to the message to its lead {x["lead"]}: {y!r}'[:300])
        except Exception as y:
            err = one_line(repr(y), 160)
        if err:
            with e.state() as st:
                t = (((st.get('small') or {}).get(x['id']) or {}).get('told') or {}).get(step)
                if t:
                    t['sent'] = False
            log(f'small  "{x["name"]}" is late, and its lead {x["lead"]} could not be told (try {tries} of '
                f'{SMALL_TRIES}): {err}')
            continue
        log(f'small  "{x["name"]}" is late ({step} min): its lead {x["lead"]} was told')
        out.append((x['name'], step))
    return out


# --- the minute check: a builder whose work is done is archived when its lead forgets -----------------------------

def drop_pending(cse, why):
    """Take `done_pending` off builder `cse` because it has new work (`why`), and log it: it stays open, and its
    lead's next --done decides again. Returns whether it had one."""
    hit = []
    with e.state() as s:
        for b in (s.get('builders') or {}).values():
            if cse and b.get('cse') == cse and b.pop('done_pending', None):
                hit.append(b.get('title') or '')
    for title in hit:
        log(f'pend   {cse} "{title}" not archived at its turn\'s end: {why}; its lead\'s next --done decides again')
    return bool(hit)


def pending_done():
    """The minute check ends what a lead's --done began while the builder's turn ran (`done_pending`, done()): it
    archives the builder with done() as soon as busy() is empty, with no AUTO_DONE wait. When busy() shows new work
    (an agent, a background command or Monitor, a claude-wait, a prompt the Kit typed in, a question to the person, or
    a turn that began after the --done), `done_pending` goes (drop_pending()). Reads only this Mac, no request but the
    archive. Returns [(cse, title)] of those it archived."""
    found = [(k, b) for k, b, _ in builders() if b.get('done_pending')]
    if not found:
        return []
    sessions = e.peek().get('sessions') or {}
    rows = e.ps_rows()
    out = []
    for k, b in found:
        asked = b['done_pending'].get('at') or 0
        pids = sorted(e.copies(b['cse'], '' if on_server(b) else k, rows))
        r = reading(k, b, transcript_of(b, sessions.get(b['cse']) or {}, pids), rows)
        why = busy_of(r)
        new = [w for w in why if w != TURN_RUNS] + (['a small change'] if any(
            x['builder'] == b['cse'] for x in small_all()) else [])
        if TURN_RUNS in why and r['since'] and r['since'] > asked:
            new.append('a new turn since %s' % e.hm(r['since']))
        if new:
            drop_pending(b['cse'], 'new work: ' + '; '.join(new))
            continue
        if why:  # its turn still runs: the next check looks again
            continue
        try:
            title, cse, archived, err = done(b['cse'], pending=True)
        except Bad as x:
            log(f'pend   {b["cse"]} "{b.get("title") or ""}" not archived at its turn\'s end: {x}')
            continue
        if archived:
            out.append((cse, title))
    return out


def idle_done(now=None):
    """The Kit archives each builder that is idle AUTO_DONE or more with nothing left (left_in(): no agent, background
    command or Monitor at work, no open claude-wait, message that waits or open pull request), and that its lead sent
    nothing in that time, with done(), as claude-builder --done does. Not a builder that the person brought back from
    the archive (`unarchived_at`, unarchived()). A builder that Claude Code's own record shows at work, or idle for
    less than AUTO_DONE, costs no request; one that may be done is read in full (status()) at most every AUTO_EVERY
    seconds (`idle_check` in its record). Returns [(cse, title)] of those it archived."""
    now = now or time.time()
    sessions = e.peek().get('sessions') or {}
    rows = e.ps_rows()
    maybe = []
    for k, b, _ in builders():
        if b.get('unarchived_at') or now - b.get('idle_check', 0) < AUTO_EVERY or now - b.get('at', 0) < AUTO_DONE:
            continue
        pids = sorted(e.copies(b['cse'], '' if on_server(b) else k, rows))
        r = reading(k, b, transcript_of(b, sessions.get(b['cse']) or {}, pids), rows)
        if (r['waiting'] or r['status'] not in ('', 'idle') or r['typed'] or r['waits'] or r['work'] is None
                or e.work_ids(r['work']) or (r['pids'] and r['since'] and now - r['since'] < AUTO_DONE)):
            continue
        maybe.append((k, b))
    if not maybe:
        return []
    with e.state() as s:
        for k, _ in maybe:
            s['builders'][k]['idle_check'] = now
    out = []
    for (k, b), g in zip(maybe, statuses(maybe, False, STATUS_TIME, {}, '', {b['cse'] for _, b in maybe})):
        idle = g.get('idle') or 0
        if not idle or now - idle < AUTO_DONE or g.get('left') or now - (g.get('lead_sent') or 0) < AUTO_DONE:
            continue
        why = 'idle %s with nothing left, and its lead sent it nothing in %d h' % (ago(idle, now), AUTO_DONE // 3600)
        try:
            title, cse, archived, err = done(b['cse'], kit=why)
        except Bad as x:
            log(f'done   {b["cse"]} "{b.get("title") or ""}" the Kit did not archive it: {x}')
            continue
        if archived:
            out.append((cse, title))
    return out


def unarchived(cse, by='window'):
    """The person brought session `cse` back from the Archived page (wait.py unarchive(); `by`: window or phone). When
    it is a builder that is done, it is its lead's builder again (no `done_at`), and `unarchived_at` records that the
    person wants it: neither the looks-done line nor the Kit's own archive (idle_done()) touches it again. Its lead can
    still archive it with --done. Returns whether it is a builder."""
    hit = []
    with e.state() as s:
        for b in (s.get('builders') or {}).values():
            if cse and b.get('cse') == cse:
                b.pop('done_at', None)
                b.pop('kit_done', None)
                b.pop('done_pending', None)
                b['unarchived_at'] = time.time()
                hit.append(b.get('title') or '')
    for title in hit:
        log(f'back   {cse} "{title}" the person brought it back from the archive ({by}): it is its lead\'s builder '
            f'again, and the Kit does not archive it by itself')
    return bool(hit)


def minute():
    """The minute check's builder work (effort-hook.py track(), check_builders()): once, realign(); then
    pending_done(), small_check() and idle_done()."""
    try:
        realign()
    except Exception as x:
        log(f'error  the records of builders a lead renamed by hand could not be set: {x!r}'[:300])
    try:
        pending_done()
    except Exception as x:
        log(f'error  the builders whose lead ran --done in their turn could not be checked: {x!r}'[:300])
    try:
        small_check()
    except Exception as x:
        log(f'error  the small changes could not be checked: {x!r}'[:300])
    idle_done()


def opt(args, name):
    if name in args:
        i = args.index(name)
        if i + 1 >= len(args):
            raise Bad('%s needs a value' % name)
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return None


def abandon(cse, title, why):
    """The builder did not start: drop its record, archive the session made for it, so it never starts later beside
    the lead's own work, and log why."""
    with e.state() as s:
        (s.get('builders') or {}).pop(cse, None)
    archived, err = archive(cse)
    log(f'nostart {cse} "{title}" {why}; ' + ('archived it' if archived else f'could not archive it: {err}'))


def start(folder, spec, title='', lead='.', work='', model='', small=None):
    """Start the builder on this Mac's server, on `model` (an id), else on this Mac's model for new sessions. Returns
    (cse, title). Raises Bad with why it did not start. Its title is `title`, else "<start><work>" (default_title())
    made unique among the lead's open builders. `small`: the name of the small change that its spec is, as in send();
    also its work name when `work` is ''."""
    folder = os.path.realpath(os.path.expanduser(folder))
    if not os.path.isdir(folder):
        raise Bad('no folder %s' % folder)
    if folder == os.path.realpath(os.path.expanduser('~')):
        raise Bad('not the home folder: give the repository folder')
    if not spec.strip():
        raise Bad('the spec is empty')
    try:
        boss = session(lead)
    except Bad as x:
        if lead not in ('.', ''):
            raise
        boss = {}
        log(f'start  with no lead session: {x}')
    work = one_line(work or (small_name(small) if small is not None else ''), WORK_CHARS)
    start_ = '' if title.strip() else title_start(boss, folder)  # the name hook keeps this start when it names the work
    title = title.strip() or unique(default_title(boss, folder, work), taken(boss.get('cse') or ''))
    env, base = server()
    if base and os.path.realpath(base) != folder and not folder.startswith(os.path.realpath(base).rstrip('/') + '/'):
        raise Bad('the server starts each session in %s, and %s is not in it, so the builder could not stay there'
                  % (base, folder))
    try:
        code, cse, d = api().create(env, title, model)
    except Exception as x:
        raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
    if not cse:
        log(f'nostart "{title}" Claude refused the session (HTTP {code}): {one_line(str(d), 200)}')
        raise Bad('Claude refused the session (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160)))
    # recorded before its first prompt goes out: from its first step it has its lead's usage limit setting and effort
    # levels (limit-hook.py leads()), so it never spends usage credits that its lead may not
    rec = {'cse': cse, 'title': title, 'folder': folder, 'repo': repo_of(folder) or folder, 'lead': boss.get('cse') or '',
           'lead_title': boss.get('title') or '', 'at': time.time(), 'kind': 'server', 'env': env,
           'start': start_, 'work': (title[len(start_):] if start_ else work) if work else '',
           'model': model, 'auto': bool(start_ and not work)}  # auto: the name hook names its work (name-hook.py)
    with e.state() as s:
        s.setdefault('builders', {})[cse] = rec
    plan = small_plan(small, boss, '', rec) if small is not None else None
    prompt = where_line(folder, base) + '\n' + first_prompt(boss, spec, small_head(plan) if plan else '')
    log(f'start  {cse} "{title}" on the server ({env}) for {folder}, lead {boss.get("cse") or "none"} '
        f'"{boss.get("title") or ""}"')
    try:
        code, mid, d = api().say(cse, prompt)
    except Exception as x:
        abandon(cse, title, f'its first prompt could not be posted: {x!r}'[:200])
        raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
    if not 200 <= code < 300:
        abandon(cse, title, f'Claude refused its first prompt (HTTP {code})')
        raise Bad('Claude refused the first prompt (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160)))
    t0, end, pids, cause = time.time(), time.time() + START_WAIT, [], ''
    while True:
        pids = child(cse)
        try:
            h = hold_of(cse, mid)
        except Exception:
            h = None
        cause = (h or {}).get('cause') or 'no cause given' if (h or {}).get('state') == 'held' else ''
        if pids or cause or time.time() >= end:
            break
        time.sleep(POLL)
    if cause:
        abandon(cse, title, f'Claude Code holds its first prompt ({cause})')
        raise Bad('Claude Code holds the first prompt, so the builder did not start. Claude Code\'s reason: %s' % cause)
    if not pids:
        abandon(cse, title, f'the server started no Claude Code for it in {START_WAIT} s')
        raise Bad('the server started no Claude Code for the builder in %d s' % START_WAIT)
    now = time.time()
    with e.state() as s:
        s.setdefault('builders', {}).setdefault(cse, rec).update(at=now, message=mid)
        x = s.setdefault('sessions', {}).setdefault(cse, {})
        if not x.get('title'):
            x.update(title=title, title_at=now)
    if plan:
        small_save(plan, cse, mid, t0)
        small_stop(plan['id'], boss)
    log(f'up     {cse} "{title}" runs on the server, {round(now - t0)} s after its first prompt')
    return cse, title


def follows(cse):
    """One line for the output of a start: what the new builder does at the usage limit and the levels Claude can pick
    for it, and from where it has each: its lead, or Settings (limit-hook.py mode_from(), effort-hook.py range_from())."""
    s, lh = e.peek(), load('limit-hook')
    mode, n, by = lh.mode_from(s, '', cse)
    lo, hi, where = e.range_from(s, cse)
    if mode == 'follow':
        limit = 'use credits' if s.get('limit_credits_all') else 'hold at the limit'
    else:
        limit = lh.describe(mode, n)
    return '%s At the usage limit: %s (from %s). Levels Claude can pick: %s to %s (from %s).' % (
        'It follows its lead for two settings.' if lh.leads(s, '', cse) else 'It has no lead, so it follows Settings.',
        limit, 'its lead' if by else 'Settings', lo, hi, 'its lead' if where else 'Settings')


def model_line(model):
    """One line on the model a builder starts on: the one given with --model, else this Mac's model for new sessions."""
    if model:
        return 'Model: %s (--model).' % session_model().label(model)
    now = session_model().status()['now']
    return 'Model: %s, this Mac\'s model for new sessions.' % (now or "Claude Code's own default")


def by_lead(cse):
    """Whether this session is the lead of builder `cse`: False outside a session, and when --lead named another."""
    try:
        me = session('.')['cse']
    except Bad:
        return False
    return bool(me) and ((e.peek().get('builders') or {}).get(cse) or {}).get('lead') == me


def builder_main(args):
    if not args or args[0] in ('-h', '--help', 'help'):
        print(BUILDER_USAGE + '\n' + model_line(''))
        return 0 if args else 2
    if args[0] == '--list':
        return list_main(args[1:])
    if args[0] == '--done':
        return done_main(args[1:])
    if args[0] == '--status':
        return status_main(args[1:])
    if args[0] == '--times':
        return times_main(args[1:])
    how = args[0] if args[0] in ('--live', '--drop') else args[1] if len(args) == 2 and args[1] in ('--live', '--drop') else ''
    if how:
        return end_main(how, [a for a in args if a != how])
    args = list(args)
    try:
        small = opt(args, '--small')
        small = small_name(small) if small is not None else None
        title = opt(args, '--title') or ''
        work = opt(args, '--work') or ''
        lead = opt(args, '--lead') or '.'
        named = opt(args, '--model') or ''
        model = session_model().resolve(named) if named else ''
        if named and not model:
            print('claude-builder: "%s" is not a model on Anthropic\'s list. Use a line (opus, sonnet), a name or an id.'
                  % named, file=sys.stderr)
            return 2
        if len(args) < 2:
            print(BUILDER_USAGE, file=sys.stderr)
            return 2
        cse, title = start(args[0], text_arg(' '.join(args[1:])), title, lead, work, model, small)
    except Bad as x:
        print('claude-builder: %s. Do the work in this session.' % x, file=sys.stderr)
        return 1
    print('Builder started: %s\n  session: %s\n  link: %s' % (title, cse, url_of(cse)))
    print(follows(cse))
    print(model_line(model))
    if small:
        print(small_said((record_of({'cse': cse})[1]).get('lead'), cse, small))
    if by_lead(cse):
        print(MORE_PARTS)
    return 0


def main():
    me = os.path.basename(sys.argv[0])
    args = sys.argv[1:]
    if args[:1] == ['--prompt-hook']:  # the lead's prompt hook (install-hooks.py)
        return hook_main()
    if me == 'claude-send' or (args[:1] == ['send']):
        return send_main(args[1:] if me != 'claude-send' else args)
    if me == 'claude-builder' or (args[:1] == ['builder']):
        return builder_main(args[1:] if me != 'claude-builder' else args)
    print(BUILDER_USAGE + '\n\n' + SEND_USAGE)
    return 2


if __name__ == '__main__':
    sys.exit(main())
